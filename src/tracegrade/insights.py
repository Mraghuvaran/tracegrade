"""Run insights: the analytics a decision-maker needs from one artifact.

A pass rate alone cannot tell you whether to ship. This module composes the
pieces Tracegrade already computes into one payload:

- **reliability** - variance decomposition, ICC and trials needed for a target
  reliability, so you know how much of the number is noise
- **cluster** - task-cluster bootstrap intervals, the honest generalization
  band when repeated trials are correlated
- **cost** - spend and cost per passed trial when a model price is known
- **latency** - p50/p90/p95/max and the slowest task
- **errors** - agent errors vs grader failures, ranked by frequency
- **tasks** - per-task pass rate, mean score and a 95% CI band for the chart

``run_insights(run)`` returns a JSON-ready dict; the viewer serves it at
``/api/runs/<id>/insights``.
"""

from __future__ import annotations

from typing import Any

from .diagnostics import diagnose_run
from .models import RunResult
from .pricing import run_cost
from .slices import metadata_keys
from .stats import bootstrap_ci, cluster_bootstrap_ci, mean, percentile
from .variance import variance_components


def _reliability(run: RunResult) -> dict[str, Any] | None:
    """Variance decomposition, or a reason it cannot be computed."""
    try:
        components = variance_components(run, metric="pass")
    except ValueError as exc:
        return {"available": False, "reason": str(exc)}
    return {
        "available": True,
        "icc": components.icc,
        "between_task_variance": components.between_task_variance,
        "within_task_variance": components.within_task_variance,
        "task_variance_share": components.task_variance_share,
        "trials_for_0_8": components.trials_for(0.8),
        "trials_for_0_9": components.trials_for(0.9),
        "observations": components.n_observations,
        "tasks": components.n_tasks,
    }


def _cluster(run: RunResult) -> dict[str, Any]:
    """Task-cluster intervals: resample whole tasks, not individual trials."""
    pass_clusters: dict[str, list[float]] = {}
    score_clusters: dict[str, list[float]] = {}
    for result in run.results:
        pass_clusters.setdefault(result.task_id, []).append(1.0 if result.passed else 0.0)
        score_clusters.setdefault(result.task_id, []).append(float(result.score))
    if len(pass_clusters) < 2:
        return {
            "available": False,
            "reason": "cluster bootstrap needs at least two tasks",
        }
    return {
        "available": True,
        "tasks": len(pass_clusters),
        "pass_rate_ci": list(cluster_bootstrap_ci(pass_clusters)),
        "mean_score_ci": list(cluster_bootstrap_ci(score_clusters)),
    }


def _cost(run: RunResult) -> dict[str, Any] | None:
    model = str(run.metadata.get("model") or "").strip()
    if not model:
        return None
    try:
        report = run_cost(run, model)
    except ValueError as exc:
        return {"available": False, "reason": str(exc), "model": model}
    payload = report.to_dict()
    payload["available"] = True
    return payload


def _latency(run: RunResult) -> dict[str, Any]:
    latencies = [float(result.latency_s) for result in run.results]
    if not latencies:
        return {"available": False}
    slowest = max(run.results, key=lambda result: result.latency_s)
    return {
        "available": True,
        "p50": percentile(latencies, 50),
        "p90": percentile(latencies, 90),
        "p95": percentile(latencies, 95),
        "max": max(latencies),
        "mean": mean(latencies),
        "slowest_task": slowest.task_id,
    }


def _errors(run: RunResult) -> dict[str, Any]:
    agent_errors = [result for result in run.results if result.error]
    grader_failures: dict[str, int] = {}
    failing_trials = 0
    for result in run.results:
        if result.error:
            continue
        failed = [grade for grade in result.grades if not grade.passed]
        if failed:
            failing_trials += 1
        for grade in failed:
            grader_failures[grade.grader] = grader_failures.get(grade.grader, 0) + 1
    ranked = sorted(grader_failures.items(), key=lambda item: item[1], reverse=True)
    return {
        "agent_errors": len(agent_errors),
        "error_rate": len(agent_errors) / len(run.results) if run.results else 0.0,
        "failing_trials": failing_trials,
        "failing_trial_rate": failing_trials / len(run.results) if run.results else 0.0,
        "top_grader_failures": [
            {"grader": grader, "count": count} for grader, count in ranked[:6]
        ],
    }


def _tasks(run: RunResult) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    aggregates = run.task_aggregates()
    for task_id, aggregate in aggregates.items():
        low, high = bootstrap_ci(aggregate.scores, n_resamples=600) if aggregate.scores else (0.0, 0.0)
        by_trial = [r for r in run.results if r.task_id == task_id]
        payload.append(
            {
                "task_id": task_id,
                "trials": aggregate.trials,
                "passes": aggregate.passes,
                "pass_rate": aggregate.pass_rate,
                "mean_score": aggregate.mean_score,
                "std_score": aggregate.std_score,
                "score_ci": [low, high],
                "errors": aggregate.errors,
                "mean_latency_s": mean([r.latency_s for r in by_trial]),
            }
        )
    payload.sort(key=lambda item: (item["pass_rate"], item["mean_score"]))
    return payload


def run_insights(run: RunResult) -> dict[str, Any]:
    """Compose reliability, cost, latency, error and per-task analytics."""
    diagnostics = diagnose_run(run) if run.results else None
    return {
        "run_id": run.run_id,
        "suite_name": run.suite_name,
        "agent": run.agent,
        "summary": run.summary(),
        "reliability": _reliability(run),
        "cluster": _cluster(run),
        "cost": _cost(run),
        "latency": _latency(run),
        "errors": _errors(run),
        "tasks": _tasks(run),
        "slice_keys": metadata_keys(run),
        "tool_hygiene": (
            {
                "calls": diagnostics.tool_calls,
                "errors": diagnostics.tool_errors,
                "repeated": diagnostics.repeated_calls,
                "mean_steps": diagnostics.mean_steps,
                "step_spread": diagnostics.step_spread,
                "consistency": diagnostics.consistency,
                "mde": diagnostics.mde,
                "tokens_per_passed_trial": diagnostics.tokens_per_passed_trial,
            }
            if diagnostics
            else None
        ),
    }
