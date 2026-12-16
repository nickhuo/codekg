from codekg.agent.tasks.common import edge_rules_section
from codekg.models.schema import KnowledgeGraph, NodeType


def build_subsystems_prompt(kg: KnowledgeGraph) -> str:
    modules = [n for n in kg.nodes if n.type == NodeType.CODE_MODULE]
    mod_lines = [
        f"- `{m.id}` (repo={m.properties.get('repo')}, path={m.provenance.evidence[0].file_path})"
        for m in modules
    ]
    module_block = "\n".join(mod_lines)

    return f"""You are a software architecture analyst enriching a Knowledge Graph.
Your workspace contains the cloned repositories and `skeleton_index.md`.
You ONLY have read-only tools (`Read`, `Grep`, `Glob`).

## Task: Subsystem Clustering & Module Summaries (`design` plane)
Below are all deterministically extracted `CodeModule` nodes:
{module_block}

### Instructions
1. Inspect module READMEs or key entry-point source files only where the module's responsibility is not obvious from its name and `skeleton_index.md`.
2. Emit a `NodePatch` in `node_patches` for each `CodeModule` with a crisp 1-sentence `summary` describing its business or technical responsibility, backed by at least one `Evidence` pointing to a real file in the workspace.
3. Group these `CodeModule` nodes into 5 to 8 high-level `Subsystem` nodes (`id` format: `sub:<canonical_name>`, `type: "Subsystem"`, `kind: "domain_group"`, `plane: "design"`, `provenance.method: "llm_inferred"`, `provenance.extractor: "llm_subsystems_agent"`).
4. Emit `CONTAINS` edges (`source: sub:<name>`, `target: <existing CodeModule id>`, `plane: "design"`, `id: "{{source}}--CONTAINS-->{{target}}"`).

{edge_rules_section()}
### Hard Rules
- NEVER invent or alter existing `CodeModule` IDs; copy them verbatim from the list above.
- Set `extractor` on the top-level `GraphDelta` to `"llm_subsystems_agent"`.
- Every `Evidence` must reference a real `repo` and `file_path` you observed.
"""
