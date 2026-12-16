import re
from pathlib import Path

from codekg.extractors.base import BaseExtractor
from codekg.extractors.java_source import line_of, load_java_index
from codekg.extractors.maven_utils import resolve_owning_module_id
from codekg.ingest.workspace import Workspace
from codekg.models.delta import GraphDelta
from codekg.models.schema import (
    Edge,
    EdgeType,
    Evidence,
    ExtractionMethod,
    Node,
    NodeType,
    Plane,
    Provenance,
)

CONFIG_ANNOTATION_RE = re.compile(r"@Config\s*\(\s*([^)]+?)\s*\)([^;]*);")
DEFAULT_ANNOTATION_RE = re.compile(r'@Default\s*\(\s*"((?:[^"\\]|\\.)*)"\s*\)')
SYSTEM_PROPERTY_RE = re.compile(r"-D([a-z][\w.]*)=\$\{?([A-Z][A-Z0-9_]*)(?::-([^}\s\"]*))?\}?")
PROPERTY_KEY_RE = re.compile(r"^[A-Za-z][\w-]*(?:\.[\w-]+)+$")
CONFIG_IMPORT = "import org.skife.config.Config;"


class ConfigExtractor(BaseExtractor):
    name = "config_extractor"

    def extract(self, ws: Workspace) -> GraphDelta:
        nodes: list[Node] = []
        edges: list[Edge] = []
        self.scan_config_readers(ws, nodes, edges)
        for repo_name in ws.repos:
            pom_cache: dict[Path, str | None] = {}
            for properties_file in ws.find_files(repo_name, "*.properties"):
                rel = ws.rel_path(repo_name, properties_file)
                if "/src/main/resources/" not in f"/{rel}":
                    continue
                module_id = resolve_owning_module_id(ws.repo_path(repo_name), properties_file, pom_cache)
                if module_id:
                    self.scan_bundled_properties(repo_name, rel, properties_file, module_id, nodes, edges)
            for script in ws.find_files(repo_name, "*.sh"):
                self.scan_env_mapping(repo_name, ws.rel_path(repo_name, script), script, nodes, edges)
        return GraphDelta(extractor=self.name, nodes=nodes, edges=edges)

    def provenance(self, repo: str, rel: str, line: int) -> Provenance:
        return Provenance(
            method=ExtractionMethod.DETERMINISTIC,
            extractor=self.name,
            evidence=[Evidence(repo=repo, file_path=rel, line_start=line)],
        )

    def scan_config_readers(self, ws: Workspace, nodes: list[Node], edges: list[Edge]) -> None:
        index = load_java_index(ws)
        pom_caches: dict[str, dict[Path, str | None]] = {}
        for java_file in index.files:
            matches = list(CONFIG_ANNOTATION_RE.finditer(java_file.text))
            if not matches or CONFIG_IMPORT not in java_file.text:
                continue
            module_id = resolve_owning_module_id(
                ws.repo_path(java_file.repo), java_file.path, pom_caches.setdefault(java_file.repo, {})
            )
            if not module_id:
                continue
            for match in matches:
                key = index.resolve_string(match.group(1), java_file.path.stem)
                if key is None:
                    continue
                default = DEFAULT_ANNOTATION_RE.search(match.group(2))
                provenance = self.provenance(java_file.repo, java_file.rel_path, line_of(java_file.text, match.start()))
                node = property_node(key, provenance, default.group(1) if default else None)
                nodes.append(node)
                edges.append(
                    Edge(
                        id=f"{module_id}--{EdgeType.ACCESSES.value}-->{node.id}",
                        source=module_id,
                        target=node.id,
                        type=EdgeType.ACCESSES,
                        plane=Plane.DESIGN,
                        properties={"mode": "read"},
                        provenance=provenance,
                    )
                )

    def scan_bundled_properties(
        self, repo: str, rel: str, path: Path, module_id: str, nodes: list[Node], edges: list[Edge]
    ) -> None:
        for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
            key, separator, value = line.partition("=")
            key = key.strip()
            if not separator or key.startswith("#") or not PROPERTY_KEY_RE.match(key):
                continue
            provenance = self.provenance(repo, rel, line_no)
            node = property_node(key, provenance, None)
            nodes.append(node)
            edges.append(
                Edge(
                    id=f"{module_id}--{EdgeType.CONFIGURES.value}-->{node.id}",
                    source=module_id,
                    target=node.id,
                    type=EdgeType.CONFIGURES,
                    plane=Plane.DESIGN,
                    properties={"value": value.strip(), "file": rel},
                    provenance=provenance,
                )
            )

    def scan_env_mapping(self, repo: str, rel: str, path: Path, nodes: list[Node], edges: list[Edge]) -> None:
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "-D" not in text:
            return
        for line_no, line in enumerate(text.splitlines(), start=1):
            for system_property in SYSTEM_PROPERTY_RE.finditer(line):
                properties = {"via": "JVM system property"}
                if system_property.group(3):
                    properties["default"] = system_property.group(3)
                provenance = self.provenance(repo, rel, line_no)
                env = env_node(system_property.group(2), provenance)
                prop = property_node(system_property.group(1), provenance, None)
                nodes.extend([env, prop])
                edges.append(
                    Edge(
                        id=f"{env.id}--{EdgeType.CONFIGURES.value}-->{prop.id}",
                        source=env.id,
                        target=prop.id,
                        type=EdgeType.CONFIGURES,
                        plane=Plane.CROSS_PLANE,
                        properties=properties,
                        provenance=provenance,
                    )
                )


def property_node(key: str, provenance: Provenance, default: str | None) -> Node:
    return Node(
        id=f"cfg:{key}",
        type=NodeType.CONFIG_ITEM,
        kind="java_property",
        plane=Plane.DESIGN,
        name=key,
        properties={"default": default} if default is not None else {},
        provenance=provenance,
    )


def env_node(name: str, provenance: Provenance) -> Node:
    return Node(
        id=f"cfg:{name}",
        type=NodeType.CONFIG_ITEM,
        kind="env_var",
        plane=Plane.DEPLOY,
        name=name,
        provenance=provenance,
    )
