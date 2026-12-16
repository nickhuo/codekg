from typing import Literal

from pydantic import BaseModel, Field

from codekg.models.schema import Evidence


class EventBus(BaseModel):
    name: str = Field(description="Short label for the bus, such as internal or external. Stored on edges as `bus`.")
    subscribe_annotation: str = Field(
        description="Fully qualified name of the annotation that marks a subscriber method, as written in its import."
    )
    publish_methods: list[str] = Field(
        description="Names of the methods that publish an event object passed as their first argument."
    )
    event_root_types: list[str] = Field(
        description="Simple names of the types that every event on this bus extends or implements."
    )
    subscribers_receive_subtypes: bool = Field(
        description="True when a subscriber of a type also receives events of its subtypes."
    )
    evidence: list[Evidence] = Field(min_length=1)


class EnvMapping(BaseModel):
    file_glob: str = Field(description="Glob, relative to a repository root, matching the scripts that apply the mapping.")
    line_pattern: str = Field(
        description="Python regular expression matched against each script line, with named groups `env` "
        "(the environment variable) and `key` (the raw property key)."
    )
    key_transform: Literal["none", "underscore_to_dot"] = Field(
        description="How the captured `key` becomes the property name before `key_prefix` is added."
    )
    key_prefix: str = Field(default="", description="Text put in front of the transformed key.")
    evidence: list[Evidence] = Field(min_length=1)


class TableTemplate(BaseModel):
    file_glob: str = Field(description="Glob, relative to a repository root, matching the data access template files.")
    table_pattern: str = Field(
        description="Python regular expression with a named group `table` that finds the table a file works on."
    )
    history_table_pattern: str | None = Field(
        default=None,
        description="Python regular expression with a named group `table` for an audit or history table, if any.",
    )
    full_access_pattern: str | None = Field(
        default=None,
        description="Python regular expression that matches a file which inherits generic create, read, update "
        "and delete statements, so its module reads and writes the table and writes the history table.",
    )
    evidence: list[Evidence] = Field(min_length=1)


class ProjectConventions(BaseModel):
    event_buses: list[EventBus] = Field(default_factory=list)
    env_mappings: list[EnvMapping] = Field(default_factory=list)
    table_templates: list[TableTemplate] = Field(default_factory=list)


class ConventionOutcome(BaseModel):
    kind: str
    index: int
    matches: int
    error: str | None = None
