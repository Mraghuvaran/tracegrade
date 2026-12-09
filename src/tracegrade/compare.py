"""Compare two runs and surface regressions.

This is the CI gate: ``tracegrade compare baseline.json candidate.json
--fail-on-regression`` exits non-zero when any task got worse, so an agent
change that trades one capability for another cannot merge silently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import stats
from .inference import EquivalenceResult, sign_flip_test, tost_equivalence
from .models import RunResult

REGRESSED = "regressed"
IMPROVED = "improved"
UNCHANGED = "unchanged"
ADDED = "added"
REMOVED = "removed"


@dataclass
class TaskDelta:
    """Per-task difference between a baseline and a candidate run."""

    task_id: str
    status: str
    baseline_trials: int = 0
    candidate_trials: int = 0
    baseline_pass_rate: float | None = None
    candidate_pass_rate: float | None = None
    baseline_score: float | None = None
    candidate_score: float | None = None

    @property
    def pass_delta(self) -> float | None:
        if self.baseline_pass_rate is None or self.candidate_pass_rate is None:
            return None
        return self.candidate_pass_rate - self.baseline_pass_rate

    @property
    def score_delta(self) -> float | None:
        if self.baseline_score is None or self.candidate_score is None:
            return None
        return self.candidate_score - self.baseline_score

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "status": self.status,
            "baseline_trials": self.baseline_trials,
            "candidate_trials": self.candidate_trials,
            "baseline_pass_rate": self.baseline_pass_rate,
            "candidate_pass_rate": self.candidate_pass_rate,
            "pass_delta": self.pass_delta,
            "baseline_score": self.baseline_score,
            "candidate_score": self.candidate_score,
            "score_delta": self.score_delta,
        }


@dataclass
class Comparison:
    """The result of diffing two runs."""

    baseline_run_id: str
    candidate_run_id: str
    threshold: float = 0.0
    deltas: list[TaskDelta] = field(default_factory=list)
    baseline_pass_rate: float = 0.0
    candidate_pass_rate: float = 0.0
    baseline_mean_score: float = 0.0
    candidate_mean_score: float = 0.0
    baseline_error_rate: float = 0.0
    candidate_error_rate: float = 0.0
    baseline_latency_p95: float = 0.0
    candidate_latency_p95: float = 0.0
    baseline_total_tokens: int = 0
    candidate_total_tokens: int = 0
    paired_tasks: int = 0
    score_delta_ci: tuple[float, float] | None = None
    p_value: float = 1.0
    significant: bool = False
    mde: float = 0.0
    sign_flip_p: float | None = None
    equivalence: EquivalenceResult | None = None
    pass_rate_delta_ci: tuple[float, float] | None = None
    pass_rate_p_value: float = 1.0
    pass_rate_significant: bool = False
    pass_rate_mde: float = 0.0
    pass_rate_sign_flip_p: float | None = None
    pass_rate_equivalence: EquivalenceResult | None = None

    def by_status(self, status: str) -> list[TaskDelta]:
        return [delta for delta in self.deltas if delta.status == status]

    @property
    def regressions(self) -> list[TaskDelta]:
        return self.by_status(REGRESSED)

    @property
    def improvements(self) -> list[TaskDelta]:
        return self.by_status(IMPROVED)

    @property
    def added(self) -> list[TaskDelta]:
        return self.by_status(ADDED)

    @property
    def removed(self) -> list[TaskDelta]:
        return self.by_status(REMOVED)

    @property
    def unchanged(self) -> list[TaskDelta]:
        return self.by_status(UNCHANGED)

    @property
    def pass_rate_delta(self) -> float:
        return self.candidate_pass_rate - self.baseline_pass_rate

    @property
    def mean_score_delta(self) -> float:
        return self.candidate_mean_score - self.baseline_mean_score

    def to_dict(self) -> dict[str, Any]:
        return {
            "baseline_run_id": self.baseline_run_id,
            "candidate_run_id": self.candidate_run_id,
            "threshold": self.threshold,
            "summary": {
                "baseline_pass_rate": self.baseline_pass_rate,
                "candidate_pass_rate": self.candidate_pass_rate,
                "pass_rate_delta": self.pass_rate_delta,
                "baseline_mean_score": self.baseline_mean_score,
                "candidate_mean_score": self.candidate_mean_score,
                "mean_score_delta": self.mean_score_delta,
                "regressions": len(self.regressions),
                "improvements": len(self.improvements),
                "added": len(self.added),
                "removed": len(self.removed),
                "unchanged": len(self.unchanged),
                "baseline_error_rate": self.baseline_error_rate,
                "candidate_error_rate": self.candidate_error_rate,
                "baseline_latency_p95_s": self.baseline_latency_p95,
                "candidate_latency_p95_s": self.candidate_latency_p95,
                "baseline_total_tokens": self.baseline_total_tokens,
                "candidate_total_tokens": self.candidate_total_tokens,
                "paired_tasks": self.paired_tasks,
                "score_delta_ci": list(self.score_delta_ci) if self.score_delta_ci else None,
                "p_value": self.p_value,
                "significant": self.significant,
                "mde": self.mde,
                "sign_flip_p": self.sign_flip_p,
                "equivalence": self.equivalence.to_dict() if self.equivalence else None,
                "pass_rate_delta_ci": (
                    list(self.pass_rate_delta_ci) if self.pass_rate_delta_ci else None
                ),
                "pass_rate_p_value": self.pass_rate_p_value,
                "pass_rate_significant": self.pass_rate_significant,
                "pass_rate_mde": self.pass_rate_mde,
                "pass_rate_sign_flip_p": self.pass_rate_sign_flip_p,
                "pass_rate_equivalence": (
                    self.pass_rate_equivalence.to_dict() if self.pass_rate_equivalence else None
                ),
            },
            "tasks": [delta.to_dict() for delta in self.deltas],
        }


def compare_runs(
    baseline: RunResult,
    candidate: RunResult,
    threshold: float = 0.0,
    equivalence_margin: float = 0.05,
) -> Comparison:
    """Diff two runs task-by-task.

    A task regresses when its pass rate or mean score drops by more than
    ``threshold``. The default (0) flags any drop; use e.g. 0.05 for noisy
    suites with few trials.

    ``equivalence_margin`` is the largest score change you would still call
    "no meaningful change". The comparison runs TOST against it, so a null
    result can be reported as *equivalent* rather than merely inconclusive.
    """
    if threshold < 0:
        raise ValueError("threshold must be >= 0")
    baseline_tasks = baseline.task_aggregates()
    candidate_tasks = candidate.task_aggregates()
    order = list(dict.fromkeys([*baseline_tasks.keys(), *candidate_tasks.keys()]))
    epsilon = 1e-9
    deltas: list[TaskDelta] = []

    for task_id in order:
        base = baseline_tasks.get(task_id)
        cand = candidate_tasks.get(task_id)
        if base is None:
            deltas.append(
                TaskDelta(
                    task_id=task_id,
                    status=ADDED,
                    candidate_trials=cand.trials,
                    candidate_pass_rate=cand.pass_rate,
                    candidate_score=cand.mean_score,
                )
            )
            continue
        if cand is None:
            deltas.append(
                TaskDelta(
                    task_id=task_id,
                    status=REMOVED,
                    baseline_trials=base.trials,
                    baseline_pass_rate=base.pass_rate,
                    baseline_score=base.mean_score,
                )
            )
            continue

        pass_delta = cand.pass_rate - base.pass_rate
        score_delta = cand.mean_score - base.mean_score
        if pass_delta < -threshold - epsilon or score_delta < -threshold - epsilon:
            status = REGRESSED
        elif pass_delta > threshold + epsilon or score_delta > threshold + epsilon:
            status = IMPROVED
        else:
            status = UNCHANGED
        deltas.append(
            TaskDelta(
                task_id=task_id,
                status=status,
                baseline_trials=base.trials,
                candidate_trials=cand.trials,
                baseline_pass_rate=base.pass_rate,
                candidate_pass_rate=cand.pass_rate,
                baseline_score=base.mean_score,
                candidate_score=cand.mean_score,
            )
        )

    paired = [
        candidate_tasks[task_id].mean_score - baseline_tasks[task_id].mean_score
        for task_id in order
        if task_id in baseline_tasks and task_id in candidate_tasks
    ]
    paired_pass_rate = [
        candidate_tasks[task_id].pass_rate - baseline_tasks[task_id].pass_rate
        for task_id in order
        if task_id in baseline_tasks and task_id in candidate_tasks
    ]
    score_delta_ci = stats.bootstrap_ci(paired) if paired else None
    p_value = stats.bootstrap_p_value(paired) if paired else 1.0
    flip_p = sign_flip_test(paired) if len(paired) > 1 else None
    equivalence = (
        tost_equivalence(deltas=paired, margin=equivalence_margin) if len(paired) > 1 else None
    )
    pass_rate_delta_ci = stats.bootstrap_ci(paired_pass_rate) if paired_pass_rate else None
    pass_rate_p_value = stats.bootstrap_p_value(paired_pass_rate) if paired_pass_rate else 1.0
    pass_rate_flip_p = sign_flip_test(paired_pass_rate) if len(paired_pass_rate) > 1 else None
    pass_rate_equivalence = (
        tost_equivalence(deltas=paired_pass_rate, margin=equivalence_margin)
        if len(paired_pass_rate) > 1
        else None
    )

    return Comparison(
        baseline_run_id=baseline.run_id,
        candidate_run_id=candidate.run_id,
        threshold=threshold,
        deltas=deltas,
        baseline_pass_rate=baseline.pass_rate,
        candidate_pass_rate=candidate.pass_rate,
        baseline_mean_score=baseline.mean_score,
        candidate_mean_score=candidate.mean_score,
        baseline_error_rate=baseline.error_rate,
        candidate_error_rate=candidate.error_rate,
        baseline_latency_p95=baseline.latency_p95,
        candidate_latency_p95=candidate.latency_p95,
        baseline_total_tokens=baseline.total_tokens,
        candidate_total_tokens=candidate.total_tokens,
        paired_tasks=len(paired),
        score_delta_ci=score_delta_ci,
        p_value=p_value,
        significant=p_value < 0.05 and len(paired) > 1,
        mde=stats.minimum_detectable_effect(paired) if paired else 0.0,
        sign_flip_p=flip_p,
        equivalence=equivalence,
        pass_rate_delta_ci=pass_rate_delta_ci,
        pass_rate_p_value=pass_rate_p_value,
        pass_rate_significant=pass_rate_p_value < 0.05 and len(paired_pass_rate) > 1,
        pass_rate_mde=(
            stats.minimum_detectable_effect(paired_pass_rate) if paired_pass_rate else 0.0
        ),
        pass_rate_sign_flip_p=pass_rate_flip_p,
        pass_rate_equivalence=pass_rate_equivalence,
    )
