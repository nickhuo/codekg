from pathlib import Path

from codekg.conventions.apply import apply_conventions
from codekg.conventions.coverage import coverage_report, relation_cells
from codekg.conventions.spec import (
    ConventionOutcome,
    ExtractionPattern,
    NodeRef,
    ProjectConventions,
    RelationFinding,
)
from codekg.extractors.skeleton import extract_skeleton
from codekg.graph.merger import merge_deltas
from codekg.ingest.workspace import RepoSpec, Workspace
from codekg.models.schema import EdgeType, Evidence, KnowledgeGraph, NodeType, Plane

POM = "<project><groupId>org.example</groupId><artifactId>{name}</artifactId></project>"
CITED = [Evidence(repo="app", file_path="pom.xml")]
FILES = {
    "app/pom.xml": POM.format(name="app"),
    "app/src/main/java/Settings.java": """class Settings {
    String url = props.getProperty("org.example.dao.url");
    String user = props.getProperty("org.example.dao.user");
    void save() { props.setProperty("org.example.dao.url", url); }
}""",
    "app/src/main/resources/app.properties": "org.example.dao.url=jdbc:h2:mem\norg.example.unused=1\n",
}
READ_PROPERTY = ExtractionPattern(
    relation="CodeModule-ACCESSES->ConfigItem",
    file_glob="**/src/main/java/**/*.java",
    match_pattern=r'getProperty\("(?P<key>[\w.]+)"\)',
    source=NodeRef(type=NodeType.CODE_MODULE, id="{module}"),
    edge_type=EdgeType.ACCESSES,
    target=NodeRef(type=NodeType.CONFIG_ITEM, id="cfg:{key}", kind="java_property"),
    properties={"mode": "read"},
    evidence=CITED,
)
WRITE_PROPERTY = READ_PROPERTY.model_copy(
    update={"match_pattern": r'setProperty\("(?P<key>[\w.]+)"', "properties": {"mode": "write"}}
)


def build(tmp_path: Path, spec: ProjectConventions) -> tuple[KnowledgeGraph, KnowledgeGraph, list[ConventionOutcome]]:
    for rel, text in FILES.items():
        path = tmp_path / "ws" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    ws = Workspace(root=tmp_path / "ws", output_dir=tmp_path, repos={"app": RepoSpec("app", "https://x", "abc")})
    skeleton = extract_skeleton(ws)
    delta, outcomes = apply_conventions(spec, ws, {n.id: n.plane for n in skeleton.nodes})
    return skeleton, merge_deltas(repos=skeleton.repos, deltas=[delta], base_graph=skeleton), outcomes


def test_pattern_links_owning_module_creates_properties_and_combines_modes(tmp_path: Path) -> None:
    _, kg, outcomes = build(tmp_path, ProjectConventions(patterns=[READ_PROPERTY, WRITE_PROPERTY]))
    edges = {e.id: e for e in kg.edges}
    url = edges["mod:org.example:app--ACCESSES-->cfg:org.example.dao.url"]
    assert url.properties == {"mode": "read_write"}
    assert url.plane == Plane.DESIGN
    assert url.provenance.evidence[0].line_start == 2
    assert edges["mod:org.example:app--ACCESSES-->cfg:org.example.dao.user"].properties == {"mode": "read"}
    assert {n.id: n.kind for n in kg.nodes}["cfg:org.example.dao.user"] == "java_property"
    assert [(o.matches, o.error) for o in outcomes] == [(2, None), (1, None)]


def test_unusable_patterns_are_reported_with_the_reason(tmp_path: Path) -> None:
    missing_node = READ_PROPERTY.model_copy(
        update={"target": NodeRef(type=NodeType.CONFIG_ITEM, id="cfg:{key}")}
    )
    unknown_field = READ_PROPERTY.model_copy(update={"properties": {"mode": "{access}"}})
    _, kg, outcomes = build(tmp_path, ProjectConventions(patterns=[missing_node, unknown_field]))
    assert (outcomes[0].matches, outcomes[0].unknown_endpoints) == (2, 1)
    assert outcomes[0].error is None
    assert outcomes[1].error == "templates use fields that are not named groups: ['access']"
    assert "mod:org.example:app--ACCESSES-->cfg:org.example.dao.user" not in {e.id for e in kg.edges}


def test_coverage_lists_every_relation_and_flags_missing_or_empty_findings(tmp_path: Path) -> None:
    finding = RelationFinding(
        relation="CodeModule-ACCESSES->ConfigItem", handling="pattern", how_written="getProperty calls", evidence=CITED
    )
    spec = ProjectConventions(relations=[finding])
    skeleton, _, _ = build(tmp_path, spec)
    report = coverage_report(skeleton, spec, [])
    cells = {r.relation: r for r in report.relations}
    assert [r.relation for r in report.relations] == relation_cells()
    assert len(cells) == 32
    assert cells["CodeModule-ACCESSES->ConfigItem"].problem == (
        "marked as a pattern, but no convention produced an edge for it"
    )
    assert cells["Repository-CONTAINS->CodeModule"].rule_edges == 1
    assert cells["Repository-CONTAINS->CodeModule"].problem == "no finding for this relation"
    probes = {p.name: p for p in report.probes}
    assert probes["property_set_but_never_read"].examples == ["org.example.dao.url", "org.example.unused"]

    _, kg, outcomes = build(tmp_path, ProjectConventions(relations=[finding], patterns=[READ_PROPERTY]))
    applied = coverage_report(kg, spec, outcomes)
    assert {r.relation: r for r in applied.relations}["CodeModule-ACCESSES->ConfigItem"].problem is None
    assert {p.name: p.examples for p in applied.probes}["property_set_but_never_read"] == ["org.example.unused"]
