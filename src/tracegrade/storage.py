"""Persist and load run artifacts as JSON."""

from __future__ import annotations

import json
from pathlib import Path

from .models import RunResult

DEFAULT_RUNS_DIR = Path(".tracegrade") / "runs"


def save_run(run: RunResult, path: str | Path | None = None) -> Path:
    """Write a run to ``path`` (or ``.tracegrade/runs/<run_id>.json``)."""
    target = Path(path) if path is not None else DEFAULT_RUNS_DIR / f"{run.run_id}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(run.to_dict(), indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    return target


def load_run(path: str | Path) -> RunResult:
    """Read a run artifact written by :func:`save_run` or ``tracegrade run``."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"run file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "results" not in data:
        raise ValueError(f"{path}: not a Tracegrade run artifact")
    return RunResult.from_dict(data)


def list_runs(directory: str | Path = DEFAULT_RUNS_DIR) -> list[Path]:
    """Run artifacts in ``directory``, newest first."""
    directory = Path(directory)
    if not directory.exists():
        return []
    files = [p for p in directory.glob("*.json") if p.is_file()]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)
