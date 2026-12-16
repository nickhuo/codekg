from codekg.graph.impact import ImpactAnalyzer
from codekg.models.schema import (
    Edge,
    EdgeType,
    Evidence,
    ExtractionMethod,
    KnowledgeGraph,
    Node,
    NodeType,
    Plane,
    Provenance,
)


def provenance(repo: str, path: str) -> Provenance:
    return Provenance(
        method=ExtractionMethod.DETERMINISTIC, extractor="t", evidence=[Evidence(repo=repo, file_path=path, line_start=3)]
    )


def node(node_id: str, node_type: NodeType, name: str, repo: str, path: str) -> Node:
    return Node(id=node_id, type=node_type, plane=Plane.DESIGN, name=name, provenance=provenance(repo, path))


def edge(source: str, edge_type: EdgeType, target: str, repo: str, path: str) -> Edge:
    return Edge(
        id=f"{source}--{edge_type.value}-->{target}",
        source=source,
        target=target,
        type=edge_type,
        plane=Plane.DESIGN,
        properties={"mode": "read"} if edge_type == EdgeType.ACCESSES else {},
        provenance=provenance(repo, path),
    )


def analyzer() -> ImpactAnalyzer:
    return ImpactAnalyzer(
        KnowledgeGraph(
            nodes=[
                node("mod:base", NodeType.CODE_MODULE, "base", "platform", "base/pom.xml"),
                node("mod:core", NodeType.CODE_MODULE, "core", "app", "core/pom.xml"),
                node("mod:web", NodeType.CODE_MODULE, "web", "app", "web/pom.xml"),
                node("cfg:app.db.url", NodeType.CONFIG_ITEM, "app.db.url", "app", "core/src/DbConfig.java"),
                node("cfg:APP_DB_URL", NodeType.CONFIG_ITEM, "APP_DB_URL", "deploy", "start.sh"),
                node("ds:bundles", NodeType.DATA_STORE, "bundles", "app", "core/ddl.sql"),
                node("art:web", NodeType.ARTIFACT, "web.war", "app", "web/pom.xml"),
            ],
            edges=[
                edge("mod:core", EdgeType.DEPENDS_ON, "mod:base", "app", "core/pom.xml"),
                edge("mod:web", EdgeType.DEPENDS_ON, "mod:core", "app", "web/pom.xml"),
                edge("mod:web", EdgeType.BUILDS, "art:web", "app", "web/pom.xml"),
                edge("cfg:APP_DB_URL", EdgeType.CONFIGURES, "cfg:app.db.url", "deploy", "start.sh"),
                edge("mod:core", EdgeType.CONTAINS, "ds:bundles", "app", "core/ddl.sql"),
            ],
        )
    )


def test_brief_crosses_repositories_and_reaches_the_deployable() -> None:
    brief = analyzer().brief("platform", "base/src/main/java/Config.java", "")
    assert "Owning module: base (platform/base)" in brief
    assert "Modules that depend on it directly: core (app/core)" in brief
    assert "Modules that depend on it through others: web (app/web)" in brief
    assert "web (app/web) -> web.war" in brief


def test_brief_uses_only_changed_lines_to_find_shared_items() -> None:
    diff = "--- a/bundles/start.sh\n+++ b/bundles/start.sh\n bundles\n+  -Dapp.db.url=$X\n"
    brief = analyzer().brief("deploy", "other.sh", diff)
    assert "No build module owns this file." in brief
    assert "ConfigItem `app.db.url`" in brief
    assert "APP_DB_URL CONFIGURES: deploy/start.sh" in brief
    assert "DataStore `bundles`" not in brief
