from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field


class Plane(str, Enum):
    DESIGN = "design"
    BUILD = "build"
    DEPLOY = "deploy"
    CROSS_PLANE = "cross_plane"  # Only used for cross-plane edges


class ExtractionMethod(str, Enum):
    DETERMINISTIC = "deterministic"
    LLM_INFERRED = "llm_inferred"
    HYBRID = "hybrid"


class NodeType(str, Enum):
    # design
    REPOSITORY = "Repository"
    SUBSYSTEM = "Subsystem"
    CODE_MODULE = "CodeModule"
    INTERFACE = "Interface"
    EVENT = "Event"
    DATA_STORE = "DataStore"
    # build
    BUILD_PIPELINE = "BuildPipeline"
    ARTIFACT = "Artifact"
    # deploy
    RUNTIME_SERVICE = "RuntimeService"
    CONFIG_ITEM = "ConfigItem"
    INFRA_DEPENDENCY = "InfraDependency"


class EdgeType(str, Enum):
    CONTAINS = "CONTAINS"
    DEPENDS_ON = "DEPENDS_ON"
    EXPOSES = "EXPOSES"
    PUBLISHES = "PUBLISHES"
    SUBSCRIBES_TO = "SUBSCRIBES_TO"
    PERSISTS_TO = "PERSISTS_TO"
    BUILDS = "BUILDS"
    RUNS = "RUNS"
    CONFIGURES = "CONFIGURES"
    CONNECTS_TO = "CONNECTS_TO"


class Evidence(BaseModel):
    repo: str
    file_path: str
    line_start: Optional[int] = None
    line_end: Optional[int] = None


class Provenance(BaseModel):
    method: ExtractionMethod
    extractor: str
    evidence: list[Evidence] = Field(min_length=1)


class Node(BaseModel):
    id: str
    type: NodeType
    kind: Optional[str] = None
    plane: Plane
    name: str
    summary: Optional[str] = None
    properties: dict[str, Any] = Field(default_factory=dict)
    provenance: Provenance


class Edge(BaseModel):
    id: str
    source: str
    target: str
    type: EdgeType
    plane: Plane
    description: Optional[str] = None
    properties: dict[str, Any] = Field(default_factory=dict)
    provenance: Provenance


class KnowledgeGraph(BaseModel):
    schema_version: str = "1.0"
    repos: dict[str, str] = Field(default_factory=dict)
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)
    run_metrics: dict[str, Any] = Field(default_factory=dict)
