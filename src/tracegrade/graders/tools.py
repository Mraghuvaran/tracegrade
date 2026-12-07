"""Graders that inspect tool use and step efficiency in a trajectory."""

from __future__ import annotations

from typing import Any

from ..models import GradeResult, Task, Trajectory
from .base import clip


def longest_common_subsequence(a: list[str], b: list[str]) -> int:
    """Length of the longest common subsequence of two string lists."""
    if not a or not b:
        return 0
    previous = [0] * (len(b) + 1)
    for item_a in a:
        current = [0] * (len(b) + 1)
        for j, item_b in enumerate(b, start=1):
            if item_a == item_b:
                current[j] = previous[j - 1] + 1
            else:
                current[j] = max(previous[j], current[j - 1])
        previous = current
    return previous[-1]


def subset_match(expected: Any, actual: Any) -> bool:
    """True if ``actual`` contains everything in ``expected`` (recursive for dicts)."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            key in actual and subset_match(value, actual[key])
            for key, value in expected.items()
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) >= len(expected)
            and all(
                any(subset_match(want, got) for got in actual) for want in expected
            )
        )
    return expected == actual


class ToolSequenceGrader:
    """Grade the order of tool calls.

    Modes:
      - ``subsequence`` (default): expected calls must appear in order, extras allowed.
      - ``exact``: the call list must match exactly.
      - ``subset``: every expected tool must be called at least once, order ignored.
    """

    name = "tool_sequence"
    MODES = ("subsequence", "exact", "subset")

    def __init__(
        self,
        expected: list[str] | None = None,
        field: str = "tools",
        mode: str = "subsequence",
        name: str | None = None,
    ):
        if mode not in self.MODES:
            raise ValueError(f"mode must be one of {self.MODES}, got {mode!r}")
        self.expected = expected
        self.field = field
        self.mode = mode
        self.name = name or "tool_sequence"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        expected = self.expected if self.expected is not None else task.expected.get(self.field) or []
        expected = [str(t) for t in expected]
        actual = trajectory.tool_names
        if not expected:
            return GradeResult(self.name, 0.0, False, "no expected tool sequence configured")
        lcs = longest_common_subsequence(expected, actual)
        if self.mode == "exact":
            passed = expected == actual
            score = 1.0 if passed else lcs / max(len(expected), len(actual), 1)
        elif self.mode == "subsequence":
            passed = lcs == len(expected)
            score = lcs / len(expected)
        else:  # subset
            set_actual = set(actual)
            missing = [tool for tool in expected if tool not in set_actual]
            passed = not missing
            score = (len(expected) - len(missing)) / len(expected)
        rationale = (
            f"{self.mode} tool match satisfied"
            if passed
            else f"expected {clip(expected, 120)}, got {clip(actual, 120)}"
        )
        return GradeResult(
            self.name,
            score,
            passed,
            rationale,
            {"expected": expected, "actual": actual, "mode": self.mode},
        )


class ForbiddenToolsGrader:
    """Fail if the agent called any tool it was told not to use."""

    name = "forbidden_tools"

    def __init__(
        self,
        forbidden: list[str] | None = None,
        field: str = "forbidden_tools",
        name: str | None = None,
    ):
        self.forbidden = forbidden
        self.field = field
        self.name = name or "forbidden_tools"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        forbidden = self.forbidden
        if forbidden is None:
            forbidden = task.expected.get(self.field) or []
        forbidden = [str(t) for t in forbidden]
        blocked = set(forbidden)
        used = [tool for tool in trajectory.tool_names if tool in blocked]
        passed = not used
        if not forbidden:
            return GradeResult(self.name, 1.0, True, "no forbidden tools configured")
        return GradeResult(
            self.name,
            0.0 if used else 1.0,
            passed,
            "no forbidden tools used" if passed else f"used forbidden tools: {clip(used, 120)}",
            {"forbidden": forbidden, "used": used},
        )


class ToolArgsGrader:
    """Check that expected tools were called with matching arguments.

    ``expected`` can be a mapping ``{tool_name: {arg: value}}`` or a list of
    ``{"tool": name, "args": {...}}`` entries checked in order.
    """

    name = "tool_args"

    def __init__(
        self,
        expected: dict[str, Any] | list[dict[str, Any]] | None = None,
        field: str = "tool_args",
        name: str | None = None,
    ):
        self.expected = expected
        self.field = field
        self.name = name or "tool_args"

    @staticmethod
    def _entries(expected: Any) -> list[dict[str, Any]]:
        if isinstance(expected, dict):
            return [{"tool": tool, "args": args if isinstance(args, dict) else {"value": args}} for tool, args in expected.items()]
        if isinstance(expected, list):
            entries = []
            for item in expected:
                if isinstance(item, dict):
                    entries.append(
                        {
                            "tool": item.get("tool") or item.get("name"),
                            "args": item.get("args") or item.get("arguments") or {},
                        }
                    )
            return entries
        return []

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        raw = self.expected if self.expected is not None else task.expected.get(self.field)
        entries = self._entries(raw)
        if not entries:
            return GradeResult(self.name, 0.0, False, "no expected tool arguments configured")
        calls = trajectory.tool_calls
        matched, missing = 0, []
        for entry in entries:
            tool = entry["tool"]
            want = entry["args"]
            if any(c.name == tool and subset_match(want, c.arguments) for c in calls):
                matched += 1
            else:
                missing.append({"tool": tool, "args": want})
        score = matched / len(entries)
        passed = matched == len(entries)
        rationale = (
            f"all {len(entries)} expected tool calls matched"
            if passed
            else f"{matched}/{len(entries)} matched; missing {clip([m['tool'] for m in missing], 120)}"
        )
        return GradeResult(
            self.name,
            score,
            passed,
            rationale,
            {"missing": missing},
        )


class StepEfficiencyGrader:
    """Reward trajectories that finish within ``max_steps`` steps."""

    name = "max_steps"

    def __init__(
        self,
        max_steps: int | None = None,
        field: str = "max_steps",
        name: str | None = None,
    ):
        self.max_steps = max_steps
        self.field = field
        self.name = name or "max_steps"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        max_steps = self.max_steps if self.max_steps is not None else task.expected.get(self.field)
        if max_steps is None:
            return GradeResult(self.name, 0.0, False, "no max_steps configured")
        max_steps = int(max_steps)
        steps = len(trajectory.steps)
        passed = steps <= max_steps
        score = 1.0 if passed else max(0.0, 1.0 - (steps - max_steps) / max(max_steps, 1))
        return GradeResult(
            self.name,
            score,
            passed,
            f"{steps} steps (limit {max_steps})",
            {"steps": steps, "max_steps": max_steps},
        )


class NoErrorGrader:
    """Fail if the agent or tool loop reported an error."""

    name = "no_error"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        passed = trajectory.error is None
        return GradeResult(
            self.name,
            1.0 if passed else 0.0,
            passed,
            "no agent error" if passed else clip(trajectory.error, 200),
        )
