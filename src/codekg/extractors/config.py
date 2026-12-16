import re
from pathlib import Path

from codekg.extractors.deploy import env_node
from codekg.extractors.java_source import line_of, load_java_index
from codekg.extractors.maven import ModuleOwners
from codekg.ingest.workspace import Workspace
from codekg.models.delta import DeltaBuilder, GraphDelta
from codekg.models.schema import EdgeType, Evidence, NodeType, Plane

CONFIG_ANNOTATION_RE = re.compile(r"@Config\s*\(\s*([^)]+?)\s*\)([^;]*);")
DEFAULT_ANNOTATION_RE = re.compile(r'@Default\s*\(\s*"((?:[^"\\]|\\.)*)"\s*\)')
SYSTEM_PROPERTY_RE = re.compile(r"-D([a-z][\w.]*)=\$\{?([A-Z][A-Z0-9_]*)(?::-([^}\s\"]*))?\}?")
PROPERTY_KEY_RE = re.compile(r"^[A-Za-z][\w-]*(?:\.[\w-]+)+$")
CONFIG_IMPORT = "import org.skife.config.Config;"


def extract_config(ws: Workspace) -> GraphDelta:
    builder = DeltaBuilder("config_extractor")
    owners = ModuleOwners(ws)
    scan_config_readers(ws, owners, builder)
    for repo in ws.repos:
        for properties_file in ws.find_files(repo, "*.properties"):
            module_id = owners.owner(repo, properties_file)
            rel = ws.rel_path(repo, properties_file)
            if module_id and "/src/main/resources/" in f"/{rel}":
                scan_bundled_properties(repo, rel, properties_file, module_id, builder)
        for script in ws.find_files(repo, "*.sh"):
            scan_system_properties(repo, ws.rel_path(repo, script), script, builder)
    return builder.delta


def property_node(builder: DeltaBuilder, key: str, evidence: Evidence, default: str | None = None) -> str:
    properties = {} if default is None else {"default": default}
    return builder.node(f"cfg:{key}", NodeType.CONFIG_ITEM, "java_property", Plane.DESIGN, key, evidence, properties)


def scan_config_readers(ws: Workspace, owners: ModuleOwners, builder: DeltaBuilder) -> None:
    index = load_java_index(ws)
    for java_file in index.files:
        module_id = owners.owner(java_file.repo, java_file.path)
        if not module_id or CONFIG_IMPORT not in java_file.text:
            continue
        for match in CONFIG_ANNOTATION_RE.finditer(java_file.text):
            key = index.resolve_string(match.group(1), java_file.path.stem)
            if key is None:
                continue
            default = DEFAULT_ANNOTATION_RE.search(match.group(2))
            evidence = Evidence(
                repo=java_file.repo, file_path=java_file.rel_path, line_start=line_of(java_file.text, match.start())
            )
            property_id = property_node(builder, key, evidence, default.group(1) if default else None)
            builder.edge(module_id, EdgeType.ACCESSES, property_id, Plane.DESIGN, [evidence], {"mode": "read"})


def scan_bundled_properties(repo: str, rel: str, path: Path, module_id: str, builder: DeltaBuilder) -> None:
    for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
        key, separator, value = line.partition("=")
        if separator and PROPERTY_KEY_RE.match(key.strip()):
            evidence = Evidence(repo=repo, file_path=rel, line_start=line_no)
            property_id = property_node(builder, key.strip(), evidence)
            properties = {"value": value.strip(), "file": rel}
            builder.edge(module_id, EdgeType.CONFIGURES, property_id, Plane.DESIGN, [evidence], properties)


def scan_system_properties(repo: str, rel: str, path: Path, builder: DeltaBuilder) -> None:
    text = path.read_text(encoding="utf-8", errors="ignore")
    for match in SYSTEM_PROPERTY_RE.finditer(text):
        key, variable, default = match.groups()
        evidence = Evidence(repo=repo, file_path=rel, line_start=line_of(text, match.start()))
        env_id = env_node(builder, variable, evidence)
        property_id = property_node(builder, key, evidence)
        properties = {"via": "JVM system property"} | ({"default": default} if default else {})
        builder.edge(env_id, EdgeType.CONFIGURES, property_id, Plane.CROSS_PLANE, [evidence], properties)
