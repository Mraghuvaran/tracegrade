"""Graders that combine other graders."""

from __future__ import annotations

from ..models import GradeResult, Task, Trajectory
from .base import Grader, as_grader


class WeightedGrader:
    """Weighted average of several graders.

    ``passed`` is either "every part passed" or, when ``threshold`` is set,
    "the weighted score reached the threshold".
    """

    name = "weighted"

    def __init__(
        self,
        graders: list[tuple[object, float]] | None = None,
        threshold: float | None = None,
        name: str | None = None,
    ):
        parts = list(graders or [])
        if not parts:
            raise ValueError("WeightedGrader needs at least one (grader, weight) pair")
        self.parts: list[tuple[Grader, float]] = [
            (as_grader(grader), float(weight)) for grader, weight in parts
        ]
        if sum(weight for _, weight in self.parts) <= 0:
            raise ValueError("grader weights must sum to a positive number")
        self.threshold = threshold
        self.name = name or "weighted"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        results = [(grader, weight, grader.grade(task, trajectory)) for grader, weight in self.parts]
        total_weight = sum(weight for _, weight, _ in results)
        score = sum(weight * result.score for _, weight, result in results) / total_weight
        if self.threshold is not None:
            passed = score >= self.threshold
        else:
            passed = all(result.passed for _, _, result in results)
        rationale = "; ".join(
            f"{result.grader}={result.score:.2f}" for _, _, result in results
        )
        return GradeResult(
            self.name,
            score,
            passed,
            rationale,
            {
                "threshold": self.threshold,
                "parts": [
                    {"grader": result.grader, "weight": weight, "score": result.score, "passed": result.passed}
                    for _, weight, result in results
                ],
            },
        )


class AllOfGrader(WeightedGrader):
    """Every child grader must pass; score is the mean."""

    name = "all_of"

    def __init__(self, *graders: object, name: str | None = None):
        super().__init__([(grader, 1.0) for grader in graders], name=name or "all_of")
        self.name = name or "all_of"


class AnyOfGrader(WeightedGrader):
    """At least one child grader must pass; score is the best child score."""

    name = "any_of"

    def __init__(self, *graders: object, name: str | None = None):
        super().__init__([(grader, 1.0) for grader in graders], name=name or "any_of")
        self.name = name or "any_of"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        children = [grader.grade(task, trajectory) for grader, _ in self.parts]
        best = max(children, key=lambda result: result.score)
        passed = any(child.passed for child in children)
        return GradeResult(
            self.name,
            best.score,
            passed,
            "; ".join(f"{c.grader}={c.score:.2f}" for c in children),
            {
                "parts": [
                    {"grader": c.grader, "score": c.score, "passed": c.passed}
                    for c in children
                ]
            },
        )
