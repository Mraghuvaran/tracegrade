"""Graders that inspect the agent's final answer."""

from __future__ import annotations

import json
import re
from typing import Any

from ..models import GradeResult, Task, Trajectory
from .base import clip


def normalize_text(text: object, case_sensitive: bool = False) -> str:
    normalized = " ".join(str(text if text is not None else "").split())
    return normalized if case_sensitive else normalized.casefold()


def parse_json_answer(text: str) -> tuple[Any, str | None]:
    """Best-effort JSON parsing, tolerating ``` fences and surrounding prose."""
    candidate = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.+?)```", candidate, re.DOTALL | re.IGNORECASE)
    if fenced:
        candidate = fenced.group(1).strip()
    try:
        return json.loads(candidate), None
    except json.JSONDecodeError as first_error:
        for opener, closer in (("{", "}"), ("[", "]")):
            start = candidate.find(opener)
            end = candidate.rfind(closer)
            if start != -1 and end > start:
                try:
                    return json.loads(candidate[start : end + 1]), None
                except json.JSONDecodeError:
                    continue
        return None, str(first_error)


class ExactMatchGrader:
    """Final answer must equal ``expected[field]`` after whitespace/case normalization."""

    name = "exact_match"

    def __init__(
        self,
        field: str = "answer",
        expected: str | None = None,
        case_sensitive: bool = False,
        name: str | None = None,
    ):
        self.field = field
        self.expected = expected
        self.case_sensitive = case_sensitive
        self.name = name or "exact_match"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        expected = self.expected if self.expected is not None else task.expected.get(self.field)
        if expected is None:
            return GradeResult(
                self.name,
                0.0,
                False,
                f"no expected value for field {self.field!r} on task {task.id!r}",
            )
        actual_norm = normalize_text(trajectory.final_answer, self.case_sensitive)
        expected_norm = normalize_text(expected, self.case_sensitive)
        passed = actual_norm == expected_norm
        rationale = (
            "final answer matches expected value"
            if passed
            else f"expected {clip(expected, 120)!r}, got {clip(trajectory.final_answer, 120)!r}"
        )
        return GradeResult(
            self.name,
            1.0 if passed else 0.0,
            passed,
            rationale,
            {"expected": str(expected), "actual": trajectory.final_answer},
        )


class ContainsGrader:
    """Score by how many required substrings appear in the final answer."""

    name = "contains"

    def __init__(
        self,
        needles: str | list[str] | None = None,
        field: str = "contains",
        case_sensitive: bool = False,
        require_all: bool = True,
        name: str | None = None,
    ):
        self.needles = needles
        self.field = field
        self.case_sensitive = case_sensitive
        self.require_all = require_all
        self.name = name or "contains"

    def _needles(self, task: Task) -> list[str]:
        raw = self.needles if self.needles is not None else task.expected.get(self.field)
        if raw is None:
            return []
        if isinstance(raw, str):
            return [raw]
        return [str(item) for item in raw]

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        needles = self._needles(task)
        if not needles:
            return GradeResult(self.name, 0.0, False, "no needles configured")
        answer = normalize_text(trajectory.final_answer, self.case_sensitive)
        found = [n for n in needles if normalize_text(n, self.case_sensitive) in answer]
        missing = [n for n in needles if n not in found]
        score = len(found) / len(needles)
        passed = len(found) == len(needles) if self.require_all else bool(found)
        rationale = (
            f"found all {len(needles)} required substrings"
            if not missing
            else f"missing {len(missing)}/{len(needles)}: {clip(', '.join(map(str, missing)), 160)}"
        )
        return GradeResult(
            self.name,
            score,
            passed,
            rationale,
            {"found": found, "missing": missing},
        )


class RegexGrader:
    """Final answer must match a regular expression."""

    name = "regex"

    def __init__(
        self,
        pattern: str | None = None,
        field: str = "regex",
        flags: int = 0,
        name: str | None = None,
    ):
        self.pattern = pattern
        self.field = field
        self.flags = flags
        self.name = name or "regex"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        pattern = self.pattern if self.pattern is not None else task.expected.get(self.field)
        if not pattern:
            return GradeResult(self.name, 0.0, False, "no regex pattern configured")
        try:
            match = re.search(str(pattern), trajectory.final_answer, self.flags)
        except re.error as exc:
            return GradeResult(self.name, 0.0, False, f"invalid regex: {exc}")
        passed = match is not None
        return GradeResult(
            self.name,
            1.0 if passed else 0.0,
            passed,
            f"pattern {'matched' if passed else 'did not match'}",
            {"pattern": str(pattern), "match": match.group(0) if match else None},
        )


class JSONValidityGrader:
    """Final answer must contain parseable JSON."""

    name = "json_valid"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        value, error = parse_json_answer(trajectory.final_answer)
        passed = error is None
        return GradeResult(
            self.name,
            1.0 if passed else 0.0,
            passed,
            "final answer is valid JSON" if passed else f"invalid JSON: {clip(error)}",
            {"parsed": value if passed else None},
        )


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, dict) and value:
        flat: dict[str, Any] = {}
        for key, item in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            flat.update(_flatten(item, path))
        return flat
    return {prefix or "$": value}


class JSONFieldGrader:
    """Check that keys in the expected JSON object appear with matching values."""

    name = "json_fields"

    def __init__(
        self,
        expected: dict[str, Any] | None = None,
        field: str = "json",
        name: str | None = None,
    ):
        self.expected = expected
        self.field = field
        self.name = name or "json_fields"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        expected = self.expected if self.expected is not None else task.expected.get(self.field)
        if not isinstance(expected, dict) or not expected:
            return GradeResult(self.name, 0.0, False, "no expected JSON object configured")
        parsed, error = parse_json_answer(trajectory.final_answer)
        if error is not None:
            return GradeResult(self.name, 0.0, False, f"invalid JSON: {clip(error)}")
        flat_expected = _flatten(expected)
        flat_actual = _flatten(parsed) if isinstance(parsed, dict) else {"$": parsed}
        matches, mismatches = [], []
        for path, want in flat_expected.items():
            got = flat_actual.get(path)
            if got == want:
                matches.append(path)
            else:
                mismatches.append({"path": path, "expected": want, "actual": got})
        score = len(matches) / len(flat_expected)
        passed = not mismatches
        rationale = (
            f"all {len(flat_expected)} expected JSON fields match"
            if passed
            else f"{len(mismatches)}/{len(flat_expected)} fields mismatched: "
            + clip(", ".join(m["path"] for m in mismatches), 160)
        )
        return GradeResult(
            self.name,
            score,
            passed,
            rationale,
            {"mismatches": mismatches},
        )


class NonEmptyAnswerGrader:
    """Smoke-test grader: the agent produced some final answer."""

    name = "non_empty_answer"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        answer = (trajectory.final_answer or "").strip()
        passed = bool(answer)
        return GradeResult(
            self.name,
            1.0 if passed else 0.0,
            passed,
            "agent produced a final answer" if passed else "agent produced an empty final answer",
        )
