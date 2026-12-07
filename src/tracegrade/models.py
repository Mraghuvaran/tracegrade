"""Core data types: tasks, trajectories, grades and runs.

Everything is a plain dataclass with explicit ``to_dict``/``from_dict`` so run
artifacts are stable JSON that can be diffed, stored in CI, or post-processed
with other tools.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from . import stats


def _clean_mapping(data: Any) -> dict[str, Any]:
    return dict(data) if isinstance(data, dict) else {}


# --------------------------------------------------------------------------- #
# Trajectories
# --------------------------------------------------------------------------- #


@dataclass
class ToolCall:
    """One tool invocation an agent made."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    id: str = ""
    result: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ToolCall:
        return cls(
            name=str(data.get("name", "")),
            arguments=_clean_mapping(data.get("arguments")),
            id=str(data.get("id", "")),
            result=data.get("result"),
        )


@dataclass
class Step:
    """A single message or tool result in an agent trajectory."""

    role: str = "assistant"
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "content": self.content,
            "tool_calls": [call.to_dict() for call in self.tool_calls],
            "metadata": _clean_mapping(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Step:
        return cls(
            role=str(data.get("role", "assistant")),
            content=str(data.get("content") or ""),
            tool_calls=[ToolCall.from_dict(c) for c in data.get("tool_calls") or []],
            metadata=_clean_mapping(data.get("metadata")),
        )


@dataclass
class Trajectory:
    """The full record of what an agent did on one task."""

    steps: list[Step] = field(default_factory=list)
    final_answer: str = ""
    usage: dict[str, int] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    @property
    def tool_calls(self) -> list[ToolCall]:
        return [call for step in self.steps for call in step.tool_calls]

    @property
    def tool_names(self) -> list[str]:
        return [call.name for call in self.tool_calls]

    @property
    def total_tokens(self) -> int:
        """Total tokens if the agent reported usage, else 0."""
        if "total_tokens" in self.usage:
            return int(self.usage["total_tokens"])
        return int(self.usage.get("input_tokens", 0)) + int(self.usage.get("output_tokens", 0))

    def add_step(
        self,
        role: str = "assistant",
        content: str = "",
        tool_calls: list[ToolCall] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Trajectory:
        """Append a step and return ``self`` for chaining."""
        self.steps.append(
            Step(
                role=role,
                content=content,
                tool_calls=list(tool_calls or []),
                metadata=dict(metadata or {}),
            )
        )
        return self

    def to_dict(self) -> dict[str, Any]:
        return {
            "steps": [step.to_dict() for step in self.steps],
            "final_answer": self.final_answer,
            "usage": {str(k): int(v) for k, v in self.usage.items()},
            "metadata": _clean_mapping(self.metadata),
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Trajectory:
        return cls(
            steps=[Step.from_dict(s) for s in data.get("steps") or []],
            final_answer=str(data.get("final_answer") or ""),
            usage={str(k): int(v) for k, v in (data.get("usage") or {}).items()},
            metadata=_clean_mapping(data.get("metadata")),
            error=data.get("error"),
        )


# --------------------------------------------------------------------------- #
# Tasks
# --------------------------------------------------------------------------- #


@dataclass
class Task:
    """One thing to evaluate an agent on."""

    id: str
    input: str | list[dict[str, Any]] = ""
    expected: dict[str, Any] = field(default_factory=dict)
    tools: list[str] = field(default_factory=list)
    graders: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def prompt(self) -> str:
        """A flat text view of the task input (last user message for chats)."""
        if isinstance(self.input, str):
            return self.input
        for message in reversed(self.input):
            if message.get("role") == "user":
                return str(message.get("content", ""))
        return "\n".join(str(m.get("content", "")) for m in self.input)

    def messages(self) -> list[dict[str, str]]:
        """Input as chat messages."""
        if isinstance(self.input, str):
            return [{"role": "user", "content": self.input}]
        return [
            {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
            for m in self.input
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "input": self.input,
            "expected": _clean_mapping(self.expected),
            "tools": list(self.tools),
            "graders": list(self.graders),
            "metadata": _clean_mapping(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], index: int | None = None) -> Task:
        if not isinstance(data, dict):
            raise TypeError(f"task record must be an object, got {type(data).__name__}")
        raw_input = data.get("input", data.get("prompt", data.get("messages", "")))
        if isinstance(raw_input, list):
            normalized_input: str | list[dict[str, Any]] = [
                dict(m) if isinstance(m, dict) else {"role": "user", "content": str(m)}
                for m in raw_input
            ]
        else:
            normalized_input = str(raw_input)
        task_id = data.get("id")
        if not task_id:
            task_id = f"task-{index + 1:03d}" if index is not None else "task"
        return cls(
            id=str(task_id),
            input=normalized_input,
            expected=_clean_mapping(data.get("expected")),
            tools=[str(t) for t in data.get("tools") or []],
            graders=[dict(g) for g in data.get("graders") or [] if isinstance(g, dict)],
            metadata=_clean_mapping(data.get("metadata")),
        )


# --------------------------------------------------------------------------- #
# Grades and results
# --------------------------------------------------------------------------- #


@dataclass
class GradeResult:
    """The outcome of one grader on one task attempt."""

    grader: str
    score: float
    passed: bool
    rationale: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.score = stats.clamp(self.score)
        self.passed = bool(self.passed)

    def to_dict(self) -> dict[str, Any]:
        return {
            "grader": self.grader,
            "score": self.score,
            "passed": self.passed,
            "rationale": self.rationale,
            "details": self.details,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GradeResult:
        return cls(
            grader=str(data.get("grader", "")),
            score=float(data.get("score", 0.0)),
            passed=bool(data.get("passed", False)),
            rationale=str(data.get("rationale") or ""),
            details=_clean_mapping(data.get("details")),
        )


@dataclass
class TaskResult:
    """One trial of one task."""

    task_id: str
    trial: int = 0
    trajectory: Trajectory = field(default_factory=Trajectory)
    grades: list[GradeResult] = field(default_factory=list)
    latency_s: float = 0.0
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def score(self) -> float:
        """Mean grader score; 0 for errors or ungraded attempts."""
        if self.error or not self.grades:
            return 0.0
        return sum(g.score for g in self.grades) / len(self.grades)

    @property
    def passed(self) -> bool:
        """True only if the agent ran without error and every grader passed."""
        return self.error is None and bool(self.grades) and all(g.passed for g in self.grades)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "trial": self.trial,
            "trajectory": self.trajectory.to_dict(),
            "grades": [g.to_dict() for g in self.grades],
            "latency_s": self.latency_s,
            "error": self.error,
            "metadata": _clean_mapping(self.metadata),
            "score": self.score,
            "passed": self.passed,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskResult:
        return cls(
            task_id=str(data.get("task_id", "")),
            trial=int(data.get("trial", 0)),
            trajectory=Trajectory.from_dict(data.get("trajectory") or {}),
            grades=[GradeResult.from_dict(g) for g in data.get("grades") or []],
            latency_s=float(data.get("latency_s", 0.0)),
            error=data.get("error"),
            metadata=_clean_mapping(data.get("metadata")),
        )


@dataclass
class TaskAggregate:
    """All trials of one task collapsed into a summary."""

    task_id: str
    trials: int
    passes: int
    scores: list[float] = field(default_factory=list)
    errors: int = 0

    @property
    def pass_rate(self) -> float:
        return self.passes / self.trials if self.trials else 0.0

    @property
    def mean_score(self) -> float:
        return stats.mean(self.scores)

    @property
    def std_score(self) -> float:
        return stats.stdev(self.scores)

    @property
    def passed_all(self) -> bool:
        return self.trials > 0 and self.passes == self.trials

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "trials": self.trials,
            "passes": self.passes,
            "pass_rate": self.pass_rate,
            "mean_score": self.mean_score,
            "std_score": self.std_score,
            "errors": self.errors,
        }


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #


@dataclass
class RunResult:
    """The artifact of evaluating one agent on one suite."""

    run_id: str
    suite_name: str = "default"
    agent: str = "agent"
    started_at: str = ""
    duration_s: float = 0.0
    results: list[TaskResult] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    schema_version: int = 1

    # -- aggregates -------------------------------------------------------- #

    def task_aggregates(self) -> dict[str, TaskAggregate]:
        """Per-task aggregates in first-seen order."""
        groups: dict[str, list[TaskResult]] = {}
        for result in self.results:
            groups.setdefault(result.task_id, []).append(result)
        aggregates: dict[str, TaskAggregate] = {}
        for task_id, group in groups.items():
            aggregates[task_id] = TaskAggregate(
                task_id=task_id,
                trials=len(group),
                passes=sum(1 for r in group if r.passed),
                scores=[r.score for r in group],
                errors=sum(1 for r in group if r.error),
            )
        return aggregates

    @property
    def task_count(self) -> int:
        return len(self.task_aggregates())

    @property
    def trial_count(self) -> int:
        return len(self.results)

    @property
    def pass_rate(self) -> float:
        """Trial-level pass rate (the pass@1 estimate)."""
        return stats.mean([1.0 if r.passed else 0.0 for r in self.results])

    @property
    def pass_hat_k(self) -> float:
        """Fraction of tasks where every trial passed."""
        aggregates = self.task_aggregates()
        return stats.mean([1.0 if a.passed_all else 0.0 for a in aggregates.values()])

    @property
    def pass_at_k(self) -> float:
        """Fraction of tasks where at least one trial passed."""
        aggregates = self.task_aggregates()
        return stats.mean([1.0 if a.passes > 0 else 0.0 for a in aggregates.values()])

    @property
    def mean_score(self) -> float:
        return stats.mean([r.score for r in self.results])

    @property
    def error_rate(self) -> float:
        return stats.mean([1.0 if r.error else 0.0 for r in self.results])

    @property
    def pass_rate_ci(self) -> tuple[float, float]:
        return stats.bootstrap_ci([1.0 if r.passed else 0.0 for r in self.results])

    @property
    def mean_score_ci(self) -> tuple[float, float]:
        return stats.bootstrap_ci([r.score for r in self.results])

    @property
    def latency_p50(self) -> float:
        return stats.percentile([r.latency_s for r in self.results], 50)

    @property
    def latency_p95(self) -> float:
        return stats.percentile([r.latency_s for r in self.results], 95)

    @property
    def total_tokens(self) -> int:
        return sum(r.trajectory.total_tokens for r in self.results)

    @property
    def total_tool_calls(self) -> int:
        return sum(len(r.trajectory.tool_calls) for r in self.results)

    def summary(self) -> dict[str, Any]:
        pass_low, pass_high = self.pass_rate_ci
        score_low, score_high = self.mean_score_ci
        return {
            "tasks": self.task_count,
            "trials": self.trial_count,
            "pass_rate": self.pass_rate,
            "pass_rate_ci": [pass_low, pass_high],
            "pass_at_k": self.pass_at_k,
            "pass_hat_k": self.pass_hat_k,
            "mean_score": self.mean_score,
            "mean_score_ci": [score_low, score_high],
            "error_rate": self.error_rate,
            "latency_p50_s": self.latency_p50,
            "latency_p95_s": self.latency_p95,
            "total_tokens": self.total_tokens,
            "total_tool_calls": self.total_tool_calls,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "suite_name": self.suite_name,
            "agent": self.agent,
            "started_at": self.started_at,
            "duration_s": self.duration_s,
            "config": self.config,
            "metadata": self.metadata,
            "summary": self.summary(),
            "results": [r.to_dict() for r in self.results],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunResult:
        return cls(
            run_id=str(data.get("run_id", "")),
            suite_name=str(data.get("suite_name", "default")),
            agent=str(data.get("agent", "agent")),
            started_at=str(data.get("started_at", "")),
            duration_s=float(data.get("duration_s", 0.0)),
            results=[TaskResult.from_dict(r) for r in data.get("results") or []],
            config=_clean_mapping(data.get("config")),
            metadata=_clean_mapping(data.get("metadata")),
            schema_version=int(data.get("schema_version", 1)),
        )
