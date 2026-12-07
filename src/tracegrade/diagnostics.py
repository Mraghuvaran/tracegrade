"""Trajectory and run diagnostics: efficiency, tool hygiene, consistency.

Agent-reliability research shows a single success metric hides operational
flaws. Tracegrade therefore reports redundant tool calls, tool errors, cost per
successful trial, and score consistency alongside pass rates.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from . import stats
from .models import RunResult, Trajectory

ERROR_PREFIXES = ("error:", "error ", "traceback", "exception:")


def _call_key(call: Any) -> str:
    return f"{call.name}:{json.dumps(call.arguments, sort_keys=True, default=str)}"


@dataclass
class TrajectoryDiagnostics:
    """Operational shape of one trajectory."""

    steps: int = 0
    tool_calls: int = 0
    unique_tools: int = 0
    tool_errors: int = 0
    repeated_calls: int = 0
    tokens: int = 0
    errored: bool = False

    @property
    def tool_error_rate(self) -> float:
        return self.tool_errors / self.tool_calls if self.tool_calls else 0.0

    @property
    def redundant_call_rate(self) -> float:
        return self.repeated_calls / self.tool_calls if self.tool_calls else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "steps": self.steps,
            "tool_calls": self.tool_calls,
            "unique_tools": self.unique_tools,
            "tool_errors": self.tool_errors,
            "tool_error_rate": self.tool_error_rate,
            "repeated_calls": self.repeated_calls,
            "redundant_call_rate": self.redundant_call_rate,
            "tokens": self.tokens,
            "errored": self.errored,
        }


def diagnose_trajectory(trajectory: Trajectory) -> TrajectoryDiagnostics:
    """Count steps, tool errors, and consecutive duplicate tool calls."""
    calls = trajectory.tool_calls
    keys = [_call_key(call) for call in calls]
    repeated = sum(
        1 for previous, current in zip(keys, keys[1:], strict=False) if previous == current
    )
    tool_errors = sum(
        1
        for step in trajectory.steps
        if step.role == "tool" and step.content.strip().lower().startswith(ERROR_PREFIXES)
    )
    return TrajectoryDiagnostics(
        steps=len(trajectory.steps),
        tool_calls=len(calls),
        unique_tools=len({call.name for call in calls}),
        tool_errors=tool_errors,
        repeated_calls=repeated,
        tokens=trajectory.total_tokens,
        errored=trajectory.error is not None,
    )


@dataclass
class RunDiagnostics:
    """Efficiency and reliability profile of a whole run."""

    run_id: str
    tasks: int
    trials: int
    passes: int
    tool_calls: int
    tool_errors: int
    repeated_calls: int
    total_tokens: int
    mean_steps: float
    step_spread: float
    tokens_per_passed_trial: float
    consistency: float | None
    mde: float
    per_task: list[dict[str, Any]] = field(default_factory=list)

    @property
    def tool_error_rate(self) -> float:
        return self.tool_errors / self.tool_calls if self.tool_calls else 0.0

    @property
    def redundant_call_rate(self) -> float:
        return self.repeated_calls / self.tool_calls if self.tool_calls else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "tasks": self.tasks,
            "trials": self.trials,
            "passes": self.passes,
            "tool_calls": self.tool_calls,
            "tool_errors": self.tool_errors,
            "tool_error_rate": self.tool_error_rate,
            "repeated_calls": self.repeated_calls,
            "redundant_call_rate": self.redundant_call_rate,
            "total_tokens": self.total_tokens,
            "mean_steps": self.mean_steps,
            "step_spread": self.step_spread,
            "tokens_per_passed_trial": self.tokens_per_passed_trial,
            "consistency": self.consistency,
            "mde": self.mde,
            "per_task": self.per_task,
        }


def diagnose_run(run: RunResult) -> RunDiagnostics:
    """Aggregate trajectory diagnostics, consistency and power for one run."""
    pairs = [(result, diagnose_trajectory(result.trajectory)) for result in run.results]
    tool_calls = sum(diag.tool_calls for _result, diag in pairs)
    tool_errors = sum(diag.tool_errors for _result, diag in pairs)
    repeated = sum(diag.repeated_calls for _result, diag in pairs)
    tokens = sum(diag.tokens for _result, diag in pairs)
    passes = sum(1 for result, _diag in pairs if result.passed)
    steps = [diag.steps for _result, diag in pairs]
    scores = [result.score for result, _diag in pairs]

    aggregates = run.task_aggregates()
    multi_trial = [agg for agg in aggregates.values() if agg.trials > 1]
    consistency = (
        max(0.0, 1.0 - stats.mean([agg.std_score for agg in multi_trial]))
        if multi_trial
        else None
    )

    per_task = []
    for aggregate in aggregates.values():
        task_pairs = [(r, d) for r, d in pairs if r.task_id == aggregate.task_id]
        per_task.append(
            {
                "task_id": aggregate.task_id,
                "trials": aggregate.trials,
                "pass_rate": aggregate.pass_rate,
                "mean_score": aggregate.mean_score,
                "std_score": aggregate.std_score,
                "tool_calls": sum(d.tool_calls for _r, d in task_pairs),
                "tool_errors": sum(d.tool_errors for _r, d in task_pairs),
                "repeated_calls": sum(d.repeated_calls for _r, d in task_pairs),
                "tokens": sum(d.tokens for _r, d in task_pairs),
            }
        )

    return RunDiagnostics(
        run_id=run.run_id,
        tasks=run.task_count,
        trials=run.trial_count,
        passes=passes,
        tool_calls=tool_calls,
        tool_errors=tool_errors,
        repeated_calls=repeated,
        total_tokens=tokens,
        mean_steps=stats.mean(steps),
        step_spread=stats.stdev(steps),
        tokens_per_passed_trial=(tokens / passes) if passes else 0.0,
        consistency=consistency,
        mde=stats.minimum_detectable_effect(scores),
        per_task=per_task,
    )
