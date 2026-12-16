from pathlib import Path
import yaml

from codekg.extractors.base import BaseExtractor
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


class CiExtractor(BaseExtractor):
    """Extracts GitHub Actions and CircleCI build pipelines."""

    name = "ci_pipeline_extractor"

    def extract(self, ws: Workspace) -> GraphDelta:
        nodes: list[Node] = []
        edges: list[Edge] = []

        for repo_name in ws.repos:
            repo_id = f"repo:{repo_name}"
            repo_root = ws.repo_path(repo_name)

            # 1. GitHub Actions
            wf_dir = repo_root / ".github" / "workflows"
            if wf_dir.is_dir():
                for wf in sorted(wf_dir.glob("*.y*ml")):
                    self._parse_github_action(ws, repo_name, repo_id, wf, nodes, edges)

            # 2. CircleCI
            circle_cfg = repo_root / ".circleci" / "config.yml"
            if circle_cfg.is_file():
                self._parse_circleci(ws, repo_name, repo_id, circle_cfg, nodes, edges)

        return GraphDelta(extractor=self.name, nodes=nodes, edges=edges)

    def _parse_github_action(
        self,
        ws: Workspace,
        repo_name: str,
        repo_id: str,
        wf_path: Path,
        nodes: list[Node],
        edges: list[Edge],
    ) -> None:
        try:
            data = yaml.safe_load(wf_path.read_text(encoding="utf-8")) or {}
        except (yaml.YAMLError, OSError):
            return
        if not isinstance(data, dict):
            return

        rel = ws.rel_path(repo_name, wf_path)
        name = str(data.get("name") or wf_path.stem)
        jobs = list((data.get("jobs") or {}).keys()) if isinstance(data.get("jobs"), dict) else []
        pipe_id = f"ci:{repo_name}:{wf_path.stem}"
        prov = Provenance(
            method=ExtractionMethod.DETERMINISTIC,
            extractor=self.name,
            evidence=[Evidence(repo=repo_name, file_path=rel)],
        )
        nodes.append(
            Node(
                id=pipe_id,
                type=NodeType.BUILD_PIPELINE,
                kind="github_action",
                plane=Plane.BUILD,
                name=name,
                properties={"repo": repo_name, "jobs": jobs},
                provenance=prov,
            )
        )
        edges.append(
            Edge(
                id=f"{repo_id}--{EdgeType.CONTAINS.value}-->{pipe_id}",
                source=repo_id,
                target=pipe_id,
                type=EdgeType.CONTAINS,
                plane=Plane.CROSS_PLANE,
                provenance=prov,
            )
        )

    def _parse_circleci(
        self,
        ws: Workspace,
        repo_name: str,
        repo_id: str,
        cfg_path: Path,
        nodes: list[Node],
        edges: list[Edge],
    ) -> None:
        try:
            data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        except (yaml.YAMLError, OSError):
            return
        if not isinstance(data, dict):
            return

        rel = ws.rel_path(repo_name, cfg_path)
        jobs = list((data.get("jobs") or {}).keys()) if isinstance(data.get("jobs"), dict) else []
        pipe_id = f"ci:{repo_name}:circleci"
        prov = Provenance(
            method=ExtractionMethod.DETERMINISTIC,
            extractor=self.name,
            evidence=[Evidence(repo=repo_name, file_path=rel)],
        )
        nodes.append(
            Node(
                id=pipe_id,
                type=NodeType.BUILD_PIPELINE,
                kind="circleci",
                plane=Plane.BUILD,
                name=f"{repo_name}-circleci",
                properties={"repo": repo_name, "jobs": jobs},
                provenance=prov,
            )
        )
        edges.append(
            Edge(
                id=f"{repo_id}--{EdgeType.CONTAINS.value}-->{pipe_id}",
                source=repo_id,
                target=pipe_id,
                type=EdgeType.CONTAINS,
                plane=Plane.CROSS_PLANE,
                provenance=prov,
            )
        )
