import yaml

from codekg.ingest.workspace import Workspace
from codekg.models.delta import DeltaBuilder, GraphDelta
from codekg.models.schema import EdgeType, Evidence, NodeType, Plane


def extract_ci(ws: Workspace) -> GraphDelta:
    builder = DeltaBuilder("ci_pipeline_extractor")
    for repo in ws.repos:
        root = ws.repo_path(repo)
        workflows = [(path, "github_action", path.stem) for path in sorted((root / ".github/workflows").glob("*.y*ml"))]
        circleci = [(path, "circleci", "circleci") for path in (root / ".circleci").glob("config.yml")]
        for path, kind, pipeline in [*workflows, *circleci]:
            config = yaml.safe_load(path.read_text(encoding="utf-8"))
            default_name = f"{repo}-circleci" if kind == "circleci" else pipeline
            evidence = Evidence(repo=repo, file_path=ws.rel_path(repo, path))
            pipeline_id = builder.node(
                f"ci:{repo}:{pipeline}",
                NodeType.BUILD_PIPELINE,
                kind,
                Plane.BUILD,
                config.get("name") or default_name,
                evidence,
                {"repo": repo, "jobs": list(config.get("jobs") or {})},
            )
            builder.edge(f"repo:{repo}", EdgeType.CONTAINS, pipeline_id, Plane.CROSS_PLANE, [evidence])
    return builder.delta
