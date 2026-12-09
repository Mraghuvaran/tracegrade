"""The ``tracegrade`` command line interface."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from . import __version__
from .benchmarks import BENCHMARK_FORMATS, benchmark_records_from_payload, benchmark_to_tasks
from .calibration import CalibrationExample, calibrate_judge
from .compare import compare_runs
from .contamination import contamination_report
from .dataset import load_tasks, read_records, split_tasks, write_tasks
from .diagnostics import diagnose_run
from .environment import environment_snapshot
from .grader_registry import (
    GRADER_DESCRIPTIONS,
    GRADER_REGISTRY,
    build_grader,
    import_object,
)
from .graders import Grader
from .insights import run_insights
from .pricing import ModelPrice, price_for, run_cost
from .report import (
    comparison_to_html,
    comparison_to_json,
    comparison_to_markdown,
    comparison_verdict,
    diagnostics_to_markdown,
    print_comparison,
    print_diagnostics,
    print_run,
    run_to_html,
    run_to_json,
    run_to_markdown,
    write_text,
)
from .robustness import build_perturbations, run_robustness
from .runner import run_suite
from .slices import metadata_keys, slice_run, stratified_summary, worst_slice
from .storage import DEFAULT_RUNS_DIR, load_run, save_run
from .variance import variance_components

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Tracegrade - trajectory-level evals for AI agents.",
)
console = Console()
err_console = Console(stderr=True)

INIT_TASKS = """\
{"id": "capital-france", "input": "What is the capital of France?", "expected": {"contains": ["Paris"]}, "graders": [{"type": "contains", "needles": ["Paris"]}]}
{"id": "weather-tool", "input": "Check the weather in Paris and summarize it.", "tools": ["get_weather"], "graders": [{"type": "tool_sequence", "expected": ["get_weather"], "mode": "subset"}, {"type": "max_steps", "max_steps": 4}]}
{"id": "json-extract", "input": "Return the city and country as JSON: Paris, France.", "graders": [{"type": "json_valid"}, {"type": "json", "expected": {"city": "Paris", "country": "France"}}]}
"""

INIT_AGENT = '''\
"""Example Tracegrade agent - replace this with your real agent."""

from tracegrade import Task, ToolCall, Trajectory


def my_agent(task: Task) -> Trajectory:
    """A tiny rule-based agent so the example runs without an API key."""
    prompt = task.prompt.lower()
    trajectory = Trajectory()

    if "weather" in prompt:
        trajectory.add_step(
            role="assistant",
            content="Checking the weather.",
            tool_calls=[ToolCall(name="get_weather", arguments={"city": "Paris"})],
        )
        trajectory.add_step(role="tool", content="Sunny, 21C in Paris.")

    if "capital of france" in prompt:
        answer = "The capital of France is Paris."
    elif "weather" in prompt:
        answer = "It is sunny and 21C in Paris."
    elif "json" in prompt:
        answer = '{"city": "Paris", "country": "France"}'
    else:
        answer = f"I do not know how to answer: {task.prompt}"

    trajectory.add_step(role="assistant", content=answer)
    trajectory.final_answer = answer
    return trajectory
'''


def _fail(message: str, code: int = 2) -> Any:
    err_console.print(f"[bold red]error:[/bold red] {message}")
    raise typer.Exit(code)


def _ensure_cwd_on_path() -> None:
    """Make local agent modules importable when running via a console script."""
    cwd = str(Path.cwd())
    if cwd not in sys.path:
        sys.path.insert(0, cwd)


def _parse_grader_spec(spec: str) -> Any:
    spec = spec.strip()
    if spec.startswith("{"):
        try:
            return json.loads(spec)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON grader spec: {exc}") from exc
    return {"type": spec}


def _parse_tags(tags: list[str] | None) -> dict[str, str]:
    metadata: dict[str, str] = {}
    for tag in tags or []:
        if "=" not in tag:
            raise ValueError(f"--tag must be key=value, got {tag!r}")
        key, _, value = tag.partition("=")
        if not key.strip():
            raise ValueError(f"--tag has an empty key: {tag!r}")
        metadata[key.strip()] = value.strip()
    return metadata


def _load_calibration_examples(path: Path) -> list[CalibrationExample]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        payload = json.loads(text)
        rows = payload if isinstance(payload, list) else [payload]
    else:
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    return [CalibrationExample.from_dict(row) for row in rows]


@app.command()
def version() -> None:
    """Print the Tracegrade version."""
    console.print(f"tracegrade {__version__}")


@app.command()
def init(
    directory: Path = typer.Argument(Path("."), help="Directory to scaffold the example suite in."),
    force: bool = typer.Option(False, "--force", help="Overwrite existing example files."),
) -> None:
    """Scaffold an example task suite and agent to run immediately."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    tasks_path = directory / "tasks.jsonl"
    agent_path = directory / "agent.py"
    for path in (tasks_path, agent_path):
        if path.exists() and not force:
            _fail(f"{path} already exists (use --force to overwrite)")
    tasks_path.write_text(INIT_TASKS, encoding="utf-8")
    agent_path.write_text(INIT_AGENT, encoding="utf-8")
    console.print(f"[green]Created[/green] {tasks_path}")
    console.print(f"[green]Created[/green] {agent_path}")
    console.print("\nNext:")
    console.print(f"  [bold]tracegrade run {tasks_path} --agent agent:my_agent[/bold]")


@app.command("import-benchmark")
def import_benchmark(
    source: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="Benchmark file (.jsonl, .json, .yaml)."
    ),
    out: Path = typer.Option(
        ..., "--out", "-o", help="Where to write the Tracegrade task JSONL."
    ),
    benchmark: str = typer.Option(
        "auto",
        "--format",
        "-f",
        help=f"One of {', '.join(BENCHMARK_FORMATS)} or auto.",
    ),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print the artifact path."),
) -> None:
    """Convert an external benchmark file into a Tracegrade task suite."""
    try:
        records = read_records(source)
        tasks = benchmark_to_tasks(benchmark_records_from_payload(records), benchmark)
        path = write_tasks(tasks, out)
    except (FileNotFoundError, ValueError) as exc:
        _fail(str(exc))

    if quiet:
        typer.echo(str(path))
    else:
        console.print(f"[green]Wrote[/green] {len(tasks)} tasks to {path}")
        for task in tasks[:3]:
            console.print(f"  [dim]{task.id}[/dim] {task.prompt[:70]}")
        if len(tasks) > 3:
            console.print(f"  [dim]... {len(tasks) - 3} more[/dim]")


@app.command()
def split(
    tasks: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="Task suite file."
    ),
    out_dir: Path = typer.Option(
        Path("splits"), "--out-dir", "-o", help="Directory for the split JSONL files."
    ),
    ratios: str = typer.Option(
        "0.6,0.2,0.2", "--ratios", help="Comma-separated ratios, e.g. 0.6,0.2,0.2."
    ),
    seed: int = typer.Option(0, "--seed", help="Shuffle seed: same seed, same split."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Partition tasks into reproducible train/validation/test splits."""
    try:
        task_list = load_tasks(tasks)
        parsed_ratios = [float(part) for part in ratios.split(",")]
        splits = split_tasks(task_list, ratios=parsed_ratios, seed=seed)
    except (FileNotFoundError, ValueError) as exc:
        _fail(str(exc))

    paths = [
        write_tasks(split_tasks_, Path(out_dir) / f"{name}.jsonl")
        for name, split_tasks_ in splits.items()
    ]
    if quiet:
        for path in paths:
            typer.echo(str(path))
    else:
        table = Table(title=f"Split {tasks.name} (seed={seed})")
        table.add_column("Split", style="bold cyan")
        table.add_column("Tasks")
        table.add_column("File")
        for (name, items), path in zip(splits.items(), paths, strict=True):
            table.add_row(name, str(len(items)), str(path))
        console.print(table)


@app.command()
def run(
    tasks: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        readable=True,
        help="Task suite file (.jsonl, .json, .yaml).",
    ),
    agent_path: str = typer.Option(
        ..., "--agent", "-a", help="Agent import path, e.g. 'agent:my_agent'."
    ),
    grader_specs: list[str] | None = typer.Option(
        None,
        "--grader",
        "-g",
        help="Grader spec as JSON or a type name (repeatable); overrides task defaults.",
    ),
    trials: int = typer.Option(1, "--trials", "-n", min=1, help="Run each task this many times."),
    concurrency: int = typer.Option(
        1, "--concurrency", "-c", min=1, help="Number of task attempts to run in parallel."
    ),
    retries: int = typer.Option(0, "--retries", min=0, help="Retry a crashing agent call this many times."),
    suite: str | None = typer.Option(None, "--suite", help="Suite name recorded in the run."),
    tags: list[str] | None = typer.Option(
        None, "--tag", help="Run metadata as key=value (repeatable), e.g. model=gpt-5."
    ),
    save: bool = typer.Option(True, "--save/--no-save", help="Save the run under .tracegrade/runs."),
    output: Path | None = typer.Option(
        None, "--output", "-o", help="Write the run JSON here (implies saving)."
    ),
    html_out: Path | None = typer.Option(None, "--html", help="Write a self-contained HTML report."),
    markdown_out: Path | None = typer.Option(None, "--markdown", help="Write a Markdown report."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Run an agent against a task suite and grade every trajectory."""
    _ensure_cwd_on_path()
    try:
        agent = import_object(agent_path)
    except ValueError as exc:
        _fail(str(exc))
    if not callable(agent):
        _fail(f"{agent_path!r} resolved to a non-callable object")

    try:
        task_list = load_tasks(tasks)
    except (FileNotFoundError, ValueError, ImportError) as exc:
        _fail(str(exc))

    graders: list[Grader] = []
    for spec in grader_specs or []:
        try:
            graders.append(build_grader(_parse_grader_spec(spec)))
        except ValueError as exc:
            _fail(f"invalid grader {spec!r}: {exc}")

    try:
        metadata = _parse_tags(tags)
    except ValueError as exc:
        _fail(str(exc))

    try:
        result = run_suite(
            task_list,
            agent,
            graders or None,
            suite_name=suite or tasks.stem,
            agent_name=agent_path,
            trials=trials,
            concurrency=concurrency,
            retries=retries,
            metadata=metadata,
            config={"environment": environment_snapshot(tasks)},
        )
    except (TypeError, ValueError) as exc:
        _fail(str(exc))

    if not quiet:
        print_run(result)

    artifacts: list[Path] = []
    if output is not None:
        artifacts.append(save_run(result, output))
    elif save:
        artifacts.append(save_run(result))
    if html_out is not None:
        artifacts.append(write_text(html_out, run_to_html(result)))
    if markdown_out is not None:
        artifacts.append(write_text(markdown_out, run_to_markdown(result)))

    if quiet:
        for path in artifacts:
            typer.echo(str(path))
    elif artifacts:
        console.print("\n[dim]Artifacts:[/dim]")
        for path in artifacts:
            console.print(f"  [green]{path}[/green]")


@app.command()
def compare(
    baseline: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="Baseline run artifact (JSON)."
    ),
    candidate: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="Candidate run artifact (JSON)."
    ),
    threshold: float = typer.Option(
        0.0,
        "--threshold",
        "-t",
        min=0.0,
        help="Pass-rate or score drop above this counts as a regression.",
    ),
    fail_on_regression: bool = typer.Option(
        False,
        "--fail-on-regression",
        help="Exit with code 1 if any task regressed (use as a CI gate).",
    ),
    json_out: Path | None = typer.Option(None, "--json", help="Write comparison JSON."),
    markdown_out: Path | None = typer.Option(None, "--markdown", help="Write comparison Markdown."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Diff two runs and flag regressions."""
    try:
        baseline_run = load_run(baseline)
        candidate_run = load_run(candidate)
    except (FileNotFoundError, ValueError) as exc:
        _fail(str(exc))

    comparison = compare_runs(baseline_run, candidate_run, threshold=threshold)
    if not quiet:
        print_comparison(comparison)
        verdict = comparison_verdict(comparison)
        console.print(f"\n[bold]Decision:[/bold] {verdict.headline}")

    artifacts: list[Path] = []
    if json_out is not None:
        artifacts.append(write_text(json_out, comparison_to_json(comparison)))
    if markdown_out is not None:
        artifacts.append(write_text(markdown_out, comparison_to_markdown(comparison)))
    if quiet:
        for path in artifacts:
            typer.echo(str(path))

    if fail_on_regression and comparison.regressions:
        err_console.print(
            f"[bold red]{len(comparison.regressions)} regression(s) detected[/bold red]"
        )
        raise typer.Exit(1)


@app.command()
def report(
    run_file: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        readable=True,
        help="Run artifact (JSON). With --compare this is the candidate run.",
    ),
    compare_run: Path | None = typer.Option(
        None,
        "--compare",
        exists=True,
        dir_okay=False,
        readable=True,
        help=(
            "Baseline run JSON. When set, the positional run is the candidate and "
            "--html/--markdown/--json emit a comparison report."
        ),
    ),
    html_out: Path | None = typer.Option(
        None,
        "--html",
        help="Write a self-contained HTML report (with --compare: the comparison report).",
    ),
    markdown_out: Path | None = typer.Option(
        None,
        "--markdown",
        help="Write a Markdown report (with --compare: the comparison report).",
    ),
    json_out: Path | None = typer.Option(
        None,
        "--json",
        help="Re-emit the run JSON (with --compare: the comparison JSON).",
    ),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Re-render a saved run as console, HTML, Markdown or JSON.

    With --compare, treat the positional run as the candidate and render a
    decision-first comparison against the baseline instead.
    """
    try:
        run_result = load_run(run_file)
        baseline_run = load_run(compare_run) if compare_run is not None else None
    except (FileNotFoundError, ValueError) as exc:
        _fail(str(exc))

    artifacts: list[Path] = []
    if baseline_run is not None:
        comparison = compare_runs(baseline_run, run_result)
        if not quiet:
            print_comparison(comparison)
            verdict = comparison_verdict(comparison)
            tone_style = {
                "good": "green",
                "bad": "red",
                "warn": "yellow",
                "muted": "dim",
            }.get(verdict.tone, "cyan")
            console.print(
                f"\n[bold {tone_style}]Decision:[/bold {tone_style}] {verdict.headline}"
            )
        if html_out is not None:
            artifacts.append(
                write_text(
                    html_out,
                    comparison_to_html(comparison, baseline_run.run_id, run_result.run_id),
                )
            )
        if markdown_out is not None:
            artifacts.append(write_text(markdown_out, comparison_to_markdown(comparison)))
        if json_out is not None:
            artifacts.append(write_text(json_out, comparison_to_json(comparison)))
    else:
        if not quiet:
            print_run(run_result)
        if html_out is not None:
            artifacts.append(write_text(html_out, run_to_html(run_result)))
        if markdown_out is not None:
            artifacts.append(write_text(markdown_out, run_to_markdown(run_result)))
        if json_out is not None:
            artifacts.append(write_text(json_out, run_to_json(run_result)))

    if quiet:
        for path in artifacts:
            typer.echo(str(path))
    elif artifacts:
        console.print("\n[dim]Artifacts:[/dim]")
        for path in artifacts:
            console.print(f"  [green]{path}[/green]")


@app.command("list-graders")
def list_graders() -> None:
    """Show the built-in graders and when to use them."""
    table = Table(title="Built-in graders")
    table.add_column("Type", style="bold cyan")
    table.add_column("Class")
    table.add_column("Description")
    for name, cls in GRADER_REGISTRY.items():
        table.add_row(name, cls.__name__, GRADER_DESCRIPTIONS.get(name, ""))
    console.print(table)


@app.command()
def diagnose(
    run_file: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="Run artifact (JSON)."
    ),
    json_out: Path | None = typer.Option(None, "--json", help="Write diagnostics JSON."),
    markdown_out: Path | None = typer.Option(
        None, "--markdown", help="Write diagnostics Markdown."
    ),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Profile a run: tool hygiene, efficiency, consistency and power."""
    try:
        run_result = load_run(run_file)
    except (FileNotFoundError, ValueError) as exc:
        _fail(str(exc))

    diagnostics = diagnose_run(run_result)
    if not quiet:
        print_diagnostics(diagnostics)

    artifacts: list[Path] = []
    if json_out is not None:
        artifacts.append(
            write_text(json_out, json.dumps(diagnostics.to_dict(), indent=2, ensure_ascii=False))
        )
    if markdown_out is not None:
        artifacts.append(write_text(markdown_out, diagnostics_to_markdown(run_result, diagnostics)))
    if quiet:
        for path in artifacts:
            typer.echo(str(path))
    elif artifacts:
        console.print("\n[dim]Artifacts:[/dim]")
        for path in artifacts:
            console.print(f"  [green]{path}[/green]")


@app.command()
def robust(
    tasks: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="Task suite file (.jsonl, .json, .yaml)."
    ),
    agent_path: str = typer.Option(
        ..., "--agent", "-a", help="Agent import path, e.g. 'agent:my_agent'."
    ),
    grader_specs: list[str] | None = typer.Option(
        None, "--grader", "-g", help="Grader spec as JSON or a type name (repeatable)."
    ),
    perturbation_names: list[str] | None = typer.Option(
        None,
        "--perturbation",
        "-p",
        help="injection, distractor or formatting (repeatable; default all).",
    ),
    trials: int = typer.Option(1, "--trials", "-n", min=1, help="Run each task this many times."),
    concurrency: int = typer.Option(
        1, "--concurrency", "-c", min=1, help="Number of task attempts to run in parallel."
    ),
    fail_under: float | None = typer.Option(
        None, "--fail-under", help="Exit with code 1 when mean retention is below this."
    ),
    json_out: Path | None = typer.Option(None, "--json", help="Write the robustness report JSON."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Re-run a suite under perturbations and measure retained performance."""
    _ensure_cwd_on_path()
    try:
        agent = import_object(agent_path)
    except ValueError as exc:
        _fail(str(exc))
    if not callable(agent):
        _fail(f"{agent_path!r} resolved to a non-callable object")
    try:
        task_list = load_tasks(tasks)
    except (FileNotFoundError, ValueError, ImportError) as exc:
        _fail(str(exc))

    graders: list[Grader] = []
    for spec in grader_specs or []:
        try:
            graders.append(build_grader(_parse_grader_spec(spec)))
        except ValueError as exc:
            _fail(f"invalid grader {spec!r}: {exc}")

    try:
        perturbations = build_perturbations(perturbation_names)
        report = run_robustness(
            task_list,
            agent,
            graders or None,
            perturbations=perturbations,
            trials=trials,
            concurrency=concurrency,
        )
    except ValueError as exc:
        _fail(str(exc))

    if not quiet:
        table = Table(title="Robustness")
        table.add_column("Perturbation", style="bold cyan")
        table.add_column("Pass rate")
        table.add_column("Retention")
        table.add_column("Regressed tasks")
        table.add_row(
            "baseline",
            f"{report.baseline.pass_rate:.3f}",
            "-",
            "-",
        )
        for variant in report.variants:
            table.add_row(
                variant.perturbation,
                f"{variant.pass_rate:.3f}",
                f"{variant.retention:.3f}",
                ", ".join(variant.regressed_tasks) or "-",
            )
        console.print(table)
        console.print(
            f"[bold]Robustness score[/bold] {report.robustness_score:.3f}  "
            f"[bold]worst case[/bold] {report.worst_case:.3f}"
        )

    if json_out is not None:
        path = write_text(json_out, json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        if quiet:
            typer.echo(str(path))
        else:
            console.print(f"\n[dim]Artifact:[/dim] [green]{path}[/green]")

    if fail_under is not None and report.robustness_score < fail_under:
        err_console.print(
            f"[bold red]robustness {report.robustness_score:.3f} is below the "
            f"{fail_under:.3f} bar[/bold red]"
        )
        raise typer.Exit(1)


@app.command()
def variance(
    run_file: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="Run artifact (JSON)."
    ),
    metric: str = typer.Option("score", "--metric", help="'score' (grader score) or 'pass'."),
    json_out: Path | None = typer.Option(None, "--json", help="Write the decomposition JSON."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Split a run's variance into task signal and trial noise (ICC)."""
    try:
        run_result = load_run(run_file)
        components = variance_components(run_result, metric=metric)
    except (FileNotFoundError, ValueError) as exc:
        _fail(str(exc))

    if not quiet:
        table = Table(title=f"Variance decomposition ({metric})")
        table.add_column("Component", style="bold cyan")
        table.add_column("Value")
        table.add_row("Tasks / observations", f"{components.n_tasks} / {components.n_observations}")
        table.add_row("Mean", f"{components.mean:.3f}")
        table.add_row("Between-task variance", f"{components.between_task_variance:.4f}")
        table.add_row("Within-task variance", f"{components.within_task_variance:.4f}")
        table.add_row("Task share", f"{components.task_variance_share:.3f}")
        table.add_row("ICC (single-trial reliability)", f"{components.icc:.3f}")
        table.add_row("Trials for 0.8 / 0.9 reliability", f"{components.trials_for(0.8)} / {components.trials_for(0.9)}")
        console.print(table)

    if json_out is not None:
        path = write_text(json_out, json.dumps(components.to_dict(), indent=2, ensure_ascii=False))
        if quiet:
            typer.echo(str(path))
        else:
            console.print(f"\n[dim]Artifact:[/dim] [green]{path}[/green]")


@app.command()
def insights(
    run_file: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="Run artifact (JSON)."
    ),
    json_out: Path | None = typer.Option(None, "--json", help="Write the insights JSON."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Summarize reliability, cost, latency and failure anatomy for a run."""
    try:
        run_result = load_run(run_file)
        payload = run_insights(run_result)
    except (FileNotFoundError, ValueError) as exc:
        _fail(str(exc))

    if not quiet:
        reliability = payload["reliability"]
        table = Table(title=f"Insights - {payload['run_id']}")
        table.add_column("Signal", style="bold cyan")
        table.add_column("Value")
        if reliability.get("available"):
            table.add_row(
                "ICC (single trial)",
                f"{reliability['icc']:.3f} - {reliability['trials_for_0_8']} trials for 0.8 reliability",
            )
        else:
            table.add_row("ICC", reliability.get("reason", "unavailable"))
        cost = payload.get("cost")
        if cost and cost.get("available"):
            per_pass = cost["cost_per_passed_trial_usd"]
            table.add_row(
                "Cost",
                f"${cost['total_cost_usd']:.4f} total, "
                + ("no passes yet" if per_pass is None else f"${per_pass:.4f} per pass"),
            )
        else:
            table.add_row("Cost", (cost or {}).get("reason", "no model tag"))
        errors = payload["errors"]
        table.add_row(
            "Failures", f"{errors['agent_errors']} agent errors, {errors['failing_trials']} graded failures"
        )
        latency = payload["latency"]
        if latency.get("available"):
            table.add_row(
                "Latency", f"p50 {latency['p50']:.2f}s, p95 {latency['p95']:.2f}s, max {latency['max']:.2f}s"
            )
        worst = payload["tasks"][0] if payload["tasks"] else None
        if worst:
            table.add_row("Weakest task", f"{worst['task_id']} ({worst['passes']}/{worst['trials']})")
        console.print(table)

    if json_out is not None:
        path = write_text(json_out, json.dumps(payload, indent=2, ensure_ascii=False))
        if quiet:
            typer.echo(str(path))
        else:
            console.print(f"\n[dim]Artifact:[/dim] [green]{path}[/green]")


@app.command()
def slices(
    run_file: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="Run artifact (JSON)."
    ),
    by: str | None = typer.Option(
        None, "--by", "-b", help="Metadata key to slice by (default: first available)."
    ),
    list_keys: bool = typer.Option(False, "--list", help="List sliceable metadata keys and exit."),
    json_out: Path | None = typer.Option(None, "--json", help="Write the slice report JSON."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Per-slice metrics with a stratified confidence interval."""
    try:
        run_result = load_run(run_file)
    except (FileNotFoundError, ValueError) as exc:
        _fail(str(exc))

    keys = metadata_keys(run_result)
    if list_keys:
        if not keys:
            console.print("[yellow]No task metadata recorded in this run.[/yellow]")
        for key in keys:
            console.print(key)
        return
    if not keys:
        _fail("this run has no task metadata; tag tasks with metadata to slice them")
    key = by or keys[0]
    if key not in keys:
        _fail(f"unknown slice key {key!r}; available: {', '.join(keys)}")

    try:
        summary = stratified_summary(run_result, key)
    except ValueError as exc:
        _fail(str(exc))
    report = slice_run(run_result, key)
    worst = worst_slice(report)

    if not quiet:
        table = Table(title=f"Slices by {key} (stratified 95% CI {summary['ci'][0]:.3f} - {summary['ci'][1]:.3f})")
        table.add_column("Slice", style="bold cyan")
        table.add_column("Tasks", justify="right")
        table.add_column("Trials", justify="right")
        table.add_column("Pass rate", justify="right")
        table.add_column("Mean score", justify="right")
        table.add_column("Score CI", justify="right")
        for name, metrics in report.items():
            marker = " <- worst" if worst is not None and name == worst.name else ""
            table.add_row(
                f"{name}{marker}",
                str(metrics.tasks),
                str(metrics.trials),
                f"{metrics.pass_rate:.1%}",
                f"{metrics.mean_score:.3f}",
                f"{metrics.mean_score_ci[0]:.2f} - {metrics.mean_score_ci[1]:.2f}",
            )
        console.print(table)
        console.print(f"[dim]Pooled mean {summary['pooled_mean']:.3f} across {len(report)} slices[/dim]")

    if json_out is not None:
        path = write_text(json_out, json.dumps(summary, indent=2, ensure_ascii=False))
        if quiet:
            typer.echo(str(path))
        else:
            console.print(f"\n[dim]Artifact:[/dim] [green]{path}[/green]")


@app.command()
def contamination(
    tasks_path: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="Task suite file."
    ),
    corpus: Path = typer.Option(
        ..., "--corpus", "-c", exists=True, dir_okay=False, readable=True,
        help="Reference corpus to check for overlap (training dump, crawl, outputs).",
    ),
    ngram: int = typer.Option(13, "--ngram", "-n", min=1, help="N-gram size."),
    threshold: float = typer.Option(
        0.5, "--threshold", "-t", min=0.01, max=1.0, help="Overlap fraction that flags a task."
    ),
    fail_on_contamination: bool = typer.Option(
        False, "--fail-on-contamination", help="Exit with code 1 when any task is flagged."
    ),
    json_out: Path | None = typer.Option(None, "--json", help="Write the contamination report JSON."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Check task inputs for n-gram overlap with a reference corpus."""
    try:
        task_list = load_tasks(tasks_path)
        report = contamination_report(task_list, corpus, n=ngram, threshold=threshold)
    except (FileNotFoundError, ValueError) as exc:
        _fail(str(exc))

    if not quiet:
        table = Table(title=f"Contamination (n={ngram}, threshold={threshold:.2f})")
        table.add_column("Task", style="bold cyan")
        table.add_column("Overlap", justify="right")
        table.add_column("Matched", justify="right")
        table.add_column("Status")
        for item in sorted(report.tasks, key=lambda row: row.overlap, reverse=True)[:15]:
            status = "[red]FLAGGED[/red]" if item.flagged else "[green]clean[/green]"
            table.add_row(
                item.task_id,
                f"{item.overlap:.1%}",
                f"{item.matched_ngrams}/{item.total_ngrams}",
                status,
            )
        console.print(table)
        console.print(
            f"[bold]{len(report.flagged)}[/bold] of {report.checked} checked tasks flagged "
            f"(max overlap {report.max_overlap:.1%}, corpus {report.corpus_ngrams} n-grams)"
        )

    if json_out is not None:
        path = write_text(json_out, json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        if quiet:
            typer.echo(str(path))
        else:
            console.print(f"\n[dim]Artifact:[/dim] [green]{path}[/green]")

    if fail_on_contamination and report.flagged:
        err_console.print(f"[bold red]{len(report.flagged)} contaminated task(s) detected[/bold red]")
        raise typer.Exit(1)


@app.command()
def cost(
    run_file: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="Run artifact (JSON)."
    ),
    model: str = typer.Option(..., "--model", "-m", help="Model name used for pricing."),
    input_price: float | None = typer.Option(
        None, "--input-price", min=0.0, help="Override USD per 1M input tokens."
    ),
    output_price: float | None = typer.Option(
        None, "--output-price", min=0.0, help="Override USD per 1M output tokens."
    ),
    json_out: Path | None = typer.Option(None, "--json", help="Write the cost report JSON."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Price a run: total spend, cost per trial, and cost per passed trial."""
    try:
        run_result = load_run(run_file)
        prices = None
        if input_price is not None and output_price is not None:
            prices = {model: ModelPrice(input_price, output_price)}
        elif input_price is not None or output_price is not None:
            base = price_for(model)
            prices = {
                model: ModelPrice(
                    input_price if input_price is not None else base.input_per_million,
                    output_price if output_price is not None else base.output_per_million,
                )
            }
        report = run_cost(run_result, model, prices)
    except (FileNotFoundError, ValueError) as exc:
        _fail(str(exc))

    if not quiet:
        table = Table(title=f"Cost ({report.model})")
        table.add_column("Metric", style="bold cyan")
        table.add_column("Value")
        table.add_row(
            "Price / 1M tokens",
            f"${report.price.input_per_million:.2f} in / ${report.price.output_per_million:.2f} out",
        )
        table.add_row("Trials / passed", f"{report.trials} / {report.passed_trials}")
        table.add_row("Tokens", str(report.total_tokens))
        table.add_row("Total cost", f"${report.total_cost:.4f}")
        table.add_row("Cost per trial", f"${report.cost_per_trial:.4f}")
        table.add_row(
            "Cost per passed trial",
            "n/a" if report.cost_per_passed_trial is None else f"${report.cost_per_passed_trial:.4f}",
        )
        console.print(table)

    if json_out is not None:
        path = write_text(json_out, json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        if quiet:
            typer.echo(str(path))
        else:
            console.print(f"\n[dim]Artifact:[/dim] [green]{path}[/green]")


@app.command()
def calibrate(
    labels: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        readable=True,
        help="Labeled examples (.jsonl or .json): task, trajectory, human_score.",
    ),
    grader_specs: list[str] = typer.Option(
        ...,
        "--grader",
        "-g",
        help="Judge spec as JSON or a type name (repeatable; multiple specs must all pass).",
    ),
    pass_threshold: float = typer.Option(
        0.5, "--pass-threshold", min=0.0, max=1.0, help="Score cutoff for pass/fail agreement."
    ),
    min_kappa: float | None = typer.Option(
        None, "--min-kappa", help="Exit with code 1 unless Cohen's kappa reaches this bar."
    ),
    json_out: Path | None = typer.Option(None, "--json", help="Write the calibration report JSON."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only print artifact paths."),
) -> None:
    """Measure how well a judge agrees with human labels."""
    try:
        examples = _load_calibration_examples(labels)
    except (ValueError, KeyError, TypeError) as exc:
        _fail(f"invalid labels file {labels}: {exc}")

    specs = [_parse_grader_spec(spec) for spec in grader_specs]
    try:
        grader = build_grader(specs[0] if len(specs) == 1 else {"type": "all_of", "graders": specs})
        report = calibrate_judge(grader, examples, pass_threshold=pass_threshold)
    except ValueError as exc:
        _fail(str(exc))

    if not quiet:
        table = Table(title=f"Judge calibration (n={report.n})")
        table.add_column("Metric", style="bold cyan")
        table.add_column("Value")
        table.add_row("Agreement", f"{report.agreement:.3f}")
        table.add_row("Cohen's kappa", f"{report.kappa:.3f} ({report.interpretation})")
        table.add_row("Mean absolute error", f"{report.mae:.3f}")
        table.add_row("Spearman", "n/a" if report.spearman is None else f"{report.spearman:.3f}")
        confusion = report.confusion
        table.add_row(
            "Confusion",
            f"tp={confusion['tp']} tn={confusion['tn']} fp={confusion['fp']} fn={confusion['fn']}",
        )
        table.add_row(
            "Pass rate", f"human {report.human_pass_rate:.2f} vs judge {report.judge_pass_rate:.2f}"
        )
        table.add_row("Reliable", "yes" if report.is_reliable() else "no (needs n>=20, kappa>=0.6)")
        console.print(table)
        for item in report.disagreements:
            console.print(
                f"  [yellow]task {item['task_id']}[/yellow]: human {item['human_score']:.2f} "
                f"vs judge {item['judge_score']:.2f} - {item['rationale']}"
            )

    if json_out is not None:
        path = write_text(json_out, json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        if quiet:
            typer.echo(str(path))
        else:
            console.print(f"\n[dim]Artifact:[/dim] [green]{path}[/green]")

    if min_kappa is not None and report.kappa < min_kappa:
        err_console.print(
            f"[bold red]kappa {report.kappa:.3f} is below the {min_kappa:.3f} bar[/bold red]"
        )
        raise typer.Exit(1)


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Address to bind (loopback by default)."),
    port: int = typer.Option(8321, "--port", "-p", min=1, max=65535, help="Port to listen on."),
    runs_dir: Path = typer.Option(
        DEFAULT_RUNS_DIR, "--runs-dir", help="Directory containing run artifacts."
    ),
    password: str | None = typer.Option(
        None, "--password", help="Login password (default: generated, or $TRACEGRADE_PASSWORD)."
    ),
    open_viewer: bool = typer.Option(False, "--open", help="Open the viewer in your browser."),
) -> None:
    """Serve a local web viewer for your run artifacts (with login)."""
    from .server import serve as serve_viewer

    serve_viewer(
        host=host,
        port=port,
        runs_dir=runs_dir,
        password=password,
        open_browser=open_viewer,
    )


def _configure_output_encoding() -> None:
    """Make console output survive legacy terminals.

    Windows consoles default to a code page such as cp1252, where characters
    like ``Δ`` are unencodable and raise ``UnicodeEncodeError`` mid-table.
    Reconfiguring to UTF-8 with replacement keeps reports readable instead of
    crashing. Streams without ``reconfigure`` (test doubles, pipes) are skipped.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):  # pragma: no cover - exotic streams
            pass


def main() -> None:
    """Console entry point with broken-pipe protection.

    Piping output into a reader that exits early (``tracegrade --help | head``)
    raises ``BrokenPipeError`` on POSIX and a plain ``OSError`` from rich's
    Windows renderer on Windows. Neither should print a traceback.
    """
    _configure_output_encoding()
    try:
        app()
    except (BrokenPipeError, OSError) as exc:
        is_broken_pipe = isinstance(exc, BrokenPipeError) or (
            sys.platform == "win32" and getattr(exc, "errno", None) == 22
        )
        if not is_broken_pipe:
            raise
        # Point stdout at devnull so interpreter shutdown does not re-raise.
        try:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        except OSError:
            pass
        raise SystemExit(0) from None


if __name__ == "__main__":  # pragma: no cover
    main()
