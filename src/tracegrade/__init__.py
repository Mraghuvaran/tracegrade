"""Tracegrade: trajectory-level evals for AI agents.

Grade the whole trajectory - tool calls, step efficiency, final answers - and
compare runs with confidence intervals instead of vibes.
"""

from .benchmarks import (
    BENCHMARK_FORMATS,
    benchmark_records_from_payload,
    benchmark_to_tasks,
    detect_benchmark_format,
    normalize_benchmark_record,
)
from .calibration import (
    CalibrationExample,
    CalibrationReport,
    calibrate_judge,
    cohen_kappa,
    spearman,
)
from .compare import Comparison, TaskDelta, compare_runs
from .dataset import load_tasks, read_records, split_tasks, write_tasks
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
from .insights import run_insights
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
from .pricing import MODEL_PRICES, ModelPrice, RunCost, cost_of, price_for, run_cost
from .robustness import (
    Perturbation,
    RobustnessReport,
    RobustnessVariant,
    build_perturbations,
    distractor,
    formatting_noise,
    prompt_injection,
    run_robustness,
)
from .runner import run_suite
from .simulations import (
    CallableUser,
    ConversationResult,
    ScriptedUser,
    UserSimulator,
    run_conversation,
)
from .variance import VarianceComponents, variance_components
from .version import __version__

__all__ = [
    "AllOfGrader",
    "AnyOfGrader",
    "BENCHMARK_FORMATS",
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
    "MODEL_PRICES",
    "ModelPrice",
    "NoErrorGrader",
    "NonEmptyAnswerGrader",
    "Observation",
    "Perturbation",
    "RegexGrader",
    "RobustnessReport",
    "RobustnessVariant",
    "RunCost",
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
    "VarianceComponents",
    "WeightedGrader",
    "__version__",
    "benchmark_records_from_payload",
    "benchmark_to_tasks",
    "build_grader",
    "build_perturbations",
    "calibrate_judge",
    "cohen_kappa",
    "compare_runs",
    "cost_of",
    "default_graders",
    "detect_benchmark_format",
    "diagnose_run",
    "diagnose_trajectory",
    "distractor",
    "environment_snapshot",
    "file_digest",
    "formatting_noise",
    "git_snapshot",
    "import_object",
    "load_tasks",
    "normalize_benchmark_record",
    "price_for",
    "prompt_injection",
    "read_records",
    "run_conversation",
    "run_cost",
    "run_environment",
    "run_insights",
    "run_robustness",
    "run_suite",
    "spearman",
    "split_tasks",
    "trajectory_from_langsmith",
    "trajectory_from_otel",
    "variance_components",
    "write_tasks",
]
