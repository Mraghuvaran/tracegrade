"""Variance decomposition: how much of your spread is signal and how much is noise.

A pass rate mixes two very different things: real differences between tasks
and luck across repeated trials. A one-way random-effects decomposition
(generalizability theory, task x trial design) separates them:

- **between-task variance** - how much task difficulty genuinely varies
- **within-task variance** - trial-to-trial noise on the same task
- **ICC** - the reliability of a *single* trial, i.e. the ceiling on how well a
  one-run leaderboard can rank agents

An ICC near 1 means one trial is almost as informative as many; an ICC near 0
means the leaderboard is mostly noise. The Spearman-Brown projection says how
many trials are needed to reach a target reliability::

    components = variance_components(run)
    components.icc            # e.g. 0.35
    components.trials_for(0.8)  # e.g. 8 trials for 0.8 reliability
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .models import RunResult


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


@dataclass
class VarianceComponents:
    """One-facet decomposition of scores into task and trial components."""

    n_tasks: int
    n_observations: int
    trials_per_task: float
    mean: float
    total_variance: float
    between_task_variance: float
    within_task_variance: float
    icc: float

    @property
    def task_variance_share(self) -> float:
        return self.between_task_variance / self.total_variance if self.total_variance else 0.0

    def trials_for(self, target_reliability: float = 0.8) -> int | None:
        """Trials needed to reach ``target_reliability`` (Spearman-Brown).

        ``None`` when single-trial reliability is zero: no number of trials
        fixes it without changing the tasks.
        """
        if not 0.0 < target_reliability < 1.0:
            raise ValueError("target_reliability must be in (0, 1)")
        if self.icc <= 0.0:
            return None
        if self.icc >= target_reliability:
            return 1
        needed = (target_reliability * (1 - self.icc)) / (self.icc * (1 - target_reliability))
        return max(1, math.ceil(needed))

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_tasks": self.n_tasks,
            "n_observations": self.n_observations,
            "trials_per_task": self.trials_per_task,
            "mean": self.mean,
            "total_variance": self.total_variance,
            "between_task_variance": self.between_task_variance,
            "within_task_variance": self.within_task_variance,
            "task_variance_share": self.task_variance_share,
            "icc": self.icc,
            "trials_for_0.8": self.trials_for(0.8),
            "trials_for_0.9": self.trials_for(0.9),
        }


def variance_components(run: RunResult, *, metric: str = "score") -> VarianceComponents:
    """Decompose a run's per-trial values into task and trial variance.

    ``metric`` is ``"score"`` (mean grader score) or ``"pass"`` (1/0).
    Needs at least two tasks and at least one task with multiple trials.
    """
    if metric not in {"score", "pass"}:
        raise ValueError("metric must be 'score' or 'pass'")

    groups: dict[str, list[float]] = {}
    for result in run.results:
        value = result.score if metric == "score" else (1.0 if result.passed else 0.0)
        groups.setdefault(result.task_id, []).append(float(value))

    k = len(groups)
    n = sum(len(values) for values in groups.values())
    if k < 2:
        raise ValueError("variance decomposition needs at least two tasks")
    if n - k < 1:
        raise ValueError("variance decomposition needs at least one task with multiple trials")

    grand = _mean([value for values in groups.values() for value in values])
    ss_between = sum(len(values) * (_mean(values) - grand) ** 2 for values in groups.values())
    ss_within = sum(
        sum((value - _mean(values)) ** 2 for value in values) for values in groups.values()
    )
    df_between = k - 1
    df_within = n - k
    ms_between = ss_between / df_between
    ms_within = ss_within / df_within if df_within else 0.0
    n0 = (n - sum(len(values) ** 2 for values in groups.values()) / n) / df_between

    between = max(0.0, (ms_between - ms_within) / n0) if n0 else 0.0
    within = ms_within
    total = between + within
    return VarianceComponents(
        n_tasks=k,
        n_observations=n,
        trials_per_task=n / k,
        mean=grand,
        total_variance=total,
        between_task_variance=between,
        within_task_variance=within,
        icc=between / total if total else 0.0,
    )
