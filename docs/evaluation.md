# Evaluation

Two questions:

1. **Impact:** when one file is edited, does the graph help an agent find the other files that must change with it,
   especially in other repositories?
2. **Q&A:** can an agent answer architecture questions from the graph alone, and how does that compare with reading
   the source?

Results from 2026-12-19 are in [`eval/results/2026-12-19/`](../eval/results/2026-12-19/). They were run on the graph from
the "every relation" conventions change; `graph_before` is the graph committed before it.

## Impact

### Tasks

18 tasks, each one edited file with its diff:

- **5 setting deletions** (`eval/impact_tasks.json`). The settings were drawn with a fixed random seed from the 36
  `@Config` properties that are defined in Java, referenced from another repository and used in 3 to 12 other files.
  The answer is every non-test file that calls the getter or names the property, its `KB_` form or the environment
  variable mapped to it. Sources are at the pinned commits.
- **13 merged pull requests** (`eval/history/pr_impact_tasks.json`). The agent sees one file of the pull request as
  already edited, plus its title. The source is checked out at the commits just before the pull request, so each task
  gets its own image. The answer is the pull request's other non-test source files, except for two tasks with a
  stricter answer in `eval/history/compiler_truth_tasks.json`. For killbill#1894 that is the 4 files that stop
  compiling, not the 16 the pull request changed. For killbill#1973 it is the file that stops compiling plus
  killbill-cloud's `setenv2.sh`, which still sets the deleted property.

9 of the 18 answers include a file in another repository.

### Arms

Both arms get the same image, source, diff and instruction. `graph` also gets the output of `codekg impact` for the
edited file. The graph is built from the pinned commits, so for pull request tasks it describes code that is slightly
newer than the source the agent sees.

The agent is Claude Code with Claude Sonnet 5.5 at medium effort: at most 40 turns, no shell or web tools, and network
access to `api.anthropic.com` only. Each task and arm ran 3 times. The reward is the F1 of the files named;
`other_repo_recall` covers only files outside the edited repository. Means are taken per task first, then over tasks.

### Result

| Tasks | Arm | F1 | Recall | Precision | Other-repo recall | Cost per trial |
|---|---|---|---|---|---|---|
| all (18) | source | 0.60 | 0.53 | 0.76 | 0.41 | $0.039 |
| all (18) | graph | 0.61 | 0.56 | 0.77 | 0.67 | $0.047 |
| setting deletion (5) | source | 0.89 | 0.84 | 0.97 | 0.53 | $0.022 |
| setting deletion (5) | graph | **0.98** | **1.00** | 0.96 | **1.00** | $0.031 |
| merged pull request (13) | source | 0.48 | 0.41 | 0.67 | 0.25 | $0.046 |
| merged pull request (13) | graph | 0.46 | 0.39 | 0.69 | 0.27 | $0.053 |
| needs another repository (9) | source | 0.69 | 0.64 | 0.83 | 0.41 | $0.026 |
| needs another repository (9) | graph | 0.73 | 0.71 | 0.86 | 0.67 | $0.033 |

Per task: [`impact_summary.md`](../eval/results/2026-12-19/impact_summary.md). Every trial's hits, misses and extra
files: [`impact_trials.json`](../eval/results/2026-12-19/impact_trials.json).

- **Where the graph helps: settings that cross repositories.** With the graph, the agent found the deployment script
  that sets the setting in all 15 setting trials; without it, in about half. That is the edge from an environment
  variable to the property, which the agent can't find by searching for the property name.
- **Where it doesn't: changes inside Java code.** On the 13 pull requests the two arms are level. The graph names
  modules, not classes, so the agent still has to search the source for the files.
- Three pull request tasks score 0 in both arms. In killbill-platform#180 and #181 the answer is a parallel copy of
  the edited class that the pull request also updated; agents judged it optional. In x04 (plugin log streaming) the
  file to change registers a filter at start-up, a relation the graph does not record.
- The answers of 11 pull request tasks are the pull request's own file list, which includes optional edits. Their
  scores measure how well an agent predicts what the authors changed, not what had to change.

## Q&A

### Questions

10 questions with 46 expected facts (`eval/history/fact_questions.json`), for example "If `KILLBILL_DAO_URL` changes,
what is affected?" with the property it maps to, the module that reads it, whether plugins and Kaui are affected.

### Arms

| Arm | What the agent gets |
|---|---|
| graph | `graph.md`: every node and relation of the graph as text lines, with evidence. No source |
| graph_before | The same for the graph before the conventions change |
| source | The three repositories at the pinned commits. No graph |
| none | Nothing; it answers from what it knows |

Claude Sonnet 5.5 answers each question 3 times per arm with `Read`, `Grep` and `Glob` (none in the `none` arm). Claude
Opus 5.5 then marks each expected fact as found, missed or contradicted. Code checks that no answer read files outside
its folder (none did).

### Result

| Arm | Facts found (of 46) | Contradicted | Answer cost |
|---|---|---|---|
| none | 28.7 | 7.0 | $0.018 |
| source | **45.3** | 0.0 | $0.045 |
| graph | 42.7 | 0.0 | $0.040 |
| graph_before | 42.3 | 0.3 | $0.042 |

Per question: [`qa_summary.md`](../eval/results/2026-12-19/qa_summary.md). Answers and verdicts:
[`qa_runs/`](../eval/results/2026-12-19/qa_runs/).

- The graph alone answers 93% of the facts, with no wrong statements, but source access answers more.
- What the graph lacks, by the facts it missed:
  - `killbill/mariadb` and `killbill/postgresql`, built by the `docker_ci` workflow. The cross-plane agent linked only
    the Kill Bill, Kaui and base images to it.
  - The InfluxDB address `host.docker.internal:8086`. Compose environment values are not stored, only the variable
    names.
- What the graph has that source reading missed: in 2 of 3 source runs the agent could not find that
  `killbill-platform-server` reads `org.killbill.dao.url`; the graph has that edge.
- The conventions change moved Q&A by 0.4 facts, within noise.

## Run

```sh
uv run codekg run
uv run codekg tasks                 # must leave eval/impact_tasks.json unchanged
uv run codekg harbor --samples 3    # builds one image per source snapshot
uv run --group eval harbor run -c output/harbor/job.yaml --env-file .env
uv run codekg harbor-summary output/harbor/jobs/<job>
uv run codekg qa --samples 3 --baseline <earlier graph.json>
```

Docker must be running. Both evaluations use a Claude subscription: create a token with `claude setup-token` and put it
in `.env` as `CLAUDE_CODE_OAUTH_TOKEN`. Check the impact scorer for free with
`harbor run -p output/harbor/tasks/graph -a oracle` (scores 1) and `-a nop` (scores 0). `codekg qa` saves each answer
under `output/qa/runs/` and skips saved ones, so it resumes after an interruption.

One full run costs, at API prices: impact $4.63 (108 trials), Q&A answers $4.34 and grading $2.46 (120 each). It
reached the subscription's 5-hour limit once.

## What earlier rounds showed

- Using the files of a merged pull request as the answer is unreliable. Pull requests include optional edits and miss
  necessary ones. In killbill#1894 the compiler needed 4 files where the pull request changed 16.
- Agents given the graph as JSON files almost never opened them. Notes computed by code and placed in the prompt are
  the form to use for impact tasks.
- 2026-12-16, one attempt per arm on the 5 setting tasks: F1 0.94 without the graph and 0.98 with it.
