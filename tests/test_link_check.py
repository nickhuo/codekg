from pathlib import Path

from codekg.evaluation.link_check import expected_reads, expected_writes, score_links
from codekg.models.schema import (
    Edge,
    EdgeType,
    Evidence,
    ExtractionMethod,
    KnowledgeGraph,
    Plane,
    Provenance,
)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def edge(source: str, edge_type: EdgeType, target: str) -> Edge:
    evidence = [Evidence(repo="killbill", file_path="A.java")]
    provenance = Provenance(method=ExtractionMethod.HYBRID, extractor="llm_conventions_agent", evidence=evidence)
    return Edge(
        id=f"{source}--{edge_type.value}-->{target}",
        source=source,
        target=target,
        type=edge_type,
        plane=Plane.DESIGN,
        provenance=provenance,
    )


def test_reads_resolve_constants_and_skip_comments_and_tests(tmp_path: Path) -> None:
    module = tmp_path / "killbill" / "catalog"
    write(module / "pom.xml", '<project xmlns="http://maven.apache.org/POM/4.0.0"><artifactId>kb-catalog</artifactId></project>')
    write(
        module / "src/main/java/A.java",
        'String PREFIX = "org.killbill.kpm.";\n'
        'String NESTED = PREFIX + "cache.";\n'
        '/* getProperty("org.killbill.commented") */\n'
        'getProperty("org.killbill.literal", "1");\n'
        'getString(NESTED + "size");\n'
        'getProperty("java.version");\n',
    )
    write(module / "src/test/java/B.java", 'getProperty("org.killbill.tested");')
    links = expected_reads(tmp_path)
    assert [(link.source, link.setting, link.line) for link in links] == [
        ("kb-catalog", "org.killbill.literal", 4),
        ("kb-catalog", "org.killbill.kpm.cache.size", 5),
    ]


def test_writes_cover_the_script_and_the_dockerfile(tmp_path: Path) -> None:
    templates = tmp_path / "killbill-cloud/docker/templates/killbill/latest"
    write(templates / "setenv2.sh", "export KB_org_killbill_dao_user=$KILLBILL_DAO_USER\n")
    write(templates / "Dockerfile.template", "ENV KB_org_killbill_server_baseUrl=http://x\nENV KB_ADMIN_PASSWORD=p\n")
    assert [(link.source, link.setting) for link in expected_writes(tmp_path)] == [
        ("KILLBILL_DAO_USER", "org.killbill.dao.user"),
        ("KB_org_killbill_server_baseUrl", "org.killbill.server.baseUrl"),
    ]


def test_score_counts_missed_and_wrong_edges(tmp_path: Path) -> None:
    templates = tmp_path / "killbill-cloud/docker/templates/killbill/latest"
    write(templates / "setenv2.sh", "export KB_org_killbill_a=$A\nexport KB_org_killbill_b=$B\n")
    graph = KnowledgeGraph(
        edges=[
            edge("cfg:A", EdgeType.CONFIGURES, "cfg:org.killbill.a"),
            edge("cfg:A", EdgeType.CONFIGURES, "cfg:org.killbill.wrong"),
        ]
    )
    score = score_links(graph, expected_writes(tmp_path), EdgeType.CONFIGURES)
    assert (score.found, score.expected, score.missed) == (1, 2, ["B -> org.killbill.b"])
    assert score.agent_edges_not_expected == ["A -> org.killbill.wrong"]
