import re

from codekg.extractors.java_source import line_of, load_java_index
from codekg.extractors.maven import ModuleOwners
from codekg.ingest.workspace import Workspace
from codekg.models.delta import DeltaBuilder, GraphDelta
from codekg.models.schema import EdgeType, Evidence, NodeType, Plane

CLASS_PATH_RE = re.compile(r"@Path\s*\(\s*([^)]+?)\s*\)[\s\S]{0,400}?\bclass\s+(\w+)")
JAX_RS_PATH_IMPORTS = ("import jakarta.ws.rs.Path;", "import javax.ws.rs.Path;")


def extract_java_surface(ws: Workspace) -> GraphDelta:
    builder = DeltaBuilder("java_surface_extractor")
    owners = ModuleOwners(ws)
    index = load_java_index(ws)
    for java_file in index.files:
        module_id = owners.owner(java_file.repo, java_file.path)
        if not module_id or not any(statement in java_file.text for statement in JAX_RS_PATH_IMPORTS):
            continue
        for match in CLASS_PATH_RE.finditer(java_file.text):
            expression, class_name = match.groups()
            resolved = index.resolve_string(expression, java_file.path.stem)
            properties = {"path": expression if resolved is None else resolved, "repo": java_file.repo}
            if resolved is None or not expression.startswith('"'):
                properties["path_expression"] = expression
            evidence = Evidence(
                repo=java_file.repo, file_path=java_file.rel_path, line_start=line_of(java_file.text, match.start())
            )
            interface_id = builder.node(
                f"iface:jaxrs:{class_name}",
                NodeType.INTERFACE,
                "jaxrs_rest_api",
                Plane.DESIGN,
                class_name,
                evidence,
                properties,
            )
            builder.edge(module_id, EdgeType.PROVIDES, interface_id, Plane.DESIGN, [evidence])
    return builder.delta
