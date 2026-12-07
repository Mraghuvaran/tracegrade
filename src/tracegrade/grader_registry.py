"""Grader registry, spec parsing, and dynamic imports.

Grader specs are JSON-friendly descriptions used in task files and on the CLI::

    {"type": "contains", "needles": ["Paris", "France"]}
    {"type": "weighted", "graders": [
        {"grader": {"type": "tool_sequence", "expected": ["search"]}, "weight": 2},
        {"grader": {"type": "llm_judge", "judge": "my_judges:grade", "rubric": "..."}, "weight": 1}
    ]}
"""

from __future__ import annotations

import importlib
from typing import Any

from .graders import (
    AllOfGrader,
    AnyOfGrader,
    ContainsGrader,
    ExactMatchGrader,
    ForbiddenToolsGrader,
    Grader,
    JSONFieldGrader,
    JSONValidityGrader,
    LLMJudgeGrader,
    NoErrorGrader,
    NonEmptyAnswerGrader,
    RegexGrader,
    StepEfficiencyGrader,
    SubprocessGrader,
    ToolArgsGrader,
    ToolSequenceGrader,
    WeightedGrader,
    as_grader,
)
from .models import Task

GRADER_REGISTRY: dict[str, type] = {
    "exact": ExactMatchGrader,
    "contains": ContainsGrader,
    "regex": RegexGrader,
    "json_valid": JSONValidityGrader,
    "json": JSONFieldGrader,
    "tool_sequence": ToolSequenceGrader,
    "forbidden_tools": ForbiddenToolsGrader,
    "tool_args": ToolArgsGrader,
    "max_steps": StepEfficiencyGrader,
    "no_error": NoErrorGrader,
    "non_empty_answer": NonEmptyAnswerGrader,
    "llm_judge": LLMJudgeGrader,
    "weighted": WeightedGrader,
    "all_of": AllOfGrader,
    "any_of": AnyOfGrader,
    "subprocess": SubprocessGrader,
}

GRADER_DESCRIPTIONS: dict[str, str] = {
    "exact": "Final answer must equal an expected value (normalized).",
    "contains": "Score by how many required substrings appear in the final answer.",
    "regex": "Final answer must match a regular expression.",
    "json_valid": "Final answer must contain parseable JSON.",
    "json": "Expected JSON fields must appear with matching values.",
    "tool_sequence": "Grade tool-call order (exact, subsequence or subset).",
    "forbidden_tools": "Fail if a forbidden tool was called.",
    "tool_args": "Expected tools must be called with matching arguments.",
    "max_steps": "Reward trajectories that finish within a step budget.",
    "no_error": "Fail if the agent reported an error.",
    "non_empty_answer": "Smoke test: the agent produced any final answer.",
    "llm_judge": "Rubric-based grading by an LLM judge callable.",
    "weighted": "Weighted average of nested graders.",
    "all_of": "Every nested grader must pass.",
    "any_of": "At least one nested grader must pass.",
    "subprocess": "Grade by running a command against the JSON task + trajectory.",
}


def import_object(path: str) -> Any:
    """Resolve ``"module:attribute"`` (attribute may be dotted) to an object."""
    if not isinstance(path, str) or ":" not in path:
        raise ValueError(f"expected an import path like 'module:attribute', got {path!r}")
    module_name, _, attribute = path.partition(":")
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise ValueError(f"could not import module {module_name!r}: {exc}") from exc
    obj: Any = module
    for part in attribute.split("."):
        try:
            obj = getattr(obj, part)
        except AttributeError as exc:
            raise ValueError(f"{module_name!r} has no attribute {attribute!r}") from exc
    return obj


def build_grader(spec: Any) -> Grader:
    """Turn a grader instance, class or JSON spec into a Grader."""
    if not isinstance(spec, dict):
        if isinstance(spec, str):
            return build_grader({"type": spec})
        return as_grader(spec)

    data = dict(spec)
    grader_type = data.pop("type", None)
    if not grader_type:
        raise ValueError("grader spec needs a 'type' field")
    if grader_type not in GRADER_REGISTRY:
        raise ValueError(
            f"unknown grader type {grader_type!r}; choose from {', '.join(sorted(GRADER_REGISTRY))}"
        )

    if grader_type == "weighted":
        raw_parts = data.pop("graders", None)
        if not raw_parts:
            raise ValueError("weighted grader needs a 'graders' list")
        parts = []
        for item in raw_parts:
            if isinstance(item, dict) and "grader" in item:
                parts.append((build_grader(item["grader"]), float(item.get("weight", 1.0))))
            else:
                parts.append((build_grader(item), 1.0))
        return WeightedGrader(parts, **data)

    if grader_type in {"all_of", "any_of"}:
        raw_parts = data.pop("graders", None)
        if not raw_parts:
            raise ValueError(f"{grader_type} grader needs a 'graders' list")
        children = [build_grader(item) for item in raw_parts]
        cls = AllOfGrader if grader_type == "all_of" else AnyOfGrader
        return cls(*children, **data)

    if grader_type == "llm_judge" and isinstance(data.get("judge"), str):
        data["judge"] = import_object(data["judge"])

    cls = GRADER_REGISTRY[grader_type]
    try:
        return cls(**data)
    except TypeError as exc:
        raise ValueError(f"invalid options for {grader_type} grader: {exc}") from exc


def default_graders(task: Task) -> list[Grader]:
    """Sensible graders when a task does not declare any.

    Uses expected signals when present, otherwise a non-empty answer smoke test.
    """
    graders: list[Grader] = []
    if "answer" in task.expected:
        graders.append(ExactMatchGrader())
    if "contains" in task.expected:
        graders.append(ContainsGrader())
    if "tools" in task.expected:
        graders.append(ToolSequenceGrader(mode="subsequence"))
    if "json" in task.expected:
        graders.append(JSONFieldGrader())
    if "max_steps" in task.expected:
        graders.append(StepEfficiencyGrader())
    if not graders:
        graders.append(NonEmptyAnswerGrader())
    return graders


def resolve_task_graders(
    task: Task,
    global_graders: list[Grader] | None = None,
) -> list[Grader]:
    """Per-task graders win, then CLI/global graders, then auto defaults."""
    if task.graders:
        return [build_grader(spec) for spec in task.graders]
    if global_graders:
        return list(global_graders)
    return default_graders(task)
