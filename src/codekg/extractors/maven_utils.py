import xml.etree.ElementTree as ET
from pathlib import Path


def xml_tag(el: ET.Element, name: str) -> str | None:
    ns = el.tag.split("}")[0] + "}" if el.tag.startswith("{") else ""
    child = el.find(f"{ns}{name}")
    return child.text.strip() if child is not None and child.text else None


def xml_children(el: ET.Element, path: str) -> list[ET.Element]:
    ns = el.tag.split("}")[0] + "}" if el.tag.startswith("{") else ""
    parts = [f"{ns}{p}" for p in path.split("/")]
    return el.findall("/".join(parts))


def parse_pom_coords(pom_path: Path) -> tuple[str, str, str] | None:
    """Return (group_id, artifact_id, packaging) for a pom.xml, or None if invalid."""
    try:
        root = ET.parse(pom_path).getroot()
    except ET.ParseError:
        return None
    parent_el = xml_children(root, "parent")
    parent_gid = xml_tag(parent_el[0], "groupId") if parent_el else None
    group_id = xml_tag(root, "groupId") or parent_gid
    artifact_id = xml_tag(root, "artifactId")
    if not group_id or not artifact_id:
        return None
    packaging = xml_tag(root, "packaging") or "jar"
    return group_id, artifact_id, packaging


def resolve_owning_module_id(
    repo_root: Path,
    file_path: Path,
    cache: dict[Path, str | None],
) -> str | None:
    """Walk up from file_path to repo_root to find the nearest pom.xml and return its mod ID."""
    cur = file_path.parent
    visited: list[Path] = []
    while True:
        if cur in cache:
            result = cache[cur]
            for v in visited:
                cache[v] = result
            return result
        visited.append(cur)
        pom = cur / "pom.xml"
        if pom.is_file():
            coords = parse_pom_coords(pom)
            result = f"mod:{coords[0]}:{coords[1]}" if coords else None
            for v in visited:
                cache[v] = result
            return result
        if cur == repo_root or cur.parent == cur:
            for v in visited:
                cache[v] = None
            return None
        cur = cur.parent
