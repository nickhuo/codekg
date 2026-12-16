from codekg.extractors.base import BaseExtractor
from codekg.extractors.ci import CiExtractor
from codekg.extractors.config import ConfigExtractor
from codekg.extractors.deploy import DeployExtractor
from codekg.extractors.java_surface import JavaSurfaceExtractor
from codekg.extractors.maven import MavenExtractor
from codekg.extractors.sql import SqlExtractor


def default_extractors() -> list[BaseExtractor]:
    return [
        MavenExtractor(),
        JavaSurfaceExtractor(),
        SqlExtractor(),
        ConfigExtractor(),
        CiExtractor(),
        DeployExtractor(),
    ]


__all__ = [
    "BaseExtractor",
    "CiExtractor",
    "ConfigExtractor",
    "DeployExtractor",
    "JavaSurfaceExtractor",
    "MavenExtractor",
    "SqlExtractor",
    "default_extractors",
]
