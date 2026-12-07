"""Load task suites from JSONL, JSON or YAML."""

from __future__ import annotations

import json
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .models import Task

SUPPORTED_SUFFIXES = {".jsonl", ".json", ".yaml", ".yml"}


def _records_from_file(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    text = path.read_text(encoding="utf-8")
    if suffix == ".jsonl":
        records = []
        for line_number, line in enumerate(text.splitlines(), start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number}: invalid JSON ({exc})") from exc
        return records
    if suffix == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("tasks", data.get("records", []))
        if not isinstance(data, list):
            raise ValueError(f"{path}: expected a JSON list of tasks or {{\"tasks\": [...]}}")
        return data
    if suffix in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as exc:
            raise ImportError(
                "loading YAML tasks needs PyYAML: pip install 'tracegrade[yaml]'"
            ) from exc
        data = yaml.safe_load(text)
        if isinstance(data, dict):
            data = data.get("tasks", [])
        if not isinstance(data, list):
            raise ValueError(f"{path}: expected a YAML list of tasks or a 'tasks:' key")
        return data
    raise ValueError(
        f"unsupported task file {path.name!r}; use one of {sorted(SUPPORTED_SUFFIXES)}"
    )


def read_records(path: str | Path) -> list[dict[str, Any]]:
    """Read raw records from a task or benchmark file."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"task file not found: {path}")
    return _records_from_file(path)


def load_tasks(path: str | Path) -> list[Task]:
    """Load and validate a task suite file."""
    path = Path(path)
    records = read_records(path)
    tasks = [Task.from_dict(record, index=index) for index, record in enumerate(records)]
    if not tasks:
        raise ValueError(f"{path}: no tasks found")
    ids = [task.id for task in tasks]
    duplicates = sorted({task_id for task_id in ids if ids.count(task_id) > 1})
    if duplicates:
        raise ValueError(f"{path}: duplicate task ids: {', '.join(duplicates)}")
    return tasks


def write_tasks(tasks: Sequence[Task], path: str | Path) -> Path:
    """Write tasks as JSONL that :func:`load_tasks` reads back."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(task.to_dict(), ensure_ascii=False) for task in tasks]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return path


def split_tasks(
    tasks: Sequence[Task],
    *,
    ratios: Sequence[float] = (0.6, 0.2, 0.2),
    seed: int = 0,
    names: Sequence[str] = ("train", "validation", "test"),
) -> dict[str, list[Task]]:
    """Deterministically partition tasks into named splits.

    The shuffle is seeded, so the same tasks, ratios and seed always produce the
    same split - a prerequisite for held-out evaluation you can reproduce.
    """
    if not tasks:
        raise ValueError("cannot split an empty task list")
    if len(ratios) != len(names):
        raise ValueError("ratios and names must have the same length")
    if any(ratio < 0 for ratio in ratios):
        raise ValueError("ratios must be non-negative")
    if abs(sum(ratios) - 1.0) > 1e-6:
        raise ValueError("ratios must sum to 1")

    shuffled = list(tasks)
    random.Random(seed).shuffle(shuffled)
    n = len(shuffled)
    boundaries: list[int] = []
    cumulative = 0.0
    for ratio in ratios:
        cumulative += ratio
        boundaries.append(int(round(n * cumulative)))
    boundaries[-1] = n

    splits: dict[str, list[Task]] = {}
    start = 0
    for name, end in zip(names, boundaries, strict=True):
        splits[str(name)] = shuffled[start:end]
        start = end
    return splits
