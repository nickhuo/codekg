from typing import Any, Optional
from pydantic import BaseModel, Field

from codekg.models.schema import Edge, Evidence, Node


class NodePatch(BaseModel):
    """Supplement semantic fields on an existing node without overwriting core structural fields."""

    target_id: str
    summary: Optional[str] = None
    properties_add: dict[str, Any] = Field(default_factory=dict)
    evidence: list[Evidence] = Field(min_length=1)


class GraphDelta(BaseModel):
    extractor: str
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)
    node_patches: list[NodePatch] = Field(default_factory=list)
