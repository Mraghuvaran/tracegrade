"""Task slicing: per-slice metrics so a pooled average cannot hide a failure.

A suite average says nothing about *where* an agent fails. If accuracy holds at
92% overall but sits at 40% on multi-hop questions, the aggregate is lying by
omission. Slicing groups tasks by a metadata tag - ``split``, ``difficulty``,
``domain``, ``language`` - and reports each slice with its own interval:

    from tracegrade import slice_run, stratified_summary

    by_split = slice_run(run, "split")          # {"train": SliceMetrics(...), ...}
    summary = stratified_summary(run, "split")  # stratified CI over all slices

Per-trial metadata is recorded with every attempt from 0.9.0 onward. For older
artifacts, pass ``tasks=`` so the metadata can be recovered from the suite.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from . import stats
from .inference import stratified_bootstrap_ci
from .models import RunResult, Task, TaskResult

UNTAGGED = "(untagged)"


def _metadata_for(result: TaskResult, task_meta: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if result.metadata:
        return result.metadata
    return task_meta.get(result.task_id, {})


def _task_metadata(tasks: Sequence[Task] | None) -> dict[str, dict[str, Any]]:
    return {task.id: dict(task.metadata) for task in tasks or []}


def metadata_keys(run: RunResult, tasks: Sequence[Task] | None = None) -> list[str]:
    """Metadata keys usable for slicing, in stable alphabetical order."""
    task_meta = _task_metadata(tasks)
    keys: set[str] = set()
    for result in run.results:
        keys.update(_metadata_for(result, task_meta).keys())
    return sorted(keys)


@dataclass
class SliceMetrics:
    """Metrics for one slice of a run."""

    name: str
    tasks: int
    trials: int
    passes: int
    pass_rate: float
    mean_score: float
    score_std: float
    pass_rate_ci: tuple[float, float]
    mean_score_ci: tuple[float, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "tasks": self.tasks,
            "trials": self.trials,
            "passes": self.passes,
            "pass_rate": self.pass_rate,
            "mean_score": self.mean_score,
            "score_std": self.score_std,
            "pass_rate_ci": list(self.pass_rate_ci),
            "mean_score_ci": list(self.mean_score_ci),
        }


def _summarize(name: str, results: list[TaskResult]) -> SliceMetrics:
    scores = [result.score for result in results]
    passes = [1.0 if result.passed else 0.0 for result in results]
    return SliceMetrics(
        name=name,
        tasks=len({result.task_id for result in results}),
        trials=len(results),
        passes=sum(1 for result in results if result.passed),
        pass_rate=stats.mean(passes),
        mean_score=stats.mean(scores),
        score_std=stats.stdev(scores),
        pass_rate_ci=stats.bootstrap_ci(passes),
        mean_score_ci=stats.bootstrap_ci(scores),
    )


def _label(result: TaskResult, key: str, task_meta: dict[str, dict[str, Any]]) -> str:
    value = _metadata_for(result, task_meta).get(key)
    return UNTAGGED if value in (None, "") else str(value)


def slice_run(
    run: RunResult,
    key: str,
    *,
    tasks: Sequence[Task] | None = None,
) -> dict[str, SliceMetrics]:
    """Group trials by metadata ``key`` and summarize each slice.

    Trials without the tag land in ``(untagged)`` rather than being dropped,
    so a partially tagged suite is visible instead of silently smaller.
    """
    if not key:
        raise ValueError("slice key must not be empty")
    task_meta = _task_metadata(tasks)
    groups: dict[str, list[TaskResult]] = {}
    for result in run.results:
        groups.setdefault(_label(result, key, task_meta), []).append(result)
    return {name: _summarize(name, groups[name]) for name in sorted(groups)}


def stratified_summary(
    run: RunResult,
    key: str,
    *,
    tasks: Sequence[Task] | None = None,
    n_resamples: int = 2_000,
    seed: int = 0,
) -> dict[str, Any]:
    """Pooled estimate plus a within-slice bootstrap interval.

    The pooled point estimate weights slices by their actual size; the interval
    is computed by resampling inside each slice, so a large easy slice cannot
    flatten the uncertainty coming from a small hard one.
    """
    task_meta = _task_metadata(tasks)
    strata: dict[str, list[float]] = {}
    results_by_slice: dict[str, list[TaskResult]] = {}
    for result in run.results:
        label = _label(result, key, task_meta)
        strata.setdefault(label, []).append(result.score)
        results_by_slice.setdefault(label, []).append(result)
    if not strata:
        raise ValueError(f"no trials to slice by {key!r}")
    bootstrap = stratified_bootstrap_ci(strata, n_resamples=n_resamples, seed=seed)
    return {
        "key": key,
        "pooled_mean": bootstrap["estimate"],
        "ci": list(bootstrap["ci"]),
        "slices": {
            name: _summarize(name, results_by_slice[name]).to_dict() for name in sorted(strata)
        },
        "n_resamples": n_resamples,
    }


def worst_slice(report: dict[str, SliceMetrics]) -> SliceMetrics | None:
    """The slice with the lowest pass rate, breaking ties on score."""
    if not report:
        return None
    return min(report.values(), key=lambda item: (item.pass_rate, item.mean_score))
