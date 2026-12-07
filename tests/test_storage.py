import pytest

from tracegrade import GradeResult, RunResult, TaskResult
from tracegrade.storage import list_runs, load_run, save_run


def make_run(run_id: str = "run-1") -> RunResult:
    return RunResult(
        run_id=run_id,
        suite_name="demo",
        agent="agent:fn",
        started_at="2026-01-01T00:00:00+00:00",
        duration_s=0.25,
        results=[
            TaskResult(
                task_id="t1",
                grades=[GradeResult("contains", 1.0, True, "found Paris")],
                latency_s=0.1,
            )
        ],
        config={"trials": 1},
        metadata={"model": "fake"},
    )


def test_roundtrip_explicit_path(tmp_path):
    path = tmp_path / "nested" / "run.json"
    saved = save_run(make_run(), path)
    assert saved == path and path.exists()
    loaded = load_run(path)
    assert loaded.run_id == "run-1"
    assert loaded.suite_name == "demo"
    assert loaded.results[0].grades[0].rationale == "found Paris"
    assert loaded.summary()["pass_rate"] == 1.0


def test_default_path_and_listing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    first = save_run(make_run("run-1"))
    second = save_run(make_run("run-2"))
    assert first.parent.name == "runs"
    assert first.parent.parent.name == ".tracegrade"
    listed = list_runs()
    assert set(listed) == {first, second}


def test_list_runs_missing_dir(tmp_path):
    assert list_runs(tmp_path / "nope") == []


def test_load_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_run(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text('{"hello": 1}', encoding="utf-8")
    with pytest.raises(ValueError):
        load_run(bad)
