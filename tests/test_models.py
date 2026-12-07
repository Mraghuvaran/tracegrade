from tracegrade import (
    GradeResult,
    RunResult,
    Step,
    Task,
    TaskResult,
    ToolCall,
    Trajectory,
)


def make_trajectory() -> Trajectory:
    return Trajectory(
        steps=[
            Step(
                role="assistant",
                content="let me check",
                tool_calls=[ToolCall(name="search", arguments={"q": "x"}, id="c1")],
            ),
            Step(role="tool", content="found it"),
            Step(role="assistant", content="The answer is 42"),
        ],
        final_answer="The answer is 42",
        usage={"input_tokens": 10, "output_tokens": 5},
        metadata={"model": "fake"},
    )


def test_trajectory_roundtrip_and_helpers():
    trajectory = make_trajectory()
    restored = Trajectory.from_dict(trajectory.to_dict())
    assert restored == trajectory
    assert restored.tool_names == ["search"]
    assert restored.tool_calls[0].arguments == {"q": "x"}
    assert restored.total_tokens == 15


def test_trajectory_total_tokens_prefers_total():
    trajectory = Trajectory(usage={"input_tokens": 3, "output_tokens": 4, "total_tokens": 20})
    assert trajectory.total_tokens == 20


def test_trajectory_add_step_chains():
    trajectory = Trajectory().add_step(content="a").add_step(content="b")
    assert [step.content for step in trajectory.steps] == ["a", "b"]


def test_task_from_dict_aliases_and_default_id():
    task = Task.from_dict({"prompt": "hello", "expected": {"answer": "hi"}}, index=2)
    assert task.id == "task-003"
    assert task.prompt == "hello"
    assert task.messages() == [{"role": "user", "content": "hello"}]
    assert task.expected == {"answer": "hi"}


def test_task_chat_input():
    task = Task(
        id="chat",
        input=[
            {"role": "system", "content": "be nice"},
            {"role": "user", "content": "first"},
            {"role": "assistant", "content": "ok"},
            {"role": "user", "content": "second"},
        ],
    )
    assert task.prompt == "second"
    assert len(task.messages()) == 4


def test_task_roundtrip():
    task = Task(
        id="t1",
        input="q",
        expected={"answer": "a"},
        tools=["search"],
        graders=[{"type": "contains", "needles": ["a"]}],
        metadata={"k": "v"},
    )
    assert Task.from_dict(task.to_dict()) == task


def test_grade_result_clamps_score():
    grade = GradeResult(grader="g", score=3.5, passed=True)
    assert grade.score == 1.0
    grade = GradeResult(grader="g", score=-1, passed=False)
    assert grade.score == 0.0


def test_task_result_semantics():
    grade = GradeResult(grader="g", score=0.5, passed=True)
    result = TaskResult(task_id="t", grades=[grade])
    assert result.score == 0.5
    assert result.passed

    failed = TaskResult(task_id="t", grades=[grade], error="boom")
    assert failed.score == 0.0
    assert not failed.passed

    ungraded = TaskResult(task_id="t")
    assert ungraded.score == 0.0
    assert not ungraded.passed


def test_task_result_roundtrip():
    result = TaskResult(
        task_id="t",
        trial=1,
        trajectory=make_trajectory(),
        grades=[GradeResult(grader="g", score=1, passed=True, rationale="ok")],
        latency_s=0.5,
    )
    restored = TaskResult.from_dict(result.to_dict())
    assert restored.task_id == result.task_id
    assert restored.trial == 1
    assert restored.trajectory == result.trajectory
    assert restored.grades == result.grades


def test_run_result_aggregates_and_summary():
    results = [
        TaskResult(task_id="a", trial=0, grades=[GradeResult("g", 1, True)]),
        TaskResult(task_id="a", trial=1, grades=[GradeResult("g", 0, False)]),
        TaskResult(task_id="b", trial=0, grades=[GradeResult("g", 1, True)]),
        TaskResult(task_id="b", trial=1, grades=[GradeResult("g", 1, True)]),
    ]
    run = RunResult(run_id="r1", results=results)
    aggregates = run.task_aggregates()
    assert aggregates["a"].pass_rate == 0.5
    assert aggregates["b"].passed_all
    assert run.task_count == 2
    assert run.trial_count == 4
    assert run.pass_rate == 0.75
    assert run.pass_hat_k == 0.5
    assert run.pass_at_k == 1.0
    summary = run.summary()
    assert summary["tasks"] == 2
    assert summary["pass_rate_ci"][0] <= summary["pass_rate"] <= summary["pass_rate_ci"][1]


def test_run_result_roundtrip():
    run = RunResult(
        run_id="r1",
        suite_name="demo",
        agent="agent:fn",
        started_at="2026-01-01T00:00:00+00:00",
        duration_s=1.5,
        results=[TaskResult(task_id="a", grades=[GradeResult("g", 1, True)])],
        config={"trials": 1},
        metadata={"model": "m"},
    )
    restored = RunResult.from_dict(run.to_dict())
    assert restored.run_id == run.run_id
    assert restored.suite_name == "demo"
    assert restored.results[0].grades[0].passed
    assert restored.config == {"trials": 1}
    assert restored.summary()["pass_rate"] == run.summary()["pass_rate"]
