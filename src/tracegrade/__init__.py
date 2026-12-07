"""Tracegrade: trajectory-level evals for AI agents.

Grade the whole trajectory - tool calls, step efficiency, final answers - and
compare runs with confidence intervals instead of vibes.
"""

from .compare import Comparison, TaskDelta, compare_runs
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

__version__ = "0.1.0"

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
    "import_object",
    "run_suite",
]
