from codekg.conventions.coverage import (
    CoverageReport,
    render_outcomes,
    render_probes,
    render_relations,
)
from codekg.conventions.spec import ProjectConventions
from codekg.models.schema import KnowledgeGraph


def id_examples(kg: KnowledgeGraph) -> str:
    examples: dict[tuple[str, str], str] = {}
    for node in kg.nodes:
        examples.setdefault((node.type.value, node.kind or ""), node.id)
    return "\n".join(f"- {node_type} ({kind}): `{node_id}`" for (node_type, kind), node_id in sorted(examples.items()))


def build_conventions_prompt(kg: KnowledgeGraph, report: CoverageReport) -> str:
    repo_list = ", ".join(f"`{name}`" for name in kg.repos)
    return f"""You are a software architecture analyst. Code builds a knowledge graph of these repositories, and you
find how the project expresses each relation the graph can hold, so that code can find every instance.
The workspace contains the repositories {repo_list} and `skeleton_index.md`, which lists every node rules found.
You only have read-only tools (`Read`, `Grep`, `Glob`).

## Relations and what rules already found
Every relation the graph allows is listed below with the number of edges deterministic rules produced. Rules only
understand framework and standard formats (Maven, JAX-RS `@Path`, `org.skife.config` `@Config`, bundled
`.properties`, JVM `-D` properties in scripts, SQL DDL and scripts, Dockerfiles, compose files, CI workflows).

{render_relations(report, with_findings=False)}

## Gaps in the graph so far
{render_probes(report)}

## Task
For every relation in the table, add one entry to `relations` saying how this project expresses it:
- `rules` when the existing rules already find every instance,
- `pattern` when the project repeats one convention for it; then describe that convention so code can apply it,
- `one_off` when there are only a few instances; a later agent reads those one by one,
- `absent` when the repositories contain no such relation,
- `not_expressible` when it exists but no file pattern can find it, such as a relation only visible at runtime.
Look at the code before deciding; a relation with zero edges is not absent until you have searched for it. Use the
gaps above to find conventions the rules miss. Subsystem nodes and build or deploy wiring between images, pipelines
and services are added by later agents; answer `one_off` for those unless a repeated convention covers them.

Describe each convention in the most specific of these forms:
1. `event_buses`: in-process publish/subscribe buses. Give the annotation that marks subscriber methods (fully
   qualified, exactly as imported), the methods that publish an event object, the root types every event on that
   bus extends or implements, and whether a subscriber of a type also receives its subtypes (check the dispatch
   code). Code follows the type hierarchy, which no regular expression can.
2. `env_mappings`: scripts that turn environment variables into property names by a naming rule, with a regex with
   named groups `env` and `key` matched against each line.
3. `table_templates`: data access template files that name their table, with a regex with named group `table`, an
   optional history table regex and an optional regex for files that inherit generic create, read, update and
   delete statements.
4. `patterns`: anything else. Code runs `match_pattern` over every file matching `file_glob` (and `file_filter`,
   if given) and turns each match into one edge from `source` to `target`. Templates use the regex's named groups
   and `{{module}}`, the module that owns the file. Give `kind` on a node only when the pattern should create it.

## Node ID formats
{id_examples(kg)}

## Rules
- Base every entry on code you read and cite it in `evidence`. Leave lists empty rather than guess.
- Check every regex against at least two real lines or files before returning it.
- Globs are relative to a repository root and use `**` for any depth. Files under test folders are skipped.
- Regexes use Python `re` syntax.
- A pattern must produce edges the edge rules allow; code drops the others.
"""


def build_revision_prompt(kg: KnowledgeGraph, first: CoverageReport, answer: ProjectConventions, applied: CoverageReport) -> str:
    return f"""{build_conventions_prompt(kg, first)}
## Your first answer
```json
{answer.model_dump_json(indent=1, exclude_defaults=True)}
```

## What code found when it applied your first answer
### Relations
{render_relations(applied, with_findings=True)}

### Conventions that failed or pointed to missing nodes
{render_outcomes(applied)}

### Gaps left in the graph
{render_probes(applied)}

## Revision task
Return the complete corrected answer, not only the changes. Fix every listed problem and failed convention. For each
remaining gap, either add or fix a convention that closes it, or say in that relation's `remaining_gaps` why the gap
is expected, for example tables that only tests use.
"""
