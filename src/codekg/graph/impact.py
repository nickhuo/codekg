import re
from pathlib import PurePosixPath

from codekg.models.schema import (
    Edge,
    EdgeType,
    Evidence,
    KnowledgeGraph,
    Node,
    NodeType,
)

SHARED_TYPES = (NodeType.CONFIG_ITEM, NodeType.DATA_STORE, NodeType.EVENT, NodeType.INTERFACE)
COVERAGE_NOTE = (
    "The graph records relations between modules, settings, tables, interfaces and deployments. It does not record "
    "which class uses which class, so search the source in the modules above for direct code uses."
)
MAX_SHARED_ITEMS = 20
MAX_PLACES_PER_ITEM = 8


class ImpactAnalyzer:
    def __init__(self, kg: KnowledgeGraph) -> None:
        self.nodes: dict[str, Node] = {n.id: n for n in kg.nodes}
        self.incoming: dict[str, list[Edge]] = {}
        self.outgoing: dict[str, list[Edge]] = {}
        for edge in kg.edges:
            self.incoming.setdefault(edge.target, []).append(edge)
            self.outgoing.setdefault(edge.source, []).append(edge)
        self.module_folders: dict[tuple[str, str], str] = {}
        for node in kg.nodes:
            if node.type == NodeType.CODE_MODULE:
                evidence = node.provenance.evidence[0]
                folder = str(PurePosixPath(evidence.file_path).parent)
                self.module_folders[(evidence.repo, "" if folder == "." else folder)] = node.id

    def owning_module(self, repo: str, path: str) -> str | None:
        for parent in PurePosixPath(path).parents:
            folder = "" if str(parent) == "." else str(parent)
            if (repo, folder) in self.module_folders:
                return self.module_folders[(repo, folder)]
        return None

    def location(self, module_id: str) -> str:
        evidence = self.nodes[module_id].provenance.evidence[0]
        folder = str(PurePosixPath(evidence.file_path).parent)
        return f"{self.nodes[module_id].name} ({evidence.repo}/{folder})"

    def dependents(self, module_id: str) -> tuple[list[str], list[str]]:
        direct = {e.source for e in self.incoming.get(module_id, []) if e.type == EdgeType.DEPENDS_ON}
        reached = set(direct)
        pending = list(direct)
        while pending:
            for edge in self.incoming.get(pending.pop(), []):
                if edge.type == EdgeType.DEPENDS_ON and edge.source not in reached and edge.source != module_id:
                    reached.add(edge.source)
                    pending.append(edge.source)
        return sorted(direct), sorted(reached - direct)

    def shared_items(self, repo: str, path: str, change_text: str) -> list[Node]:
        changed = "\n".join(
            line[1:]
            for line in change_text.splitlines()
            if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
        )
        named = {
            node.id
            for node in self.nodes.values()
            if node.type in SHARED_TYPES
            and re.search(rf"(?:(?<![\w.])|(?<=-D)){re.escape(node.name)}(?!\w)", changed)
        }
        items = [
            node
            for node in self.nodes.values()
            if node.type in SHARED_TYPES
            and (
                node.id in named
                or any(e.repo == repo and e.file_path == path for e in self.touching_evidence(node))
            )
        ]
        return sorted(items, key=lambda n: (n.id not in named, n.id))

    def touching_edges(self, node: Node) -> list[Edge]:
        return [*self.incoming.get(node.id, []), *self.outgoing.get(node.id, [])]

    def touching_evidence(self, node: Node) -> list[Evidence]:
        return [*node.provenance.evidence, *(e for edge in self.touching_edges(node) for e in edge.provenance.evidence)]

    def shared_tables(self, module_id: str) -> list[Node]:
        own = {e.target for e in self.outgoing.get(module_id, []) if self.nodes[e.target].type == NodeType.DATA_STORE}
        return sorted(
            (
                self.nodes[table]
                for table in own
                if any(e.source != module_id for e in self.incoming.get(table, []))
            ),
            key=lambda n: n.id,
        )

    def deployables(self, module_id: str) -> list[str]:
        direct, indirect = self.dependents(module_id)
        lines: list[str] = []
        for owner in [module_id, *direct, *indirect]:
            for build in self.outgoing.get(owner, []):
                if build.type != EdgeType.BUILDS:
                    continue
                chain = [self.nodes[build.target].name]
                for image in self.incoming.get(build.target, []):
                    if image.type == EdgeType.CONTAINS:
                        chain.append(f"image {self.nodes[image.source].name}")
                lines.append(f"{self.location(owner)} -> {' -> '.join(chain)}")
        return lines

    def describe_item(self, node: Node, seed: tuple[str, str]) -> list[str]:
        lines = [f"- {node.type.value} `{node.name}`"]
        seen: set[str] = set()
        for edge in self.touching_edges(node):
            other = self.nodes[edge.source if edge.target == node.id else edge.target]
            for evidence in edge.provenance.evidence:
                if (evidence.repo, evidence.file_path) == seed:
                    continue
                arrow = f"{other.name} {edge.type.value}" if edge.target == node.id else f"{edge.type.value} {other.name}"
                mode = f" ({edge.properties['mode']})" if "mode" in edge.properties else ""
                seen.add(f"  - {arrow}{mode}: {evidence.repo}/{evidence.file_path}")
        ordered = sorted(seen)
        lines.extend(ordered[:MAX_PLACES_PER_ITEM])
        if len(ordered) > MAX_PLACES_PER_ITEM:
            lines.append(f"  - and {len(ordered) - MAX_PLACES_PER_ITEM} more places")
        return lines if len(lines) > 1 else []

    def brief(self, repo: str, path: str, change_text: str) -> str:
        lines = [f"# What the code graph knows about {repo}/{path}", ""]
        module_id = self.owning_module(repo, path)
        if module_id is None:
            lines.append("No build module owns this file.")
        else:
            module = self.nodes[module_id]
            direct, indirect = self.dependents(module_id)
            uses = sorted(e.target for e in self.outgoing.get(module_id, []) if e.type == EdgeType.DEPENDS_ON)
            lines.append(f"Owning module: {self.location(module_id)}" + (f". {module.summary}" if module.summary else ""))
            for title, modules in (
                ("Modules that depend on it directly", direct),
                ("Modules that depend on it through others", indirect),
                ("Modules it depends on", uses),
            ):
                lines.append(f"{title}: {', '.join(self.location(m) for m in modules) or 'none'}")
            deployables = self.deployables(module_id)
            if deployables:
                lines += ["", "Deployed through:", *(f"- {line}" for line in deployables)]
        sections = [("Shared items this file or change names", self.shared_items(repo, path, change_text))]
        if module_id is not None:
            sections.append(("Tables of the owning module that other modules also touch", self.shared_tables(module_id)))
        described: set[str] = set()
        for title, items in sections:
            blocks = [self.describe_item(i, (repo, path)) for i in items if i.id not in described]
            described |= {i.id for i in items}
            blocks = [b for b in blocks if b]
            if blocks:
                lines += ["", f"{title}:", *(line for block in blocks[:MAX_SHARED_ITEMS] for line in block)]
                if len(blocks) > MAX_SHARED_ITEMS:
                    lines.append(f"- and {len(blocks) - MAX_SHARED_ITEMS} more items")
        lines += [
            "",
            COVERAGE_NOTE,
        ]
        return "\n".join(lines) + "\n"
