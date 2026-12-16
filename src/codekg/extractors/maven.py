from pathlib import Path
import xml.etree.ElementTree as ET

from codekg.extractors.base import BaseExtractor
from codekg.extractors.maven_utils import parse_pom_coords, xml_children, xml_tag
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


class MavenExtractor(BaseExtractor):
    name = "maven_pom_extractor"

    def extract(self, ws: Workspace) -> GraphDelta:
        nodes: list[Node] = []
        edges: list[Edge] = []

        for repo_name, spec in ws.repos.items():
            repo_id = f"repo:{repo_name}"
            nodes.append(
                Node(
                    id=repo_id,
                    type=NodeType.REPOSITORY,
                    kind="git_repo",
                    plane=Plane.DESIGN,
                    name=repo_name,
                    properties={"url": spec.url, "commit": spec.commit},
                    provenance=Provenance(
                        method=ExtractionMethod.DETERMINISTIC,
                        extractor=self.name,
                        evidence=[Evidence(repo=repo_name, file_path=".")],
                    ),
                )
            )

            for pom_path in ws.find_files(repo_name, "pom.xml"):
                self._parse_pom(ws, repo_name, repo_id, pom_path, nodes, edges)

        return GraphDelta(extractor=self.name, nodes=nodes, edges=edges)

    def _parse_pom(
        self,
        ws: Workspace,
        repo_name: str,
        repo_id: str,
        pom_path: Path,
        nodes: list[Node],
        edges: list[Edge],
    ) -> None:
        coords = parse_pom_coords(pom_path)
        if coords is None:
            return
        group_id, artifact_id, packaging = coords

        try:
            root = ET.parse(pom_path).getroot()
        except ET.ParseError:
            return

        rel = ws.rel_path(repo_name, pom_path)
        ev = Evidence(repo=repo_name, file_path=rel)
        prov = Provenance(
            method=ExtractionMethod.DETERMINISTIC, extractor=self.name, evidence=[ev]
        )

        mod_id = f"mod:{group_id}:{artifact_id}"
        nodes.append(
            Node(
                id=mod_id,
                type=NodeType.CODE_MODULE,
                kind="maven_module",
                plane=Plane.DESIGN,
                name=artifact_id,
                properties={
                    "group_id": group_id,
                    "artifact_id": artifact_id,
                    "packaging": packaging,
                    "repo": repo_name,
                },
                provenance=prov,
            )
        )
        edges.append(
            Edge(
                id=f"{repo_id}--{EdgeType.CONTAINS.value}-->{mod_id}",
                source=repo_id,
                target=mod_id,
                type=EdgeType.CONTAINS,
                plane=Plane.DESIGN,
                provenance=prov,
            )
        )

        if packaging == "war":
            art_id = f"art:war:{group_id}:{artifact_id}"
            nodes.append(
                Node(
                    id=art_id,
                    type=NodeType.ARTIFACT,
                    kind="war",
                    plane=Plane.BUILD,
                    name=f"{artifact_id}.war",
                    properties={"group_id": group_id, "artifact_id": artifact_id},
                    provenance=prov,
                )
            )
            edges.append(
                Edge(
                    id=f"{mod_id}--{EdgeType.BUILDS.value}-->{art_id}",
                    source=mod_id,
                    target=art_id,
                    type=EdgeType.BUILDS,
                    plane=Plane.CROSS_PLANE,
                    provenance=prov,
                )
            )

        for dep in xml_children(root, "dependencies/dependency"):
            dep_gid = xml_tag(dep, "groupId")
            dep_aid = xml_tag(dep, "artifactId")
            scope = xml_tag(dep, "scope") or "compile"
            if not dep_gid or not dep_aid or scope == "test":
                continue
            if dep_gid == "${project.groupId}":
                dep_gid = group_id
            target_id = f"mod:{dep_gid}:{dep_aid}"
            if target_id == mod_id:
                continue
            edges.append(
                Edge(
                    id=f"{mod_id}--{EdgeType.DEPENDS_ON.value}-->{target_id}",
                    source=mod_id,
                    target=target_id,
                    type=EdgeType.DEPENDS_ON,
                    plane=Plane.DESIGN,
                    properties={"scope": scope},
                    provenance=prov,
                )
            )
