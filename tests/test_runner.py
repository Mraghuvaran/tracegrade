import pytest

from tracegrade import (
    NonEmptyAnswerGrader,
    StepEfficiencyGrader,
    Task,
    Trajectory,
    run_suite,
)


def make_tasks(n: int = 3) -> list[Task]:
    return [Task(id=f"t{i}", input=f"question {i}") for i in range(n)]


def good_agent(task: Task) -> Trajectory:
    return Trajectory(final_answer=f"answer {task.id}", steps=[], usage={"total_tokens": 10})


def empty_agent(task: Task) -> Trajectory:
    return Trajectory(final_answer="")


def raising_agent(task: Task) -> Trajectory:
    raise RuntimeError("model exploded")


def test_run_suite_basic_metrics():
    run = run_suite(make_tasks(3), good_agent, [NonEmptyAnswerGrader()], trials=2)
    assert run.trial_count == 6
    assert run.task_count == 3
    assert run.pass_rate == 1.0
    assert run.pass_hat_k == 1.0
    assert run.pass_at_k == 1.0
    assert run.mean_score == 1.0
    assert run.error_rate == 0.0
    assert run.total_tokens == 60
    assert run.config["trials"] == 2
    assert [r.trial for r in run.results] == [0, 0, 0, 1, 1, 1]


def test_run_suite_failing_agent():
    run = run_suite(make_tasks(2), empty_agent)
    assert run.pass_rate == 0.0
    assert run.mean_score == 0.0
    assert all(not r.passed for r in run.results)


def test_run_suite_records_agent_errors():
    run = run_suite(make_tasks(2), raising_agent, retries=0)
    assert run.error_rate == 1.0
    assert all(r.error and "RuntimeError" in r.error for r in run.results)
    assert all(r.grades == [] for r in run.results)
    assert all(not r.passed for r in run.results)


def test_run_suite_retries():
    calls = {"n": 0}

    def flaky(task: Task) -> str:
        calls["n"] += 1
        if calls["n"] % 3 != 0:
            raise RuntimeError("transient")
        return "eventually fine"

    run = run_suite(make_tasks(2), flaky, retries=2)
    assert run.pass_rate == 1.0
    assert all(r.error is None for r in run.results)

    calls["n"] = 0
    run = run_suite(make_tasks(1), flaky, retries=0)
    assert run.pass_rate == 0.0


def test_run_suite_grader_exception_is_contained():
    class ExplodingGrader:
        name = "exploding"

        def grade(self, task, trajectory):
            raise ValueError("bad grader")

    run = run_suite(make_tasks(1), good_agent, [ExplodingGrader()])
    result = run.results[0]
    assert not result.passed
    assert result.grades[0].grader == "exploding"
    assert result.grades[0].rationale.startswith("grader error")


def test_run_suite_accepts_string_agent_output():
    run = run_suite(make_tasks(1), lambda task: "plain string")
    assert run.results[0].trajectory.final_answer == "plain string"
    assert run.results[0].passed


def test_run_suite_concurrency_preserves_order():
    run = run_suite(make_tasks(5), good_agent, concurrency=4, trials=2)
    assert [r.task_id for r in run.results] == [f"t{i}" for i in range(5)] * 2


def test_run_suite_on_result_callback():
    seen = []
    run_suite(make_tasks(3), good_agent, trials=2, on_result=seen.append)
    assert len(seen) == 6


def test_run_suite_validation():
    with pytest.raises(ValueError):
        run_suite([], good_agent)
    with pytest.raises(ValueError):
        run_suite(make_tasks(1), good_agent, trials=0)
    with pytest.raises(ValueError):
        run_suite(make_tasks(1), good_agent, concurrency=0)
    with pytest.raises(ValueError):
        run_suite(make_tasks(1), good_agent, retries=-1)
    with pytest.raises(ValueError):
        run_suite([Task(id="dup"), Task(id="dup")], good_agent)
    with pytest.raises(TypeError):
        run_suite(make_tasks(1), "not callable")


def test_run_suite_per_task_graders_win():
    task = Task(id="t", input="q", graders=[{"type": "contains", "needles": ["nope"]}])
    run = run_suite([task], good_agent, [NonEmptyAnswerGrader()])
    assert [g.grader for g in run.results[0].grades] == ["contains"]
    assert not run.results[0].passed


def test_run_suite_metadata_and_config():
    run = run_suite(
        make_tasks(1),
        good_agent,
        metadata={"model": "fake"},
        config={"seed": 42},
    )
    assert run.metadata == {"model": "fake"}
    assert run.config["seed"] == 42
    assert "python" in run.config


def test_latency_is_recorded():
    run = run_suite(make_tasks(1), good_agent)
    assert run.results[0].latency_s >= 0
    assert run.latency_p95 >= 0


def test_step_efficiency_through_run():
    long_agent = lambda task: Trajectory(  # noqa: E731
        final_answer="done", steps=[__import__("tracegrade").Step(content="x")] * 5
    )
    run = run_suite(make_tasks(1), long_agent, [StepEfficiencyGrader(max_steps=2)])
    assert not run.results[0].passed
    assert run.results[0].score < 1.0
