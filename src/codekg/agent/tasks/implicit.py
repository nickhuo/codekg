from codekg.agent.tasks.common import edge_rules_section
from codekg.models.schema import KnowledgeGraph, NodeType


def build_implicit_prompt(kg: KnowledgeGraph) -> str:
    modules = [n for n in kg.nodes if n.type == NodeType.CODE_MODULE]
    module_block = "\n".join(f"- `{m.id}`" for m in modules)

    return f"""You are a Java systems architect analyzing implicit runtime dependencies (Guice bindings and OSGi plugin extension points).
The workspace contains the cloned repositories and `skeleton_index.md`.
You only have read-only tools (`Read`, `Grep`, `Glob`).

## Task: implicit architecture relations (`design` plane)

### Existing CodeModule IDs
{module_block}

### Instructions
1. Use `Grep` to inspect Guice `AbstractModule` subclasses and OSGi plugin API bindings in the repositories.
2. Find high-signal runtime dependencies or extension interfaces that `pom.xml` does not show.
3. Emit `DEPENDS_ON` or `PROVIDES` edges (`plane: "design"`) with a clear `description`.
4. Emit at most 20 edges.

{edge_rules_section()}
### Output rules
- Reuse existing CodeModule IDs verbatim.
- Set top-level `extractor` to `"llm_implicit_agent"` and `provenance.method` to `"llm_inferred"`.
"""
