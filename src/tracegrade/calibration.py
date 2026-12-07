"""Judge calibration: measure whether a judge agrees with human labels.

An LLM judge is a measurement instrument, and an uncalibrated instrument is
worse than no instrument: it produces confident numbers with unknown error.
This module compares a grader's scores against human labels and reports the
statistics that actually matter for trust:

- raw agreement and Cohen's kappa (chance-corrected agreement)
- mean absolute error and Spearman rank correlation of scores
- the pass/fail confusion matrix, so you can see *which way* it is wrong
- the individual disagreements, so you can read the cases it fails

Example::

    examples = [
        CalibrationExample(task, trajectory, human_score=1.0),
        CalibrationExample(task2, trajectory2, human_score=0.0),
    ]
    report = calibrate_judge(my_judge, examples)
    report.kappa, report.agreement, report.mae
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from .graders.base import Grader
from .models import Task, Trajectory


@dataclass
class CalibrationExample:
    """One labeled item: what the judge will see and what a human decided."""

    task: Task
    trajectory: Trajectory
    human_score: float
    notes: str = ""

    def __post_init__(self) -> None:
        if not 0.0 <= self.human_score <= 1.0:
            raise ValueError(f"human_score must be in [0, 1], got {self.human_score}")

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> CalibrationExample:
        if "task" not in payload or "trajectory" not in payload:
            raise ValueError("calibration example needs 'task' and 'trajectory'")
        if "human_score" not in payload:
            raise ValueError("calibration example needs 'human_score'")
        return cls(
            task=Task.from_dict(payload["task"]),
            trajectory=Trajectory.from_dict(payload["trajectory"]),
            human_score=float(payload["human_score"]),
            notes=str(payload.get("notes", "")),
        )


def cohen_kappa(a: Sequence[int], b: Sequence[int]) -> float:
    """Chance-corrected agreement between two binary label sequences."""
    if len(a) != len(b):
        raise ValueError("label sequences must have the same length")
    n = len(a)
    if n == 0:
        raise ValueError("cannot compute kappa on zero labels")
    observed = sum(1 for x, y in zip(a, b, strict=True) if x == y) / n
    a_rate = sum(a) / n
    b_rate = sum(b) / n
    expected = a_rate * b_rate + (1 - a_rate) * (1 - b_rate)
    if expected == 1.0:
        return 1.0 if observed == 1.0 else 0.0
    return (observed - expected) / (1 - expected)


def _average_ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        average = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = average
        i = j + 1
    return ranks


def spearman(x: Sequence[float], y: Sequence[float]) -> float | None:
    """Spearman rank correlation; ``None`` when it is undefined."""
    if len(x) != len(y):
        raise ValueError("sequences must have the same length")
    if len(x) < 2:
        return None
    rx, ry = _average_ranks(x), _average_ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if vx == 0 or vy == 0:
        return None
    return cov / (vx**0.5 * vy**0.5)


def _interpret_kappa(kappa: float) -> str:
    """Landis & Koch convention."""
    if kappa < 0.0:
        return "worse than chance"
    if kappa < 0.21:
        return "slight"
    if kappa < 0.41:
        return "fair"
    if kappa < 0.61:
        return "moderate"
    if kappa < 0.81:
        return "substantial"
    return "almost perfect"


@dataclass
class CalibrationReport:
    """How well a judge reproduces human labels."""

    n: int
    agreement: float
    kappa: float
    mae: float
    spearman: float | None
    confusion: dict[str, int]
    human_pass_rate: float
    judge_pass_rate: float
    disagreements: list[dict[str, Any]] = field(default_factory=list)

    @property
    def interpretation(self) -> str:
        return _interpret_kappa(self.kappa)

    def is_reliable(self, *, min_kappa: float = 0.6, min_n: int = 20) -> bool:
        """Conservative bar for trusting a judge: enough labels, real agreement."""
        return self.n >= min_n and self.kappa >= min_kappa

    def to_dict(self) -> dict[str, Any]:
        return {
            "n": self.n,
            "agreement": self.agreement,
            "kappa": self.kappa,
            "kappa_interpretation": self.interpretation,
            "mae": self.mae,
            "spearman": self.spearman,
            "confusion": self.confusion,
            "human_pass_rate": self.human_pass_rate,
            "judge_pass_rate": self.judge_pass_rate,
            "disagreements": self.disagreements,
        }


def calibrate_judge(
    grader: Grader,
    examples: Sequence[CalibrationExample],
    *,
    pass_threshold: float = 0.5,
    max_disagreements: int = 20,
) -> CalibrationReport:
    """Grade every example and compare the judge against human labels."""
    if not examples:
        raise ValueError("calibrate_judge needs at least one labeled example")
    if not 0.0 <= pass_threshold <= 1.0:
        raise ValueError("pass_threshold must be in [0, 1]")

    human_scores: list[float] = []
    judge_scores: list[float] = []
    human_pass: list[int] = []
    judge_pass: list[int] = []
    disagreements: list[dict[str, Any]] = []

    for index, example in enumerate(examples):
        result = grader.grade(example.task, example.trajectory)
        judge_score = float(result.score)
        human_scores.append(example.human_score)
        judge_scores.append(judge_score)
        h_pass = int(example.human_score >= pass_threshold)
        j_pass = int(judge_score >= pass_threshold)
        human_pass.append(h_pass)
        judge_pass.append(j_pass)
        if h_pass != j_pass and len(disagreements) < max_disagreements:
            disagreements.append(
                {
                    "index": index,
                    "task_id": example.task.id,
                    "human_score": example.human_score,
                    "judge_score": judge_score,
                    "rationale": result.rationale,
                }
            )

    n = len(examples)
    pairs = list(zip(human_pass, judge_pass, strict=True))
    tp = sum(1 for h, j in pairs if h == 1 and j == 1)
    tn = sum(1 for h, j in pairs if h == 0 and j == 0)
    fp = sum(1 for h, j in pairs if h == 0 and j == 1)
    fn = sum(1 for h, j in pairs if h == 1 and j == 0)

    return CalibrationReport(
        n=n,
        agreement=(tp + tn) / n,
        kappa=cohen_kappa(human_pass, judge_pass),
        mae=sum(abs(h - j) for h, j in zip(human_scores, judge_scores, strict=True)) / n,
        spearman=spearman(human_scores, judge_scores),
        confusion={"tp": tp, "tn": tn, "fp": fp, "fn": fn},
        human_pass_rate=sum(human_pass) / n,
        judge_pass_rate=sum(judge_pass) / n,
        disagreements=disagreements,
    )
