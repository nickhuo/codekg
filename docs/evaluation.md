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

Each arm is a Harbor dataset whose image holds only that arm's material in `/workspace`, so an answer can't read
anything else. The agent is the same Claude Code setup as for impact (Sonnet 5.5, medium effort, no shell or web
tools), 3 trials per question and arm. It writes its answer to `/workspace/answer.md`. The verifier then runs Claude
Opus 5.5 in the container to mark each expected fact as found, missed or contradicted; the reward is the share found,
with `facts_found` and `facts_contradicted` alongside.

### Result

Harbor job `qa-2026-12-19`, 120 trials, none failed:

| Arm | Facts found (of 46) | Contradicted | Answer cost per trial |
|---|---|---|---|
| none | 26.0 | 9.3 | $0.020 |
| source | **45.7** | 0.0 | $0.049 |
| graph | 43.0 | 0.0 | $0.037 |
| graph_before | 43.0 | 0.0 | $0.044 |

Per question: [`qa_summary.md`](../eval/results/2026-12-19/qa_summary.md). Every trial's answer and verdicts:
[`qa_trials.json`](../eval/results/2026-12-19/qa_trials.json).

- The graph alone answers 93% of the facts with no wrong statements, at about three quarters of the cost of reading
  the source. Source access answers more.
- The graph misses the same 3 facts in every trial, in both graph arms:
  - `killbill/mariadb` and `killbill/postgresql`, built by the `docker_ci` workflow. The cross-plane agent linked only
    the Kill Bill, Kaui and base images to it.
  - The InfluxDB address `host.docker.internal:8086`. Compose environment values are not stored, only the variable
    names.
- Source reading missed once that `killbill-platform-server` reads `org.killbill.dao.url`, which is an edge in the
  graph.
- The conventions change did not move Q&A: both graphs answer the same facts. The 10 questions don't touch the
  relations it added.
- Without any files the agent states 9 wrong facts per run, and 2 of its 30 trials answered only in the final message
  instead of the file. When `answer.md` is missing, the verifier grades the agent's last message instead.

## Before and after the conventions change

Run on 2026-12-20 as four Harbor jobs, 3 trials per task, 168 trials, none failed. Graph v1 is the graph on `main`
before the conventions change; the source-only column is from 2026-12-19, since it does not use a graph.

| Metric | Source only | Graph v1 | Graph after | Jobs |
|---|---|---|---|---|
| Q&A facts found (of 46) | 45.7 | 43.0 | 43.0 | `qa-graph-v1`, `qa-graph-pr4` |
| Impact F1 (18 tasks) | 0.60 | 0.61 | 0.62 | `impact-graph-v1`, `impact-graph-pr4` |
| Impact other-repo recall (9 tasks) | 0.41 | 0.67 | 0.67 | same |

The conventions change moves neither evaluation. The 2026-12-19 run of the same graph scored F1 0.61, so 0.01 is
noise. The impact notes for the two graphs are identical on 3 of the 18 tasks and differ by a few lines on the others,
and no question asks about the relations the change added. Per task:
[`eval/results/2026-12-20/`](../eval/results/2026-12-20/).

### Links in the graph

Neither evaluation above asks about the links the change targets, so this check looks at the graph itself. The agent's
patterns fill four relations. Two came out the same before and after: events (199 edges) and SQL tables (48). The other
two changed, and for both the full list of links can be read from the source without the graph:

- **Code reads a setting:** every `getProperty` or `getString` call in non-test Java whose name resolves to
  `org.killbill...`, following string constants. 56 links from a module to a setting.
- **Deploy file sets a setting:** every `export KB_...=$VAR` in `setenv2.sh` and `ENV KB_org_killbill_...` in the
  Dockerfile templates. 229 links from a variable to a setting.

A link counts only if both ends match. The after graph was built three times, each time calling the model again.

| Link | Expected | Before | After | After, run 2 | After, run 3 |
|---|---|---|---|---|---|
| Code reads a setting | 56 | 10 | 22 | 41 | 24 |
| Deploy file sets a setting | 229 | 229 | 221 | 221 | 221 |
| Pattern edges not in the list (wrong) | 0 | 1 | 0 | 0 | 0 |

- The change finds 12 to 31 more reads, and none of the pattern edges is wrong.
- How many it finds depends on the run. Only run 2 found the 15 KPM settings whose prefix is built from another constant.
- It loses the same 8 Dockerfile links in every run.
- The check covers settings read by a direct call. Settings bound through `@Config` interfaces come from rules, and those
  read inside the killbill-commons library can't be checked from these three repositories.

`uv run codekg links <graph.json>...` rebuilds the list and prints the scores. The list with file and line is in
[`eval/link_checklist.json`](../eval/link_checklist.json); every missed link is in
[`eval/results/2026-12-20/links.md`](../eval/results/2026-12-20/links.md). The before graph is `results/graph.json` on
`main`. The graphs of runs 2 and 3 are not committed.

## Run

```sh
uv run codekg run
uv run codekg tasks                 # must leave eval/impact_tasks.json unchanged
uv run codekg harbor --samples 3 --baseline <earlier graph.json>
uv run --group eval harbor run -c output/harbor/job.yaml --env-file .env
uv run --group eval harbor view jobs
uv run codekg harbor-summary jobs/<job>
uv run codekg links <graph.json>...
```

Both evaluations are Harbor datasets in one job: `impact-source`, `impact-graph` and `impact-graph_before` under `output/harbor/tasks/`, and
`qa-graph`, `qa-graph_before`, `qa-source` and `qa-none` under `output/harbor/qa_tasks/`. Every trial lands in `jobs/`,
where `harbor view jobs` shows the instruction, the agent's trajectory and the verifier's output.

Docker must be running. Both evaluations use a Claude subscription: create a token with `claude setup-token` and put it
in `.env` as `CLAUDE_CODE_OAUTH_TOKEN`. The Q&A verifier calls Claude Opus 5.5 inside the container with the same token.
Check a scorer with the oracle agent, which writes the expected answer (`harbor run -p <dataset> -a oracle`, scores 1),
and with `-a nop` (scores 0). If trials stop at the subscription's usage limit, rerun only those after it resets:
`harbor jobs resume -p jobs/<job> -f ApiRateLimitError`, with the variables from `.env` exported.

Agent cost of one full run, at API prices: impact $4.63 (108 trials) and Q&A $4.51 (120 trials). The Q&A verifier's
Claude Opus 5.5 calls are not counted; the earlier SDK version of this evaluation spent $2.46 on grading. The first Q&A
run reached the subscription's 5-hour limit.

## What earlier rounds showed

- Using the files of a merged pull request as the answer is unreliable. Pull requests include optional edits and miss
  necessary ones. In killbill#1894 the compiler needed 4 files where the pull request changed 16.
- Agents given the graph as JSON files almost never opened them. Notes computed by code and placed in the prompt are
  the form to use for impact tasks.
- 2026-12-16, one attempt per arm on the 5 setting tasks: F1 0.94 without the graph and 0.98 with it.
