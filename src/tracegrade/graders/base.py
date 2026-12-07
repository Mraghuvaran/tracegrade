"""Grader protocol and helpers."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Protocol, runtime_checkable

from ..models import GradeResult, Task, Trajectory


@runtime_checkable
class Grader(Protocol):
    """Anything with a ``name`` and a ``grade`` method can grade a trajectory."""

    name: str

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult: ...


def clamp01(value: float) -> float:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(value):
        return 0.0
    return max(0.0, min(1.0, value))


def clip(text: object, limit: int = 280) -> str:
    """Shorten long text for rationales and reports."""
    text = str(text).replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


class FunctionGrader:
    """Wrap a plain function as a grader.

    The function receives ``(task, trajectory)`` and may return a
    :class:`GradeResult`, a bool, a float in ``[0, 1]``, or a dict with
    ``score`` / ``passed`` / ``rationale`` keys.
    """

    def __init__(self, fn: Callable[[Task, Trajectory], object], name: str | None = None):
        if not callable(fn):
            raise TypeError("FunctionGrader expects a callable")
        self.fn = fn
        self.name = name or getattr(fn, "__name__", "function")

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        raw = self.fn(task, trajectory)
        if isinstance(raw, GradeResult):
            if not raw.grader:
                raw.grader = self.name
            return raw
        if isinstance(raw, bool):
            return GradeResult(self.name, 1.0 if raw else 0.0, raw)
        if isinstance(raw, (int, float)):
            score = clamp01(raw)
            return GradeResult(self.name, score, score >= 1.0)
        if isinstance(raw, dict):
            score = clamp01(raw.get("score", 0.0))
            passed = bool(raw.get("passed", score >= 1.0))
            return GradeResult(
                self.name,
                score,
                passed,
                str(raw.get("rationale", "")),
                dict(raw.get("details") or {}),
            )
        raise TypeError(
            f"grader function {self.name!r} returned unsupported type "
            f"{type(raw).__name__}; expected GradeResult, bool, float or dict"
        )


def as_grader(obj: object) -> Grader:
    """Coerce a callable or grader-like object into a Grader."""
    if isinstance(obj, FunctionGrader):
        return obj
    if hasattr(obj, "grade"):
        return obj  # type: ignore[return-value]
    if callable(obj):
        return FunctionGrader(obj)
    raise TypeError(f"cannot use {type(obj).__name__} as a grader")
