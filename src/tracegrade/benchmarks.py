"""Benchmark adapters: normalize common agent-benchmark records into Tasks.

Every benchmark ships its own schema. These adapters map the common ones into
Tracegrade tasks so an agent can be evaluated on them without rewriting the
harness::

    from tracegrade import benchmark_to_tasks
    tasks = benchmark_to_tasks(records, "swe-bench")

Supported formats:

- ``generic`` - simple records with ``input``/``prompt``/``question``
- ``swe-bench`` - ``instance_id`` + ``problem_statement``
- ``tau-bench`` - ``user_goal`` (+ optional expected ``actions``)
- ``gaia`` - ``Question`` + ``Final answer``
- ``webarena`` - ``intent`` + ``start_url``

``format="auto"`` (the default) sniffs the record shape and falls back to
``generic``. Unknown formats raise ``ValueError``. Adapters never invent
graders: expected values are preserved on the task, so you choose how to grade.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from typing import Any

from .models import Task

BENCHMARK_FORMATS = ("generic", "swe-bench", "tau-bench", "gaia", "webarena")


def _first(record: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if record.get(key) not in (None, ""):
            return record[key]
    return default


def _record_id(record: dict[str, Any], index: int) -> str:
    value = _first(record, "id", "task_id", "instance_id", "question_id", "uid")
    return str(value) if value is not None else f"task-{index + 1:03d}"


def _generic(record: dict[str, Any], index: int) -> dict[str, Any]:
    expected = record.get("expected")
    if not isinstance(expected, dict):
        expected = {}
        answer = _first(record, "answer", "target", "ground_truth", "reference")
        if answer is not None:
            expected["answer"] = answer
    normalized: dict[str, Any] = {
        "id": _record_id(record, index),
        "input": _first(record, "input", "prompt", "question", "instruction", "query", default=""),
        "expected": expected,
        "tools": [str(tool) for tool in record.get("tools") or []],
        "graders": [g for g in record.get("graders") or [] if isinstance(g, dict)],
        "metadata": dict(record.get("metadata") or {}),
    }
    return normalized


def _swe_bench(record: dict[str, Any], index: int) -> dict[str, Any]:
    statement = _first(record, "problem_statement", "problem", "issue")
    if not statement:
        raise ValueError(f"record {index}: SWE-bench record has no problem_statement")
    expected: dict[str, Any] = {}
    for key in ("patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS"):
        if record.get(key) is not None:
            expected[key] = record[key]
    metadata = {"benchmark": "swe-bench"}
    for key in ("repo", "base_commit", "version", "environment_setup_commit"):
        if record.get(key) is not None:
            metadata[key] = record[key]
    return {
        "id": _record_id(record, index),
        "input": str(statement),
        "expected": expected,
        "metadata": metadata,
    }


def _tau_bench(record: dict[str, Any], index: int) -> dict[str, Any]:
    goal = _first(record, "user_goal", "instruction", "goal", "query")
    if not goal:
        raise ValueError(f"record {index}: tau-bench record has no user_goal")
    actions = record.get("actions") or record.get("expected_actions") or []
    tool_names: list[str] = []
    for action in actions:
        if isinstance(action, dict):
            name = action.get("name") or action.get("tool") or action.get("action")
            if name:
                tool_names.append(str(name))
    expected = {"actions": actions} if actions else {}
    graders = (
        [{"type": "tool_sequence", "expected": tool_names, "mode": "subset"}]
        if tool_names
        else []
    )
    metadata = {"benchmark": "tau-bench", "domain": record.get("domain", "")}
    return {
        "id": _record_id(record, index),
        "input": str(goal),
        "expected": expected,
        "graders": graders,
        "metadata": {k: v for k, v in metadata.items() if v != ""},
    }


def _gaia(record: dict[str, Any], index: int) -> dict[str, Any]:
    question = _first(record, "Question", "question")
    if not question:
        raise ValueError(f"record {index}: GAIA record has no Question")
    answer = _first(record, "Final answer", "final_answer", "answer")
    metadata = {"benchmark": "gaia"}
    for key in ("Level", "file_name", "file_path", "Annotator Metadata"):
        if record.get(key) is not None:
            metadata[key] = record[key]
    return {
        "id": _record_id(record, index),
        "input": str(question),
        "expected": {"answer": answer} if answer is not None else {},
        "metadata": metadata,
    }


def _webarena(record: dict[str, Any], index: int) -> dict[str, Any]:
    intent = _first(record, "intent", "task", "instruction")
    if not intent:
        raise ValueError(f"record {index}: WebArena record has no intent")
    expected: dict[str, Any] = {}
    if record.get("eval") is not None:
        expected["webarena_eval"] = record["eval"]
    metadata = {"benchmark": "webarena"}
    for key in ("start_url", "sites", "require_login", "geolocation"):
        if record.get(key) is not None:
            metadata[key] = record[key]
    return {
        "id": _record_id(record, index),
        "input": str(intent),
        "expected": expected,
        "metadata": metadata,
    }


_ADAPTERS = {
    "generic": _generic,
    "swe-bench": _swe_bench,
    "tau-bench": _tau_bench,
    "gaia": _gaia,
    "webarena": _webarena,
}


def detect_benchmark_format(record: dict[str, Any]) -> str:
    """Sniff a record's shape; fall back to ``generic``."""
    if not isinstance(record, dict):
        raise ValueError(f"benchmark record must be an object, got {type(record).__name__}")
    if "instance_id" in record and ("problem_statement" in record or "patch" in record):
        return "swe-bench"
    if "user_goal" in record:
        return "tau-bench"
    if "Question" in record and ("Final answer" in record or "Level" in record):
        return "gaia"
    if "intent" in record and ("start_url" in record or "eval" in record):
        return "webarena"
    return "generic"


def normalize_benchmark_record(
    record: dict[str, Any], benchmark: str = "auto", index: int = 0
) -> dict[str, Any]:
    """Turn one benchmark record into a task dict (still Task-validated later)."""
    if not isinstance(record, dict):
        raise ValueError(f"benchmark record must be an object, got {type(record).__name__}")
    name = detect_benchmark_format(record) if benchmark == "auto" else benchmark
    if name not in _ADAPTERS:
        raise ValueError(
            f"unknown benchmark format {name!r}; choose from {', '.join(BENCHMARK_FORMATS)}"
        )
    return _ADAPTERS[name](record, index)


def benchmark_to_tasks(
    records: Iterable[dict[str, Any]], benchmark: str = "auto"
) -> list[Task]:
    """Normalize benchmark records into validated, de-duplicated tasks."""
    tasks: list[Task] = []
    for index, record in enumerate(records):
        normalized = normalize_benchmark_record(record, benchmark, index)
        tasks.append(Task.from_dict(normalized, index=index))
    if not tasks:
        raise ValueError("no benchmark records found")
    ids = [task.id for task in tasks]
    duplicates = sorted({task_id for task_id in ids if ids.count(task_id) > 1})
    if duplicates:
        raise ValueError(f"duplicate task ids: {', '.join(duplicates)}")
    return tasks


def benchmark_records_from_payload(payload: Any) -> list[dict[str, Any]]:
    """Accept a list, ``{"tasks"/"records"/"data": [...]}`` or one record."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("tasks", "records", "data", "instances"):
            if isinstance(payload.get(key), list):
                return payload[key]
        return [payload]
    raise ValueError("benchmark payload must be a record, a list, or an object with records")


def dumps_tasks(tasks: Sequence[Task]) -> str:
    """Serialize tasks as JSONL (the format ``load_tasks`` reads back)."""
    return "\n".join(json.dumps(task.to_dict(), ensure_ascii=False) for task in tasks) + "\n"
