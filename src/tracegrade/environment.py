"""Reproducibility fingerprints recorded with every run.

Agent evals are confounded by everything around the model: prompts, toolsets,
scaffolds, data versions, and the code that produced the run. A run artifact
that does not say what produced it cannot be compared honestly later.
"""

from __future__ import annotations

import hashlib
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

from .version import __version__


def file_digest(path: str | Path) -> str:
    """SHA-256 of a file, prefixed for readability."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def git_snapshot(cwd: str | Path | None = None) -> dict[str, Any]:
    """Commit, branch and dirty state of the enclosing git repo (or {})."""
    directory = Path(cwd or Path.cwd())

    def git(*args: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=directory,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if result.returncode != 0:
            return None
        return result.stdout.strip()

    commit = git("rev-parse", "HEAD")
    if not commit:
        return {}
    branch = git("rev-parse", "--abbrev-ref", "HEAD") or ""
    status = git("status", "--porcelain") or ""
    return {"commit": commit, "branch": branch, "dirty": bool(status)}


def environment_snapshot(task_file: str | Path | None = None) -> dict[str, Any]:
    """Python, platform, package version, task-file hash and git state."""
    snapshot: dict[str, Any] = {
        "tracegrade": __version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
    }
    if task_file is not None:
        path = Path(task_file)
        if path.is_file():
            snapshot["tasks_sha256"] = file_digest(path)
    git = git_snapshot()
    if git:
        snapshot["git"] = git
    return snapshot
