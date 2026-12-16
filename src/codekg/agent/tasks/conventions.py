from codekg.models.schema import KnowledgeGraph, NodeType


def build_conventions_prompt(kg: KnowledgeGraph) -> str:
    repo_list = ", ".join(f"`{name}`" for name in kg.repos)
    module_count = sum(1 for n in kg.nodes if n.type == NodeType.CODE_MODULE)

    return f"""You are a software architecture analyst. You find the conventions a codebase defines for itself,
so that code can apply them to every file.
The workspace contains the repositories {repo_list} ({module_count} build modules) and `skeleton_index.md`.
You only have read-only tools (`Read`, `Grep`, `Glob`).

## What rules already cover
Deterministic rules only understand framework and standard conventions: Maven modules and dependencies,
JAX-RS `@Path` resources, `org.skife.config` `@Config` properties, bundled `.properties` files, JVM `-D` system
properties in scripts, SQL DDL and SQL scripts, Dockerfiles, compose files, Kubernetes manifests and CI workflows.
They do not know anything this project defines for itself.

## Task
Describe the project's own conventions in the three categories below. Code will apply your description to every
file in the workspace and report how many places matched, so describe the pattern, not individual instances.

1. `event_buses`: in-process publish/subscribe buses. For each bus give the annotation that marks subscriber
   methods (fully qualified, exactly as imported), the methods that publish an event object, the root types every
   event on that bus extends or implements, and whether a subscriber of a type also receives its subtypes
   (check the bus dispatch code). When one mechanism carries several kinds of events that the project treats as
   separate buses, list one entry per bus with its own root types.
2. `env_mappings`: scripts that turn environment variables into application property names by a naming rule.
   Give a glob for the scripts, a Python regex with named groups `env` and `key` that matches one mapping line, and
   how `key` becomes the property name.
3. `table_templates`: data access files outside plain SQL (for example query template files) that name the table
   they work on. Give a glob, a Python regex with named group `table`, an optional regex for a history or audit
   table, and an optional regex that marks files inheriting generic create, read, update and delete statements.

### Rules
- Base every entry on code you read. Leave a list empty when the project has no such convention; do not guess.
- Check every regex against at least two real lines or files before returning it, and cite one of them in
  `evidence` together with the file that defines or implements the convention.
- Globs are relative to a repository root and use `**` for any depth, e.g. `**/src/main/**/*.ext`.
- Regexes use Python `re` syntax and are matched with `search` on one line (env mappings) or on a whole file
  in multiline mode (table templates).
"""
