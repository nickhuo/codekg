# Kill Bill Codebase Knowledge Graph (`codekg`)

An end-to-end **Deterministic + Agentic (Claude Agent SDK)** engine that extracts a layered Knowledge Graph (`design` / `build` / `deploy`) from multi-repository codebases.

## Quickstart

```bash
# 1. Install dependencies with uv
uv sync --extra dev

# 2. Run unit & end-to-end fixture tests
uv run pytest

# 3. Stage 1: Clone and checkout pinned commits
uv run codekg ingest

# 4. Stage 2: Deterministic extraction -> output/skeleton.json & .workspace/skeleton_index.md
uv run codekg extract

# 5. Stage 3: Claude Agent SDK semantic enrichment -> output/graph.json
#    (reads ANTHROPIC_API_KEY from the environment, or from .env next to repos.yaml)
uv run codekg enrich

# 6. Stage 4: Render interactive HTML report -> output/report.html
uv run codekg report

# Or run the full pipeline end-to-end:
uv run codekg run
```

## Pipeline Architecture

1. **Stage 1 — Ingestion (`src/codekg/ingest/`)**: Clones and checks out exact pinned commits defined in `repos.yaml`.
2. **Stage 2 — Deterministic Extractors (`src/codekg/extractors/`)**:
   - `MavenExtractor`: `pom.xml` -> `Repository`, `CodeModule`, `Artifact` (WAR), `CONTAINS`, `DEPENDS_ON`, `BUILDS`.
   - `JavaSurfaceExtractor`: `@Path` JAX-RS endpoints & `@Subscribe` / `*InternalEvent` -> `Interface`, `Event`, `EXPOSES`, `PUBLISHES`, `SUBSCRIBES_TO`.
   - `SqlExtractor`: `CREATE TABLE` DDL files -> `DataStore`, `PERSISTS_TO`.
   - `CiExtractor`: `.github/workflows/*.yml`, `.circleci/config.yml` -> `BuildPipeline`, `CONTAINS`, `BUILDS`.
   - `DeployExtractor`: `Dockerfile*`, `docker-compose*.yml`, Helm/K8s manifests, `*.properties` -> `Artifact`, `RuntimeService`, `ConfigItem`, `InfraDependency`, `RUNS`, `CONFIGURES`, `CONNECTS_TO`.
3. **Stage 3 — Agentic Enrichment (`src/codekg/agent/`)**:
   - Uses Claude Agent SDK with strictly read-only tools (`Read`, `Grep`, `Glob`) and Pydantic `GraphDelta` structured output.
   - Micro-tasks: `subsystems` (summaries + `Subsystem` clustering), `cross_plane` (code-to-deploy bridging), `implicit` (optional Guice/OSGi relations).
4. **Stage 4 — Visualization & Verification (`src/codekg/report/`, `src/codekg/verify/`)**:
   - Interactive Cytoscape.js HTML report with plane filtering, search, node inspector, and run cost/metrics summary.
   - `verify/` is reserved for independent source-grounding verification in the next iteration.
