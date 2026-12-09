"""HumanEval execution grader.

Tracegrade invokes this as a ``SubprocessGrader`` command: task and trajectory
arrive as JSON on stdin, and a verdict JSON goes to stdout.

The candidate program runs in a **separate process** with a hard timeout and a
denied-import preamble. ``os`` and ``sys`` are allowed because legitimate
solutions import them; ``subprocess``, ``socket``, ``shutil``, ``pathlib``,
``ctypes``, ``importlib``, ``multiprocessing`` and ``signal`` are blocked.
This is process isolation for generated code, not a security sandbox: only
grade code you are willing to execute, and prefer a container or VM for
untrusted models.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

TIMEOUT_S = float(os.environ.get("HUMANEVAL_TIMEOUT_S", "10"))

DENIED = {
    "ctypes",
    "importlib",
    "multiprocessing",
    "pathlib",
    "shutil",
    "signal",
    "socket",
    "subprocess",
}

GUARD = f"""\
import builtins as _builtins

_DENIED = {DENIED!r}
_real_import = _builtins.__import__


def _guarded_import(name, *args, **kwargs):
    root = name.split(".")[0]
    if root in _DENIED:
        raise ImportError("blocked import in graded program: " + name)
    return _real_import(name, *args, **kwargs)


_builtins.__import__ = _guarded_import
"""

FENCE = re.compile(r"```(?:python|py)?\s*\n?(.*?)```", re.DOTALL)


def extract_code(text: str) -> str:
    """Take the first fenced block when present, else the raw text."""
    match = FENCE.search(text)
    if match:
        text = match.group(1)
    return text.strip("\n")


def compose_program(task: dict[str, Any], candidate: str) -> str:
    """Build a runnable module from the HumanEval prompt, completion and tests."""
    meta = task.get("metadata") or {}
    entry_point = meta.get("entry_point")
    tests = meta.get("test")
    if not entry_point or not tests:
        raise ValueError("task metadata needs entry_point and test")
    code = extract_code(candidate)
    already_complete = re.search(
        rf"(?m)^\s*def\s+{re.escape(entry_point)}\s*\(", code
    )
    if already_complete:
        body = code
    else:
        prompt = (task.get("input") or "").rstrip("\n")
        body = f"{prompt}\n{code}"
    return f"{GUARD}\n{body}\n\n{tests}\n\ncheck({entry_point})\n"


def run_program(program: str, timeout_s: float = TIMEOUT_S) -> dict[str, Any]:
    """Execute one program and report the first failure, if any."""
    with tempfile.TemporaryDirectory(prefix="humaneval-") as tmp:
        path = Path(tmp) / "candidate.py"
        path.write_text(program, encoding="utf-8")
        try:
            completed = subprocess.run(
                [sys.executable, "-I", str(path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_s,
                cwd=tmp,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "passed": False,
                "score": 0.0,
                "rationale": f"timeout after {timeout_s:g}s",
                "details": {"timed_out": True},
            }
        stdout = (completed.stdout or "").strip()
        stderr = (completed.stderr or "").strip()
        passed = completed.returncode == 0
        if passed:
            rationale = "all HumanEval tests passed"
        else:
            last = stderr.splitlines()[-1] if stderr else f"exit {completed.returncode}"
            rationale = last[:300]
        return {
            "passed": passed,
            "score": 1.0 if passed else 0.0,
            "rationale": rationale,
            "details": {
                "exit_code": completed.returncode,
                "stdout": stdout[-1000:],
                "stderr": stderr[-2000:],
            },
        }


def _emit(verdict: dict[str, Any]) -> None:
    """Write an ASCII-safe JSON verdict; Windows consoles are not UTF-8."""
    print(json.dumps(verdict, ensure_ascii=True))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as exc:
        _emit({"score": 0.0, "passed": False, "rationale": f"bad payload: {exc}"})
        return 0

    task = payload.get("task") or {}
    trajectory = payload.get("trajectory") or {}
    candidate = trajectory.get("final_answer") or ""
    if not candidate.strip():
        _emit({"score": 0.0, "passed": False, "rationale": "empty completion"})
        return 0
    try:
        program = compose_program(task, candidate)
    except ValueError as exc:
        _emit({"score": 0.0, "passed": False, "rationale": str(exc)})
        return 0

    _emit(run_program(program))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
