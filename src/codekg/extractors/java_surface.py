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

CLASS_PATH_RE = re.compile(r"@Path\s*\(\s*([^)]+?)\s*\)[\s\S]{0,400}?\bclass\s+(\w+)")
JAX_RS_PATH_IMPORTS = ("import jakarta.ws.rs.Path;", "import javax.ws.rs.Path;")


class JavaSurfaceExtractor(BaseExtractor):
    name = "java_surface_extractor"

    def extract(self, ws: Workspace) -> GraphDelta:
        index = load_java_index(ws)
        nodes: list[Node] = []
        edges: list[Edge] = []
        pom_caches: dict[str, dict[Path, str | None]] = {}
        for java_file in index.files:
            if not any(statement in java_file.text for statement in JAX_RS_PATH_IMPORTS):
                continue
            module_id = resolve_owning_module_id(
                ws.repo_path(java_file.repo), java_file.path, pom_caches.setdefault(java_file.repo, {})
            )
            if not module_id:
                continue
            for match in CLASS_PATH_RE.finditer(java_file.text):
                expression = match.group(1)
                class_name = match.group(2)
                resolved = index.resolve_string(expression, java_file.path.stem)
                provenance = Provenance(
                    method=ExtractionMethod.DETERMINISTIC,
                    extractor=self.name,
                    evidence=[
                        Evidence(
                            repo=java_file.repo,
                            file_path=java_file.rel_path,
                            line_start=line_of(java_file.text, match.start()),
                        )
                    ],
                )
                interface_id = f"iface:jaxrs:{class_name}"
                properties = {"path": resolved if resolved is not None else expression, "repo": java_file.repo}
                if resolved is None or not expression.startswith('"'):
                    properties["path_expression"] = expression
                nodes.append(
                    Node(
                        id=interface_id,
                        type=NodeType.INTERFACE,
                        kind="jaxrs_rest_api",
                        plane=Plane.DESIGN,
                        name=class_name,
                        properties=properties,
                        provenance=provenance,
                    )
                )
                edges.append(
                    Edge(
                        id=f"{module_id}--{EdgeType.PROVIDES.value}-->{interface_id}",
                        source=module_id,
                        target=interface_id,
                        type=EdgeType.PROVIDES,
                        plane=Plane.DESIGN,
                        provenance=provenance,
                    )
                )
        return GraphDelta(extractor=self.name, nodes=nodes, edges=edges)
