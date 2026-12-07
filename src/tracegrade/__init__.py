"""Tracegrade: trajectory-level evals for AI agents.

Grade the whole trajectory - tool calls, step efficiency, final answers - and
compare runs with confidence intervals instead of vibes.
"""

from .calibration import (
    CalibrationExample,
    CalibrationReport,
    calibrate_judge,
    cohen_kappa,
    spearman,
)
from .compare import Comparison, TaskDelta, compare_runs
from .diagnostics import RunDiagnostics, diagnose_run, diagnose_trajectory
from .environment import environment_snapshot, file_digest, git_snapshot
from .environments import (
    Environment,
    EnvironmentResult,
    Observation,
    SubprocessEnvironment,
    run_environment,
)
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
    SubprocessGrader,
    ToolArgsGrader,
    ToolSequenceGrader,
    WeightedGrader,
)
from .interop import trajectory_from_langsmith, trajectory_from_otel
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
from .simulations import (
    CallableUser,
    ConversationResult,
    ScriptedUser,
    UserSimulator,
    run_conversation,
)
from .version import __version__

__all__ = [
    "AllOfGrader",
    "AnyOfGrader",
    "CalibrationExample",
    "CalibrationReport",
    "CallableUser",
    "Comparison",
    "ContainsGrader",
    "ConversationResult",
    "Environment",
    "EnvironmentResult",
    "ExactMatchGrader",
    "ForbiddenToolsGrader",
    "FunctionGrader",
    "GradeResult",
    "JSONFieldGrader",
    "JSONValidityGrader",
    "LLMJudgeGrader",
    "NoErrorGrader",
    "NonEmptyAnswerGrader",
    "Observation",
    "RegexGrader",
    "RunDiagnostics",
    "RunResult",
    "ScriptedUser",
    "Step",
    "StepEfficiencyGrader",
    "SubprocessEnvironment",
    "SubprocessGrader",
    "Task",
    "TaskAggregate",
    "TaskDelta",
    "TaskResult",
    "ToolArgsGrader",
    "ToolCall",
    "ToolSequenceGrader",
    "Trajectory",
    "UserSimulator",
    "WeightedGrader",
    "__version__",
    "build_grader",
    "calibrate_judge",
    "cohen_kappa",
    "compare_runs",
    "default_graders",
    "diagnose_run",
    "diagnose_trajectory",
    "environment_snapshot",
    "file_digest",
    "git_snapshot",
    "import_object",
    "run_conversation",
    "run_environment",
    "run_suite",
    "spearman",
    "trajectory_from_langsmith",
    "trajectory_from_otel",
]
