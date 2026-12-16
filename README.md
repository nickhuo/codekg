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

# Show what an edit to one file can affect across repositories
uv run codekg impact <repo>/<path> --diff change.diff

# Write the evaluation as Harbor tasks (see docs/evaluation.md to run them)
uv run codekg harbor
```

Edge types and their allowed endpoints: [docs/edge-types.md](docs/edge-types.md).
Evaluation and results: [docs/evaluation.md](docs/evaluation.md).

## Pipeline Architecture

1. **Stage 1 — Ingestion (`src/codekg/ingest/`)**: Clones and checks out exact pinned commits defined in `repos.yaml`.
2. **Stage 2 — Deterministic Extractors (`src/codekg/extractors/`)**: rules match only framework and standard conventions, never a project's own names.
   - `MavenExtractor`: `pom.xml` -> `Repository`, `CodeModule`, `Artifact` (WAR), `CONTAINS`, `DEPENDS_ON`, `BUILDS`.
   - `JavaSurfaceExtractor`: classes annotated with JAX-RS `@Path` (`jakarta.ws.rs` or `javax.ws.rs`), constants resolved to full paths -> `Interface`, `PROVIDES`.
   - `SqlExtractor`: `CREATE TABLE` DDL -> `DataStore`, `CONTAINS`; SQL maintenance scripts -> `ACCESSES` with read/write mode.
   - `ConfigExtractor`: `org.skife.config` `@Config` getters -> `ConfigItem` + `ACCESSES` (read); bundled `src/main/resources/*.properties` -> `CONFIGURES` with value; JVM `-Dprop=${VAR}` in scripts -> env var `CONFIGURES` property.
   - `CiExtractor`: `.github/workflows/*.yml`, `.circleci/config.yml` -> `BuildPipeline`, `CONTAINS`.
   - `DeployExtractor`: `Dockerfile*`, `docker-compose*.yml`, Helm/K8s manifests -> `Artifact`, `RuntimeService`, `ConfigItem`, `InfraDependency`, `BUILDS`, `RUNS`, `CONFIGURES`, `DEPENDS_ON`.
   - The merger checks every edge against the rules in `codekg.models.schema.EDGE_RULES` and records rejected edges in `run_metrics.rejected_edges`.
3. **Stage 3 — Agentic Enrichment (`src/codekg/agent/`)**:
   - Uses Claude Agent SDK with strictly read-only tools (`Read`, `Grep`, `Glob`) and Pydantic structured output.
   - `conventions` runs first: the agent describes the project's own conventions (event buses, env var to property naming, data access templates) as a `ProjectConventions` spec, and `src/codekg/conventions/apply.py` applies that spec to every file. Each convention's match count or rejection reason is stored in `run_metrics.conventions`.
   - Then `subsystems` (summaries + `Subsystem` clustering) and `cross_plane` (code-to-deploy bridging) return `GraphDelta`s; `implicit` (Guice/OSGi relations) is optional.
4. **Stage 4 — Visualization & Verification (`src/codekg/report/`, `src/codekg/verify/`)**:
   - Interactive Cytoscape.js HTML report with plane filtering, search, node inspector, and run cost/metrics summary.
   - `verify/` is reserved for independent source-grounding verification in the next iteration.
