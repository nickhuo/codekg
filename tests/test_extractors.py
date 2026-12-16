from pathlib import Path

from codekg.conventions.apply import apply_conventions
from codekg.conventions.spec import (
    EnvMapping,
    EventBus,
    ProjectConventions,
    TableTemplate,
)
from codekg.extractors import default_extractors
from codekg.graph.merger import merge_deltas
from codekg.ingest.workspace import RepoSpec, Workspace
from codekg.models.delta import GraphDelta
from codekg.models.schema import (
    EDGE_RULES,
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

POM = """<project><groupId>org.kill-bill.billing</groupId><artifactId>{name}</artifactId></project>"""


CITED = [Evidence(repo="killbill", file_path="pom.xml")]
INTERNAL_BUS = EventBus(
    name="internal",
    subscribe_annotation="org.example.eventbus.Subscribe",
    publish_methods=["post", "postFromTransaction"],
    event_root_types=["BusInternalEvent"],
    subscribers_receive_subtypes=True,
    evidence=CITED,
)


def build_graph(
    tmp_path: Path, files: dict[str, str], conventions: ProjectConventions | None = None
) -> KnowledgeGraph:
    for rel, text in files.items():
        path = tmp_path / ".workspace" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    repos = {name: RepoSpec(name, "https://example.com", "abc") for name in {rel.split("/")[0] for rel in files}}
    ws = Workspace(root=tmp_path / ".workspace", output_dir=tmp_path / "output", repos=repos)
    kg = merge_deltas(repos={k: "abc" for k in repos}, deltas=[e.extract(ws) for e in default_extractors()])
    if conventions is None:
        return kg
    delta, outcomes = apply_conventions(conventions, ws)
    kg = merge_deltas(repos=kg.repos, deltas=[delta], base_graph=kg)
    kg.run_metrics["conventions"] = [o.model_dump() for o in outcomes]
    return kg


def edge(kg: KnowledgeGraph, edge_id: str) -> Edge:
    return next(e for e in kg.edges if e.id == edge_id)


def test_publish_resolves_posted_variable_and_bus(tmp_path: Path) -> None:
    kg = build_graph(
        tmp_path,
        {
            "killbill/api/pom.xml": POM.format(name="killbill-api"),
            "killbill/api/src/main/java/a/BusInternalEvent.java": "public interface BusInternalEvent extends BusEvent {}",
            "killbill/api/src/main/java/a/TenantChangeInternalEvent.java": "public interface TenantChangeInternalEvent extends BusInternalEvent {}",
            "killbill/tenant/pom.xml": POM.format(name="killbill-tenant"),
            "killbill/tenant/src/main/java/a/DefaultTenantChangeEvent.java": "public class DefaultTenantChangeEvent implements TenantChangeInternalEvent {}",
            "killbill/tenant/src/main/java/a/Notifier.java": """import org.example.eventbus.Subscribe;
public class Notifier {
    public void notify(final boolean changed) {
        final BusInternalEvent event;
        event = new DefaultTenantChangeEvent();
        parent.getEventBus().post(event);
    }

    private void forward(final BusInternalEvent event) {
        eventBus.post(event);
    }

    public void call() {
        httpClient.post(request);
    }
}""",
        },
        ProjectConventions(event_buses=[INTERNAL_BUS]),
    )
    resolved = edge(kg, "mod:org.kill-bill.billing:killbill-tenant--PROVIDES-->evt:bus:DefaultTenantChangeEvent")
    assert resolved.properties == {"bus": "internal", "resolved": True}
    unresolved = edge(kg, "mod:org.kill-bill.billing:killbill-tenant--PROVIDES-->evt:bus:BusInternalEvent")
    assert unresolved.properties["resolved"] is False
    assert len([e for e in kg.edges if e.type == EdgeType.PROVIDES]) == 2


def test_subscription_to_supertype_reaches_every_subtype(tmp_path: Path) -> None:
    kg = build_graph(
        tmp_path,
        {
            "killbill/api/pom.xml": POM.format(name="killbill-api"),
            "killbill/api/src/main/java/a/BusInternalEvent.java": "public interface BusInternalEvent extends BusEvent {}",
            "killbill/api/src/main/java/a/InvoiceCreationInternalEvent.java": "public interface InvoiceCreationInternalEvent extends BusInternalEvent {}",
            "killbill/beatrix/pom.xml": POM.format(name="killbill-beatrix"),
            "killbill/beatrix/src/main/java/a/Listener.java": """import org.example.eventbus.Subscribe;
public class Listener {
    @AllowConcurrentEvents
    @Subscribe
    public void handleAll(final BusInternalEvent event) {}
}""",
        },
        ProjectConventions(event_buses=[INTERNAL_BUS]),
    )
    via = edge(kg, "mod:org.kill-bill.billing:killbill-beatrix--USES-->evt:bus:InvoiceCreationInternalEvent")
    assert via.properties == {"via_supertype": "BusInternalEvent"}
    direct = edge(kg, "mod:org.kill-bill.billing:killbill-beatrix--USES-->evt:bus:BusInternalEvent")
    assert direct.properties == {}


def test_rest_path_and_config_keys_resolve_through_constants(tmp_path: Path) -> None:
    kg = build_graph(
        tmp_path,
        {
            "killbill/jaxrs/pom.xml": POM.format(name="killbill-jaxrs"),
            "killbill/jaxrs/src/main/java/a/JaxrsResource.java": """public interface JaxrsResource {
    String API_VERSION = "/1.0";
    String PREFIX = API_VERSION + "/kb";
    String ACCOUNTS_PATH = PREFIX + "/" + "accounts";
}""",
            "killbill/jaxrs/src/main/java/a/AccountResource.java": "import jakarta.ws.rs.Path;\n@Path(JaxrsResource.ACCOUNTS_PATH)\npublic class AccountResource {}",
            "killbill/jaxrs/src/main/java/a/DbConfig.java": """import org.skife.config.Config;
public interface DbConfig {
    String DATA_SOURCE_PROP_PREFIX = "org.killbill.billing.osgi.dao.";

    @Config(DATA_SOURCE_PROP_PREFIX + "url")
    @Default("jdbc:h2:file")
    String getJdbcUrl();
}""",
        },
    )
    account = next(n for n in kg.nodes if n.id == "iface:jaxrs:AccountResource")
    assert account.properties["path"] == "/1.0/kb/accounts"
    reader = edge(kg, "mod:org.kill-bill.billing:killbill-jaxrs--ACCESSES-->cfg:org.killbill.billing.osgi.dao.url")
    assert reader.properties == {"mode": "read"}
    assert next(n for n in kg.nodes if n.id == "cfg:org.killbill.billing.osgi.dao.url").properties["default"] == "jdbc:h2:file"


def test_bundled_properties_and_env_mapping(tmp_path: Path) -> None:
    kg = build_graph(
        tmp_path,
        {
            "killbill/profiles/killbill/pom.xml": POM.format(name="killbill-profiles-killbill"),
            "killbill/profiles/killbill/src/main/resources/killbill-server.properties": "# comment\norg.killbill.server.test.mode=true\nother.key=1\n",
            "killbill-cloud/docker/setenv2.sh": """if [ ! -z ${KILLBILL_OSGI_DAO_URL+x} ]; then
  export KB_org_killbill_billing_osgi_dao_url=$KILLBILL_OSGI_DAO_URL
elif [ ! -z ${KILLBILL_DAO_URL+x} ]; then
  export KB_org_killbill_billing_osgi_dao_url=$KILLBILL_DAO_URL
fi
if [ ! -z ${KILLBILL_DAO_URL+x} ]; then
  export KB_org_killbill_dao_url=$KILLBILL_DAO_URL
fi
""",
        },
        ProjectConventions(
            env_mappings=[
                EnvMapping(
                    file_glob="docker/*.sh",
                    line_pattern=r"^\s*export\s+KB_(?P<key>\w+)=\$\{?(?P<env>[A-Z][A-Z0-9_]*)\}?\s*$",
                    key_transform="underscore_to_dot",
                    evidence=CITED,
                )
            ]
        ),
    )
    bundled = edge(kg, "mod:org.kill-bill.billing:killbill-profiles-killbill--CONFIGURES-->cfg:org.killbill.server.test.mode")
    assert bundled.properties["value"] == "true"
    assert edge(kg, "mod:org.kill-bill.billing:killbill-profiles-killbill--CONFIGURES-->cfg:other.key")
    fallback = edge(kg, "cfg:KILLBILL_DAO_URL--CONFIGURES-->cfg:org.killbill.billing.osgi.dao.url")
    assert fallback.properties["when_unset"] == ["KILLBILL_OSGI_DAO_URL"]
    assert "when_unset" not in edge(kg, "cfg:KILLBILL_DAO_URL--CONFIGURES-->cfg:org.killbill.dao.url").properties


def test_table_definition_templates_and_scripts(tmp_path: Path) -> None:
    kg = build_graph(
        tmp_path,
        {
            "killbill/entitlement/pom.xml": POM.format(name="killbill-entitlement"),
            "killbill/entitlement/src/main/resources/ddl.sql": "CREATE TABLE blocking_states (id int);\nCREATE TABLE blocking_state_history (id int);\n",
            "killbill/entitlement/src/main/resources/BlockingStateSqlDao.sql.stg": 'import "EntitySqlDao.sql.stg"\ntableName() ::= "blocking_states"\nhistoryTableName() ::= "blocking_state_history"\n',
            "killbill/util/pom.xml": POM.format(name="killbill-util"),
            "killbill/util/src/main/resources/trimAccount.sql": "select record_id from accounts;\nDELETE FROM blocking_states WHERE x = 1;\n",
            "killbill-cloud/kpm/spec/account_test_ddl.sql": "CREATE TABLE spec_only (id int);\n",
        },
        ProjectConventions(
            table_templates=[
                TableTemplate(
                    file_glob="**/src/main/**/*.sql.stg",
                    table_pattern=r'^tableName\(\)\s*::=\s*"(?P<table>\w+)"',
                    history_table_pattern=r'^historyTableName\(\)\s*::=\s*"(?P<table>\w+)"',
                    full_access_pattern=r'import "EntitySqlDao\.sql\.stg"',
                    evidence=CITED,
                )
            ]
        ),
    )
    entitlement = "mod:org.kill-bill.billing:killbill-entitlement"
    assert edge(kg, f"{entitlement}--CONTAINS-->ds:sql:blocking_states")
    assert edge(kg, f"{entitlement}--ACCESSES-->ds:sql:blocking_states").properties == {"mode": "read_write"}
    assert edge(kg, f"{entitlement}--ACCESSES-->ds:sql:blocking_state_history").properties == {"mode": "write"}
    assert edge(kg, "mod:org.kill-bill.billing:killbill-util--ACCESSES-->ds:sql:blocking_states").properties == {"mode": "write"}
    assert next(n for n in kg.nodes if n.id == "ds:sql:blocking_states").properties["history_table"] == "blocking_state_history"
    assert not any(n.id == "ds:sql:spec_only" for n in kg.nodes)


def test_rules_alone_find_no_project_events_and_bad_conventions_are_reported(tmp_path: Path) -> None:
    files = {
        "killbill/api/pom.xml": POM.format(name="killbill-api"),
        "killbill/api/src/main/java/a/BusInternalEvent.java": "public interface BusInternalEvent {}",
        "killbill/api/src/main/java/a/Notifier.java": "public class Notifier { void run() { bus.post(new Created()); } }",
        "killbill/api/src/main/java/a/Created.java": "public class Created implements BusInternalEvent {}",
    }
    assert not any(n.type == NodeType.EVENT for n in build_graph(tmp_path, files).nodes)
    kg = build_graph(
        tmp_path,
        files,
        ProjectConventions(
            event_buses=[INTERNAL_BUS.model_copy(update={"event_root_types": ["MissingEvent"]})],
            env_mappings=[
                EnvMapping(file_glob="**/*.sh", line_pattern="export (.*)", key_transform="none", evidence=CITED)
            ],
            table_templates=[
                TableTemplate(file_glob="**/*.stg", table_pattern="(?P<table>x)", evidence=CITED)
            ],
        ),
    )
    errors = [o["error"] for o in kg.run_metrics["conventions"]]
    assert errors == [
        "no event root type exists in the code",
        "missing named groups: ['env', 'key']",
        "file_glob matches no file",
    ]
    assert not any(n.type == NodeType.EVENT for n in kg.nodes)


def node(node_id: str, node_type: NodeType) -> Node:
    return Node(
        id=node_id,
        type=node_type,
        plane=Plane.DESIGN,
        name=node_id,
        provenance=Provenance(method=ExtractionMethod.DETERMINISTIC, extractor="t", evidence=[Evidence(repo="r", file_path="f")]),
    )


def llm_edge(source: str, target: str, edge_type: EdgeType, properties: dict[str, str], description: str | None = None) -> Edge:
    return Edge(
        id=f"{source}--{edge_type.value}-->{target}",
        source=source,
        target=target,
        type=edge_type,
        plane=Plane.DESIGN,
        description=description,
        properties=properties,
        provenance=Provenance(method=ExtractionMethod.LLM_INFERRED, extractor="llm", evidence=[Evidence(repo="r", file_path="f")]),
    )


def test_merger_rejects_edges_that_break_the_rules() -> None:
    nodes = [node("mod:a", NodeType.CODE_MODULE), node("ds:t", NodeType.DATA_STORE), node("cfg:p", NodeType.CONFIG_ITEM)]
    edges = [
        llm_edge("mod:a", "ds:t", EdgeType.ACCESSES, {"mode": "write"}),
        llm_edge("mod:a", "cfg:p", EdgeType.ACCESSES, {}),
        llm_edge("ds:t", "mod:a", EdgeType.PROVIDES, {}),
        llm_edge("mod:a", "cfg:p", EdgeType.RELATES_TO, {}),
        llm_edge("cfg:p", "ds:t", EdgeType.RELATES_TO, {}, description="DDL file name is derived from the property"),
    ]
    kg = merge_deltas(repos={}, deltas=[GraphDelta(extractor="llm", nodes=nodes, edges=edges)])
    assert sorted(e.id for e in kg.edges) == ["cfg:p--RELATES_TO-->ds:t", "mod:a--ACCESSES-->ds:t"]
    assert len(kg.run_metrics["rejected_edges"]) == 3


def test_definition_page_covers_every_edge_type() -> None:
    page = (Path(__file__).parent.parent / "docs" / "edge-types.md").read_text(encoding="utf-8")
    for edge_type in EDGE_RULES:
        assert f"## {edge_type.value}" in page
