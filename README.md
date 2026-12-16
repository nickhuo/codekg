# codekg

Builds one knowledge graph from several repositories: code modules, interfaces, events, tables, settings, images and
services, with the file and line behind every relation. The configured example is Kill Bill (`repos.yaml`).

## Reproduce the graph

Needs `uv` and `git`.

```sh
uv sync
uv run pytest
uv run codekg run
```

`codekg run` writes `output/graph.json` and `output/report.html` without calling a model. It prints the graph's
sha256, which must be:

```
5944bf8fa9fd4bd1aa96e6e46dc7b64a6c49dab213e156a7a1a04ade99a8f227
```

| Input | Pinned by |
|---|---|
| Source repositories | commits in `repos.yaml`; a command stops if a checkout differs or has local changes |
| Agent output | files in `recordings/`, each tied to a hash of its model, effort and prompt |
| Python packages, Harbor | `uv.lock` |
| Evaluation image | base image digest in `eval/harbor/Dockerfile`, Claude Code version in `harbor_tasks.py` |

If a change to the rules or prompts alters what the agent is asked, replay stops and names the task. Then run
`uv run codekg enrich --live`. It asks the model again only for tasks whose request changed and updates `recordings/`.
Live runs use a Claude subscription: your Claude Code login, or `CLAUDE_CODE_OAUTH_TOKEN` in `.env`.

## Use the graph

```sh
uv run codekg impact <repo>/<path> --diff change.diff
```

Lists the modules, settings, tables, interfaces and deployments an edit to one file can affect.

## How it works

| Stage | Command | Code |
|---|---|---|
| Check out pinned commits | `codekg ingest` | `ingest/` |
| Apply rules for framework and standard formats | `codekg extract` | `extractors/` |
| Add what only an agent can judge | `codekg enrich` | `agent/`, `conventions/` |
| Write the HTML report | `codekg report` | `report/` |

- Rules match only framework and standard formats (Maven, JAX-RS, `@Config`, SQL, compose, Dockerfile, CI), never a
  project's own names.
- The agent has read-only tools and runs three tasks. `conventions` describes the project's own patterns, such as its
  event bus and how environment variables map to settings, and code applies that description to every file.
  `subsystems` summarizes and groups modules. `cross_plane` links code to images and services.
- Convention globs skip directories named `test`, `tests` or `spec`.
- `graph/merger.py` combines both. Rules win over the agent, and edges that break
  [the edge rules](docs/edge-types.md) are rejected and listed in `run_metrics`.

Evaluation and results: [docs/evaluation.md](docs/evaluation.md).
