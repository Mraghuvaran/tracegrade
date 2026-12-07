"""Tracegrade: trajectory-level evals for AI agents.

Grade the whole trajectory - tool calls, step efficiency, final answers - and
compare runs with confidence intervals instead of vibes.
"""

from .compare import Comparison, TaskDelta, compare_runs
from .diagnostics import RunDiagnostics, diagnose_run, diagnose_trajectory
from .environment import environment_snapshot, file_digest, git_snapshot
from .grader_registry import build_grader, default_graders, import_object
from .graders import (
    AllOfGrader,
    AnyOfGrader,
    ContainsGrader,
    ExactMatchGrader,
    ForbiddenToolsGrader,
    FunctionGrader,
    GradeResult,
    JSONFieldGrader,
    JSONValidityGrader,
    LLMJudgeGrader,
    NoErrorGrader,
    NonEmptyAnswerGrader,
    RegexGrader,
    StepEfficiencyGrader,
    ToolArgsGrader,
    ToolSequenceGrader,
    WeightedGrader,
)
from .models import (
    RunResult,
    Step,
    Task,
    TaskAggregate,
    TaskResult,
    ToolCall,
    Trajectory,
)
from .runner import run_suite
from .version import __version__

__all__ = [
    "AllOfGrader",
    "AnyOfGrader",
    "Comparison",
    "ContainsGrader",
    "ExactMatchGrader",
    "ForbiddenToolsGrader",
    "FunctionGrader",
    "GradeResult",
    "JSONFieldGrader",
    "JSONValidityGrader",
    "LLMJudgeGrader",
    "NoErrorGrader",
    "NonEmptyAnswerGrader",
    "RegexGrader",
    "RunDiagnostics",
    "RunResult",
    "Step",
    "StepEfficiencyGrader",
    "Task",
    "TaskAggregate",
    "TaskDelta",
    "TaskResult",
    "ToolArgsGrader",
    "ToolCall",
    "ToolSequenceGrader",
    "Trajectory",
    "WeightedGrader",
    "__version__",
    "build_grader",
    "compare_runs",
    "default_graders",
    "diagnose_run",
    "diagnose_trajectory",
    "environment_snapshot",
    "file_digest",
    "git_snapshot",
    "import_object",
    "run_suite",
]
