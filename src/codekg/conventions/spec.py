from typing import Literal

from pydantic import BaseModel, Field

from codekg.models.schema import EdgeType, Evidence, NodeType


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


class NodeRef(BaseModel):
    type: NodeType
    id: str = Field(
        description="ID template. `{name}` inserts the named regex group `name`; `{module}` inserts the ID of the "
        "Maven module that owns the matched file. Follow the ID formats of existing nodes."
    )
    kind: str | None = Field(
        default=None,
        description="Set to create the node when it does not exist yet, e.g. `java_property`. Leave empty to link "
        "only to nodes that already exist.",
    )


class ExtractionPattern(BaseModel):
    relation: str = Field(description="The relation this pattern finds, as `<SourceType>-<EDGE_TYPE>-><TargetType>`.")
    file_glob: str = Field(description="Glob, relative to a repository root, matching the files to scan.")
    file_filter: str | None = Field(
        default=None, description="Python regular expression a file must contain to be scanned at all."
    )
    match_pattern: str = Field(
        description="Python regular expression run with `finditer` over the whole file in multiline mode. Each "
        "match produces one edge; its named groups fill the templates."
    )
    group_transforms: dict[str, Literal["underscore_to_dot", "lower"]] = Field(
        default_factory=dict, description="How to rewrite a named group before it fills the templates."
    )
    source: NodeRef
    edge_type: EdgeType
    target: NodeRef
    properties: dict[str, str] = Field(
        default_factory=dict, description="Edge property templates, e.g. `{\"mode\": \"read\"}` for ACCESSES."
    )
    evidence: list[Evidence] = Field(min_length=1)


class RelationFinding(BaseModel):
    relation: str = Field(description="One relation from the list, as `<SourceType>-<EDGE_TYPE>-><TargetType>`.")
    handling: Literal["rules", "pattern", "one_off", "absent", "not_expressible"] = Field(
        description="`rules`: the existing rules already find every instance. `pattern`: the project expresses it "
        "by a repeated convention, described in `event_buses`, `env_mappings`, `table_templates` or `patterns`. "
        "`one_off`: only a few instances, left to a later agent that reads them one by one. `absent`: the "
        "repositories contain no such relation. `not_expressible`: it exists but no file pattern can find it."
    )
    how_written: str = Field(description="One or two sentences on how the code expresses this relation.")
    remaining_gaps: str = Field(
        default="", description="Why the gaps code reported for this relation are expected, if they are."
    )
    evidence: list[Evidence] = Field(min_length=1)


class ProjectConventions(BaseModel):
    relations: list[RelationFinding] = Field(default_factory=list)
    event_buses: list[EventBus] = Field(default_factory=list)
    env_mappings: list[EnvMapping] = Field(default_factory=list)
    table_templates: list[TableTemplate] = Field(default_factory=list)
    patterns: list[ExtractionPattern] = Field(default_factory=list)


class ConventionOutcome(BaseModel):
    kind: str
    label: str = ""
    matches: int
    unknown_endpoints: int = 0
    error: str | None = None
