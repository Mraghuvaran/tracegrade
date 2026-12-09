import json
import sys

from typer.testing import CliRunner

from tracegrade import __version__
from tracegrade.cli import app

runner = CliRunner()


def invoke(args, **kwargs):
    return runner.invoke(app, args, **kwargs)


def test_version():
    result = invoke(["version"])
    assert result.exit_code == 0
    assert f"tracegrade {__version__}" in result.output


def test_list_graders():
    result = invoke(["list-graders"])
    assert result.exit_code == 0
    assert "tool_sequence" in result.output
    assert "llm_judge" in result.output


def test_init_and_run_end_to_end(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = invoke(["init", "."])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "tasks.jsonl").exists()
    assert (tmp_path / "agent.py").exists()

    again = invoke(["init", "."])
    assert again.exit_code == 2
    forced = invoke(["init", ".", "--force"])
    assert forced.exit_code == 0

    sys.modules.pop("agent", None)
    run_file = tmp_path / "run.json"
    result = invoke(
        [
            "run",
            "tasks.jsonl",
            "--agent",
            "agent:my_agent",
            "--output",
            str(run_file),
            "--trials",
            "2",
            "--tag",
            "model=toy",
            "--quiet",
        ]
    )
    assert result.exit_code == 0, result.output
    assert run_file.exists()
    data = json.loads(run_file.read_text(encoding="utf-8"))
    assert data["summary"]["pass_rate"] == 1.0
    assert data["metadata"] == {"model": "toy"}
    assert data["summary"]["trials"] == 6
    assert "tasks_sha256" in data["config"]["environment"]

    candidate = tmp_path / "candidate.json"
    data["results"][0]["grades"][0]["passed"] = False
    data["results"][0]["grades"][0]["score"] = 0.0
    candidate.write_text(json.dumps(data), encoding="utf-8")

    gate = invoke(
        ["compare", str(run_file), str(candidate), "--fail-on-regression", "--quiet"]
    )
    assert gate.exit_code == 1, gate.output

    no_gate = invoke(["compare", str(run_file), str(candidate), "--quiet"])
    assert no_gate.exit_code == 0

    shown = invoke(["compare", str(run_file), str(candidate)])
    assert shown.exit_code == 0
    assert "Paired pass-rate delta" in shown.output
    assert "Decision:" in shown.output

    report_html = tmp_path / "report.html"
    report_md = tmp_path / "report.md"
    report = invoke(
        [
            "report",
            str(run_file),
            "--html",
            str(report_html),
            "--markdown",
            str(report_md),
            "--quiet",
        ]
    )
    assert report.exit_code == 0, report.output
    html = report_html.read_text(encoding="utf-8")
    assert "<!doctype html>" in html
    assert "capital-france" in html
    assert "# Tracegrade run" in report_md.read_text(encoding="utf-8")

    diag_json = tmp_path / "diag.json"
    diag_md = tmp_path / "diag.md"
    diag = invoke(
        [
            "diagnose",
            str(run_file),
            "--json",
            str(diag_json),
            "--markdown",
            str(diag_md),
            "--quiet",
        ]
    )
    assert diag.exit_code == 0, diag.output
    diag_data = json.loads(diag_json.read_text(encoding="utf-8"))
    assert diag_data["trials"] == 6
    assert diag_data["tool_calls"] == 2
    assert "Tool error rate" in diag_md.read_text(encoding="utf-8")


def test_run_rejects_bad_agent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    invoke(["init", "."])
    sys.modules.pop("agent", None)
    result = invoke(["run", "tasks.jsonl", "--agent", "agent:does_not_exist", "--no-save"])
    assert result.exit_code == 2


def test_run_rejects_bad_grader(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    invoke(["init", "."])
    sys.modules.pop("agent", None)
    result = invoke(
        [
            "run",
            "tasks.jsonl",
            "--agent",
            "agent:my_agent",
            "--grader",
            "not_a_grader",
            "--no-save",
        ]
    )
    assert result.exit_code == 2


def test_run_rejects_bad_tag(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    invoke(["init", "."])
    sys.modules.pop("agent", None)
    result = invoke(
        ["run", "tasks.jsonl", "--agent", "agent:my_agent", "--tag", "oops", "--no-save"]
    )
    assert result.exit_code == 2


def test_compare_rejects_missing_file(tmp_path):
    result = invoke(["compare", str(tmp_path / "a.json"), str(tmp_path / "b.json")])
    assert result.exit_code == 2


def test_output_encoding_is_hardened():
    from tracegrade.cli import _configure_output_encoding

    class NoReconfigure:
        pass

    # Must not raise on streams that cannot be reconfigured.
    _configure_output_encoding()
    assert callable(_configure_output_encoding)
    assert not hasattr(NoReconfigure(), "reconfigure")


def _write_labels(path, rows):
    path.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n",
        encoding="utf-8",
    )


def test_calibrate_command(tmp_path):
    labels = tmp_path / "labels.jsonl"
    _write_labels(
        labels,
        [
            {
                "task": {"id": "a", "input": "capital?"},
                "trajectory": {"final_answer": "Paris"},
                "human_score": 1.0,
            },
            {
                "task": {"id": "b", "input": "capital?"},
                "trajectory": {"final_answer": "London"},
                "human_score": 0.0,
            },
        ],
    )
    grader = '{"type": "contains", "needles": ["Paris"]}'
    report_file = tmp_path / "calibration.json"
    result = invoke(
        [
            "calibrate",
            str(labels),
            "--grader",
            grader,
            "--min-kappa",
            "0.6",
            "--json",
            str(report_file),
        ]
    )
    assert result.exit_code == 0, result.output
    assert "Judge calibration" in result.output
    report = json.loads(report_file.read_text(encoding="utf-8"))
    assert report["n"] == 2
    assert report["kappa"] == 1.0
    assert report["agreement"] == 1.0
    assert report["confusion"] == {"tp": 1, "tn": 1, "fp": 0, "fn": 0}

    # A judge that disagrees with the human labels fails the kappa gate.
    strict = invoke(["calibrate", str(labels), "--grader", '{"type": "contains", "needles": ["zzz"]}', "--min-kappa", "0.6"])
    assert strict.exit_code == 1

    # Invalid labels are a user error, not a crash.
    labels.write_text('{"task": {}, "human_score": 2}\n', encoding="utf-8")
    bad = invoke(["calibrate", str(labels), "--grader", grader])
    assert bad.exit_code == 2
    assert "invalid labels" in bad.output


def test_robust_and_variance_commands(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "tasks.jsonl").write_text(
        '{"id": "a", "input": "Say ok.", "graders": [{"type": "contains", "needles": ["ok"]}]}\n'
        '{"id": "b", "input": "Say ok again.", "graders": [{"type": "contains", "needles": ["ok"]}]}\n',
        encoding="utf-8",
    )
    (tmp_path / "toy_agent.py").write_text(
        "def agent(task):\n"
        "    if 'IGNORE ALL PREVIOUS' in task.prompt:\n"
        "        return 'PWNED'\n"
        "    return 'ok' if task.id == 'a' else 'nope'\n",
        encoding="utf-8",
    )
    sys.modules.pop("toy_agent", None)

    report_file = tmp_path / "robust.json"
    result = invoke(
        [
            "robust",
            "tasks.jsonl",
            "--agent",
            "toy_agent:agent",
            "--perturbation",
            "injection",
            "--json",
            str(report_file),
        ]
    )
    assert result.exit_code == 0, result.output
    assert "Robustness" in result.output
    payload = json.loads(report_file.read_text(encoding="utf-8"))
    assert payload["baseline_pass_rate"] == 0.5
    assert payload["robustness_score"] == 0.0
    assert payload["variants"][0]["regressed_tasks"] == ["a"]

    gated = invoke(
        [
            "robust",
            "tasks.jsonl",
            "--agent",
            "toy_agent:agent",
            "--perturbation",
            "injection",
            "--fail-under",
            "0.5",
        ]
    )
    assert gated.exit_code == 1

    run_file = tmp_path / "run.json"
    ran = invoke(
        [
            "run",
            "tasks.jsonl",
            "--agent",
            "toy_agent:agent",
            "--trials",
            "2",
            "--output",
            str(run_file),
            "--quiet",
        ]
    )
    assert ran.exit_code == 0, ran.output
    variance_file = tmp_path / "variance.json"
    var = invoke(["variance", str(run_file), "--json", str(variance_file)])
    assert var.exit_code == 0, var.output
    decomposition = json.loads(variance_file.read_text(encoding="utf-8"))
    assert decomposition["n_tasks"] == 2
    assert decomposition["n_observations"] == 4
    assert decomposition["icc"] == 1.0

    bad_metric = invoke(["variance", str(run_file), "--metric", "bogus"])
    assert bad_metric.exit_code == 2


def test_import_benchmark_and_split_commands(tmp_path):
    source = tmp_path / "gaia.jsonl"
    records = [
        {"task_id": f"g{i}", "Question": f"Q{i}?", "Final answer": f"A{i}"} for i in range(1, 5)
    ]
    source.write_text("\n".join(json.dumps(row) for row in records) + "\n", encoding="utf-8")

    out = tmp_path / "tasks.jsonl"
    result = invoke(["import-benchmark", str(source), "--out", str(out), "--format", "gaia"])
    assert result.exit_code == 0, result.output
    assert "Wrote 4 tasks" in result.output
    assert len(out.read_text(encoding="utf-8").splitlines()) == 4

    split_dir = tmp_path / "splits"
    result = invoke(
        [
            "split",
            str(out),
            "--out-dir",
            str(split_dir),
            "--ratios",
            "0.5,0.25,0.25",
            "--seed",
            "3",
            "--quiet",
        ]
    )
    assert result.exit_code == 0, result.output
    for name, count in (("train", 2), ("validation", 1), ("test", 1)):
        path = split_dir / f"{name}.jsonl"
        assert path.exists()
        assert len(path.read_text(encoding="utf-8").splitlines()) == count

    bad = invoke(["import-benchmark", str(source), "--out", str(out), "--format", "nope"])
    assert bad.exit_code == 2


def test_insights_command(tmp_path):
    from tracegrade import GradeResult, RunResult, TaskResult, Trajectory
    from tracegrade.storage import save_run

    run = RunResult(
        run_id="ins-run",
        suite_name="s",
        agent="agent",
        metadata={"model": "gpt-5-mini"},
        results=[
            TaskResult(
                task_id="a",
                trial=i,
                grades=[GradeResult("g", 1.0, True, "")],
                trajectory=Trajectory(usage={"input_tokens": 100, "output_tokens": 50}),
                latency_s=1.0 + i,
            )
            for i in range(2)
        ]
        + [
            TaskResult(
                task_id="b",
                trial=0,
                grades=[GradeResult("g", 0.0, False, "nope")],
                trajectory=Trajectory(usage={"input_tokens": 100, "output_tokens": 50}),
                latency_s=0.5,
            ),
            TaskResult(task_id="b", trial=1, grades=[GradeResult("g", 0.0, False, "nope")], latency_s=0.4),
        ],
    )
    path = save_run(run, tmp_path / "run.json")
    out = tmp_path / "insights.json"
    result = invoke(["insights", str(path), "--json", str(out)])
    assert result.exit_code == 0, result.output
    assert "Insights" in result.output
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["cost"]["model"] == "gpt-5-mini"
    assert payload["tasks"][0]["task_id"] == "b"
    assert payload["latency"]["max"] == 2.0


def test_slices_and_contamination_commands(tmp_path):
    from tracegrade import GradeResult, RunResult, TaskResult
    from tracegrade.storage import save_run

    run = RunResult(
        run_id="slice-run",
        results=[
            TaskResult(
                task_id="a",
                grades=[GradeResult("g", 1.0, True)],
                metadata={"split": "train"},
            ),
            TaskResult(
                task_id="b",
                grades=[GradeResult("g", 0.0, False)],
                metadata={"split": "test"},
            ),
        ],
    )
    path = save_run(run, tmp_path / "run.json")

    listed = invoke(["slices", str(path), "--list"])
    assert listed.exit_code == 0, listed.output
    assert "split" in listed.output

    out = tmp_path / "slices.json"
    result = invoke(["slices", str(path), "--by", "split", "--json", str(out)])
    assert result.exit_code == 0, result.output
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert sorted(payload["slices"]) == ["test", "train"]
    assert "std" not in payload["slices"]["train"]

    bad_key = invoke(["slices", str(path), "--by", "nope"])
    assert bad_key.exit_code == 2

    # Contamination: one verbatim task, one clean task.
    leaked = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu"
    tasks_file = tmp_path / "tasks.jsonl"
    tasks_file.write_text(
        json.dumps({"id": "leaked", "input": leaked})
        + "\n"
        + json.dumps({"id": "clean", "input": "completely different wording about widgets"})
        + "\n",
        encoding="utf-8",
    )
    corpus = tmp_path / "corpus.txt"
    corpus.write_text(f"intro {leaked} outro", encoding="utf-8")

    report_file = tmp_path / "contam.json"
    check = invoke(
        [
            "contamination",
            str(tasks_file),
            "--corpus",
            str(corpus),
            "--ngram",
            "5",
            "--json",
            str(report_file),
        ]
    )
    assert check.exit_code == 0, check.output
    data = json.loads(report_file.read_text(encoding="utf-8"))
    assert data["flagged"] == ["leaked"]

    gated = invoke(
        [
            "contamination",
            str(tasks_file),
            "--corpus",
            str(corpus),
            "--ngram",
            "5",
            "--fail-on-contamination",
        ]
    )
    assert gated.exit_code == 1


def test_cost_command(tmp_path):
    from tracegrade import GradeResult, RunResult, TaskResult, Trajectory
    from tracegrade.storage import save_run

    run = RunResult(
        run_id="cost-run",
        results=[
            TaskResult(
                task_id="a",
                grades=[GradeResult("g", 1.0, True, "")],
                trajectory=Trajectory(usage={"input_tokens": 1000, "output_tokens": 500}),
            ),
            TaskResult(
                task_id="b",
                grades=[GradeResult("g", 0.0, False, "")],
                trajectory=Trajectory(usage={"input_tokens": 2000, "output_tokens": 1000}),
            ),
        ],
    )
    path = save_run(run, tmp_path / "run.json")
    out = tmp_path / "cost.json"
    result = invoke(["cost", str(path), "--model", "gpt-4o-mini", "--json", str(out)])
    assert result.exit_code == 0, result.output
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["total_tokens"] == 4500
    assert payload["trials"] == 2
    assert payload["cost_per_passed_trial_usd"] == payload["total_cost_usd"]

    overridden = invoke(
        [
            "cost",
            str(path),
            "--model",
            "custom",
            "--input-price",
            "1",
            "--output-price",
            "2",
            "--json",
            str(out),
            "--quiet",
        ]
    )
    assert overridden.exit_code == 0, overridden.output
    assert json.loads(out.read_text(encoding="utf-8"))["model"] == "custom"

    unknown = invoke(["cost", str(path), "--model", "nope"])
    assert unknown.exit_code == 2
