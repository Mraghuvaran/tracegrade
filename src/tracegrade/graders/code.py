"""Code-execution graders: let a program decide whether a trajectory passed.

The grader sends ``{"task": ..., "trajectory": ...}`` as JSON on stdin to a
command and reads a JSON verdict from stdout::

    {"score": 0.0-1.0, "passed": true, "rationale": "..."}

If stdout is not a JSON verdict, the exit code decides (0 = pass). Commands run
in a subprocess with a timeout and a scrubbed environment. That is process
isolation, not a security sandbox: only run grader code you trust.
"""

from __future__ import annotations

import json
import os
import subprocess
from typing import Any

from ..models import GradeResult, Task, Trajectory
from .base import clamp01, clip


def _scrubbed_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not any(marker in key.upper() for marker in ("TOKEN", "SECRET", "PASSWORD", "API_KEY"))
    }
    env.update(extra or {})
    return env


class SubprocessGrader:
    """Grade by running a command against the JSON-serialized task + trajectory."""

    name = "subprocess"

    def __init__(
        self,
        command: list[str] | str,
        *,
        timeout_s: float = 30.0,
        shell: bool = False,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        pass_exit_codes: tuple[int, ...] = (0,),
        name: str | None = None,
    ):
        if not command:
            raise ValueError("SubprocessGrader needs a command")
        self.command = command
        self.timeout_s = timeout_s
        self.shell = shell
        self.cwd = cwd
        self.env = env
        self.pass_exit_codes = tuple(pass_exit_codes)
        self.name = name or "subprocess"

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        payload = json.dumps(
            {"task": task.to_dict(), "trajectory": trajectory.to_dict()},
            ensure_ascii=True,
            default=str,
        )
        try:
            completed = subprocess.run(  # noqa: S602 - caller supplies the command
                self.command,
                input=payload,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_s,
                cwd=self.cwd,
                env=_scrubbed_env(self.env),
                shell=self.shell,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return GradeResult(
                self.name,
                0.0,
                False,
                f"grader timed out after {self.timeout_s}s",
                {"timed_out": True},
            )
        except OSError as exc:
            return GradeResult(self.name, 0.0, False, f"grader failed to start: {exc}")

        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        details: dict[str, Any] = {
            "exit_code": completed.returncode,
            "stdout": clip(stdout, 1000),
            "stderr": clip(stderr, 1000),
        }

        verdict = _parse_verdict(stdout)
        if verdict is not None:
            score = clamp01(verdict.get("score", 0.0))
            passed = bool(verdict.get("passed", score >= 1.0))
            rationale = str(verdict.get("rationale", f"verdict score {score:.2f}"))
            details.update(verdict.get("details") or {})
            return GradeResult(self.name, score, passed, rationale, details)

        passed = completed.returncode in self.pass_exit_codes
        rationale = (
            f"grader exited {completed.returncode}"
            + (f": {clip(stderr)}" if stderr.strip() else "")
        )
        return GradeResult(self.name, 1.0 if passed else 0.0, passed, rationale, details)


def _parse_verdict(stdout: str) -> dict[str, Any] | None:
    """Parse a JSON verdict object from grader stdout, tolerating extra lines."""
    text = (stdout or "").strip()
    if not text:
        return None
    candidates = [text, text.splitlines()[-1].strip()]
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and ("score" in value or "passed" in value):
            return value
    return None
