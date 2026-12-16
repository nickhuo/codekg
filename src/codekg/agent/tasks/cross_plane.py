from codekg.models.schema import KnowledgeGraph, NodeType, Plane


def build_cross_plane_prompt(kg: KnowledgeGraph) -> str:
    build_deploy = [
        n for n in kg.nodes if n.plane in {Plane.BUILD, Plane.DEPLOY}
    ]
    modules = [n for n in kg.nodes if n.type == NodeType.CODE_MODULE]

    bd_block = "\n".join(
        f"- `{n.id}` [{n.plane.value}/{n.type.value}] ({n.provenance.evidence[0].repo}:{n.provenance.evidence[0].file_path})"
        for n in build_deploy
    )
    mod_block = "\n".join(f"- `{m.id}`" for m in modules)

    return f"""You are a DevOps and systems architecture analyst enriching a Knowledge Graph.
Your workspace contains the cloned repositories (`killbill`, `killbill-platform`, `killbill-cloud`) and `skeleton_index.md`.
You ONLY have read-only tools (`Read`, `Grep`, `Glob`).

## Task: Cross-Plane & Cross-Repo Bridging (`cross_plane`)
### Existing Build & Deploy Nodes
{bd_block}

### Existing CodeModule IDs
{mod_block}

### Instructions
1. **Code -> Artifact (`BUILDS`)**: Inspect `killbill-cloud` Dockerfiles, build scripts, or Helm/K8s configs to determine which `CodeModule` (e.g., WAR profile) or build pipeline produces each container `Artifact`. Emit `BUILDS` edges (`plane: "cross_plane"`).
2. **Artifact -> RuntimeService (`RUNS`)**: Connect any unlinked `RuntimeService` nodes to the `Artifact` (Docker image / WAR) they run.
3. **ConfigItem -> CodeModule (`CONFIGURES`)**: Pick the most critical configuration items (e.g., database URL/credentials, server port, OSGi plugin paths, notification queue settings). Use `Grep` in `killbill` and `killbill-platform` to find the exact Java config class reading them, and emit `CONFIGURES` edges (`plane: "cross_plane"`) with exact `line_start`.
4. **RuntimeService -> InfraDependency (`CONNECTS_TO`)**: Add any missing service-to-infrastructure connections (e.g., Kill Bill -> MySQL / MariaDB / Jetty) observed in deployment manifests.
5. Add concise `summary` patches via `node_patches` for key `RuntimeService` and `Artifact` nodes.

### Hard Rules
- Reuse existing node IDs verbatim whenever a node already exists.
- If you must create a missing `RuntimeService`, `Artifact`, `ConfigItem`, or `InfraDependency` node, follow the ID convention `<prefix>:<scope>:<name>` (`svc:`, `art:`, `cfg:`, `infra:`).
- Set top-level `extractor` to `"llm_cross_plane_agent"` and `provenance.method` to `"llm_inferred"`.
- Every node and edge must cite real `Evidence(repo, file_path, line_start)` you verified via `Read` or `Grep`.
"""
