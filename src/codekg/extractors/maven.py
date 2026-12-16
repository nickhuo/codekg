import xml.etree.ElementTree as ET
from pathlib import Path

from codekg.ingest.workspace import Workspace
from codekg.models.delta import DeltaBuilder, GraphDelta
from codekg.models.schema import EdgeType, Evidence, NodeType, Plane


def xml_children(element: ET.Element, path: str) -> list[ET.Element]:
    namespace = element.tag.split("}")[0] + "}" if element.tag.startswith("{") else ""
    return element.findall("/".join(f"{namespace}{part}" for part in path.split("/")))


def xml_text(element: ET.Element, path: str) -> str | None:
    found = xml_children(element, path)
    return found[0].text.strip() if found and found[0].text else None


def module_coordinates(pom: ET.Element) -> tuple[str, str] | None:
    group_id = xml_text(pom, "groupId") or xml_text(pom, "parent/groupId")
    artifact_id = xml_text(pom, "artifactId")
    return (group_id, artifact_id) if group_id and artifact_id else None


class ModuleOwners:
    def __init__(self, ws: Workspace) -> None:
        self.ws = ws
        self.owner_of_folder: dict[Path, str | None] = {}

    def owner(self, repo: str, file_path: Path) -> str | None:
        return self.folder_owner(self.ws.repo_path(repo), file_path.parent)

    def folder_owner(self, repo_root: Path, folder: Path) -> str | None:
        if folder not in self.owner_of_folder:
            pom = folder / "pom.xml"
            if pom.is_file():
                coordinates = module_coordinates(ET.parse(pom).getroot())
                owner = f"mod:{coordinates[0]}:{coordinates[1]}" if coordinates else None
            elif folder == repo_root:
                owner = None
            else:
                owner = self.folder_owner(repo_root, folder.parent)
            self.owner_of_folder[folder] = owner
        return self.owner_of_folder[folder]


def extract_maven(ws: Workspace) -> GraphDelta:
    builder = DeltaBuilder("maven_pom_extractor")
    for repo, spec in ws.repos.items():
        repo_id = builder.node(
            f"repo:{repo}",
            NodeType.REPOSITORY,
            "git_repo",
            Plane.DESIGN,
            repo,
            Evidence(repo=repo, file_path="."),
            {"url": spec.url, "commit": spec.commit},
        )
        for pom_path in ws.find_files(repo, "pom.xml"):
            pom = ET.parse(pom_path).getroot()
            coordinates = module_coordinates(pom)
            if coordinates is None:
                continue
            group_id, artifact_id = coordinates
            packaging = xml_text(pom, "packaging") or "jar"
            evidence = Evidence(repo=repo, file_path=ws.rel_path(repo, pom_path))
            module_id = builder.node(
                f"mod:{group_id}:{artifact_id}",
                NodeType.CODE_MODULE,
                "maven_module",
                Plane.DESIGN,
                artifact_id,
                evidence,
                {"group_id": group_id, "artifact_id": artifact_id, "packaging": packaging, "repo": repo},
            )
            builder.edge(repo_id, EdgeType.CONTAINS, module_id, Plane.DESIGN, [evidence])
            if packaging == "war":
                war_id = builder.node(
                    f"art:war:{group_id}:{artifact_id}",
                    NodeType.ARTIFACT,
                    "war",
                    Plane.BUILD,
                    f"{artifact_id}.war",
                    evidence,
                    {"group_id": group_id, "artifact_id": artifact_id},
                )
                builder.edge(module_id, EdgeType.BUILDS, war_id, Plane.CROSS_PLANE, [evidence])
            for dependency in xml_children(pom, "dependencies/dependency"):
                dependency_group = xml_text(dependency, "groupId")
                if dependency_group == "${project.groupId}":
                    dependency_group = group_id
                target_id = f"mod:{dependency_group}:{xml_text(dependency, 'artifactId')}"
                scope = xml_text(dependency, "scope") or "compile"
                if scope != "test" and target_id != module_id:
                    builder.edge(module_id, EdgeType.DEPENDS_ON, target_id, Plane.DESIGN, [evidence], {"scope": scope})
    return builder.delta
