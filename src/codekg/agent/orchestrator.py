from codekg.agent.runner import AgentRun, TaskRunner
from codekg.agent.tasks.conventions import (
    build_conventions_prompt,
    build_revision_prompt,
)
from codekg.agent.tasks.cross_plane import build_cross_plane_prompt
from codekg.agent.tasks.subsystems import build_subsystems_prompt
from codekg.conventions.apply import apply_conventions
from codekg.conventions.coverage import coverage_report
from codekg.conventions.spec import ConventionOutcome, ProjectConventions
from codekg.graph.merger import merge_deltas
from codekg.ingest.workspace import Workspace
from codekg.models.delta import GraphDelta
from codekg.models.schema import KnowledgeGraph


async def enrich_graph(skeleton: KnowledgeGraph, ws: Workspace, runner: TaskRunner) -> KnowledgeGraph:
    known_planes = {n.id: n.plane for n in skeleton.nodes}

    def apply(spec: ProjectConventions) -> tuple[KnowledgeGraph, list[ConventionOutcome]]:
        delta, outcomes = apply_conventions(spec, ws, known_planes)
        return merge_deltas(repos=skeleton.repos, deltas=[delta], base_graph=skeleton), outcomes

    before = coverage_report(skeleton, ProjectConventions(), [])
    first = await runner("conventions", ws.root, build_conventions_prompt(skeleton, before), ProjectConventions)
    draft, draft_outcomes = apply(first.output)
    applied = coverage_report(draft, first.output, draft_outcomes)
    revision_prompt = build_revision_prompt(skeleton, before, first.output, applied)
    revised = await runner("conventions_revision", ws.root, revision_prompt, ProjectConventions)
    kg, outcomes = apply(revised.output)
    final = coverage_report(kg, revised.output, outcomes)

    runs: dict[str, AgentRun[ProjectConventions] | AgentRun[GraphDelta]] = {
        "conventions": first,
        "conventions_revision": revised,
    }
    for name, build_prompt in (("subsystems", build_subsystems_prompt), ("cross_plane", build_cross_plane_prompt)):
        run = await runner(name, ws.root, build_prompt(kg), GraphDelta)
        kg = merge_deltas(repos=kg.repos, deltas=[run.output], base_graph=kg)
        runs[name] = run
    kg.run_metrics["conventions"] = [outcome.model_dump() for outcome in outcomes]
    findings = {f.relation: f for f in revised.output.relations}
    kg.run_metrics["relation_coverage"] = [
        r.model_dump()
        | (
            {"how_written": findings[r.relation].how_written, "remaining_gaps": findings[r.relation].remaining_gaps}
            if r.relation in findings
            else {}
        )
        for r in final.relations
    ]
    kg.run_metrics["gap_probes"] = {
        stage: {p.name: p.count for p in report.probes}
        for stage, report in (("rules", before), ("first_answer", applied), ("revised_answer", final))
    }
    kg.run_metrics["agent_tasks"] = {name: {"cost_usd": run.cost_usd, "usage": run.usage} for name, run in runs.items()}
    kg.run_metrics["llm_cost_usd"] = round(sum(run.cost_usd for run in runs.values()), 6)
    return kg
