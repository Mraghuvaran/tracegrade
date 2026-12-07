"""Human and machine reports: console tables, Markdown and HTML.

The HTML report is a single self-contained file (inline CSS, no JavaScript) so
it can be attached to a CI artifact or opened straight from disk.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from .compare import ADDED, IMPROVED, REGRESSED, REMOVED, UNCHANGED, Comparison
from .diagnostics import RunDiagnostics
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
        ("Mean steps", f"{diagnostics.mean_steps:.1f} ± {diagnostics.step_spread:.1f}"),
        ("Tokens", f"{diagnostics.total_tokens:,}"),
        ("Tokens / passed trial", f"{diagnostics.tokens_per_passed_trial:,.0f}"),
        ("Consistency", consistency),
        ("Min detectable effect", f"±{diagnostics.mde:.3f}"),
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
        f"| Mean steps | {diagnostics.mean_steps:.1f} ± {diagnostics.step_spread:.1f} |",
        f"| Tokens | {diagnostics.total_tokens:,} |",
        f"| Tokens / passed trial | {diagnostics.tokens_per_passed_trial:,.0f} |",
        f"| Consistency | {consistency} |",
        f"| Min detectable effect | ±{diagnostics.mde:.3f} |",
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
