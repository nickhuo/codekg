# codekg vs Google's SpannerCG

[SpannerCG](https://github.com/cloudspannerecosystem/spannercg) (Spanner Code Graph, `@google-cloud/spannercg` 0.1.19)
is a Google Cloud open-source tool that indexes codebases into a graph stored in Cloud Spanner and lets coding agents
query it over MCP. Both projects build a code graph so an agent can answer "what does this change affect?" without
reading the whole repository. They model different things:

- **SpannerCG** maps every function, class and call in a codebase, for any of about 35 languages, and stores it for a
  whole team. It is deterministic: no model runs while the graph is built.
- **codekg** maps how one system is designed, built and deployed: Maven modules, settings, tables, events, REST
  interfaces, WARs, Docker images and services, across three Kill Bill repositories. Rules read standard formats, and
  an agent fills in what the project decided for itself.

In short, SpannerCG tells an agent which function calls which. codekg tells it how a setting travels from an
environment variable to the code that reads it, and how a module ends up inside a running container. Neither covers
what the other does.

```mermaid
flowchart LR
    subgraph S[SpannerCG: what calls what]
        direction TB
        S1[function or class] -- calls / imports / extends --> S2[function or class]
    end
    subgraph C[codekg: how the system is built and run]
        direction TB
        C1[env var KILLBILL_DAO_URL] -- CONFIGURES --> C2[setting org.killbill.dao.url]
        C2 -- read by --> C3[module platform-server]
        C3 -- packaged into --> C4[WAR] -- shipped in --> C5[Docker image] -- runs as --> C6[service]
    end
```

## Side by side

| | SpannerCG | codekg |
|---|---|---|
| Question it answers | Who calls this function, what breaks if I change it, where is this code | What an edit to a file affects across modules and repositories, including settings, tables, images and services |
| Smallest unit | A symbol: function, method, class, variable, route | A Maven module, plus settings, tables, events and REST interfaces |
| Relation types | `contains`, `calls`, `references`, `imports`, `instantiates`, `extends`, `implements` | `CONTAINS`, `DEPENDS_ON`, `PROVIDES`, `USES`, `ACCESSES`, `CONFIGURES`, `BUILDS`, `RUNS`, plus `RELATES_TO` with a stated reason |
| Build and deploy files | Not read: no Dockerfile, compose, CI or `pom.xml` handling. Terraform and `.properties` are parsed; YAML is tracked per file only | The core of the graph: Maven, Dockerfiles, compose, CI workflows, `.properties`, env vars and the mapping between them |
| Languages | About 35 through tree-sitter; compiler-accurate references for 9 when CI supplies a SCIP index | Java and the Kill Bill build and deploy formats only |
| How references are resolved | Tree-sitter parsing; SCIP index where available, otherwise name matching | Rules for standard formats; an agent describes project conventions once (for example `KB_x_y` → `x.y`) and code applies them to every file |
| Model use | None while indexing | Claude Opus 5.5 through the Agent SDK in three steps: find conventions, group subsystems, link code to deployment. Answers are recorded and replayed |
| Evidence | File path and line on every symbol and edge | Repo, commit, file and usually line on every node and edge; edges that break the type rules are rejected |
| Storage | Cloud Spanner (Enterprise), one database per repo plus a catalog database; a local Spanner Omni container for development | One `graph.json` file |
| How an agent uses it | MCP server; one tool, `spannercg_explore`, by default. `search`, `callers`, `callees`, `impact`, `node`, `files` and `status` can be turned on | CLI: `codekg impact <repo>/<path> --diff change.diff` prints a note an agent can read. No MCP server |
| Impact analysis | Per symbol: walks incoming edges from one symbol, 2 levels deep by default | Per edit: reads the diff, finds the owning module, its dependent modules, settings and tables it names, and the WARs and images that ship it |
| Keeping it current | `spannercg sync` in CI on every merge, incremental | Rebuilt from pinned commits; replay takes about 2 minutes and costs $0 |
| Who runs it | A platform team indexes repos once; every engineer's agent queries the shared graph, including repos they never cloned | One person, one run, three pinned repositories |
| Visual | Local dashboard with code search and call-graph view | Filterable HTML report: <https://codekg-graph.vercel.app/> |
| Evaluation | None published | Impact F1 on 5 config-deletion tasks: 0.94 without the graph, 0.98 with it; larger sets planned |
| Maturity | 0.1.x, Cloud Spanner backend marked experimental, no schema migration yet | Take-home prototype, 838 nodes and 1,332 relations |

## Where they agree

- **A shared graph beats every agent re-reading the code.** SpannerCG's pitch is "one shared code graph for your whole
  team" instead of each agent rebuilding its own picture from file reads and searches. That is the same reason codekg
  exists.
- **Every fact points to a file and line.** Both store the location of each node and edge, so an agent or a reviewer
  can jump to the source.
- **Deterministic parsing first.** SpannerCG uses no model at all. codekg uses rules for everything a standard defines
  and limits the agent to project conventions, then checks its output with the same rules.
- **Agents ignore extra tools.** SpannerCG exposes only one MCP tool by default and hides the rest behind
  `SPANNERCG_MCP_TOOLS`. codekg's evaluation found agents search the source instead of using the graph. Both point to
  the same lesson: fewer, higher-level tools.
- **Possibly a common reference.** SpannerCG says it is derived from CodeGraph by Colby Mchenry. codekg's README
  compares its design with "CodeGraph" under "Time spent" but does not link it; if that is the same project, both
  started from the same deterministic baseline.

## Where they differ, and what it means for codekg

1. **SpannerCG fills codekg's biggest gap.** codekg's first listed failure is that it has no relations between
   classes, so it can name the module to look in but not the file to change. SpannerCG's graph is exactly that layer:
   calls, imports and inheritance between symbols. Indexing the three Kill Bill repositories with SpannerCG and linking
   its symbols to codekg's modules by file path would give both layers without writing a Java call-graph extractor.
2. **codekg covers what SpannerCG does not read.** SpannerCG has no Dockerfile, compose, CI or `pom.xml` handling, and
   does not connect environment variables to settings. The cross-repo example in the README, where killbill#1973
   removed `invoiceFormatterFactoryClass` but killbill-cloud's `setenv2.sh` still sets it, is a link SpannerCG cannot
   find, because one side is a shell script setting a JVM property and the other is a Java `@Config` annotation.
3. **Start-up wiring is missing from both.** codekg's second failure, a Jersey filter registered in
   `KillbillGuiceListener`, is a registration made at runtime, not a direct call. SpannerCG would see the class and the
   call to register it, but not the link to the logger bundle in the other repository. Neither tool solves the SSE
   case from the README.
4. **Scale and operations.** SpannerCG is built for many repositories and many engineers: Spanner storage, a catalog
   of repos, incremental sync in CI, IAM roles and Terraform. codekg is a single JSON file rebuilt from pinned commits.
   That is enough for three repositories and makes every run reproducible, but it has no incremental update.
5. **Model use is a trade-off.** SpannerCG never guesses but also never learns a project's own conventions; anything
   that is not a call or an import is invisible to it. codekg pays about $2.53 per live run to learn conventions such
   as the `KB_x_y` → `x.y` mapping, which turns into 221 edges once code applies it.
6. **Evaluation.** SpannerCG publishes no measurement of whether its graph helps an agent. codekg does, even if the
   current set is too small to show a real gain. That is a point worth making in the walkthrough.

## Talking points for the walkthrough

- SpannerCG confirms the direction: Google is shipping a shared code graph for agents over MCP, with evidence on every
  fact and deterministic extraction.
- It works at a different layer. SpannerCG is a call graph for any language. codekg is a design, build and deploy
  graph for one system, and links code to the containers and settings that run it.
- The two fit together. SpannerCG's symbol graph is the class-level layer codekg is missing; codekg's build and deploy
  layer is what SpannerCG does not read.
- What codekg should borrow: an MCP server with one high-level tool instead of a CLI, and incremental sync so the graph
  follows the code after the pinned commits.

Sources: the SpannerCG README, `using-spannercg.md`, `CHANGELOG.md`, `package.json`, `src/db/schema.spanner.sql`,
`src/mcp/tools.ts`, `src/graph/traversal.ts` and `src/extraction/grammars.ts` on the `main` branch, read on
2026-12-19.
