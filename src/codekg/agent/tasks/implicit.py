from codekg.models.schema import KnowledgeGraph, NodeType


def build_implicit_prompt(kg: KnowledgeGraph) -> str:
    modules = [n for n in kg.nodes if n.type == NodeType.CODE_MODULE]
    mod_block = "\n".join(f"- `{m.id}`" for m in modules)

    return f"""You are a Java systems architect analyzing implicit runtime dependencies (Guice DI bindings and OSGi plugin extension points).
Your workspace contains the cloned repositories and `skeleton_index.md`.
You ONLY have read-only tools (`Read`, `Grep`, `Glob`).

## Task: Implicit Architecture Relations (`design` plane)
### Existing CodeModule IDs
{mod_block}

### Instructions
1. Use `Grep` to inspect key Guice `AbstractModule` subclasses and OSGi `OSGIKillbill` / plugin API bindings across `killbill` and `killbill-platform`.
2. Identify high-signal runtime dependencies or extension interfaces that are NOT obvious from `pom.xml` alone.
3. Emit `DEPENDS_ON` or `EXPOSES` edges (`plane: "design"`) with clear `description` fields and exact `Evidence(repo, file_path, line_start)`.
4. Keep output focused and high-signal (at most 20 new edges).

### Hard Rules
- Reuse existing `CodeModule` IDs verbatim.
- Set top-level `extractor` to `"llm_implicit_agent"` and `provenance.method` to `"llm_inferred"`.
"""
