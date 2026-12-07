import pytest

from tracegrade import (
    AllOfGrader,
    AnyOfGrader,
    ContainsGrader,
    ExactMatchGrader,
    ForbiddenToolsGrader,
    FunctionGrader,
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
from tracegrade.graders import (
    longest_common_subsequence,
    parse_judge_output,
    subset_match,
)
from tracegrade.models import Step, Task, ToolCall, Trajectory


def make_task(**expected) -> Task:
    return Task(id="task", input="question", expected=expected)


def make_trajectory(answer: str = "", tools=(), steps: int | None = None) -> Trajectory:
    trajectory = Trajectory(final_answer=answer)
    for name, args in tools:
        trajectory.steps.append(
            Step(role="assistant", tool_calls=[ToolCall(name=name, arguments=args)])
        )
    if steps is not None:
        while len(trajectory.steps) < steps:
            trajectory.steps.append(Step(role="assistant", content="step"))
    return trajectory


# -- answer graders -------------------------------------------------------- #


def test_exact_match_normalizes_by_default():
    grader = ExactMatchGrader()
    task = make_task(answer="Paris")
    assert grader.grade(task, make_trajectory("  paris ")).passed
    assert not grader.grade(task, make_trajectory("Lyon")).passed
    assert grader.grade(task, make_trajectory("Lyon")).score == 0.0


def test_exact_match_case_sensitive_and_missing_expected():
    grader = ExactMatchGrader(case_sensitive=True)
    task = make_task(answer="Paris")
    assert not grader.grade(task, make_trajectory("paris")).passed
    missing = grader.grade(make_task(), make_trajectory("anything"))
    assert not missing.passed
    assert "no expected value" in missing.rationale


def test_contains_partial_credit():
    grader = ContainsGrader(needles=["Paris", "France"])
    result = grader.grade(make_task(), make_trajectory("Paris is nice"))
    assert result.score == 0.5
    assert not result.passed
    assert result.details["missing"] == ["France"]


def test_contains_reads_task_expected_and_require_all():
    task = make_task(contains=["alpha", "beta"])
    assert ContainsGrader().grade(task, make_trajectory("alpha")).score == 0.5
    relaxed = ContainsGrader(require_all=False)
    assert relaxed.grade(task, make_trajectory("alpha")).passed
    assert ContainsGrader().grade(make_task(), make_trajectory("x")).score == 0.0


def test_regex_grader():
    grader = RegexGrader(pattern=r"\d{3}-\d{4}")
    assert grader.grade(make_task(), make_trajectory("call 555-1234")).passed
    assert not grader.grade(make_task(), make_trajectory("nope")).passed
    invalid = RegexGrader(pattern="[")
    result = invalid.grade(make_task(), make_trajectory("x"))
    assert not result.passed
    assert "invalid regex" in result.rationale


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ('{"a": 1}', True),
        ('```json\n{"a": 1}\n```', True),
        ('Sure! Here you go: {"a": 1} hope that helps', True),
        ("not json", False),
    ],
)
def test_json_validity(answer, expected):
    result = JSONValidityGrader().grade(make_task(), make_trajectory(answer))
    assert result.passed is expected


def test_json_field_grader_partial_and_full():
    grader = JSONFieldGrader(expected={"city": "Paris", "country": "France"})
    partial = grader.grade(make_task(), make_trajectory('{"city": "Paris", "country": "FR"}'))
    assert partial.score == 0.5
    assert not partial.passed
    assert partial.details["mismatches"][0]["path"] == "country"
    full = grader.grade(make_task(), make_trajectory('{"city": "Paris", "country": "France"}'))
    assert full.passed


def test_json_field_grader_nested_and_invalid():
    grader = JSONFieldGrader(expected={"user": {"name": "Ada"}})
    assert grader.grade(make_task(), make_trajectory('{"user": {"name": "Ada", "age": 30}}')).passed
    invalid = grader.grade(make_task(), make_trajectory("oops"))
    assert not invalid.passed
    assert "invalid JSON" in invalid.rationale


def test_non_empty_answer():
    assert NonEmptyAnswerGrader().grade(make_task(), make_trajectory("hi")).passed
    assert not NonEmptyAnswerGrader().grade(make_task(), make_trajectory("   ")).passed


# -- tool graders ---------------------------------------------------------- #


def test_lcs_and_subset_match():
    assert longest_common_subsequence(["a", "b", "c"], ["a", "x", "c"]) == 2
    assert longest_common_subsequence([], ["a"]) == 0
    assert subset_match({"a": 1}, {"a": 1, "b": 2})
    assert not subset_match({"a": 2}, {"a": 1})
    assert subset_match({"a": {"b": 1}}, {"a": {"b": 1, "c": 2}})
    assert subset_match(["x"], ["x", "y"])


def test_tool_sequence_subsequence_allows_extras():
    grader = ToolSequenceGrader(expected=["search", "read"])
    trajectory = make_trajectory(tools=[("search", {}), ("summarize", {}), ("read", {})])
    result = grader.grade(make_task(), trajectory)
    assert result.passed
    assert result.score == 1.0


def test_tool_sequence_exact_and_subset():
    trajectory = make_trajectory(tools=[("search", {}), ("read", {})])
    assert ToolSequenceGrader(expected=["search", "read"], mode="exact").grade(make_task(), trajectory).passed
    exact_fail = ToolSequenceGrader(expected=["read", "search"], mode="exact").grade(make_task(), trajectory)
    assert not exact_fail.passed
    assert 0 < exact_fail.score < 1
    subset = ToolSequenceGrader(expected=["read", "search"], mode="subset").grade(make_task(), trajectory)
    assert subset.passed


def test_tool_sequence_invalid_mode():
    with pytest.raises(ValueError):
        ToolSequenceGrader(mode="nope")


def test_tool_sequence_missing_config():
    result = ToolSequenceGrader().grade(make_task(), make_trajectory())
    assert not result.passed
    assert "no expected tool sequence" in result.rationale


def test_forbidden_tools():
    grader = ForbiddenToolsGrader(forbidden=["rm", "deploy"])
    clean = make_trajectory(tools=[("search", {})])
    assert grader.grade(make_task(), clean).passed
    dirty = make_trajectory(tools=[("search", {}), ("deploy", {})])
    result = grader.grade(make_task(), dirty)
    assert not result.passed
    assert result.details["used"] == ["deploy"]
    empty = grader.grade(make_task(), make_trajectory())
    assert empty.passed  # no forbidden tools configured -> no-op pass


def test_tool_args_subset_matching():
    grader = ToolArgsGrader(expected={"search": {"query": "evals"}})
    hit = make_trajectory(tools=[("search", {"query": "evals", "limit": 5})])
    assert grader.grade(make_task(), hit).passed
    miss = make_trajectory(tools=[("search", {"query": "other"})])
    result = grader.grade(make_task(), miss)
    assert not result.passed
    assert result.score == 0.0


def test_tool_args_list_form():
    grader = ToolArgsGrader(expected=[{"tool": "a", "args": {"x": 1}}, {"tool": "b"}])
    trajectory = make_trajectory(tools=[("a", {"x": 1})])
    assert grader.grade(make_task(), trajectory).score == 0.5


def test_step_efficiency():
    grader = StepEfficiencyGrader(max_steps=3)
    assert grader.grade(make_task(), make_trajectory(steps=3)).passed
    over = grader.grade(make_task(), make_trajectory(steps=5))
    assert not over.passed
    assert 0 < over.score < 1
    assert not StepEfficiencyGrader().grade(make_task(), make_trajectory(steps=1)).passed


def test_no_error():
    assert NoErrorGrader().grade(make_task(), make_trajectory("ok")).passed
    failed = NoErrorGrader().grade(make_task(), Trajectory(error="boom"))
    assert not failed.passed
    assert failed.rationale == "boom"


# -- composite graders ----------------------------------------------------- #


def test_weighted_grader_threshold():
    grader = WeightedGrader(
        [(ContainsGrader(needles=["a"]), 3.0), (StepEfficiencyGrader(max_steps=1), 1.0)],
        threshold=0.7,
    )
    trajectory = make_trajectory("a", steps=5)
    result = grader.grade(make_task(), trajectory)
    assert result.score == pytest.approx(0.75)
    assert result.passed  # threshold reached even though max_steps failed
    strict = WeightedGrader([(ContainsGrader(needles=["a"]), 1.0), (StepEfficiencyGrader(max_steps=1), 1.0)])
    assert not strict.grade(make_task(), trajectory).passed


def test_weighted_grader_validation():
    with pytest.raises(ValueError):
        WeightedGrader([])
    with pytest.raises(ValueError):
        WeightedGrader([(NonEmptyAnswerGrader(), 0)])


def test_all_of_and_any_of():
    passing = NonEmptyAnswerGrader()
    failing = StepEfficiencyGrader(max_steps=0)
    trajectory = make_trajectory("hi", steps=2)
    assert not AllOfGrader(passing, failing).grade(make_task(), trajectory).passed
    any_result = AnyOfGrader(passing, failing).grade(make_task(), trajectory)
    assert any_result.passed
    assert any_result.score == 1.0


# -- function grader ------------------------------------------------------- #


@pytest.mark.parametrize(
    ("returned", "score", "passed"),
    [
        (True, 1.0, True),
        (False, 0.0, False),
        (0.4, 0.4, False),
        ({"score": 0.2, "passed": True, "rationale": "custom"}, 0.2, True),
    ],
)
def test_function_grader_conversions(returned, score, passed):
    grader = FunctionGrader(lambda task, trajectory: returned)
    result = grader.grade(make_task(), make_trajectory())
    assert result.score == score
    assert result.passed is passed


def test_function_grader_grade_result_and_bad_return():
    grader = FunctionGrader(
        lambda task, trajectory: __import__("tracegrade").GradeResult("g", 0.9, True, "fine")
    )
    result = grader.grade(make_task(), make_trajectory())
    assert result.score == 0.9
    with pytest.raises(TypeError):
        FunctionGrader(lambda task, trajectory: "nope").grade(make_task(), make_trajectory())


# -- LLM judge ------------------------------------------------------------- #


def test_llm_judge_good_output():
    seen = {}

    def judge(prompt: str) -> str:
        seen["prompt"] = prompt
        return '{"score": 0.8, "reason": "solid"}'

    result = LLMJudgeGrader(judge, rubric="must be solid").grade(
        make_task(), make_trajectory("answer")
    )
    assert result.score == 0.8
    assert result.passed
    assert result.rationale == "solid"
    assert "must be solid" in seen["prompt"]
    assert "answer" in seen["prompt"]


def test_llm_judge_parses_messy_output():
    result = LLMJudgeGrader(lambda prompt: "I'd say score: 7", rubric="r").grade(
        make_task(), make_trajectory("x")
    )
    assert result.score == pytest.approx(0.7)
    assert result.passed


def test_llm_judge_handles_garbage_and_errors():
    garbage = LLMJudgeGrader(lambda prompt: "no numbers here", rubric="r").grade(
        make_task(), make_trajectory("x")
    )
    assert garbage.score == 0.0
    assert not garbage.passed
    error = LLMJudgeGrader(lambda prompt: (_ for _ in ()).throw(RuntimeError("api down")), rubric="r").grade(
        make_task(), make_trajectory("x")
    )
    assert error.score == 0.0
    assert "judge error" in error.rationale


def test_llm_judge_requires_callable():
    with pytest.raises(TypeError):
        LLMJudgeGrader("not callable", rubric="r")  # type: ignore[arg-type]


def test_llm_judge_self_consistency():
    outputs = iter(['{"score": 1.0}', '{"score": 0.5}', '{"score": 0.5}'])
    grader = LLMJudgeGrader(lambda prompt: next(outputs), rubric="r", samples=3, pass_threshold=0.6)
    result = grader.grade(make_task(), make_trajectory("x"))
    assert result.score == pytest.approx(2 / 3)
    assert result.details["sample_scores"] == [1.0, 0.5, 0.5]
    assert 0 < result.details["agreement"] < 1
    assert result.passed


def test_llm_judge_aggregates_and_validation():
    outputs = iter([0.2, 0.9, 0.4])
    median = LLMJudgeGrader(
        lambda prompt: str(next(outputs)), rubric="r", samples=3, aggregate="median"
    ).grade(make_task(), make_trajectory("x"))
    assert median.score == pytest.approx(0.4)

    outputs = iter([0.2, 0.9, 0.4])
    minimum = LLMJudgeGrader(
        lambda prompt: str(next(outputs)), rubric="r", samples=3, aggregate="min"
    ).grade(make_task(), make_trajectory("x"))
    assert minimum.score == pytest.approx(0.2)

    with pytest.raises(ValueError):
        LLMJudgeGrader(lambda prompt: "1", rubric="r", samples=0)
    with pytest.raises(ValueError):
        LLMJudgeGrader(lambda prompt: "1", rubric="r", aggregate="max")


def test_llm_judge_include_expected_toggle():
    seen = {}

    def judge(prompt: str) -> str:
        seen["prompt"] = prompt
        return '{"score": 1}'

    task = make_task(answer="Paris")
    LLMJudgeGrader(judge, rubric="r", include_expected=False).grade(task, make_trajectory("Paris"))
    assert "Expected signals" not in seen["prompt"]
    LLMJudgeGrader(judge, rubric="r").grade(task, make_trajectory("Paris"))
    assert "Expected signals" in seen["prompt"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"score": 1, "reason": "great"}', 1.0),
        ('{"score": 5}', 0.5),
        ("0.25", 0.25),
        ("score: 8/10", 0.8),
        ("totally unparseable", 0.0),
    ],
)
def test_parse_judge_output(raw, expected):
    score, _reason = parse_judge_output(raw)
    assert score == pytest.approx(expected)
