# codekg

codekg is an agent that reads three repositories of Kill Bill, an open-source billing and payments platform, and builds
one knowledge graph of how the system is designed, built and deployed. The repositories are pinned to fixed commits.
The graph has 836 nodes and 1,336 relations, and each one points back to the file it came from, usually with the line.

What I want from the graph is help with impact analysis: when someone edits one file, a coding agent should be able to
find every other file that has to change with it, even in another module or repository. So far I've tested this on 5
config-deletion tasks, and the graph helped the agent find one more file (F1 0.98 vs 0.94), which is too small to count
as a real gain. The next evaluations are in [Planned evaluation](#planned-evaluation).

- [What it builds](#what-it-builds)
- [Rules vs agent](#rules-vs-agent)
- [Evaluation](#evaluation)
- [Where it fails](#where-it-fails)
- [Cost](#cost) · [Time spent](#time-spent) · [Reproduce](#reproduce)

## What it builds

```mermaid
flowchart LR
    A[Check out<br/>pinned commits] --> B[Rules read<br/>standard formats]
    B --> C[Agent says how the project<br/>writes each relation]
    C --> D[Code applies them<br/>to every file]
    D --> R[Code reports gaps,<br/>agent revises once]
    R --> E[Agent groups modules<br/>into subsystems]
    E --> F[Agent links code<br/>to images and services]
    F --> G[Merger checks every<br/>edge against the schema]
    G --> H[graph.json<br/>report.html]
```

The graph covers three layers, which I call planes:

| Plane | Nodes | Example question it answers |
|---|---|---|
| Design | modules, REST interfaces, events, tables, settings, 7 subsystems | Which modules publish account events? |
| Build | CI pipelines, WAR files (the Java web archives that get deployed), Docker images | Which image ships `killbill-profiles-killbill.war`, and is it installed at build or start-up? |
| Deploy | services, environment variables, infrastructure | If `KILLBILL_DAO_URL` changes, what else changes? |

The graph can already answer three kinds of question:

- What an edit affects: `codekg impact <repo>/<path> --diff change.diff` lists the affected modules, settings, tables,
  interfaces, WARs and images, including those in other repositories.
- How a setting travels across repositories: the environment variable `KILLBILL_DAO_URL` becomes the property
  `org.killbill.dao.url`, which `platform-server` reads. Plugins read it too, unless `KILLBILL_OSGI_DAO_URL` is set.
- How code ends up running: module → WAR → Docker image (the WAR goes in when the image is built or when the container
  starts) → service → database.

**Browse the graph: <https://codekg-graph.vercel.app/>**, filterable by subsystem, node type, plane and relation
type. The same page is written locally to `output/report.html`. The output from the recorded run is committed in
[`results/`](results/): [`graph.json`](results/graph.json) and [`report.html`](results/report.html).

[![The graph report: modules grouped by subsystem, with build and deploy nodes](docs/images/graph-report.png)](https://codekg-graph.vercel.app/)

Every relation has one of 9 types: `CONTAINS`, `DEPENDS_ON`, `PROVIDES`, `USES`, `ACCESSES`, `CONFIGURES`, `BUILDS`,
`RUNS`, plus `RELATES_TO` as a fallback for anything that doesn't fit, which has to say why. I kept the types coarse on
purpose and put the detail in the node types and their properties. When the graph is merged, any edge that breaks the
rules in [docs/edge-types.md](docs/edge-types.md), for example one that connects the wrong kinds of nodes, is rejected.

## Rules vs agent

Building an agent application is mostly deciding, step by step, what plain code should do and what to leave to the
model. My split is: rules handle anything a standard or framework defines, the agent handles what this particular
project decided for itself, and code double-checks whatever the agent returns.

| Goes to rules | Goes to the agent |
|---|---|
| Maven modules, dependencies, WARs | What counts as an event in this project, and how it is published |
| JAX-RS `@Path`, resolved to the full URL | How environment variables map to settings (`KB_x_y` → `x.y` in Kill Bill) |
| `@Config` settings, bundled `.properties` | Which DAO template points at which table |
| SQL DDL, read/write statements | What each module is for, and how modules group into subsystems |
| Dockerfile, compose, CI files | Which image installs which WAR, which service runs which image |

Two things keep this split working:

- The agent describes a convention once, and code applies it everywhere. For example, Kill Bill maps 221 environment
  variables to settings. If I ask the agent for all 221 edges, it's slow and misses some. If I ask it for the one naming
  rule behind them and apply that rule in code, I get all of them.
- The agent's output goes through the same checks as the rules' output. If an edge connects the wrong kinds of nodes or
  is missing a required property, it's rejected and listed in `run_metrics.rejected_edges`.

### Which conventions the agent looks for

The agent isn't given a list of conventions to find. It is given every relation the edge rules allow (32 pairs of node
types, such as `CodeModule-ACCESSES->ConfigItem`), with how many edges rules already found for each, and says for every
one how the project writes it:

| Answer | What happens |
|---|---|
| `rules` | The rules already find every instance |
| `pattern` | The agent describes the convention and code applies it: an event bus, an env var naming rule, a table template, or a general pattern (files, regex, which edge each match becomes) |
| `one_off` | Only a few instances; the later cross-plane agent reads them one by one |
| `absent` | The repositories have no such relation |
| `not_expressible` | It exists, but no file pattern can find it |

So the search is complete with respect to the schema: every relation gets an answer with evidence, and
`run_metrics.relation_coverage` records them. Code then counts gaps the graph still has, such as properties set but
never read or events with subscribers but no publisher, and sends them back with any convention that failed. The agent
revises its answer once, either fixing conventions or saying why a gap is expected (most remaining gaps are read by
the external killbill-commons library or by plugins outside these repositories).

Gaps in the final graph, before and after this change:

| Gap | Before | After |
|---|---|---|
| Property set but never read | 83 | 77 |
| Event with subscribers but no publisher | 48 | 48 |
| Table no module reads or writes | 44 | 44 |
| Env var not mapped to a property | 47 | 48 |
| Code module with no links | 14 | 14 |

The gap counts only see nodes the rules created. The earlier run found a second env var rule, `ENV KB_x_y=...` lines
in the beta and cloudsmith Dockerfiles, that this run missed; rules never create those lowercase variables, so no gap
pointed at them, and 8 correct edges are gone (a ninth, `KB_ADMIN_PASSWORD → ADMIN.PASSWORD`, was wrong).

## Evaluation

### Success criteria

Give two agents the same source code and the same edit, and give only one of them the graph. If the graph is useful,
that agent should find more of the files the edit affects, especially ones in other modules and repositories, without
listing more wrong files.

The current evaluation is still a bit rough. PRs and issues are a great data source, but the data needs to be cleaned
up first. For example, not all file changes in a PR actually belong to it; sometimes people just casually modify a few
extra files along the way.

### Current evaluation

I measure Impact F1 on [5 config-deletion tasks](eval/impact_tasks.json). F1 combines two things: how many of the
right files the agent found, and how many wrong files it listed.

- Tasks: I picked 5 settings at random, with a fixed seed. Each task deletes one setting and asks which other files have
  to change.
- Answer: every non-test file that sets or reads that setting. I curated the list together with an agent.
- Setup: two agents answer each task. One has only the source; the other also gets a short note generated from the
  graph.
- Result: 0.94 with only the source, 0.98 with the graph note. The difference is a single file
  ([details](docs/evaluation.md)).
- Limit: in all 5 tasks, the only file in another repository is the same script, `setenv2.sh`, so this set is too
  narrow to show whether the graph helps.

### Planned evaluation

- Fact questions: [10 architecture questions with 46 expected facts](eval/history/fact_questions.json). The same model
  answers each question three times: with only the graph, with only the source, and with nothing. A judge model then
  marks each expected fact as found, missed or contradicted, so each setup gets a count of facts found and of wrong
  claims.
- Impact tasks from merged PRs, starting from [9 issue tasks](eval/history/issue_tasks.json) and
  [13 PR impact tasks](eval/history/pr_impact_tasks.json):
  - Task: the agent sees one file from the PR as if it had already been edited, and names the other files that must
    change.
  - Answer: only the files that really have to change, meaning files that stop compiling without the PR's version, plus
    files that set or read a setting the PR removed. The PR's full file list would overcount: killbill#1894 changed 16
    files, but [only 4 of them fail to compile](eval/history/compiler_truth_tasks.json) without the change.
  - Setup and score: the same two setups as above, at least 3 runs per task, scored by Impact F1 and by how many files
    in other repositories the agent finds.

In practice, I've found that agents tend to search the source directly instead of using the graph. To really test the
graph, you might need to put some restrictions in place: for instance, only letting the agent see the graph, so it has
to use the graph to locate code instead of searching the codebase.

### Cross-repo changes

Two real changes show where the graph helps and where it doesn't:

| Change | What happened |
|---|---|
| killbill#1973 removed the setting `invoiceFormatterFactoryClass` (Feb 2024) | The PR missed that killbill-cloud's `setenv2.sh` still sets it, so at the pinned commit that line silently does nothing. The graph does have this link. |
| A bug in plugin log streaming (SSE), fixed by killbill-platform#189 and killbill#2169 | The fix needed a Jersey filter (code that adjusts HTTP responses) in `killbill-profiles-killbill`, registered in `KillbillGuiceListener`. The graph has no edge between the logger bundle and that module, so it misses this change ([why](#where-it-fails)). |

## Where it fails

| Failure | What goes wrong | Fix that would work on other codebases too |
|---|---|---|
| No relations between classes | The smallest unit in the graph is a Maven module. It can tell the agent which module to look in, but not which file to change, so the agent still finds files by searching the source. That's why the graph barely moves Impact F1. | Build a graph from Java `import` statements |
| Start-up wiring is missing | Some pieces are only connected when the server starts: a class is registered as a Jersey filter, a Guice module or a `web.xml` entry. The graph doesn't read any of that. In the SSE case above, the fix is a filter registered in `KillbillGuiceListener`, and nothing in the graph connects it to the logger bundle in the other repository. | Rules for Jersey, Guice and Servlet registration. Even then, the filter and the logger are related only through HTTP behaviour, which needs another source, such as runtime traces. |
| Different Docker images merged into one node | An image's ID comes only from the folder its Dockerfile sits in (`latest`, `tagged`). So `killbill-cloud/latest` lumps together the base, Kaui and Kill Bill images, and `tagged` lumps together four. Tracing impact through an image then pulls in unrelated images. | Use the Dockerfile's full path as the ID, and attach an image name only when there's evidence, such as a `docker build -t` command |

## Cost

| Item | Model usage |
|---|---|
| Find conventions | $1.65 |
| Revise conventions after the gap report | $0.62 |
| Group subsystems | $0.46 |
| Link code to deployment | $1.23 |
| **One live run** | **$3.96** |
| Replay (`codekg run`) | $0 (~2 min) |
| Evaluation, 5 tasks × 2 arms | $0.34 |

The graph-building costs are what the Claude Agent SDK reports for Claude Opus 5.5, and the evaluation cost is what
Claude Code reports for Claude Sonnet 5.5. Both ran at medium effort and are priced at API rates, although I actually
ran everything on a Claude subscription.

## Time spent

Planning and development took about 4 to 5 hours. Most of it went into these parts:

- Research. I compared two ways of building a code graph. NVIDIA's [Auto Ontology](https://github.com/NVIDIA/auto-ontology) is hybrid: it scans the repository and
  lets a model pick a domain ontology. CodeGraph is fully deterministic and builds the graph from static analysis.
  codekg sits in between: rules handle what a standard or framework defines, and the agent handles what the project
  decided for itself.
- Learning enough Java. I come from Python, so I first mapped Maven, JAX-RS and Guice onto Python concepts I already
  knew.
- Ontology and schema. I spent a lot of time settling these before writing code. The graph has three planes (design,
  build, deploy). Every node and edge has a strict envelope (ID, type, evidence) and a flexible payload. Evidence stores
  only file coordinates.
- Edge types. I started with 16 fine-grained types and cut them to 8 plus a fallback, after comparing how other systems
  model relations: the [Backstage](https://backstage.io/docs/features/software-catalog/well-known-relations) software catalog, two
  code-graph research systems ([CodexGraph](https://arxiv.org/abs/2408.03910) and
  [LocAgent](https://arxiv.org/abs/2503.09089)), and the
  [ArchiMate](https://pubs.opengroup.org/architecture/archimate3-doc/) and [C4](https://c4model.com/) architecture
  models. See [docs/edge-types.md](docs/edge-types.md).
- Architecture. Rules parse standard formats with plain pattern matching. The agent runs with read-only tools (Read,
  Grep, Glob) and has to return JSON that matches a schema. A merger combines the two, lets rules win when they
  disagree, and checks every edge against the type rules. The agent's answers are recorded and replayed, so the graph
  is stored as one JSON file and rebuilds the same way every time.
  - Why it's good enough: every fact points to a file, rules cost nothing and don't guess, and the agent covers project
    conventions without me writing Kill Bill–specific rules.
  - Evaluation design. Building the eval set from real GitHub issues and PRs. It led to the rounds described
  in [Planned evaluation](#planned-evaluation).

## Reproduce

### Environment variables

Needs `uv` and `git`; the evaluation also needs Docker. Copy the example file and fill in the token:

```sh
cp .env.example .env
```

### Getting the OAuth token

The agent runs on the Claude Agent SDK and signs in with a Claude subscription, not an API key. With Claude Code
installed, run:

```sh
claude setup-token
```

Sign in when asked, then copy the token it prints into `.env`.

### Commands

```sh
# Install the Python packages pinned in uv.lock
uv sync

# Run the tests
uv run pytest

# Build the graph: ingest, extract, enrich and report, replaying recorded agent output
uv run codekg run

# Or run the stages one by one
uv run codekg ingest          # clone the repositories and check out the commits pinned in repos.yaml
uv run codekg extract         # apply the rules, write output/skeleton.json
uv run codekg enrich          # add the agent's findings, write output/graph.json
uv run codekg enrich --live   # ask the model again for tasks whose prompt changed, update recordings/
uv run codekg report          # write output/report.html

# List what an edit to one file can affect
uv run codekg impact <repo>/<path> --diff change.diff

# Evaluate (details in docs/evaluation.md)
uv run codekg tasks           # draw the evaluation tasks into eval/impact_tasks.json
uv run codekg harbor          # build the task image, write the Harbor job
uv run --group eval harbor run -c output/harbor/job.yaml --env-file .env
```
