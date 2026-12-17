# Evaluation

The question under test: when one setting is deleted, does the graph help an agent find everything that still uses or
sets it, across the three repositories?

## Tasks

`eval/impact_tasks.json` holds five settings. They were drawn with a fixed random seed from the 36 `@Config`
properties that are defined in Java, referenced from another repository and used in 3 to 12 other files. The answer for
each is every non-test file that calls the getter or names the property, its `KB_` form or the environment variable
mapped to it. Each answer was curated by me together with an agent against the pinned commits. Comments do not count.

## Arms

Both arms get the same image, the same source and the same diff. `graph` also gets the output of `codekg impact` for
the edited file, built from `output/graph.json`.

## Run

```sh
uv run codekg run
uv run codekg tasks
uv run codekg harbor
uv run --group eval harbor run -c output/harbor/job.yaml --env-file .env
uv run --group eval harbor view output/harbor/jobs
```

`codekg tasks` redraws the tasks from the pinned commits. It must leave `eval/impact_tasks.json` unchanged.

Docker must be running. The job uses a Claude subscription: create a token with `claude setup-token` and put it in
`.env` as `CLAUDE_CODE_OAUTH_TOKEN`. Tasks, image and scoring are fixed, but the model's answers vary between runs, so
compare means over `codekg harbor --samples 3` or more.

The reward is the F1 of the files named. `other_repo_recall` covers only files outside the edited repository. The
agent can reach only `api.anthropic.com`, has no shell or web tools, and the answer file is uploaded after it finishes.
Check the scorer for free with `harbor run -p output/harbor/tasks/graph -a oracle` (must score 1) and `-a nop` (0).

## Result, 2026-12-16

One attempt per task and arm. A second run gave the same scores.

| Arm | F1 | Files found | Other-repository file found | Cost |
|---|---|---|---|---|
| source | 0.94 | 17/18 | 4/5 | $0.09 |
| source + graph notes | 0.98 | 18/18 | 5/5 | $0.25 |

The whole difference is one file in one task, so this does not show that the graph helps. In all five tasks the
other-repository file is the same script, `setenv2.sh`.

## What earlier rounds showed

- Using the files of a merged pull request as the answer is unreliable. Pull requests include optional edits and miss
  necessary ones. In killbill#1894 the compiler needed 4 files where the pull request changed 16.
- Agents given the graph as JSON files almost never opened them. Notes computed by code and placed in the prompt are
  the form to use.
- For changes inside Java code, searching the source was enough and the graph added nothing measurable.
