from codekg.extractors.ci import extract_ci
from codekg.extractors.config import extract_config
from codekg.extractors.deploy import extract_deploy
from codekg.extractors.java_surface import extract_java_surface
from codekg.extractors.maven import extract_maven
from codekg.extractors.sql import extract_sql
from codekg.graph.merger import merge_deltas
from codekg.ingest.workspace import Workspace
from codekg.models.schema import KnowledgeGraph

EXTRACTORS = (extract_maven, extract_java_surface, extract_sql, extract_config, extract_ci, extract_deploy)


def extract_skeleton(ws: Workspace) -> KnowledgeGraph:
    deltas = [extract(ws) for extract in EXTRACTORS]
    kg = merge_deltas(repos={repo: spec.commit for repo, spec in ws.repos.items()}, deltas=deltas)
    kg.run_metrics["extractors"] = {d.extractor: {"nodes": len(d.nodes), "edges": len(d.edges)} for d in deltas}
    return kg


def render_skeleton_index(kg: KnowledgeGraph) -> str:
    lines = [
        "# Skeleton Knowledge Graph Index",
        "",
        "| ID | Plane | Type | Name | Primary Evidence |",
        "|---|---|---|---|---|",
    ]
    for node in kg.nodes:
        evidence = node.provenance.evidence[0]
        lines.append(
            f"| `{node.id}` | {node.plane.value} | {node.type.value} | {node.name} | {evidence.repo}:{evidence.file_path} |"
        )
    return "\n".join(lines) + "\n"
