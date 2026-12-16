from abc import ABC, abstractmethod

from codekg.ingest.workspace import Workspace
from codekg.models.delta import GraphDelta


class BaseExtractor(ABC):
    name: str

    @abstractmethod
    def extract(self, ws: Workspace) -> GraphDelta:
        """Read-only scan of the workspace returning an immutable GraphDelta."""
        ...
