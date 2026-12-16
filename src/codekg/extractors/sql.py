import re
from pathlib import Path

from codekg.extractors.base import BaseExtractor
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

_CREATE_TABLE_RE = re.compile(
    r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`"]?([a-zA-Z0-9_]+)[`"]?',
    re.IGNORECASE,
)


class SqlExtractor(BaseExtractor):
    """Extracts SQL tables from DDL files and links them to their owning CodeModule."""

    name = "sql_ddl_extractor"

    def extract(self, ws: Workspace) -> GraphDelta:
        nodes: list[Node] = []
        edges: list[Edge] = []

        for repo_name in ws.repos:
            repo_root = ws.repo_path(repo_name)
            pom_cache: dict[Path, str | None] = {}

            for sql_file in ws.find_files(repo_name, "*.sql"):
                rel = ws.rel_path(repo_name, sql_file)
                if "/test/" in f"/{rel}" or "migration" in rel.lower():
                    continue

                try:
                    content = sql_file.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue

                mod_id = resolve_owning_module_id(repo_root, sql_file, pom_cache)
                owner_id = mod_id or f"repo:{repo_name}"

                for match in _CREATE_TABLE_RE.finditer(content):
                    table_name = match.group(1).lower()
                    line_no = content.count("\n", 0, match.start()) + 1
                    prov = Provenance(
                        method=ExtractionMethod.DETERMINISTIC,
                        extractor=self.name,
                        evidence=[
                            Evidence(repo=repo_name, file_path=rel, line_start=line_no)
                        ],
                    )
                    ds_id = f"ds:sql:{table_name}"
                    nodes.append(
                        Node(
                            id=ds_id,
                            type=NodeType.DATA_STORE,
                            kind="sql_table",
                            plane=Plane.DESIGN,
                            name=table_name,
                            properties={"repo": repo_name, "ddl_file": rel},
                            provenance=prov,
                        )
                    )
                    edges.append(
                        Edge(
                            id=f"{owner_id}--{EdgeType.PERSISTS_TO.value}-->{ds_id}",
                            source=owner_id,
                            target=ds_id,
                            type=EdgeType.PERSISTS_TO,
                            plane=Plane.DESIGN,
                            provenance=prov,
                        )
                    )

        return GraphDelta(extractor=self.name, nodes=nodes, edges=edges)
