import pytest

from tracegrade import GradeResult, RunResult, TaskResult, Trajectory, run_insights
from tracegrade.insights import _cluster, _cost, _errors, _latency, _reliability


def build_run(model: str | None = None) -> RunResult:
    results = [
        TaskResult(
            task_id="a",
            trial=0,
            grades=[GradeResult("g", 1.0, True, "ok")],
            trajectory=Trajectory(usage={"input_tokens": 1000, "output_tokens": 500}),
            latency_s=1.0,
        ),
        TaskResult(
            task_id="a",
            trial=1,
            grades=[GradeResult("g", 1.0, True, "ok")],
            trajectory=Trajectory(usage={"input_tokens": 1000, "output_tokens": 500}),
            latency_s=2.0,
        ),
        TaskResult(
            task_id="b",
            trial=0,
            grades=[GradeResult("json", 0.0, False, "bad json")],
            trajectory=Trajectory(usage={"input_tokens": 2000, "output_tokens": 1000}),
            latency_s=3.0,
        ),
        TaskResult(
            task_id="b",
            trial=1,
            error="RuntimeError: boom",
            latency_s=0.5,
        ),
    ]
    metadata = {"model": model} if model else {}
    return RunResult(run_id="r1", suite_name="s", agent="agent", results=results, metadata=metadata)


def test_reliability_available_with_repeats():
    payload = _reliability(build_run())
    assert payload["available"] is True
    assert 0.0 <= payload["icc"] <= 1.0
    assert payload["tasks"] == 2
    assert payload["observations"] == 4
    assert payload["trials_for_0_9"] is not None


def test_reliability_reports_why_unavailable():
    single = RunResult(
        run_id="r", results=[TaskResult(task_id="a", grades=[GradeResult("g", 1.0, True, "")])]
    )
    payload = _reliability(single)
    assert payload["available"] is False
    assert "at least two tasks" in payload["reason"]


def test_cluster_interval_resamples_tasks():
    payload = _cluster(build_run())
    assert payload["available"] is True
    assert payload["tasks"] == 2
    low, high = payload["pass_rate_ci"]
    assert 0.0 <= low <= 0.5 <= high <= 1.0
    score_low, score_high = payload["mean_score_ci"]
    assert 0.0 <= score_low <= 0.5 <= score_high <= 1.0


def test_cluster_interval_reports_why_unavailable():
    single = RunResult(
        run_id="r", results=[TaskResult(task_id="a", grades=[GradeResult("g", 1.0, True, "")])]
    )
    payload = _cluster(single)
    assert payload["available"] is False
    assert "at least two tasks" in payload["reason"]


def test_cost_requires_a_model_tag():
    assert _cost(build_run()) is None
    priced = _cost(build_run("gpt-4o-mini"))
    assert priced["available"] is True
    assert priced["total_cost_usd"] > 0
    # b/trial 1 has no usage, so only three trials contribute tokens.
    assert priced["total_tokens"] == 6000
    assert priced["passed_trials"] == 2

    unknown = _cost(build_run("totally-private-model"))
    assert unknown["available"] is False
    assert "unknown model" in unknown["reason"]


def test_cost_falls_back_to_known_name_inside_label():
    payload = _cost(build_run("openai/gpt-4o-mini-2024-07-18"))
    assert payload["available"] is True
    assert payload["model"] == "gpt-4o-mini"


def test_latency_percentiles_and_slowest():
    payload = _latency(build_run())
    assert payload["available"] is True
    assert payload["max"] == 3.0
    assert payload["slowest_task"] == "b"
    assert payload["p50"] <= payload["p95"] <= payload["max"]


def test_error_anatomy():
    payload = _errors(build_run())
    assert payload["agent_errors"] == 1
    assert payload["error_rate"] == pytest.approx(0.25)
    assert payload["failing_trials"] == 1
    assert payload["top_grader_failures"] == [{"grader": "json", "count": 1}]


def test_run_insights_shape():
    payload = run_insights(build_run("gpt-4o-mini"))
    for key in (
        "summary",
        "reliability",
        "cluster",
        "cost",
        "latency",
        "errors",
        "tasks",
        "tool_hygiene",
    ):
        assert key in payload
    tasks = payload["tasks"]
    assert [task["task_id"] for task in tasks] == ["b", "a"]  # worst first
    assert tasks[1]["pass_rate"] == 1.0
    assert len(tasks[1]["score_ci"]) == 2
    assert payload["tool_hygiene"]["calls"] == 0
