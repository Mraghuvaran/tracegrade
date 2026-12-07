"""The evaluation runner: tasks x trials -> a RunResult."""

from __future__ import annotations

import platform
import sys
import time
import uuid
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from .agents import AgentOutput, as_trajectory
from .grader_registry import resolve_task_graders
from .graders import Grader
from .models import GradeResult, RunResult, Task, TaskResult, Trajectory


def new_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{uuid.uuid4().hex[:6]}"


def _run_one(
    task: Task,
    trial: int,
    agent: Callable[[Task], AgentOutput],
    graders: Sequence[Grader],
    retries: int,
) -> TaskResult:
    started = time.perf_counter()
    trajectory: Trajectory | None = None
    error: str | None = None
    for _ in range(retries + 1):
        try:
            trajectory = as_trajectory(agent(task))
            error = trajectory.error
            if error is None:
                break
        except Exception as exc:  # noqa: BLE001 - agent failures are data, not crashes
            error = f"{type(exc).__name__}: {exc}"
            trajectory = None
    latency = time.perf_counter() - started
    trajectory = trajectory or Trajectory(error=error)

    grades: list[GradeResult] = []
    if error is None:
        for grader in graders:
            try:
                grades.append(grader.grade(task, trajectory))
            except Exception as exc:  # noqa: BLE001 - a broken grader should not kill the run
                grades.append(
                    GradeResult(
                        grader=getattr(grader, "name", type(grader).__name__),
                        score=0.0,
                        passed=False,
                        rationale=f"grader error: {type(exc).__name__}: {exc}",
                    )
                )
    return TaskResult(
        task_id=task.id,
        trial=trial,
        trajectory=trajectory,
        grades=grades,
        latency_s=latency,
        error=error,
        metadata=dict(task.metadata),
    )


def run_suite(
    tasks: Iterable[Task],
    agent: Callable[[Task], AgentOutput],
    graders: Sequence[Grader] | None = None,
    *,
    suite_name: str = "default",
    agent_name: str | None = None,
    trials: int = 1,
    concurrency: int = 1,
    retries: int = 0,
    metadata: dict[str, Any] | None = None,
    config: dict[str, Any] | None = None,
    on_result: Callable[[TaskResult], None] | None = None,
) -> RunResult:
    """Evaluate ``agent`` on every task, ``trials`` times each.

    Results preserve task/trial order regardless of concurrency. Agent
    exceptions are recorded as failed attempts (and retried when ``retries`` >
    0); a grader exception becomes a failed grade instead of crashing the run.
    """
    task_list = list(tasks)
    if not task_list:
        raise ValueError("run_suite needs at least one task")
    if trials < 1:
        raise ValueError("trials must be >= 1")
    if concurrency < 1:
        raise ValueError("concurrency must be >= 1")
    if retries < 0:
        raise ValueError("retries must be >= 0")

    seen: set[str] = set()
    for task in task_list:
        if task.id in seen:
            raise ValueError(f"duplicate task id {task.id!r}; task ids must be unique per run")
        seen.add(task.id)

    if not callable(agent):
        raise TypeError("agent must be callable: (Task) -> Trajectory | str")

    resolved: dict[str, list[Grader]] = {
        task.id: resolve_task_graders(task, list(graders) if graders else None)
        for task in task_list
    }
    jobs = [(task, trial) for trial in range(trials) for task in task_list]

    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    started = time.perf_counter()
    results: list[TaskResult] = []
    if concurrency == 1:
        for task, trial in jobs:
            result = _run_one(task, trial, agent, resolved[task.id], retries)
            results.append(result)
            if on_result:
                on_result(result)
    else:
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = [
                pool.submit(_run_one, task, trial, agent, resolved[task.id], retries)
                for task, trial in jobs
            ]
            for future in futures:
                result = future.result()
                results.append(result)
                if on_result:
                    on_result(result)
    duration = time.perf_counter() - started

    run_config: dict[str, Any] = {
        "trials": trials,
        "concurrency": concurrency,
        "retries": retries,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
    }
    if config:
        run_config.update(config)

    return RunResult(
        run_id=new_run_id(),
        suite_name=suite_name,
        agent=agent_name or getattr(agent, "__name__", type(agent).__name__),
        started_at=started_at,
        duration_s=duration,
        results=results,
        config=run_config,
        metadata=dict(metadata or {}),
    )
