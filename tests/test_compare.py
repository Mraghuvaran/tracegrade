import pytest

from tracegrade import GradeResult, RunResult, TaskResult, compare_runs


def make_run(run_id: str, task_passes: dict[str, list[bool]]) -> RunResult:
    results = []
    for task_id, passes in task_passes.items():
        for trial, passed in enumerate(passes):
            results.append(
                TaskResult(
                    task_id=task_id,
                    trial=trial,
                    grades=[GradeResult("g", 1.0 if passed else 0.0, passed)],
                )
            )
    return RunResult(run_id=run_id, results=results)


def test_compare_statuses():
    baseline = make_run("base", {"a": [True], "b": [True], "c": [True], "gone": [True]})
    candidate = make_run("cand", {"a": [True], "b": [False], "c": [True, True], "new": [True]})
    comparison = compare_runs(baseline, candidate)
    statuses = {delta.task_id: delta.status for delta in comparison.deltas}
    assert statuses == {
        "a": "unchanged",
        "b": "regressed",
        "c": "unchanged",
        "gone": "removed",
        "new": "added",
    }
    assert [d.task_id for d in comparison.regressions] == ["b"]
    assert [d.task_id for d in comparison.added] == ["new"]
    assert [d.task_id for d in comparison.removed] == ["gone"]
    # 4/4 baseline trials passed vs 4/5 candidate trials passed.
    assert comparison.pass_rate_delta == pytest.approx(-0.2)
    assert comparison.mean_score_delta < 0


def test_compare_improvement():
    baseline = make_run("base", {"a": [False]})
    candidate = make_run("cand", {"a": [True]})
    comparison = compare_runs(baseline, candidate)
    assert comparison.deltas[0].status == "improved"
    assert comparison.pass_rate_delta == pytest.approx(1.0)


def test_compare_threshold_suppresses_noise():
    baseline = make_run("base", {"a": [True]})
    candidate = make_run("cand", {"a": [True]})
    # Same pass/fail, but a grader score dropped by 0.4.
    candidate.results[0].grades[0].score = 0.6
    lenient = compare_runs(baseline, candidate, threshold=0.5)
    assert lenient.deltas[0].status == "unchanged"
    strict = compare_runs(baseline, candidate, threshold=0.2)
    assert strict.deltas[0].status == "regressed"


def test_compare_threshold_boundary_is_not_regression():
    baseline = make_run("base", {"a": [True]})
    candidate = make_run("cand", {"a": [True]})
    candidate.results[0].grades[0].score = 0.5
    comparison = compare_runs(baseline, candidate, threshold=0.5)
    assert comparison.deltas[0].status == "unchanged"


def test_compare_validation_and_serialization():
    run = make_run("base", {"a": [True]})
    with pytest.raises(ValueError):
        compare_runs(run, run, threshold=-0.1)
    comparison = compare_runs(run, make_run("cand", {"a": [False]}))
    data = comparison.to_dict()
    assert data["summary"]["regressions"] == 1
    assert data["tasks"][0]["status"] == "regressed"
    assert data["tasks"][0]["score_delta"] == pytest.approx(-1.0)


def test_compare_paired_significance():
    baseline = make_run("base", {"a": [True], "b": [True], "c": [True]})
    candidate = make_run("cand", {"a": [False], "b": [False], "c": [False]})
    comparison = compare_runs(baseline, candidate)
    assert comparison.paired_tasks == 3
    assert comparison.score_delta_ci is not None
    assert comparison.score_delta_ci[1] < 0
    assert comparison.p_value < 0.05
    assert comparison.significant
    assert comparison.to_dict()["summary"]["significant"] is True


def test_compare_same_run_is_not_significant():
    run = make_run("same", {"a": [True], "b": [False]})
    comparison = compare_runs(run, run)
    assert comparison.p_value == 1.0
    assert not comparison.significant
    assert comparison.paired_tasks == 2


def test_compare_equivalence_and_sign_flip():
    # Six tasks, every one down 1 point: a detectable but negligible change.
    # The sign-flip test calls it significant; TOST calls it equivalent.
    baseline = make_run("base", {f"t{i}": [True] for i in range(6)})
    candidate = RunResult(
        run_id="cand",
        results=[
            TaskResult(task_id=f"t{i}", grades=[GradeResult("g", 0.99, True)])
            for i in range(6)
        ],
    )
    comparison = compare_runs(baseline, candidate, equivalence_margin=0.05)
    assert comparison.equivalence is not None
    assert comparison.equivalence.equivalent is True
    assert comparison.sign_flip_p is not None and comparison.sign_flip_p < 0.05
    summary = comparison.to_dict()["summary"]
    assert summary["equivalence"]["equivalent"] is True
    assert summary["sign_flip_p"] < 0.05

    # Noisy movement across tasks: neither significant nor equivalent.
    noisy = RunResult(
        run_id="noisy",
        results=[
            TaskResult(task_id=f"t{i}", grades=[GradeResult("g", 1.0 if i % 2 else 0.9, True)])
            for i in range(6)
        ],
    )
    shaky = compare_runs(baseline, noisy, equivalence_margin=0.05)
    assert shaky.sign_flip_p is not None and shaky.sign_flip_p > 0.05
    assert shaky.equivalence is not None and shaky.equivalence.equivalent is False

    # A real collapse is both significant and not equivalent.
    collapse = make_run("cand", {f"t{i}": [False] for i in range(6)})
    hard = compare_runs(baseline, collapse, equivalence_margin=0.05)
    assert hard.equivalence is not None
    assert hard.equivalence.equivalent is False
    assert hard.sign_flip_p is not None and hard.sign_flip_p < 0.05


def test_compare_single_paired_task_skips_inference():
    baseline = make_run("base", {"only": [True]})
    candidate = make_run("cand", {"only": [False]})
    comparison = compare_runs(baseline, candidate)
    assert comparison.paired_tasks == 1
    assert comparison.equivalence is None
    assert comparison.sign_flip_p is None
