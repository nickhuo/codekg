from codekg.agent.tasks.common import edge_rules_section
from codekg.models.schema import EdgeType, KnowledgeGraph, NodeType, Plane


def build_cross_plane_prompt(kg: KnowledgeGraph) -> str:
    build_deploy = [n for n in kg.nodes if n.plane in {Plane.BUILD, Plane.DEPLOY} and n.kind != "env_var"]
    modules = [n for n in kg.nodes if n.type == NodeType.CODE_MODULE]
    read_properties = {e.target for e in kg.edges if e.type == EdgeType.ACCESSES}
    set_properties = {e.target for e in kg.edges if e.type == EdgeType.CONFIGURES}
    unread = sorted(
        n.name for n in kg.nodes if n.kind == "java_property" and n.id in set_properties and n.id not in read_properties
    )

    build_deploy_block = "\n".join(
        f"- `{n.id}` [{n.type.value}] ({n.provenance.evidence[0].repo}:{n.provenance.evidence[0].file_path})"
        for n in build_deploy
    )
    module_block = "\n".join(f"- `{m.id}`" for m in modules)
    unread_block = ", ".join(f"`{name}`" for name in unread)
    repo_list = ", ".join(f"`{name}`" for name in kg.repos)

    return f"""You are a DevOps and systems architecture analyst enriching a knowledge graph.
The workspace contains the repositories {repo_list} and `skeleton_index.md`.
You only have read-only tools (`Read`, `Grep`, `Glob`).

## Task: cross-plane and cross-repo bridging (`cross_plane`)

Rules already extracted Maven modules and dependencies, REST interfaces, SQL tables, `@Config` properties,
bundled `.properties` values, JVM system properties and compose/Dockerfile env vars. The project's own conventions
(event buses, env var to property mappings, table templates) were found by an earlier step and applied to every
file. Do not repeat those. Add only what needs reading across files.

### Existing build and deploy nodes
{build_deploy_block}

### Existing CodeModule IDs
{module_block}

### Java properties set by deployment or bundled files but with no reader in the graph
{unread_block}

### Instructions
1. `BUILDS`: which CodeModule or BuildPipeline produces each Docker image Artifact.
2. Image contents: when an image installs a WAR, emit image `CONTAINS` WAR with `installed_at` (`build` or `startup`) and name the installing tool in `description`.
3. `RUNS`: connect RuntimeService nodes that have no `RUNS` edge to the Artifact they run.
4. Property readers outside the repositories: for the most important properties above (database, messaging, server), find the module that builds the config object that reads them (for example a config interface from a library built with a config factory) and emit CodeModule `ACCESSES` ConfigItem with `mode: read`, citing the line that builds or binds it. Use the existing `cfg:<property>` IDs.
5. Runtime infrastructure seen in deployment files and not yet linked (servlet container, database, metrics backend): emit `DEPENDS_ON` from the RuntimeService or Artifact, with `optional` and `enabled_by_default` when a flag controls it.
6. Add a one-sentence `summary` patch in `node_patches` for key RuntimeService and Artifact nodes.
7. Emit at most 60 edges; prefer facts a developer would ask about.

{edge_rules_section()}
### Output rules
- Reuse existing node IDs verbatim. Create a node only when it is missing, with ID prefix `svc:`, `art:`, `cfg:` or `infra:`.
- Set top-level `extractor` to `"llm_cross_plane_agent"` and `provenance.method` to `"llm_inferred"`.
"""
