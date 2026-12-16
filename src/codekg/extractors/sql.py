import re
from dataclasses import dataclass, field

from codekg.extractors.java_source import line_of
from codekg.extractors.maven import ModuleOwners
from codekg.ingest.workspace import Workspace
from codekg.models.delta import DeltaBuilder, GraphDelta
from codekg.models.schema import EdgeType, Evidence, NodeType, Plane

CREATE_TABLE_RE = re.compile(r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`"]?([a-zA-Z0-9_]+)[`"]?', re.IGNORECASE)
SCRIPT_WRITE_RE = re.compile(r"\b(?:delete\s+from|insert\s+into|update)\s+`?(\w+)", re.IGNORECASE)
SCRIPT_READ_RE = re.compile(r"\b(?:from|join)\s+`?(\w+)", re.IGNORECASE)
SKIPPED_PATH_PARTS = ("/test/", "/spec/", "migration")


@dataclass
class Access:
    modes: set[str] = field(default_factory=set)
    evidence: list[Evidence] = field(default_factory=list)


class TableAccesses:
    def __init__(self) -> None:
        self.by_module_and_table: dict[tuple[str, str], Access] = {}

    def record(self, module_id: str, table: str, modes: set[str], evidence: Evidence) -> None:
        access = self.by_module_and_table.setdefault((module_id, table), Access())
        access.modes |= modes
        access.evidence.append(evidence)

    def write_edges(self, builder: DeltaBuilder) -> None:
        for (module_id, table), access in self.by_module_and_table.items():
            mode = "read_write" if len(access.modes) > 1 else next(iter(access.modes))
            builder.edge(module_id, EdgeType.ACCESSES, f"ds:sql:{table}", Plane.DESIGN, access.evidence, {"mode": mode})


def extract_sql(ws: Workspace) -> GraphDelta:
    builder = DeltaBuilder("sql_ddl_extractor")
    owners = ModuleOwners(ws)
    tables: set[str] = set()
    scripts: list[tuple[str, str, str, str]] = []
    for repo in ws.repos:
        for sql_file in ws.find_files(repo, "*.sql"):
            rel = ws.rel_path(repo, sql_file)
            if any(part in f"/{rel}".lower() for part in SKIPPED_PATH_PARTS):
                continue
            content = sql_file.read_text(encoding="utf-8", errors="ignore")
            module_id = owners.owner(repo, sql_file)
            definitions = list(CREATE_TABLE_RE.finditer(content))
            if not definitions and module_id:
                scripts.append((repo, rel, module_id, content))
            for match in definitions:
                table = match.group(1).lower()
                tables.add(table)
                evidence = Evidence(repo=repo, file_path=rel, line_start=line_of(content, match.start()))
                table_id = table_node(builder, table, evidence, {"repo": repo, "ddl_file": rel})
                builder.edge(module_id or f"repo:{repo}", EdgeType.CONTAINS, table_id, Plane.DESIGN, [evidence])

    accesses = TableAccesses()
    for repo, rel, module_id, content in scripts:
        writes = list(SCRIPT_WRITE_RE.finditer(content))
        write_starts = {match.start(1) for match in writes}
        reads = [match for match in SCRIPT_READ_RE.finditer(content) if match.start(1) not in write_starts]
        for mode, matches in (("write", writes), ("read", reads)):
            for match in matches:
                if match.group(1).lower() in tables:
                    evidence = Evidence(repo=repo, file_path=rel, line_start=line_of(content, match.start()))
                    accesses.record(module_id, match.group(1).lower(), {mode}, evidence)
    accesses.write_edges(builder)
    return builder.delta


def table_node(builder: DeltaBuilder, table: str, evidence: Evidence, properties: dict[str, str]) -> str:
    return builder.node(
        f"ds:sql:{table}", NodeType.DATA_STORE, "sql_table", Plane.DESIGN, table, evidence, properties
    )
