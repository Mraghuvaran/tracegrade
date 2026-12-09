"""Human and machine reports: console tables, Markdown and HTML.

The HTML report is a single self-contained file (inline CSS, no JavaScript) so
it can be attached to a CI artifact or opened straight from disk.
"""

from __future__ import annotations

import html
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from .compare import ADDED, IMPROVED, REGRESSED, REMOVED, UNCHANGED, Comparison
from .diagnostics import RunDiagnostics
from .inference import EquivalenceResult
from .models import RunResult

STATUS_STYLE = {
    REGRESSED: "bold red",
    IMPROVED: "bold green",
    ADDED: "bold cyan",
    REMOVED: "bold yellow",
    UNCHANGED: "dim",
}


def _pct(value: float | None, digits: int = 1) -> str:
    return "n/a" if value is None else f"{value * 100:.{digits}f}%"


def _signed(value: float | None, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    return f"{value:+.{digits}f}"


def _console(console: Console | None) -> Console:
    return console or Console()


# --------------------------------------------------------------------------- #
# Console
# --------------------------------------------------------------------------- #


def print_run(run: RunResult, console: Console | None = None, max_tasks: int = 50) -> None:
    """Print a run summary and per-task table."""
    console = _console(console)
    summary = run.summary()
    pass_low, pass_high = summary["pass_rate_ci"]
    score_low, score_high = summary["mean_score_ci"]

    table = Table(title=f"tracegrade - {run.suite_name} - {run.run_id}", title_justify="left")
    table.add_column("Metric", style="bold")
    table.add_column("Value")
    table.add_row("Agent", escape(run.agent))
    table.add_row("Tasks / trials", f"{summary['tasks']} / {summary['trials']}")
    table.add_row(
        "Pass rate",
        f"{_pct(summary['pass_rate'])}  [dim]95% CI {_pct(pass_low)} - {_pct(pass_high)}[/dim]",
    )
    table.add_row("pass@k / pass^k", f"{_pct(summary['pass_at_k'])} / {_pct(summary['pass_hat_k'])}")
    table.add_row(
        "Mean score",
        f"{summary['mean_score']:.3f}  [dim]95% CI {score_low:.3f} - {score_high:.3f}[/dim]",
    )
    table.add_row("Errors", _pct(summary["error_rate"]))
    table.add_row("Latency p50 / p95", f"{summary['latency_p50_s']:.2f}s / {summary['latency_p95_s']:.2f}s")
    table.add_row("Tokens", f"{summary['total_tokens']:,}")
    table.add_row("Tool calls", f"{summary['total_tool_calls']:,}")
    table.add_row("Duration", f"{run.duration_s:.2f}s")
    console.print(table)

    aggregates = run.task_aggregates()
    if not aggregates:
        return
    tasks = Table(title="Tasks", title_justify="left")
    tasks.add_column("Task")
    tasks.add_column("Trials", justify="right")
    tasks.add_column("Pass", justify="right")
    tasks.add_column("Score", justify="right")
    tasks.add_column("Latency", justify="right")
    tasks.add_column("Tools", justify="right")
    tasks.add_column("Status")
    for index, aggregate in enumerate(aggregates.values()):
        if index >= max_tasks:
            console.print(f"[dim]... {len(aggregates) - max_tasks} more tasks not shown[/dim]")
            break
        attempts = [r for r in run.results if r.task_id == aggregate.task_id]
        latency = sum(r.latency_s for r in attempts) / len(attempts) if attempts else 0.0
        tools = sum(len(r.trajectory.tool_calls) for r in attempts)
        errors = aggregate.errors
        status = f"[red]{errors} error(s)[/red]" if errors else "[green]ok[/green]"
        tasks.add_row(
            escape(aggregate.task_id),
            str(aggregate.trials),
            f"{aggregate.passes}/{aggregate.trials}",
            f"{aggregate.mean_score:.2f}",
            f"{latency:.2f}s",
            str(tools),
            status,
        )
    console.print(tasks)


def print_comparison(comparison: Comparison, console: Console | None = None) -> None:
    """Print a run-to-run diff with regressions highlighted."""
    console = _console(console)
    summary = Table(
        title=(
            f"tracegrade compare - threshold {comparison.threshold:g} - "
            f"{comparison.baseline_run_id} -> {comparison.candidate_run_id}"
        ),
        title_justify="left",
    )
    summary.add_column("Metric", style="bold")
    summary.add_column("Baseline")
    summary.add_column("Candidate")
    summary.add_column("Delta")
    summary.add_row(
        "Pass rate",
        _pct(comparison.baseline_pass_rate),
        _pct(comparison.candidate_pass_rate),
        _signed(comparison.pass_rate_delta),
    )
    summary.add_row(
        "Mean score",
        f"{comparison.baseline_mean_score:.3f}",
        f"{comparison.candidate_mean_score:.3f}",
        _signed(comparison.mean_score_delta),
    )
    summary.add_row(
        "Error rate",
        _pct(comparison.baseline_error_rate),
        _pct(comparison.candidate_error_rate),
        _signed(comparison.candidate_error_rate - comparison.baseline_error_rate),
    )
    summary.add_row(
        "Latency p95",
        f"{comparison.baseline_latency_p95:.2f}s",
        f"{comparison.candidate_latency_p95:.2f}s",
        _signed(comparison.candidate_latency_p95 - comparison.baseline_latency_p95, 2),
    )
    summary.add_row(
        "Tokens",
        f"{comparison.baseline_total_tokens:,}",
        f"{comparison.candidate_total_tokens:,}",
        _signed(comparison.candidate_total_tokens - comparison.baseline_total_tokens, 0),
    )
    console.print(summary)

    if comparison.score_delta_ci is not None:
        low, high = comparison.score_delta_ci
        verdict = "significant" if comparison.significant else "not significant"
        console.print(
            f"Paired score delta [bold]{_signed(comparison.mean_score_delta)}[/bold] "
            f"[dim]95% CI {_signed(low)} to {_signed(high)} - p={comparison.p_value:.3f} "
            f"({verdict}) - MDE {comparison.mde:.2f} over {comparison.paired_tasks} tasks[/dim]"
        )
        if comparison.sign_flip_p is not None:
            console.print(f"[dim]Sign-flip permutation p={comparison.sign_flip_p:.3f}[/dim]")
        equivalence = comparison.equivalence
        if equivalence is not None:
            verdict = (
                f"[green]equivalent within +/-{equivalence.margin:.2f}[/green]"
                if equivalence.equivalent
                else f"[yellow]not equivalent within +/-{equivalence.margin:.2f}[/yellow]"
            )
            console.print(
                f"TOST {verdict} [dim](p={equivalence.p_value:.3f}, "
                f"90% CI {_signed(equivalence.ci[0])} to {_signed(equivalence.ci[1])})[/dim]"
            )

    if comparison.pass_rate_delta_ci is not None:
        low, high = comparison.pass_rate_delta_ci
        verdict = (
            "significant" if comparison.pass_rate_significant else "not significant"
        )
        console.print(
            f"Paired pass-rate delta [bold]{_signed(comparison.pass_rate_delta)}[/bold] "
            f"[dim]95% CI {_signed(low)} to {_signed(high)} - "
            f"p={comparison.pass_rate_p_value:.3f} ({verdict}) - "
            f"MDE {comparison.pass_rate_mde:.2f} over {comparison.paired_tasks} tasks[/dim]"
        )
        if comparison.pass_rate_sign_flip_p is not None:
            console.print(
                f"[dim]Pass-rate sign-flip p={comparison.pass_rate_sign_flip_p:.3f}[/dim]"
            )

    counts = (
        f"[bold red]{len(comparison.regressions)} regressed[/bold red] | "
        f"[bold green]{len(comparison.improvements)} improved[/bold green] | "
        f"{len(comparison.unchanged)} unchanged | "
        f"{len(comparison.added)} added | {len(comparison.removed)} removed"
    )
    console.print(counts)

    if not comparison.deltas:
        return
    table = Table(title="Task deltas", title_justify="left")
    table.add_column("Task")
    table.add_column("Baseline pass", justify="right")
    table.add_column("Candidate pass", justify="right")
    table.add_column("Δ pass", justify="right")
    table.add_column("Δ score", justify="right")
    table.add_column("Status")
    ordered = sorted(
        comparison.deltas,
        key=lambda d: (d.status == UNCHANGED, d.status != REGRESSED, d.task_id),
    )
    for delta in ordered:
        style = STATUS_STYLE.get(delta.status, "")
        table.add_row(
            escape(delta.task_id),
            _pct(delta.baseline_pass_rate),
            _pct(delta.candidate_pass_rate),
            _signed(delta.pass_delta),
            _signed(delta.score_delta),
            f"[{style}]{delta.status}[/{style}]" if style else delta.status,
        )
    console.print(table)


# --------------------------------------------------------------------------- #
# Decision
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ComparisonVerdict:
    """A plain-language decision plus the detail that supports it."""

    tone: str
    badge: str
    headline: str
    detail: str


def _metric_direction(value: float) -> int:
    if abs(value) < 1e-12:
        return 0
    return 1 if value > 0 else -1


def _score_change(comparison: Comparison) -> str:
    text = f"mean score {_signed(comparison.mean_score_delta)}"
    if comparison.score_delta_ci is not None:
        low, high = comparison.score_delta_ci
        text += f" (95% CI {_signed(low)} to {_signed(high)})"
    return text


def _pass_rate_change(comparison: Comparison) -> str:
    text = f"pass rate {comparison.pass_rate_delta * 100:+.1f} pp"
    if comparison.pass_rate_delta_ci is not None:
        low, high = comparison.pass_rate_delta_ci
        text += f" (95% CI {low * 100:+.1f} to {high * 100:+.1f} pp)"
    return text


def _capitalized(text: str) -> str:
    return text[:1].upper() + text[1:]


def _metric_is_reliable(significant: bool, flip_p: float | None, paired: int) -> bool:
    return paired > 1 and significant and (flip_p is None or flip_p < 0.05)


def _metric_state(
    reliable: bool, direction: int, equivalence: EquivalenceResult | None
) -> str:
    if equivalence is not None and equivalence.equivalent:
        return "equivalent"
    if reliable and direction > 0:
        return "improved"
    if reliable and direction < 0:
        return "regressed"
    return "inconclusive"


def comparison_verdict(comparison: Comparison) -> ComparisonVerdict:
    """Classify a comparison into a decision a reader can act on.

    Both mean score and pass rate are considered. A metric is "reliable" only
    when the bootstrap test says p < 0.05 *and* the distribution-free sign-flip
    test agrees. TOST equivalence wins only when both metrics are equivalent;
    one equivalent metric cannot hide a reliable change in the other.
    """
    n = comparison.paired_tasks
    pass_change = _pass_rate_change(comparison)
    score_change = _score_change(comparison)
    score_equivalence = comparison.equivalence
    pass_equivalence = comparison.pass_rate_equivalence

    score_reliable = _metric_is_reliable(
        comparison.significant, comparison.sign_flip_p, n
    )
    pass_reliable = _metric_is_reliable(
        comparison.pass_rate_significant, comparison.pass_rate_sign_flip_p, n
    )
    score_state = _metric_state(
        score_reliable,
        _metric_direction(comparison.mean_score_delta),
        score_equivalence,
    )
    pass_state = _metric_state(
        pass_reliable,
        _metric_direction(comparison.pass_rate_delta),
        pass_equivalence,
    )

    if n < 2:
        return ComparisonVerdict(
            "muted",
            "insufficient data",
            "Inconclusive: too few paired tasks to decide",
            f"Only {n} paired task(s) are shared between the runs; inference needs at least two.",
        )

    if score_state == "equivalent" and pass_state == "equivalent":
        margin = score_equivalence.margin if score_equivalence else pass_equivalence.margin
        return ComparisonVerdict(
            "good",
            "equivalent",
            f"Equivalent within \u00b1{margin:.2f}: no meaningful change",
            f"{_capitalized(pass_change)} and {score_change} across {n} paired tasks. "
            f"Both equivalence tests pass at the \u00b1{margin:.2f} margin.",
        )

    if score_state == "improved" and pass_state == "improved":
        return ComparisonVerdict(
            "good",
            "improvement",
            "Significant improvement: score and pass rate both rose",
            f"{_capitalized(pass_change)} and {score_change} across {n} paired tasks; "
            "both clear the reliability bar.",
        )
    if score_state == "regressed" and pass_state == "regressed":
        return ComparisonVerdict(
            "bad",
            "regression",
            "Significant regression: score and pass rate both fell",
            f"{_capitalized(pass_change)} and {score_change} across {n} paired tasks; "
            "both clear the reliability bar.",
        )
    if score_state == "improved" and pass_state == "regressed":
        return ComparisonVerdict(
            "warn",
            "conflicting",
            "Conflicting signals: mean score improved while pass rate regressed",
            f"{_capitalized(pass_change)} and {score_change} across {n} paired tasks; "
            "both are reliable but point in opposite directions.",
        )
    if score_state == "regressed" and pass_state == "improved":
        return ComparisonVerdict(
            "warn",
            "conflicting",
            "Conflicting signals: pass rate improved while mean score regressed",
            f"{_capitalized(pass_change)} and {score_change} across {n} paired tasks; "
            "both are reliable but point in opposite directions.",
        )

    if pass_state == "improved":
        other = (
            f"{_capitalized(score_change)} is equivalent within "
            f"\u00b1{score_equivalence.margin:.2f}."
            if score_state == "equivalent" and score_equivalence is not None
            else f"{_capitalized(score_change)} is inconclusive."
        )
        return ComparisonVerdict(
            "good",
            "improvement",
            "Significant pass-rate improvement: the candidate solves more tasks",
            f"{_capitalized(pass_change)} across {n} paired tasks clears the reliability "
            f"bar. {other}",
        )
    if pass_state == "regressed":
        other = (
            f"{_capitalized(score_change)} is equivalent within "
            f"\u00b1{score_equivalence.margin:.2f}."
            if score_state == "equivalent" and score_equivalence is not None
            else f"{_capitalized(score_change)} is inconclusive."
        )
        return ComparisonVerdict(
            "bad",
            "regression",
            "Significant pass-rate regression: the candidate solves fewer tasks",
            f"{_capitalized(pass_change)} across {n} paired tasks clears the reliability "
            f"bar. {other}",
        )
    if score_state == "improved":
        other = (
            f"{_capitalized(pass_change)} is equivalent within "
            f"\u00b1{pass_equivalence.margin:.2f}."
            if pass_state == "equivalent" and pass_equivalence is not None
            else f"{_capitalized(pass_change)} is inconclusive."
        )
        return ComparisonVerdict(
            "good",
            "improvement",
            "Significant score improvement: the candidate grades higher",
            f"{_capitalized(score_change)} across {n} paired tasks clears the reliability "
            f"bar. {other}",
        )
    if score_state == "regressed":
        other = (
            f"{_capitalized(pass_change)} is equivalent within "
            f"\u00b1{pass_equivalence.margin:.2f}."
            if pass_state == "equivalent" and pass_equivalence is not None
            else f"{_capitalized(pass_change)} is inconclusive."
        )
        return ComparisonVerdict(
            "bad",
            "regression",
            "Significant score regression: the candidate grades lower",
            f"{_capitalized(score_change)} across {n} paired tasks clears the reliability "
            f"bar. {other}",
        )

    disagreements = []
    if (
        comparison.p_value < 0.05
        and comparison.sign_flip_p is not None
        and comparison.sign_flip_p >= 0.05
    ):
        disagreements.append(
            (
                "mean score",
                comparison.p_value,
                comparison.sign_flip_p,
            )
        )
    if (
        comparison.pass_rate_p_value < 0.05
        and comparison.pass_rate_sign_flip_p is not None
        and comparison.pass_rate_sign_flip_p >= 0.05
    ):
        disagreements.append(
            (
                "pass rate",
                comparison.pass_rate_p_value,
                comparison.pass_rate_sign_flip_p,
            )
        )
    if disagreements:
        names = " and ".join(name for name, _, _ in disagreements)
        tests = "; ".join(
            f"{name} bootstrap p={p_value:.3f} vs sign-flip p={flip:.3f}"
            for name, p_value, flip in disagreements
        )
        return ComparisonVerdict(
            "warn",
            "inconclusive",
            "Inconclusive: the significance tests disagree",
            f"{_capitalized(pass_change)} and {score_change} across {n} paired tasks. "
            f"The tests disagree for {names} ({tests}); treat the result as noise.",
        )

    if score_state == "equivalent" and pass_state == "inconclusive":
        return ComparisonVerdict(
            "warn",
            "inconclusive",
            "Inconclusive: mean score is equivalent, pass rate is unresolved",
            f"{_capitalized(score_change)} and {pass_change} across {n} paired tasks. "
            f"Only the mean score is equivalent within \u00b1{score_equivalence.margin:.2f}; "
            "the pass rate has not been shown equivalent.",
        )
    if pass_state == "equivalent" and score_state == "inconclusive":
        return ComparisonVerdict(
            "warn",
            "inconclusive",
            "Inconclusive: pass rate is equivalent, mean score is unresolved",
            f"{_capitalized(pass_change)} and {score_change} across {n} paired tasks. "
            f"Only the pass rate is equivalent within \u00b1{pass_equivalence.margin:.2f}; "
            "the mean score has not been shown equivalent.",
        )

    return ComparisonVerdict(
        "warn",
        "inconclusive",
        "Inconclusive: neither metric cleared the reliability bar",
        f"{_capitalized(pass_change)} and {score_change} across {n} paired tasks; "
        "neither is reliable at this sample size.",
    )


# --------------------------------------------------------------------------- #
# Markdown
# --------------------------------------------------------------------------- #


def run_to_markdown(run: RunResult) -> str:
    """Render a run as a GitHub-flavored Markdown report."""
    summary = run.summary()
    pass_low, pass_high = summary["pass_rate_ci"]
    lines = [
        f"# Tracegrade run `{run.run_id}`",
        "",
        f"**Suite:** {run.suite_name}  ",
        f"**Agent:** `{run.agent}`  ",
        f"**Started:** {run.started_at}  ",
        f"**Duration:** {run.duration_s:.2f}s",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Tasks / trials | {summary['tasks']} / {summary['trials']} |",
        f"| Pass rate | {_pct(summary['pass_rate'])} (95% CI {_pct(pass_low)} – {_pct(pass_high)}) |",
        f"| pass@k / pass^k | {_pct(summary['pass_at_k'])} / {_pct(summary['pass_hat_k'])} |",
        f"| Mean score | {summary['mean_score']:.3f} |",
        f"| Errors | {_pct(summary['error_rate'])} |",
        f"| Latency p50 / p95 | {summary['latency_p50_s']:.2f}s / {summary['latency_p95_s']:.2f}s |",
        f"| Tokens | {summary['total_tokens']:,} |",
        "",
        "## Tasks",
        "",
        "| Task | Trials | Pass | Mean score |",
        "| --- | ---: | ---: | ---: |",
    ]
    for aggregate in run.task_aggregates().values():
        lines.append(
            f"| `{aggregate.task_id}` | {aggregate.trials} | "
            f"{aggregate.passes}/{aggregate.trials} | {aggregate.mean_score:.2f} |"
        )

    failures = [
        (result.task_id, grade)
        for result in run.results
        for grade in result.grades
        if not grade.passed
    ]
    errors = [(result.task_id, result.error) for result in run.results if result.error]
    if failures or errors:
        lines += ["", "## Failures", ""]
        for task_id, grade in failures[:50]:
            lines.append(f"- `{task_id}` · **{grade.grader}** ({grade.score:.2f}): {grade.rationale}")
        for task_id, error in errors[:50]:
            lines.append(f"- `{task_id}` · **agent error**: {error}")
        hidden = max(0, len(failures) - 50) + max(0, len(errors) - 50)
        if hidden:
            lines.append(f"- … {hidden} more")
    lines.append("")
    return "\n".join(lines)


def comparison_to_markdown(comparison: Comparison) -> str:
    """Render a comparison as GitHub-flavored Markdown."""
    lines = [
        "# Tracegrade comparison",
        "",
        f"**Baseline:** `{comparison.baseline_run_id}`  ",
        f"**Candidate:** `{comparison.candidate_run_id}`  ",
        f"**Regression threshold:** {comparison.threshold:g}",
        "",
        "| Metric | Baseline | Candidate | Delta |",
        "| --- | ---: | ---: | ---: |",
        f"| Pass rate | {_pct(comparison.baseline_pass_rate)} | "
        f"{_pct(comparison.candidate_pass_rate)} | {_signed(comparison.pass_rate_delta)} |",
        f"| Mean score | {comparison.baseline_mean_score:.3f} | "
        f"{comparison.candidate_mean_score:.3f} | {_signed(comparison.mean_score_delta)} |",
        f"| Error rate | {_pct(comparison.baseline_error_rate)} | "
        f"{_pct(comparison.candidate_error_rate)} | "
        f"{_signed(comparison.candidate_error_rate - comparison.baseline_error_rate)} |",
        "",
        (
            f"**{len(comparison.regressions)} regressed**, "
            f"**{len(comparison.improvements)} improved**, "
            f"{len(comparison.unchanged)} unchanged, "
            f"{len(comparison.added)} added, {len(comparison.removed)} removed."
        ),
        *(
            [
                f"Paired score delta **{_signed(comparison.mean_score_delta)}** "
                f"(95% CI {_signed(comparison.score_delta_ci[0])} to "
                f"{_signed(comparison.score_delta_ci[1])}, p={comparison.p_value:.3f}, "
                f"{'significant' if comparison.significant else 'not significant'}, "
                f"MDE {comparison.mde:.2f} over {comparison.paired_tasks} tasks)."
            ]
            if comparison.score_delta_ci
            else []
        ),
        "",
        "| Task | Status | Baseline pass | Candidate pass | Δ score |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    for delta in comparison.deltas:
        lines.append(
            f"| `{delta.task_id}` | {delta.status} | {_pct(delta.baseline_pass_rate)} | "
            f"{_pct(delta.candidate_pass_rate)} | {_signed(delta.score_delta)} |"
        )
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# HTML
# --------------------------------------------------------------------------- #

HTML_CSS = """
:root { color-scheme: dark; --bg:#0b0d10; --panel:#12151a; --border:#232833;
  --text:#e6e9ef; --muted:#98a2b3; --green:#34d399; --red:#f87171; --amber:#fbbf24;
  --cyan:#22d3ee; --violet:#a78bfa; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--text);
  font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; line-height:1.55; }
main { max-width: 1040px; margin: 0 auto; padding: 48px 24px 80px; }
header h1 { margin: 0 0 8px; font-size: 28px; letter-spacing: -0.02em; }
header .meta { color: var(--muted); font-size: 14px; }
header .meta code { color: var(--text); }
.badge { display:inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px;
  font-weight: 600; border: 1px solid var(--border); }
.cards { display:grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap:12px;
  margin: 28px 0 36px; }
.card { background: var(--panel); border:1px solid var(--border); border-radius: 12px; padding: 14px 16px; }
.card .label { color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .06em; }
.card .value { font-size: 22px; font-weight: 700; margin-top: 4px; }
.card .sub { color: var(--muted); font-size: 12px; }
h2 { font-size: 18px; margin: 36px 0 14px; }
.task { background: var(--panel); border:1px solid var(--border); border-radius: 12px;
  padding: 16px 18px; margin-bottom: 12px; }
.task .head { display:flex; justify-content: space-between; gap:12px; align-items:baseline; }
.task .name { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-weight: 600; }
.task .stats { color: var(--muted); font-size: 13px; margin: 4px 0 10px; }
.bar { height: 6px; background:#1b2028; border-radius: 999px; overflow: hidden; margin: 6px 0 12px; }
.bar > span { display:block; height:100%; border-radius:999px; background: linear-gradient(90deg, var(--cyan), var(--green)); }
.grade { display:flex; gap:10px; font-size: 14px; padding: 6px 0; border-top: 1px dashed #1e232c; }
.grade:first-of-type { border-top: 0; }
.grade .g-name { min-width: 150px; font-family: ui-monospace, Menlo, Consolas, monospace; color: var(--muted); }
.grade .g-score { font-variant-numeric: tabular-nums; }
.ok { color: var(--green); } .fail { color: var(--red); }
.error { background:#2a1215; border:1px solid #5b1d24; color:#fecaca; padding:10px 12px;
  border-radius: 8px; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 13px;
  white-space: pre-wrap; margin-top: 10px; }
details summary { cursor: pointer; color: var(--muted); font-size: 13px; }
table { width:100%; border-collapse: collapse; font-size: 14px; }
th, td { text-align:left; padding: 8px 10px; border-bottom: 1px solid var(--border); }
th { color: var(--muted); font-weight: 600; font-size: 12px; text-transform: uppercase; letter-spacing: .05em; }
td.num { font-variant-numeric: tabular-nums; }
footer { margin-top: 48px; color: var(--muted); font-size: 13px; }
"""

HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{title}</title>
<style>{css}</style>
</head>
<body>
<main>
<header>
  <h1>{title}</h1>
  <div class="meta">Suite <code>{suite}</code> · Agent <code>{agent}</code> · {started} · {duration}</div>
</header>
<div class="cards">{cards}</div>
<h2>Tasks</h2>
{tasks}
<h2>Run configuration</h2>
<table>{config_rows}</table>
<footer>Generated by <strong>tracegrade</strong> · run <code>{run_id}</code></footer>
</main>
</body>
</html>
"""


def _html_card(label: str, value: str, sub: str = "") -> str:
    sub_html = f'<div class="sub">{html.escape(sub)}</div>' if sub else ""
    return (
        f'<div class="card"><div class="label">{html.escape(label)}</div>'
        f'<div class="value">{html.escape(value)}</div>{sub_html}</div>'
    )


def _html_task(run: RunResult, task_id: str) -> str:
    aggregates = run.task_aggregates()[task_id]
    attempts = [r for r in run.results if r.task_id == task_id]
    latency = sum(r.latency_s for r in attempts) / len(attempts) if attempts else 0.0
    tools = sum(len(r.trajectory.tool_calls) for r in attempts)
    badge_class = "ok" if aggregates.passed_all else "fail"
    badge = "PASS" if aggregates.passed_all else "FAIL"
    parts = [
        f'<div class="task"><div class="head"><span class="name">{html.escape(task_id)}</span>'
        f'<span class="badge {badge_class}">{badge}</span></div>',
        f'<div class="stats">{aggregates.trials} trial(s) · '
        f"{aggregates.passes} passed · mean score {aggregates.mean_score:.2f} · "
        f"{latency:.2f}s · {tools} tool call(s)</div>",
        f'<div class="bar"><span style="width:{aggregates.mean_score * 100:.1f}%"></span></div>',
    ]
    for result in attempts:
        for grade in result.grades:
            state = "ok" if grade.passed else "fail"
            parts.append(
                f'<div class="grade"><span class="g-name">{html.escape(grade.grader)}</span>'
                f'<span class="g-score {state}">{grade.score:.2f}</span>'
                f"<span>{html.escape(grade.rationale)}</span></div>"
            )
        if result.error:
            parts.append(f'<div class="error">{html.escape(result.error)}</div>')
    parts.append("</div>")
    return "".join(parts)


def run_to_html(run: RunResult) -> str:
    """Render a run as one self-contained HTML page."""
    summary = run.summary()
    pass_low, pass_high = summary["pass_rate_ci"]
    cards = "".join(
        [
            _html_card(
                "Pass rate",
                _pct(summary["pass_rate"]),
                f"95% CI {_pct(pass_low)} – {_pct(pass_high)}",
            ),
            _html_card("Mean score", f"{summary['mean_score']:.3f}", f"pass@k {_pct(summary['pass_at_k'])}"),
            _html_card("pass^k", _pct(summary["pass_hat_k"]), "all k trials passed"),
            _html_card("Tasks", str(summary["tasks"]), f"{summary['trials']} trials"),
            _html_card("Errors", _pct(summary["error_rate"]), "agent or tool failures"),
            _html_card("Latency p95", f"{summary['latency_p95_s']:.2f}s", f"p50 {summary['latency_p50_s']:.2f}s"),
            _html_card("Tokens", f"{summary['total_tokens']:,}", f"{summary['total_tool_calls']} tool calls"),
        ]
    )
    tasks = "".join(_html_task(run, task_id) for task_id in run.task_aggregates())
    config_rows = "".join(
        f"<tr><th>{html.escape(str(key))}</th><td>{html.escape(str(value))}</td></tr>"
        for key, value in {**run.config, **run.metadata}.items()
    )
    return HTML_TEMPLATE.format(
        title=f"Tracegrade · {html.escape(run.suite_name)}",
        css=HTML_CSS,
        suite=html.escape(run.suite_name),
        agent=html.escape(run.agent),
        started=html.escape(run.started_at),
        duration=f"{run.duration_s:.2f}s",
        cards=cards,
        tasks=tasks,
        config_rows=config_rows or "<tr><td>No configuration recorded.</td></tr>",
        run_id=html.escape(run.run_id),
    )


COMPARISON_CSS = (
    HTML_CSS
    + """
body { line-height: 1.65; }
::selection { background: var(--cyan); color: #061014; }
html { scrollbar-color: #3a424f var(--bg); }
header h1 { text-wrap: balance; }
header .meta { margin: 0; }
.brand { color: var(--text); font-weight: 600; }
.decision { background: var(--panel); border: 1px solid var(--border);
  border-radius: 12px; padding: 22px 24px; margin: 28px 0 8px; }
.decision.good { border-color: #2f6f58; background: #101a16; }
.decision.bad { border-color: #7f2d35; background: #1b1113; }
.decision.warn { border-color: #7a5b14; background: #1b1810; }
.decision.muted { border-color: #3a424f; background: var(--panel); }
.decision-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.decision-label { color: var(--muted); font-size: 12px; font-weight: 700;
  letter-spacing: .1em; text-transform: uppercase; }
.badge-good { color: var(--green); border-color: #1f6f52; background: #0f2a22; }
.badge-bad { color: var(--red); border-color: #7f2d35; background: #2a1215; }
.badge-warn { color: var(--amber); border-color: #7a5b14; background: #2a2210; }
.badge-muted { color: var(--muted); }
.verdict { font-size: 26px; font-weight: 700; letter-spacing: -.01em; line-height: 1.25;
  text-wrap: balance; margin: 10px 0 6px; }
.verdict-detail { color: var(--muted); margin: 0; max-width: 68ch; font-size: 15px;
  line-height: 1.65; }
.evidence { margin-top: 20px; padding-top: 16px; border-top: 1px solid var(--border); }
.evidence-head { display: flex; align-items: baseline; justify-content: space-between;
  gap: 12px; color: var(--muted); font-size: 12px; text-transform: uppercase;
  letter-spacing: .06em; }
.evidence-paired { color: var(--muted); font-size: 13px; text-transform: none;
  letter-spacing: 0; }
.evidence-scroll { overflow-x: auto; margin-top: 6px; }
.evidence-table { min-width: 660px; font-size: 13px; }
.evidence-table th, .evidence-table td { padding: 7px 10px;
  border-bottom: 1px solid var(--border); }
.evidence-table thead th { white-space: nowrap; }
.evidence-table tbody th { color: var(--text); font-weight: 600; white-space: nowrap; }
.evidence-table tbody tr:last-child th, .evidence-table tbody tr:last-child td {
  border-bottom: 0; }
.evidence-table strong { white-space: nowrap; }
.evidence-table .ci { display: block; color: var(--muted); font-size: 12px;
  font-weight: 400; line-height: 1.45; }
@media (max-width: 720px) {
  .evidence-table { min-width: 0; }
  .evidence-table thead { position: absolute; width: 1px; height: 1px; padding: 0;
    margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; }
  .evidence-table tbody tr { display: block; padding: 10px 0;
    border-bottom: 1px solid var(--border); }
  .evidence-table tbody tr:last-child { border-bottom: 0; }
  .evidence-table tbody th { display: block; padding: 0 0 4px; border: 0; }
  .evidence-table tbody td { display: flex; justify-content: space-between; gap: 16px;
    padding: 2px 0; border: 0; }
  .evidence-table tbody td::before { content: attr(data-label); color: var(--muted);
    font-size: 12px; }
}
.table-wrap { overflow-x: auto; border: 1px solid var(--border); border-radius: 10px;
  padding: 10px 14px; }
.table-wrap table { min-width: 620px; }
.table-wrap th, .table-wrap td { padding: 10px 14px; }
.table-wrap tbody tr:last-child th, .table-wrap tbody tr:last-child td { border-bottom: 0; }
.task-id { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  overflow-wrap: anywhere; }
.counts { color: var(--muted); font-size: 14px; margin: -2px 0 12px; }
.count-regressed { color: var(--red); font-weight: 600; }
.count-improved { color: var(--green); font-weight: 600; }
.count-added { color: var(--cyan); font-weight: 600; }
.count-removed { color: var(--amber); font-weight: 600; }
.delta-good { color: var(--green); }
.delta-bad { color: var(--red); }
.delta-flat { color: var(--muted); }
.status-regressed { color: var(--red); border-color: #7f2d35; background: #2a1215; }
.status-improved { color: var(--green); border-color: #1f6f52; background: #0f2a22; }
.status-unchanged { color: var(--muted); }
.status-added { color: var(--cyan); border-color: #155e6e; background: #0b2429; }
.status-removed { color: var(--amber); border-color: #7a5b14; background: #2a2210; }
.empty { color: var(--muted); text-align: center !important; }
.note { margin-top: 40px; padding-top: 24px; border-top: 1px solid var(--border); }
.note h2 { margin: 0 0 10px; }
.note p { color: var(--muted); margin: 0 0 8px; font-size: 15px; line-height: 1.65;
  max-width: 72ch; }
.note p:last-child { margin-bottom: 0; }
footer { margin-top: 40px; padding-top: 14px; border-top: 1px solid var(--border);
  overflow-wrap: anywhere; }
.sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
  overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
@media print {
  body { background: #fff; color: #111; }
  main { max-width: none; padding: 0; }
  header h1 { font-size: 24pt; }
  header .meta, .verdict-detail, .decision-label, .note p, .evidence-head,
  .evidence-paired, .evidence-table .ci, .counts, footer { color: #444; }
  .brand, header .meta code, footer code { color: #111; }
  .decision, .decision.good, .decision.bad, .decision.warn, .decision.muted,
  .table-wrap, .note { background: #fff; border-color: #b9c0cc; }
  .note { border: 0; border-top: 1px solid #b9c0cc; padding: 18px 0 0; }
  .decision { border: 1px solid #b9c0cc; border-radius: 0; }
  th, td { border-color: #d5d9e0; }
  th, .evidence-table tbody th { color: #333; }
  .table-wrap { overflow: visible; }
  .table-wrap table { min-width: 0; }
  table { font-size: 10pt; }
  thead { display: table-header-group; }
  h2 { break-after: avoid; }
  .decision, .note, tr { break-inside: avoid; }
  .badge, .badge-good, .badge-bad, .badge-warn, .badge-muted,
  .status-regressed, .status-improved, .status-unchanged, .status-added, .status-removed {
    background: #fff; border-color: #999; }
  .badge-good, .status-improved, .delta-good, .count-improved { color: #0b6b45; }
  .badge-bad, .status-regressed, .delta-bad, .count-regressed { color: #9f1c28; }
  .badge-warn, .status-removed, .count-removed { color: #7a4b00; }
  .badge-muted, .status-unchanged, .delta-flat, .count-unchanged { color: #444; }
  .status-added, .count-added { color: #075e6e; }
  footer { border-top: 1px solid #d5d9e0; }
}
@page { margin: 14mm; }
"""
)

COMPARISON_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Tracegrade comparison report</title>
<style>{css}</style>
</head>
<body>
<main>
<header>
  <h1>Run comparison</h1>
  <p class="meta"><span class="brand">Tracegrade</span> comparison · Baseline {baseline_label}
  &nbsp;→&nbsp; Candidate {candidate_label}<br />
  Generated {generated} · regression threshold {threshold}</p>
</header>
<section class="decision {tone}" aria-labelledby="verdict-heading">
  <div class="decision-head">
    <span class="decision-label">Decision</span>
    <span class="badge badge-{tone}">{badge}</span>
  </div>
  <h2 class="verdict" id="verdict-heading">{headline}</h2>
  <p class="verdict-detail">{detail}</p>
  <div class="evidence">
    <div class="evidence-head">
      <span>Statistical evidence</span>
      <span class="evidence-paired">{paired} paired task(s)</span>
    </div>
    <div class="evidence-scroll">
      <table class="evidence-table">
        <caption class="sr-only">Paired bootstrap, sign-flip, MDE and TOST evidence for mean score and pass rate</caption>
        <thead><tr>
          <th scope="col">Metric</th>
          <th scope="col">Delta (95% CI)</th>
          <th scope="col">Bootstrap p</th>
          <th scope="col">Sign-flip p</th>
          <th scope="col">MDE</th>
          <th scope="col">TOST ({margin})</th>
        </tr></thead>
        <tbody>{evidence_rows}</tbody>
      </table>
    </div>
  </div>
</section>
<h2>Summary</h2>
<div class="table-wrap">
<table>
<caption class="sr-only">Summary metrics for the baseline and candidate runs</caption>
<thead><tr><th scope="col">Metric</th><th scope="col">Baseline</th>
<th scope="col">Candidate</th><th scope="col">Delta</th></tr></thead>
<tbody>{summary_rows}</tbody>
</table>
</div>
<h2>Task deltas</h2>
<div class="counts">{counts}</div>
<div class="table-wrap">
<table>
<caption class="sr-only">Per-task pass-rate and score deltas</caption>
<thead><tr><th scope="col">Task</th><th scope="col">Status</th>
<th scope="col">Baseline pass</th><th scope="col">Candidate pass</th>
<th scope="col">Δ pass</th><th scope="col">Δ score</th></tr></thead>
<tbody>{task_rows}</tbody>
</table>
</div>
<section class="note">
<h2>How to read this</h2>
<p>A non-significant result is not proof that nothing changed. With few tasks the suite may
simply be underpowered, so compare the observed interval with the minimum detectable effect
(MDE) before concluding that a change is absent.</p>
<p>Equivalence is the positive claim that the change stays within the margin. It is only
reported when the two one-sided tests (TOST) pass; without it, a null result means
“not proven either way”, not “no change”.</p>
<p>The bootstrap and sign-flip p-values use different assumptions. When they disagree, treat
the result as inconclusive; the per-task table shows which capabilities actually moved.</p>
</section>
<footer>Generated by <strong>tracegrade</strong> · baseline run <code>{baseline_run_id}</code>
· candidate run <code>{candidate_run_id}</code> · {generated}</footer>
</main>
</body>
</html>
"""


def _html_run_label(title: str, run_id: str) -> str:
    """Render a display title without duplicating the run id."""
    escaped_id = html.escape(run_id)
    if not title or title == run_id:
        return f"<code>{escaped_id}</code>"
    return f"{html.escape(title)} <code>{escaped_id}</code>"


def _html_evidence_row(
    metric: str,
    delta: float,
    ci: tuple[float, float] | None,
    p_value: float,
    sign_flip_p: float | None,
    mde: float,
    equivalence: EquivalenceResult | None,
    *,
    percent: bool,
) -> str:
    has_pairs = ci is not None
    if percent:
        delta_text = f"{delta * 100:+.1f} pp"
        ci_text = (
            f"95% CI {ci[0] * 100:+.1f} to {ci[1] * 100:+.1f} pp" if ci else ""
        )
        mde_text = f"\u00b1{mde * 100:.1f} pp" if has_pairs else "n/a"
    else:
        delta_text = _signed(delta)
        ci_text = f"95% CI {_signed(ci[0])} to {_signed(ci[1])}" if ci else ""
        mde_text = f"\u00b1{mde:.2f}" if has_pairs else "n/a"
    ci_html = f'<span class="ci">{html.escape(ci_text)}</span>' if ci_text else ""
    bootstrap_p = f"{p_value:.3f}" if has_pairs else "n/a"
    flip_p = f"{sign_flip_p:.3f}" if sign_flip_p is not None else "n/a"
    if equivalence is None:
        tost = "n/a"
    else:
        tost = "equivalent" if equivalence.equivalent else "not equivalent"
    return (
        f'<tr><th scope="row">{html.escape(metric)}</th>'
        f'<td class="num" data-label="Delta (95% CI)">'
        f"<strong>{html.escape(delta_text)}</strong>{ci_html}</td>"
        f'<td class="num" data-label="Bootstrap p">{html.escape(bootstrap_p)}</td>'
        f'<td class="num" data-label="Sign-flip p">{html.escape(flip_p)}</td>'
        f'<td class="num" data-label="MDE">{html.escape(mde_text)}</td>'
        f'<td data-label="TOST">{html.escape(tost)}</td></tr>'
    )


def _delta_tone(value: float | None, higher_is_better: bool | None) -> str:
    if value is None or higher_is_better is None or abs(value) < 1e-12:
        return "delta-flat"
    return "delta-good" if (value > 0) == higher_is_better else "delta-bad"


def _html_summary_row(
    label: str,
    baseline: str,
    candidate: str,
    delta: str,
    delta_value: float,
    higher_is_better: bool | None,
) -> str:
    tone = _delta_tone(delta_value, higher_is_better)
    return (
        f'<tr><th scope="row">{html.escape(label)}</th>'
        f'<td class="num">{html.escape(baseline)}</td>'
        f'<td class="num">{html.escape(candidate)}</td>'
        f'<td class="num {tone}">{html.escape(delta)}</td></tr>'
    )


def comparison_to_html(
    comparison: Comparison,
    baseline_title: str,
    candidate_title: str,
) -> str:
    """Render a decision-first, self-contained HTML comparison page.

    No JavaScript, external stylesheet, font or image is referenced, so the
    page renders from disk and is safe under a policy that blocks active
    content. ``baseline_title`` and ``candidate_title`` are display labels
    (normally the run ids, but a suite or agent name also works).
    """
    verdict = comparison_verdict(comparison)
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    equivalence = comparison.equivalence

    pass_delta = comparison.pass_rate_delta
    error_delta = comparison.candidate_error_rate - comparison.baseline_error_rate
    latency_delta = comparison.candidate_latency_p95 - comparison.baseline_latency_p95
    token_delta = comparison.candidate_total_tokens - comparison.baseline_total_tokens
    latency_text = "+0.00s" if abs(latency_delta) < 0.005 else f"{latency_delta:+.2f}s"

    summary_rows = "".join(
        [
            _html_summary_row(
                "Pass rate",
                _pct(comparison.baseline_pass_rate),
                _pct(comparison.candidate_pass_rate),
                f"{pass_delta * 100:+.1f} pp",
                round(pass_delta, 3),
                True,
            ),
            _html_summary_row(
                "Mean score",
                f"{comparison.baseline_mean_score:.3f}",
                f"{comparison.candidate_mean_score:.3f}",
                _signed(comparison.mean_score_delta),
                round(comparison.mean_score_delta, 3),
                True,
            ),
            _html_summary_row(
                "Error rate",
                _pct(comparison.baseline_error_rate),
                _pct(comparison.candidate_error_rate),
                f"{error_delta * 100:+.1f} pp",
                round(error_delta, 3),
                False,
            ),
            _html_summary_row(
                "Latency p95",
                f"{comparison.baseline_latency_p95:.2f}s",
                f"{comparison.candidate_latency_p95:.2f}s",
                latency_text,
                round(latency_delta, 2),
                False,
            ),
            _html_summary_row(
                "Tokens",
                f"{comparison.baseline_total_tokens:,}",
                f"{comparison.candidate_total_tokens:,}",
                f"{token_delta:+,}",
                float(token_delta),
                None,
            ),
        ]
    )

    status_order = {REGRESSED: 0, IMPROVED: 1, ADDED: 2, REMOVED: 3, UNCHANGED: 4}
    ordered = sorted(
        comparison.deltas,
        key=lambda item: (status_order.get(item.status, 5), item.task_id),
    )
    task_rows = []
    for delta in ordered:
        pass_delta_text = (
            "n/a" if delta.pass_delta is None else f"{delta.pass_delta * 100:+.1f} pp"
        )
        score_delta_text = _signed(delta.score_delta)
        pass_tone = _delta_tone(delta.pass_delta, True)
        score_tone = _delta_tone(delta.score_delta, True)
        task_rows.append(
            f'<tr><td class="task-id">{html.escape(delta.task_id)}</td>'
            f'<td><span class="badge status-{html.escape(delta.status)}">'
            f"{html.escape(delta.status)}</span></td>"
            f'<td class="num">{_pct(delta.baseline_pass_rate)}</td>'
            f'<td class="num">{_pct(delta.candidate_pass_rate)}</td>'
            f'<td class="num {pass_tone}">{html.escape(pass_delta_text)}</td>'
            f'<td class="num {score_tone}">{html.escape(score_delta_text)}</td></tr>'
        )
    if not task_rows:
        task_rows.append('<tr><td colspan="6" class="empty">No tasks in either run.</td></tr>')

    counts = (
        f'<span class="count-regressed">{len(comparison.regressions)} regressed</span> · '
        f'<span class="count-improved">{len(comparison.improvements)} improved</span> · '
        f'<span class="count-unchanged">{len(comparison.unchanged)} unchanged</span> · '
        f'<span class="count-added">{len(comparison.added)} added</span> · '
        f'<span class="count-removed">{len(comparison.removed)} removed</span>'
    )

    margin = f"\u00b1{equivalence.margin:.2f}" if equivalence is not None else "n/a"
    evidence_rows = "".join(
        [
            _html_evidence_row(
                "Mean score",
                comparison.mean_score_delta,
                comparison.score_delta_ci,
                comparison.p_value,
                comparison.sign_flip_p,
                comparison.mde,
                comparison.equivalence,
                percent=False,
            ),
            _html_evidence_row(
                "Pass rate",
                comparison.pass_rate_delta,
                comparison.pass_rate_delta_ci,
                comparison.pass_rate_p_value,
                comparison.pass_rate_sign_flip_p,
                comparison.pass_rate_mde,
                comparison.pass_rate_equivalence,
                percent=True,
            ),
        ]
    )

    return COMPARISON_TEMPLATE.format(
        css=COMPARISON_CSS,
        baseline_label=_html_run_label(baseline_title, comparison.baseline_run_id),
        candidate_label=_html_run_label(candidate_title, comparison.candidate_run_id),
        generated=html.escape(generated),
        threshold=html.escape(f"{comparison.threshold:g}"),
        tone=html.escape(verdict.tone),
        badge=html.escape(verdict.badge),
        headline=html.escape(verdict.headline),
        detail=html.escape(verdict.detail),
        margin=html.escape(margin),
        paired=comparison.paired_tasks,
        evidence_rows=evidence_rows,
        summary_rows=summary_rows,
        counts=counts,
        task_rows="".join(task_rows),
        baseline_run_id=html.escape(comparison.baseline_run_id),
        candidate_run_id=html.escape(comparison.candidate_run_id),
    )


# --------------------------------------------------------------------------- #
# Diagnostics
# --------------------------------------------------------------------------- #


def print_diagnostics(diagnostics: RunDiagnostics, console: Console | None = None) -> None:
    """Print an efficiency/consistency profile for a run."""
    console = _console(console)
    table = Table(
        title=f"tracegrade diagnose - {diagnostics.run_id}",
        title_justify="left",
    )
    table.add_column("Metric", style="bold")
    table.add_column("Value")
    consistency = (
        "n/a (single trial)"
        if diagnostics.consistency is None
        else f"{diagnostics.consistency:.3f}"
    )
    rows = [
        ("Tasks / trials", f"{diagnostics.tasks} / {diagnostics.trials}"),
        ("Passed trials", f"{diagnostics.passes}/{diagnostics.trials}"),
        ("Tool calls", f"{diagnostics.tool_calls}"),
        ("Tool error rate", _pct(diagnostics.tool_error_rate)),
        ("Redundant call rate", _pct(diagnostics.redundant_call_rate)),
        ("Mean steps", f"{diagnostics.mean_steps:.1f} \u00b1 {diagnostics.step_spread:.1f}"),
        ("Tokens", f"{diagnostics.total_tokens:,}"),
        ("Tokens / passed trial", f"{diagnostics.tokens_per_passed_trial:,.0f}"),
        ("Consistency", consistency),
        ("Min detectable effect", f"\u00b1{diagnostics.mde:.3f}"),
    ]
    for label, value in rows:
        table.add_row(label, value)
    console.print(table)

    noisy = [
        task
        for task in diagnostics.per_task
        if task["tool_errors"] or task["repeated_calls"]
    ]
    if noisy:
        detail = Table(title="Tool hygiene by task", title_justify="left")
        detail.add_column("Task")
        detail.add_column("Calls", justify="right")
        detail.add_column("Errors", justify="right")
        detail.add_column("Repeated", justify="right")
        for task in noisy:
            detail.add_row(
                escape(task["task_id"]),
                str(task["tool_calls"]),
                str(task["tool_errors"]),
                str(task["repeated_calls"]),
            )
        console.print(detail)


def diagnostics_to_markdown(run: RunResult, diagnostics: RunDiagnostics) -> str:
    """Render a diagnostics profile as GitHub-flavored Markdown."""
    consistency = (
        "n/a (single trial)"
        if diagnostics.consistency is None
        else f"{diagnostics.consistency:.3f}"
    )
    lines = [
        f"# Tracegrade diagnostics `{diagnostics.run_id}`",
        "",
        f"**Suite:** {run.suite_name}  ",
        f"**Agent:** `{run.agent}`",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Tasks / trials | {diagnostics.tasks} / {diagnostics.trials} |",
        f"| Passed trials | {diagnostics.passes}/{diagnostics.trials} |",
        f"| Tool calls | {diagnostics.tool_calls} |",
        f"| Tool error rate | {_pct(diagnostics.tool_error_rate)} |",
        f"| Redundant call rate | {_pct(diagnostics.redundant_call_rate)} |",
        f"| Mean steps | {diagnostics.mean_steps:.1f} \u00b1 {diagnostics.step_spread:.1f} |",
        f"| Tokens | {diagnostics.total_tokens:,} |",
        f"| Tokens / passed trial | {diagnostics.tokens_per_passed_trial:,.0f} |",
        f"| Consistency | {consistency} |",
        f"| Min detectable effect | \u00b1{diagnostics.mde:.3f} |",
        "",
        "## Tasks",
        "",
        "| Task | Trials | Pass rate | Mean score | Std | Tool errors | Repeated | Tokens |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for task in diagnostics.per_task:
        lines.append(
            f"| `{task['task_id']}` | {task['trials']} | {_pct(task['pass_rate'])} | "
            f"{task['mean_score']:.2f} | {task['std_score']:.2f} | {task['tool_errors']} | "
            f"{task['repeated_calls']} | {task['tokens']:,} |"
        )
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# File helpers
# --------------------------------------------------------------------------- #


def write_text(path: str | Path, content: str) -> Path:
    """Write a report artifact, creating parent directories."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def run_to_json(run: RunResult) -> str:
    return json.dumps(run.to_dict(), indent=2, ensure_ascii=False, default=str)


def comparison_to_json(comparison: Comparison) -> str:
    return json.dumps(comparison.to_dict(), indent=2, ensure_ascii=False, default=str)
