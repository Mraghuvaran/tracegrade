import pytest

from tracegrade import (
    UNTAGGED,
    GradeResult,
    RunResult,
    Task,
    TaskResult,
    metadata_keys,
    slice_run,
    stratified_summary,
    worst_slice,
)


def build_run(tagging):
    """tagging: {task_id: metadata dict} -> two trials per task."""
    results = []
    for task_id, metadata in tagging.items():
        for trial in range(2):
            passed = metadata.get("passes", True)
            results.append(
                TaskResult(
                    task_id=task_id,
                    trial=trial,
                    grades=[GradeResult("g", 1.0 if passed else 0.0, passed, "")],
                    metadata={"split": metadata["split"], "difficulty": metadata["difficulty"]},
                )
            )
    return RunResult(run_id="r", results=results)


def test_slice_run_by_split():
    run = build_run(
        {
            "a": {"split": "train", "difficulty": "easy"},
            "b": {"split": "train", "difficulty": "easy"},
            "c": {"split": "test", "difficulty": "hard", "passes": False},
        }
    )
    report = slice_run(run, "split")
    assert list(report) == ["test", "train"]
    assert report["train"].tasks == 2
    assert report["train"].trials == 4
    assert report["train"].pass_rate == 1.0
    assert report["test"].pass_rate == 0.0
    assert report["test"].mean_score == 0.0
    assert len(report["train"].pass_rate_ci) == 2
    assert report["test"].to_dict()["passes"] == 0


def test_untagged_trials_are_kept():
    run = RunResult(
        run_id="r",
        results=[
            TaskResult(task_id="a", grades=[GradeResult("g", 1.0, True)], metadata={"split": "test"}),
            TaskResult(task_id="b", grades=[GradeResult("g", 1.0, True)], metadata={}),
        ],
    )
    report = slice_run(run, "split")
    assert set(report) == {"test", UNTAGGED}
    assert report[UNTAGGED].trials == 1


def test_slice_falls_back_to_task_metadata():
    tasks = [
        Task(id="a", input="x", metadata={"split": "train"}),
        Task(id="b", input="y", metadata={"split": "test"}),
    ]
    run = RunResult(
        run_id="legacy",
        results=[
            TaskResult(task_id="a", grades=[GradeResult("g", 1.0, True)]),
            TaskResult(task_id="b", grades=[GradeResult("g", 0.0, False)]),
        ],
    )
    report = slice_run(run, "split", tasks=tasks)
    assert sorted(report) == ["test", "train"]
    assert report["train"].pass_rate == 1.0
    assert metadata_keys(run, tasks=tasks) == ["split"]


def test_metadata_keys_across_results():
    run = build_run({"a": {"split": "train", "difficulty": "easy"}})
    assert metadata_keys(run) == ["difficulty", "split"]


def test_stratified_summary():
    run = build_run(
        {
            "a": {"split": "easy", "difficulty": "easy"},
            "b": {"split": "easy", "difficulty": "easy"},
            "c": {"split": "hard", "difficulty": "hard", "passes": False},
        }
    )
    summary = stratified_summary(run, "split", n_resamples=400)
    assert summary["key"] == "split"
    assert 0.0 < summary["pooled_mean"] < 1.0
    low, high = summary["ci"]
    assert low <= summary["pooled_mean"] <= high
    assert sorted(summary["slices"]) == ["easy", "hard"]


def test_worst_slice():
    run = build_run(
        {
            "a": {"split": "easy", "difficulty": "easy"},
            "b": {"split": "hard", "difficulty": "hard", "passes": False},
        }
    )
    report = slice_run(run, "split")
    worst = worst_slice(report)
    assert worst is not None and worst.name == "hard"
    assert worst_slice({}) is None


def test_validation():
    run = build_run({"a": {"split": "train", "difficulty": "easy"}})
    with pytest.raises(ValueError):
        slice_run(run, "")
    with pytest.raises(ValueError):
        stratified_summary(RunResult(run_id="empty"), "split")
