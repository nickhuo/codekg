from codekg.graph.impact import ImpactAnalyzer
from codekg.graph.merger import merge_deltas
from codekg.models.delta import DeltaBuilder
from codekg.models.schema import EdgeType, Evidence, NodeType, Plane


def analyzer() -> ImpactAnalyzer:
    builder = DeltaBuilder("test")
    for node_id, node_type, name, repo, path in (
        ("mod:base", NodeType.CODE_MODULE, "base", "platform", "base/pom.xml"),
        ("mod:core", NodeType.CODE_MODULE, "core", "app", "core/pom.xml"),
        ("mod:web", NodeType.CODE_MODULE, "web", "app", "web/pom.xml"),
        ("cfg:app.db.url", NodeType.CONFIG_ITEM, "app.db.url", "app", "core/src/DbConfig.java"),
        ("cfg:APP_DB_URL", NodeType.CONFIG_ITEM, "APP_DB_URL", "deploy", "start.sh"),
        ("ds:bundles", NodeType.DATA_STORE, "bundles", "app", "core/ddl.sql"),
        ("art:web", NodeType.ARTIFACT, "web.war", "app", "web/pom.xml"),
    ):
        builder.node(node_id, node_type, "test", Plane.DESIGN, name, Evidence(repo=repo, file_path=path))
    for source, edge_type, target, repo, path in (
        ("mod:core", EdgeType.DEPENDS_ON, "mod:base", "app", "core/pom.xml"),
        ("mod:web", EdgeType.DEPENDS_ON, "mod:core", "app", "web/pom.xml"),
        ("mod:web", EdgeType.BUILDS, "art:web", "app", "web/pom.xml"),
        ("cfg:APP_DB_URL", EdgeType.CONFIGURES, "cfg:app.db.url", "deploy", "start.sh"),
        ("mod:core", EdgeType.CONTAINS, "ds:bundles", "app", "core/ddl.sql"),
    ):
        builder.edge(source, edge_type, target, Plane.DESIGN, [Evidence(repo=repo, file_path=path)])
    return ImpactAnalyzer(merge_deltas(repos={}, deltas=[builder.delta]))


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
