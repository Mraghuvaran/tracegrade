import pytest

from tracegrade import GradeResult, RunResult, TaskResult, variance_components


def make_run(scores_by_task, passed_by_task=None):
    results = []
    for task_id, scores in scores_by_task.items():
        for trial, score in enumerate(scores):
            passed = score >= 0.5
            if passed_by_task is not None:
                passed = passed_by_task[task_id][trial]
            results.append(
                TaskResult(
                    task_id=task_id,
                    trial=trial,
                    grades=[GradeResult("g", score, passed, "")],
                )
            )
    return RunResult(run_id="r", results=results)


def test_all_variance_between_tasks():
    components = variance_components(make_run({"a": [1, 1], "b": [1, 1], "c": [0, 0], "d": [0, 0]}))
    assert components.n_tasks == 4
    assert components.n_observations == 8
    assert components.trials_per_task == 2
    assert components.mean == 0.5
    assert components.within_task_variance == 0.0
    assert components.between_task_variance == pytest.approx(1 / 3)
    assert components.icc == 1.0
    assert components.task_variance_share == 1.0
    assert components.trials_for(0.8) == 1


def test_pure_noise_icc_zero():
    components = variance_components(make_run({"a": [1, 0], "b": [1, 0], "c": [0, 1], "d": [0, 1]}))
    assert components.between_task_variance == 0.0
    assert components.within_task_variance == pytest.approx(0.5)
    assert components.icc == 0.0
    assert components.trials_for(0.8) is None


def test_mixed_components():
    components = variance_components(
        make_run({"a": [1, 1, 1, 1], "b": [0, 0, 0, 0], "c": [1, 0, 0, 0]})
    )
    assert 0.0 < components.icc < 1.0
    assert components.trials_for(0.9) > 1
    payload = components.to_dict()
    assert payload["icc"] == components.icc
    assert payload["trials_for_0.8"] == components.trials_for(0.8)


def test_pass_metric_uses_passed_flag():
    run = make_run(
        {"a": [0.6, 0.6], "b": [0.4, 0.4]},
        passed_by_task={"a": [False, True], "b": [True, False]},
    )
    score_based = variance_components(run, metric="score")
    pass_based = variance_components(run, metric="pass")
    assert score_based.mean == pytest.approx(0.5)
    assert score_based.within_task_variance == 0.0
    assert pass_based.mean == pytest.approx(0.5)
    assert pass_based.within_task_variance == pytest.approx(0.5)
    assert pass_based.icc == 0.0


def test_validation():
    with pytest.raises(ValueError):
        variance_components(make_run({"only": [1, 0]}))
    with pytest.raises(ValueError):
        variance_components(make_run({"a": [1], "b": [0]}))
    with pytest.raises(ValueError):
        variance_components(make_run({"a": [1, 0], "b": [1, 0]}), metric="latency")
    components = variance_components(make_run({"a": [1, 1], "b": [0, 0]}))
    with pytest.raises(ValueError):
        components.trials_for(1.5)
