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

# Class-level JAX-RS @Path(...)
_CLASS_PATH_RE = re.compile(
    r'@Path\s*\(\s*([^)]+)\s*\)[\s\S]{0,400}?\bclass\s+(\w+)'
)
# Event bus @Subscribe handler: @Subscribe public void handle(final SomeEvent event)
_SUBSCRIBE_RE = re.compile(
    r'@Subscribe[\s\S]{0,200}?\(\s*(?:final\s+)?([A-Z]\w*Event)\s+\w+\s*\)'
)
# Event bus publish: eventBus.post(new SomeEvent(...)) or bus.postFromTransaction(event, ...)
_PUBLISH_NEW_RE = re.compile(
    r'\.(?:post|postFromTransaction)\s*\(\s*new\s+([A-Z]\w*Event)\b'
)
# Event type declaration: public interface/class FooInternalEvent
_EVENT_DECL_RE = re.compile(
    r'\b(?:interface|class)\s+([A-Z]\w*(?:Internal|Ext)?Event)\b'
)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


class JavaSurfaceExtractor(BaseExtractor):
    """Shallow scan of Java main sources for JAX-RS REST interfaces and Event Bus flows."""

    name = "java_surface_extractor"

    def extract(self, ws: Workspace) -> GraphDelta:
        nodes: list[Node] = []
        edges: list[Edge] = []

        for repo_name in ws.repos:
            repo_root = ws.repo_path(repo_name)
            pom_cache: dict[Path, str | None] = {}

            for java_file in ws.find_files(repo_name, "*.java"):
                rel = ws.rel_path(repo_name, java_file)
                if "/src/main/java/" not in f"/{rel}":
                    continue

                mod_id = resolve_owning_module_id(repo_root, java_file, pom_cache)
                if not mod_id:
                    continue

                try:
                    content = java_file.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue

                self._scan_file(repo_name, rel, mod_id, content, nodes, edges)

        return GraphDelta(extractor=self.name, nodes=nodes, edges=edges)

    def _scan_file(
        self,
        repo_name: str,
        rel: str,
        mod_id: str,
        content: str,
        nodes: list[Node],
        edges: list[Edge],
    ) -> None:
        # 1. JAX-RS @Path resource classes -> Interface + EXPOSES
        for match in _CLASS_PATH_RE.finditer(content):
            raw_path = match.group(1).strip().strip('"')
            cls_name = match.group(2)
            line_no = _line_of(content, match.start())
            prov = Provenance(
                method=ExtractionMethod.DETERMINISTIC,
                extractor=self.name,
                evidence=[Evidence(repo=repo_name, file_path=rel, line_start=line_no)],
            )
            iface_id = f"iface:jaxrs:{cls_name}"
            nodes.append(
                Node(
                    id=iface_id,
                    type=NodeType.INTERFACE,
                    kind="jaxrs_rest_api",
                    plane=Plane.DESIGN,
                    name=cls_name,
                    properties={"path": raw_path, "repo": repo_name},
                    provenance=prov,
                )
            )
            edges.append(
                Edge(
                    id=f"{mod_id}--{EdgeType.EXPOSES.value}-->{iface_id}",
                    source=mod_id,
                    target=iface_id,
                    type=EdgeType.EXPOSES,
                    plane=Plane.DESIGN,
                    provenance=prov,
                )
            )

        # 2. Event declarations -> Event nodes
        for match in _EVENT_DECL_RE.finditer(content):
            ev_name = match.group(1)
            if ev_name in {"BusEvent", "BusInternalEvent", "ExtBusEvent"}:
                continue
            line_no = _line_of(content, match.start())
            prov = Provenance(
                method=ExtractionMethod.DETERMINISTIC,
                extractor=self.name,
                evidence=[Evidence(repo=repo_name, file_path=rel, line_start=line_no)],
            )
            ev_id = f"evt:bus:{ev_name}"
            nodes.append(
                Node(
                    id=ev_id,
                    type=NodeType.EVENT,
                    kind="internal_bus_event",
                    plane=Plane.DESIGN,
                    name=ev_name,
                    properties={"repo": repo_name},
                    provenance=prov,
                )
            )

        # 3. @Subscribe handlers -> Event + SUBSCRIBES_TO
        for match in _SUBSCRIBE_RE.finditer(content):
            ev_name = match.group(1)
            line_no = _line_of(content, match.start())
            prov = Provenance(
                method=ExtractionMethod.DETERMINISTIC,
                extractor=self.name,
                evidence=[Evidence(repo=repo_name, file_path=rel, line_start=line_no)],
            )
            ev_id = f"evt:bus:{ev_name}"
            nodes.append(
                Node(
                    id=ev_id,
                    type=NodeType.EVENT,
                    kind="internal_bus_event",
                    plane=Plane.DESIGN,
                    name=ev_name,
                    provenance=prov,
                )
            )
            edges.append(
                Edge(
                    id=f"{mod_id}--{EdgeType.SUBSCRIBES_TO.value}-->{ev_id}",
                    source=mod_id,
                    target=ev_id,
                    type=EdgeType.SUBSCRIBES_TO,
                    plane=Plane.DESIGN,
                    provenance=prov,
                )
            )

        # 4. Bus publish calls -> Event + PUBLISHES
        for match in _PUBLISH_NEW_RE.finditer(content):
            ev_name = match.group(1)
            line_no = _line_of(content, match.start())
            prov = Provenance(
                method=ExtractionMethod.DETERMINISTIC,
                extractor=self.name,
                evidence=[Evidence(repo=repo_name, file_path=rel, line_start=line_no)],
            )
            ev_id = f"evt:bus:{ev_name}"
            nodes.append(
                Node(
                    id=ev_id,
                    type=NodeType.EVENT,
                    kind="internal_bus_event",
                    plane=Plane.DESIGN,
                    name=ev_name,
                    provenance=prov,
                )
            )
            edges.append(
                Edge(
                    id=f"{mod_id}--{EdgeType.PUBLISHES.value}-->{ev_id}",
                    source=mod_id,
                    target=ev_id,
                    type=EdgeType.PUBLISHES,
                    plane=Plane.DESIGN,
                    provenance=prov,
                )
            )
