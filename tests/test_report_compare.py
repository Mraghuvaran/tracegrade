import json
import re

from typer.testing import CliRunner

from tracegrade import GradeResult, RunResult, TaskResult, compare_runs
from tracegrade.cli import app
from tracegrade.report import comparison_to_html, comparison_verdict
from tracegrade.storage import save_run

runner = CliRunner()


def invoke(args, **kwargs):
    return runner.invoke(app, args, **kwargs)


def make_run(run_id: str, task_scores: dict[str, list[float]]) -> RunResult:
    results = []
    for task_id, scores in task_scores.items():
        for trial, score in enumerate(scores):
            results.append(
                TaskResult(
                    task_id=task_id,
                    trial=trial,
                    grades=[GradeResult("g", score, score >= 0.5)],
                )
            )
    return RunResult(run_id=run_id, results=results)


def make_run_with_pass(
    run_id: str, task_data: dict[str, list[tuple[float, bool]]]
) -> RunResult:
    """Build a run where score and pass/fail are controlled independently."""
    results = []
    for task_id, attempts in task_data.items():
        for trial, (score, passed) in enumerate(attempts):
            results.append(
                TaskResult(
                    task_id=task_id,
                    trial=trial,
                    grades=[GradeResult("g", score, passed)],
                )
            )
    return RunResult(run_id=run_id, results=results)


def test_verdict_significant_regression():
    baseline = make_run("base", {f"t{i}": [1.0] for i in range(6)})
    candidate = make_run("cand", {f"t{i}": [0.0] for i in range(6)})
    verdict = comparison_verdict(compare_runs(baseline, candidate))
    assert verdict.tone == "bad"
    assert verdict.badge == "regression"
    assert verdict.headline.startswith("Significant regression: score and pass rate")
    assert "both clear the reliability bar" in verdict.detail


def test_verdict_significant_improvement():
    baseline = make_run("base", {f"t{i}": [0.0] for i in range(6)})
    candidate = make_run("cand", {f"t{i}": [1.0] for i in range(6)})
    verdict = comparison_verdict(compare_runs(baseline, candidate))
    assert verdict.tone == "good"
    assert verdict.badge == "improvement"
    assert verdict.headline.startswith("Significant improvement: score and pass rate")
    assert "both clear the reliability bar" in verdict.detail


def test_verdict_equivalent():
    # A real but tiny drop that stays inside the default +/-0.05 margin.
    baseline = make_run("base", {f"t{i}": [1.0] for i in range(6)})
    candidate = make_run("cand", {f"t{i}": [0.99] for i in range(6)})
    comparison = compare_runs(baseline, candidate, equivalence_margin=0.05)
    assert comparison.equivalence is not None and comparison.equivalence.equivalent
    verdict = comparison_verdict(comparison)
    assert verdict.tone == "good"
    assert verdict.badge == "equivalent"
    assert verdict.headline.startswith("Equivalent within \u00b10.05")
    assert "Both equivalence tests pass" in verdict.detail


def test_verdict_inconclusive_when_noisy():
    baseline = make_run("base", {f"t{i}": [1.0] for i in range(6)})
    candidate = make_run(
        "cand",
        {
            "t0": [1.0],
            "t1": [0.0],
            "t2": [1.0],
            "t3": [0.0],
            "t4": [1.0],
            "t5": [1.0],
        },
    )
    comparison = compare_runs(baseline, candidate)
    assert not comparison.significant
    assert not comparison.pass_rate_significant
    verdict = comparison_verdict(comparison)
    assert verdict.tone == "warn"
    assert verdict.badge == "inconclusive"
    assert verdict.headline == "Inconclusive: neither metric cleared the reliability bar"
    assert "neither is reliable" in verdict.detail


def test_verdict_inconclusive_when_tests_disagree():
    # The bootstrap can flag a change that the sign-flip test does not confirm.
    baseline = make_run("base", {f"t{i}": [1.0] for i in range(6)})
    candidate = make_run(
        "cand",
        {f"t{i}": [0.9 if i % 2 == 0 else 1.0] for i in range(6)},
    )
    comparison = compare_runs(baseline, candidate)
    assert comparison.significant
    assert comparison.sign_flip_p is not None and comparison.sign_flip_p >= 0.05
    verdict = comparison_verdict(comparison)
    assert verdict.badge == "inconclusive"
    assert "significance tests disagree" in verdict.headline
    assert "mean score bootstrap p=" in verdict.detail


def test_verdict_large_pass_rate_gain_with_flat_score():
    # Same grader score on every task; only the pass/fail verdict changes.
    baseline = make_run_with_pass(
        "base", {f"t{i}": [(0.5, False)] for i in range(6)}
    )
    candidate = make_run_with_pass(
        "cand", {f"t{i}": [(0.5, True)] for i in range(6)}
    )
    comparison = compare_runs(baseline, candidate)
    assert comparison.mean_score_delta == 0.0
    assert comparison.pass_rate_delta == 1.0
    assert comparison.pass_rate_significant
    assert comparison.pass_rate_sign_flip_p is not None
    assert comparison.pass_rate_sign_flip_p < 0.05

    verdict = comparison_verdict(comparison)
    assert verdict.tone == "good"
    assert verdict.badge == "improvement"
    assert verdict.headline == (
        "Significant pass-rate improvement: the candidate solves more tasks"
    )
    assert "Pass rate +100.0 pp" in verdict.detail
    assert "no reliable change" not in verdict.headline.lower()
    assert "no reliable change" not in verdict.detail.lower()


def test_verdict_large_pass_rate_regression_with_flat_score():
    baseline = make_run_with_pass(
        "base", {f"t{i}": [(0.5, True)] for i in range(6)}
    )
    candidate = make_run_with_pass(
        "cand", {f"t{i}": [(0.5, False)] for i in range(6)}
    )
    comparison = compare_runs(baseline, candidate)
    verdict = comparison_verdict(comparison)
    assert verdict.tone == "bad"
    assert verdict.badge == "regression"
    assert verdict.headline == (
        "Significant pass-rate regression: the candidate solves fewer tasks"
    )
    assert "Pass rate -100.0 pp" in verdict.detail


def test_verdict_mixed_direction_is_explicit():
    baseline = make_run_with_pass(
        "base", {f"t{i}": [(0.0, True)] for i in range(6)}
    )
    candidate = make_run_with_pass(
        "cand", {f"t{i}": [(1.0, False)] for i in range(6)}
    )
    comparison = compare_runs(baseline, candidate)
    assert comparison.significant
    assert comparison.pass_rate_significant
    verdict = comparison_verdict(comparison)
    assert verdict.tone == "warn"
    assert verdict.badge == "conflicting"
    assert verdict.headline == (
        "Conflicting signals: mean score improved while pass rate regressed"
    )
    assert "point in opposite directions" in verdict.detail
    assert "Pass rate -100.0 pp" in verdict.detail
    assert "mean score +1.000" in verdict.detail


def test_verdict_to_dict_includes_pass_rate_inference():
    baseline = make_run_with_pass(
        "base", {f"t{i}": [(0.5, False)] for i in range(6)}
    )
    candidate = make_run_with_pass(
        "cand", {f"t{i}": [(0.5, True)] for i in range(6)}
    )
    comparison = compare_runs(baseline, candidate)
    summary = comparison.to_dict()["summary"]
    assert summary["pass_rate_p_value"] == comparison.pass_rate_p_value
    assert summary["pass_rate_significant"] is True
    assert summary["pass_rate_sign_flip_p"] == comparison.pass_rate_sign_flip_p
    assert summary["pass_rate_delta_ci"] == [1.0, 1.0]
    assert summary["pass_rate_equivalence"]["equivalent"] is False
    assert summary["pass_rate_mde"] == comparison.pass_rate_mde


def test_verdict_insufficient_paired_tasks():
    baseline = make_run("base", {"only": [1.0]})
    candidate = make_run("cand", {"only": [0.0]})
    verdict = comparison_verdict(compare_runs(baseline, candidate))
    assert verdict.tone == "muted"
    assert verdict.headline.startswith("Inconclusive")
    assert "needs at least two" in verdict.detail


def test_comparison_html_escapes_task_ids_and_is_self_contained():
    task_id = '<script>alert("x")</script>'
    baseline = make_run("base<&>", {task_id: [1.0], "a&b": [1.0]})
    candidate = make_run('cand"', {task_id: [0.0], "a&b": [1.0]})
    comparison = compare_runs(baseline, candidate)

    page = comparison_to_html(comparison, "base <b>", "cand & \"x\"")

    assert page.startswith("<!doctype html>")
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in page
    assert "<script" not in page.lower()
    assert "a&amp;b" in page
    assert "base &lt;b&gt;" in page
    assert "cand &amp; &quot;x&quot;" in page
    assert "<style>" in page
    assert "<link" not in page.lower()
    assert "<img" not in page.lower()
    assert "http://" not in page and "https://" not in page
    assert "onclick" not in page.lower()
    assert "@media print" in page
    assert "border-left" not in page
    assert 'class="eyebrow"' not in page
    assert "data-label=\"Bootstrap p\"" in page


def test_comparison_html_decision_strip_and_tables():
    baseline = make_run("base", {f"t{i}": [1.0] for i in range(6)})
    candidate = make_run("cand", {f"t{i}": [0.0] for i in range(6)})
    page = comparison_to_html(compare_runs(baseline, candidate), "base", "cand")

    for label in (
        "Bootstrap p",
        "Sign-flip p",
        "MDE",
        "TOST",
        "Pass rate",
    ):
        assert f">{label}<" in page or f">{label} (" in page
    assert "Significant regression: score and pass rate both fell" in page
    assert "not equivalent" in page
    assert "TOST (\u00b10.05)" in page
    assert "Statistical evidence" in page
    assert "paired task(s)" in page
    assert "Mean score" in page
    assert "Error rate" in page
    assert "Latency p95" in page
    assert "Tokens" in page
    assert "Δ pass" in page and "Δ score" in page
    assert "How to read this" in page
    assert "null result" in page
    assert page.count("<caption") == 3
    assert page.count('scope="col"') == 16
    assert page.count('data-label="Bootstrap p"') == 2
    assert page.count('data-label="Sign-flip p"') == 2
    assert page.count('data-label="TOST"') == 2
    assert re.search(r"Generated \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC", page)


def test_comparison_html_shows_pass_rate_evidence():
    baseline = make_run_with_pass(
        "base", {f"t{i}": [(0.5, False)] for i in range(6)}
    )
    candidate = make_run_with_pass(
        "cand", {f"t{i}": [(0.5, True)] for i in range(6)}
    )
    comparison = compare_runs(baseline, candidate)
    page = comparison_to_html(comparison, "base", "cand")

    assert "Significant pass-rate improvement" in page
    assert "Pass rate +100.0 pp" in page
    pass_row = page.split('<th scope="row">Pass rate</th>', 1)[1].split("</tr>", 1)[0]
    assert f"{comparison.pass_rate_p_value:.3f}" in pass_row
    assert f"{comparison.pass_rate_sign_flip_p:.3f}" in pass_row
    assert "\u00b10.0 pp" in pass_row
    assert "not equivalent" in pass_row


def test_comparison_html_status_badges_cover_all_five_states():
    baseline = make_run("base", {"reg": [1.0], "imp": [0.0], "same": [1.0], "gone": [1.0]})
    candidate = make_run("cand", {"reg": [0.0], "imp": [1.0], "same": [1.0], "new": [1.0]})
    page = comparison_to_html(compare_runs(baseline, candidate), "base", "cand")

    for status in ("regressed", "improved", "unchanged", "added", "removed"):
        assert f'class="badge status-{status}"' in page
        assert f">{status}</span>" in page


def test_report_compare_cli_writes_html(tmp_path):
    baseline = make_run("cli-base", {f"t{i}": [1.0] for i in range(6)})
    candidate = make_run("cli-cand", {f"t{i}": [0.0] for i in range(6)})
    baseline_path = save_run(baseline, tmp_path / "baseline.json")
    candidate_path = save_run(candidate, tmp_path / "candidate.json")
    out = tmp_path / "comparison.html"
    markdown = tmp_path / "comparison.md"
    payload_path = tmp_path / "comparison.json"

    result = invoke(
        [
            "report",
            str(candidate_path),
            "--compare",
            str(baseline_path),
            "--html",
            str(out),
            "--markdown",
            str(markdown),
            "--json",
            str(payload_path),
            "--quiet",
        ]
    )

    assert result.exit_code == 0, result.output
    assert str(out) in result.output
    page = out.read_text(encoding="utf-8")
    assert "<!doctype html>" in page
    assert "cli-base" in page and "cli-cand" in page
    assert "Significant regression: score and pass rate both fell" in page
    assert "# Tracegrade comparison" in markdown.read_text(encoding="utf-8")
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    assert payload["summary"]["regressions"] == 6
    assert payload["tasks"][0]["status"] == "regressed"

    stdout = invoke(["report", str(candidate_path), "--compare", str(baseline_path)])
    assert stdout.exit_code == 0, stdout.output
    assert "Decision:" in stdout.output
    assert "Significant regression" in stdout.output


def test_report_compare_cli_rejects_missing_baseline(tmp_path):
    run = make_run("only", {"a": [1.0]})
    path = save_run(run, tmp_path / "run.json")
    result = invoke(
        ["report", str(path), "--compare", str(tmp_path / "missing.json"), "--quiet"]
    )
    assert result.exit_code == 2
