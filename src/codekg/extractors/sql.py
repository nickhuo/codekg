import re
from dataclasses import dataclass, field
from pathlib import Path

from codekg.extractors.base import BaseExtractor
from codekg.extractors.java_source import line_of
from codekg.extractors.maven_utils import resolve_owning_module_id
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

CREATE_TABLE_RE = re.compile(r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`"]?([a-zA-Z0-9_]+)[`"]?', re.IGNORECASE)
SCRIPT_WRITE_RE = re.compile(r"\b(?:delete\s+from|insert\s+into|update)\s+`?(\w+)", re.IGNORECASE)
SCRIPT_READ_RE = re.compile(r"\b(?:from|join)\s+`?(\w+)", re.IGNORECASE)
SKIPPED_PATH_PARTS = ("/test/", "/spec/")


@dataclass
class Access:
    modes: set[str] = field(default_factory=set)
    evidence: list[Evidence] = field(default_factory=list)


class SqlExtractor(BaseExtractor):
    name = "sql_ddl_extractor"

    def extract(self, ws: Workspace) -> GraphDelta:
        nodes: list[Node] = []
        edges: list[Edge] = []
        accesses: dict[tuple[str, str], Access] = {}
        scripts: list[tuple[str, str, str, str]] = []

        for repo_name in ws.repos:
            repo_root = ws.repo_path(repo_name)
            pom_cache: dict[Path, str | None] = {}
            for sql_file in ws.find_files(repo_name, "*.sql"):
                rel = ws.rel_path(repo_name, sql_file)
                if any(part in f"/{rel}" for part in SKIPPED_PATH_PARTS) or "migration" in rel.lower():
                    continue
                content = sql_file.read_text(encoding="utf-8", errors="ignore")
                owner_id = resolve_owning_module_id(repo_root, sql_file, pom_cache) or f"repo:{repo_name}"
                tables = list(CREATE_TABLE_RE.finditer(content))
                if not tables:
                    scripts.append((repo_name, rel, owner_id, content))
                for match in tables:
                    table_name = match.group(1).lower()
                    evidence = Evidence(repo=repo_name, file_path=rel, line_start=line_of(content, match.start()))
                    nodes.append(self.table_node(table_name, {"repo": repo_name, "ddl_file": rel}, evidence))
                    edges.append(self.edge(owner_id, f"ds:sql:{table_name}", EdgeType.CONTAINS, {}, [evidence]))
        known_tables = {n.name for n in nodes}
        for repo_name, rel, owner_id, content in scripts:
            if owner_id.startswith("repo:"):
                continue
            text_without_writes = SCRIPT_WRITE_RE.sub(lambda m: "written_" + m.group(1), content)
            for match in SCRIPT_WRITE_RE.finditer(content):
                self.record(accesses, owner_id, match.group(1).lower(), "write", repo_name, rel, line_of(content, match.start()), known_tables)
            for match in SCRIPT_READ_RE.finditer(text_without_writes):
                line = line_of(text_without_writes, match.start())
                self.record(accesses, owner_id, match.group(1).lower(), "read", repo_name, rel, line, known_tables)

        for (module_id, table_name), access in accesses.items():
            mode = "read_write" if len(access.modes) > 1 else next(iter(access.modes))
            edges.append(self.edge(module_id, f"ds:sql:{table_name}", EdgeType.ACCESSES, {"mode": mode}, access.evidence))
        return GraphDelta(extractor=self.name, nodes=nodes, edges=edges)

    def table_node(self, table_name: str, properties: dict[str, str], evidence: Evidence) -> Node:
        return Node(
            id=f"ds:sql:{table_name}",
            type=NodeType.DATA_STORE,
            kind="sql_table",
            plane=Plane.DESIGN,
            name=table_name,
            properties=properties,
            provenance=Provenance(method=ExtractionMethod.DETERMINISTIC, extractor=self.name, evidence=[evidence]),
        )

    def edge(
        self, source: str, target: str, edge_type: EdgeType, properties: dict[str, str], evidence: list[Evidence]
    ) -> Edge:
        return Edge(
            id=f"{source}--{edge_type.value}-->{target}",
            source=source,
            target=target,
            type=edge_type,
            plane=Plane.DESIGN,
            properties=properties,
            provenance=Provenance(
                method=ExtractionMethod.DETERMINISTIC,
                extractor=self.name,
                evidence=sorted(evidence, key=lambda e: (e.file_path, e.line_start or 0))[:5],
            ),
        )

    def record(
        self,
        accesses: dict[tuple[str, str], Access],
        module_id: str,
        table_name: str,
        mode: str,
        repo: str,
        rel: str,
        line: int,
        known_tables: set[str],
    ) -> None:
        if table_name not in known_tables:
            return
        access = accesses.setdefault((module_id, table_name), Access())
        access.modes.add(mode)
        access.evidence.append(Evidence(repo=repo, file_path=rel, line_start=line))
