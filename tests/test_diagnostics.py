import subprocess

import pytest

from tracegrade import (
    Task,
    ToolCall,
    Trajectory,
    diagnose_run,
    diagnose_trajectory,
    environment_snapshot,
    file_digest,
    git_snapshot,
    run_suite,
)
from tracegrade.models import Step


def make_trajectory(tools=(), tool_errors=0, error=None):
    trajectory = Trajectory(error=error)
    for index, (name, args) in enumerate(tools):
        trajectory.steps.append(
            Step(role="assistant", tool_calls=[ToolCall(name=name, arguments=args)])
        )
        if index < tool_errors:
            trajectory.steps.append(Step(role="tool", content="Error: boom"))
    trajectory.final_answer = "done"
    return trajectory


def test_trajectory_diagnostics():
    trajectory = make_trajectory(
        [("search", {"q": "a"}), ("search", {"q": "a"}), ("read", {"id": 1})],
        tool_errors=1,
    )
    diagnostics = diagnose_trajectory(trajectory)
    assert diagnostics.steps == 4
    assert diagnostics.tool_calls == 3
    assert diagnostics.unique_tools == 2
    assert diagnostics.tool_errors == 1
    assert diagnostics.repeated_calls == 1
    assert diagnostics.tool_error_rate == pytest.approx(1 / 3)
    assert diagnostics.redundant_call_rate == pytest.approx(1 / 3)
    assert not diagnostics.errored


def test_trajectory_diagnostics_edge_cases():
    empty = diagnose_trajectory(Trajectory())
    assert empty.tool_error_rate == 0.0
    assert empty.redundant_call_rate == 0.0
    errored = diagnose_trajectory(Trajectory(error="boom"))
    assert errored.errored


def test_run_diagnostics():
    tasks = [Task(id=f"t{i}", input="q") for i in range(3)]

    def agent(task):
        return make_trajectory(
            [("search", {"q": task.id}), ("search", {"q": task.id})], tool_errors=1
        )

    run = run_suite(tasks, agent, trials=2)
    diagnostics = diagnose_run(run)
    assert diagnostics.tasks == 3
    assert diagnostics.trials == 6
    assert diagnostics.tool_calls == 12
    assert diagnostics.tool_errors == 6
    assert diagnostics.repeated_calls == 6
    assert diagnostics.passes == 6
    assert diagnostics.consistency is not None
    assert diagnostics.mde >= 0
    assert len(diagnostics.per_task) == 3
    payload = diagnostics.to_dict()
    assert payload["tool_error_rate"] == pytest.approx(0.5)
    assert payload["redundant_call_rate"] == pytest.approx(0.5)
    assert "tokens_per_passed_trial" in payload


def test_run_diagnostics_single_trial_has_no_consistency():
    run = run_suite([Task(id="t", input="q")], lambda task: "ok", trials=1)
    assert diagnose_run(run).consistency is None


def test_environment_snapshot(tmp_path):
    task_file = tmp_path / "tasks.jsonl"
    task_file.write_text('{"id": "a"}\n', encoding="utf-8")
    snapshot = environment_snapshot(task_file)
    assert snapshot["tracegrade"]
    assert snapshot["python"]
    assert snapshot["platform"]
    assert snapshot["tasks_sha256"] == file_digest(task_file)
    assert snapshot["tasks_sha256"].startswith("sha256:")


def test_environment_snapshot_missing_task_file(tmp_path):
    snapshot = environment_snapshot(tmp_path / "nope.jsonl")
    assert "tasks_sha256" not in snapshot


def test_git_snapshot(tmp_path):
    try:
        subprocess.run(["git", "--version"], capture_output=True, check=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pytest.skip("git not available")
    assert git_snapshot(tmp_path) == {}
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True, check=True)
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-m", "x"],
        cwd=tmp_path,
        capture_output=True,
        check=True,
    )
    snapshot = git_snapshot(tmp_path)
    assert len(snapshot["commit"]) == 40
    assert snapshot["dirty"] is False
    (tmp_path / "b.txt").write_text("b", encoding="utf-8")
    assert git_snapshot(tmp_path)["dirty"] is True
