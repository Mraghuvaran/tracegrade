"""Reproducible external validation: HumanEval subset, real local model.

The study runs a real model through Tracegrade's normal execution path:

- tasks come from the public HumanEval release (deterministic subset);
- the agent is an HTTP client for a local Ollama model (no paid API);
- each trial is graded by *running* the candidate program in a subprocess with
  a timeout and an import guard, via ``SubprocessGrader``;
- the artifact, HTML report and VALIDATION.md are written next to this script.

Usage::

    python validation/run_humaneval.py --limit 30 --trials 3 --concurrency 3

Everything is reproducible from the seed, the prompt template and the model
tag, all of which are recorded in the artifact metadata.
"""

from __future__ import annotations

import argparse
import gzip
import json
import random
import sys
import threading
import time
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tracegrade import (  # noqa: E402
    SubprocessGrader,
    Task,
    Trajectory,
    run_insights,
    run_suite,
)
from tracegrade.report import run_to_html, run_to_markdown  # noqa: E402
from tracegrade.stats import cluster_bootstrap_ci  # noqa: E402
from tracegrade.storage import save_run  # noqa: E402

HUMANEVAL_URL = (
    "https://raw.githubusercontent.com/openai/human-eval/master/data/HumanEval.jsonl.gz"
)

SYSTEM_PROMPT = (
    "You are a precise Python code completion engine. Complete the given "
    "function so that it satisfies its docstring and passes hidden tests. "
    "Return only Python code: no explanation, no example usage, no tests."
)

STOP = ["\nclass ", "\ndef ", "\n#", "\nif __name__", "\nprint(", "\n```"]


def load_humaneval(data_dir: Path) -> list[dict[str, Any]]:
    """Download once, then read the canonical 164-problem release."""
    raw = data_dir / "HumanEval.jsonl"
    if not raw.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        gz = data_dir / "HumanEval.jsonl.gz"
        print(f"downloading {HUMANEVAL_URL}", flush=True)
        urllib.request.urlretrieve(HUMANEVAL_URL, gz)
        raw.write_bytes(gzip.decompress(gz.read_bytes()))
    problems = [
        json.loads(line)
        for line in raw.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len(problems) != 164:
        raise RuntimeError(f"expected 164 HumanEval problems, found {len(problems)}")
    return problems


def select_problems(
    problems: list[dict[str, Any]], limit: int, seed: int
) -> list[dict[str, Any]]:
    """Deterministic subset; a fixed seed makes the study reproducible."""
    if limit <= 0:
        raise ValueError("limit must be positive")
    if limit >= len(problems):
        return sorted(problems, key=lambda item: item["task_id"])
    by_id = {problem["task_id"]: problem for problem in problems}
    picked = random.Random(seed).sample(sorted(by_id), limit)
    return [by_id[task_id] for task_id in sorted(picked)]


def make_agent(model: str, host: str, temperature: float, max_tokens: int):
    """A real agent: one Ollama chat call per task, no tools."""

    def agent(task: Task) -> Trajectory:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": task.prompt},
            ],
            "stream": False,
            "options": {
                "temperature": temperature,
                "top_p": 0.95,
                "num_predict": max_tokens,
                "num_ctx": 4096,
                "seed": 0,
            },
            "stop": STOP,
        }
        request = urllib.request.Request(
            f"{host.rstrip('/')}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=600) as response:
            data = json.load(response)
        message = (data.get("message") or {}).get("content") or ""
        usage = {
            "input_tokens": int(data.get("prompt_eval_count") or 0),
            "output_tokens": int(data.get("eval_count") or 0),
        }
        return Trajectory(
            final_answer=message,
            usage=usage,
            metadata={"model": model, "temperature": temperature},
        )

    return agent


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def display_path(path: Path) -> str:
    """Repo-relative path for public reports, with an absolute fallback."""
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def build_validation_markdown(
    run,
    insights: dict[str, Any],
    *,
    model: str,
    baseline: float | None,
    baseline_source: str,
    cluster_ci: tuple[float, float],
    cluster_score_ci: tuple[float, float],
    elapsed_s: float,
    subset: int,
    seed: int,
    trials: int,
    temperature: float,
    failures: Counter[str],
    artifacts: dict[str, Path],
) -> str:
    summary = run.summary()
    reliability = insights.get("reliability") or {}
    pass_ci = summary.get("pass_rate_ci") or [0.0, 0.0]
    total_tokens = int(summary.get("total_tokens") or 0)
    passes = sum(1 for result in run.results if result.passed)
    seconds_per_pass = elapsed_s / passes if passes else float("inf")

    lines = [
        "# External validation: HumanEval",
        "",
        f"Run `{run.run_id}` - {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## Setup",
        "",
        f"- **Benchmark**: OpenAI HumanEval, {subset} of 164 problems, "
        f"deterministic subset (seed {seed})",
        f"- **Model**: `{model}` served by local Ollama (CPU, quantized)",
        f"- **Agent**: single chat completion, temperature {temperature}, "
        "no tools, no retries",
        f"- **Trials**: {trials} per task ({run.trial_count} graded programs)",
        "- **Grader**: `SubprocessGrader` executes each candidate in an isolated "
        "Python process with a 10 s timeout and a denied-import guard",
        "- **Excluded**: `subprocess`, `socket`, `shutil`, `pathlib`, "
        "`ctypes`, `importlib`, `multiprocessing`, `signal` imports in generated code "
        "(`os` and `sys` are allowed so legitimate solutions are not rejected)",
        "- **Contamination**: Qwen reports 10-gram decontamination of HumanEval "
        "(arXiv:2409.12186), so a high score is not explained by verbatim leakage",
        "",
        "## Results",
        "",
        "| Metric | Value | 95% CI |",
        "| --- | --- | --- |",
        f"| Pass@1 (trial mean) | {pct(summary['pass_rate'])} | "
        f"{pct(cluster_ci[0])} - {pct(cluster_ci[1])} (task-cluster) |",
        f"| Row bootstrap (reference) | - | {pct(pass_ci[0])} - {pct(pass_ci[1])} |",
        f"| Mean score | {summary['mean_score']:.3f} | "
        f"{cluster_score_ci[0]:.3f} - {cluster_score_ci[1]:.3f} (task-cluster) |",
        f"| pass@k (k={trials}) | {pct(summary['pass_at_k'])} | - |",
        f"| pass^k (all {trials} trials) | {pct(summary['pass_hat_k'])} | - |",
        f"| Agent errors | {summary.get('error_rate', 0) * 100:.1f}% | - |",
        "",
        "Trials within a task are correlated; the headline interval resamples whole "
        "tasks, so three trials of one task count as one task, not three independent "
        "samples.",
        "",
    ]
    if reliability.get("available"):
        lines += [
            f"- **ICC (single trial)**: {reliability['icc']:.3f} - "
            f"{pct(reliability['task_variance_share'])} of score spread is real task signal",
            f"- **Trials needed** for 0.8 / 0.9 reliability: "
            f"{reliability['trials_for_0_8']} / {reliability['trials_for_0_9']}",
        ]
    else:
        lines.append(f"- **ICC**: unavailable ({reliability.get('reason', 'no repeats')})")
    lines += [
        f"- **Tokens**: {total_tokens:,} across {run.trial_count} trials",
        f"- **Wall clock**: {elapsed_s / 60:.1f} min "
        f"({seconds_per_pass:.1f} s per passing trial)",
        "- **API spend**: $0.00 (local CPU inference; no hosted provider)",
        "",
    ]

    if baseline is not None:
        delta = summary["pass_rate"] - baseline
        inside = cluster_ci[0] <= baseline <= cluster_ci[1]
        lines += [
            "## Comparison to the published baseline",
            "",
            f"- Reported pass@1 for `{model}`: **{pct(baseline)}**",
            f"- Measured here: **{pct(summary['pass_rate'])}** "
            f"(**{delta * 100:+.1f} pp**; task-cluster 95% CI "
            f"{pct(cluster_ci[0])} - {pct(cluster_ci[1])})",
            f"- Task-cluster interval covers the baseline: **{'yes' if inside else 'no'}**",
            f"- Source: {baseline_source}",
            "",
            (
                "The published baseline lies inside this run's task-cluster interval, "
                "so this study is consistent with it; it does not demonstrate a "
                "benchmark-wide improvement."
                if inside
                else "The published baseline lies outside this run's task-cluster interval."
            ),
            "",
            "**This is not a like-for-like reproduction.** Differences that can move "
            "the number in either direction:",
            "",
            "1. **Quantization** - Ollama's default 4-bit weights are not the "
            "full-precision checkpoint the baseline reports.",
            "2. **Sampling** - trials use temperature "
            f"{temperature} ({trials} samples), not greedy decoding.",
            f"3. **Subset** - {subset} of 164 problems; the interval above reflects only "
            "task sampling noise, not benchmark-wide variance.",
            "4. **Prompting** - a chat system prompt asks for code only, whereas "
            "HumanEval baselines typically use raw completion prompts.",
            "5. **Grading** - execution grading with an import guard can reject a "
            "program the reference harness would run (or vice versa).",
            "",
            "The honest claim is: *a "
            f"{subset}-task, execution-graded estimate that lands "
            "in the neighborhood of the published number*, not a leaderboard entry.",
            "",
        ]

    lines += ["## Failure anatomy", ""]
    if failures:
        for name, count in failures.most_common(10):
            lines.append(f"- `{name}`: {count}")
    else:
        lines.append("- No failures.")
    lines += [
        "",
        "## What the study caught",
        "",
        "The first pass exposed two harness defects, both fixed before this run:",
        "",
        "- `SubprocessGrader` passed non-ASCII trajectories through a locale pipe on "
        "Windows and crashed; it now serializes an ASCII-safe payload and uses UTF-8 pipes.",
        "- The execution grader's import guard rejected legitimate `os` imports; `os` "
        "and `sys` are now allowed, while process/network/filesystem modules stay blocked.",
        "",
        "The pre-fix run is retained under `artifacts/pre-fix/` for audit; the numbers "
        "above come from the fixed run.",
        "",
        "## Artifacts",
        "",
        f"- Run JSON: `{artifacts['json']}`",
        f"- HTML report: `{artifacts['html']}`",
        f"- Markdown report: `{artifacts['markdown']}`",
        "",
        "Reproduce:",
        "",
        "```bash",
        "python validation/run_humaneval.py --limit 30 --trials 3 --concurrency 3",
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen2.5-coder:3b")
    parser.add_argument("--host", default="http://127.0.0.1:11434")
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--max-tokens", type=int, default=384)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument(
        "--reported-pass1",
        type=float,
        default=0.841,
        help="Published HumanEval pass@1 for the model (default: Qwen2.5-Coder-3B).",
    )
    parser.add_argument(
        "--reported-source",
        default=(
            "Qwen2.5-Coder Technical Report (arXiv:2409.12186), Table 16: "
            "HumanEval 84.1 for Qwen2.5-Coder-3B-Instruct"
        ),
    )
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).parent)
    args = parser.parse_args()

    out_dir = args.out_dir.resolve()
    data_dir = out_dir / "data"
    artifacts_dir = out_dir / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    problems = load_humaneval(data_dir)
    selected = select_problems(problems, args.limit, args.seed)
    tasks = [
        Task(
            id=problem["task_id"],
            input=problem["prompt"],
            metadata={
                "benchmark": "humaneval",
                "split": "test",
                "entry_point": problem["entry_point"],
                "test": problem["test"],
            },
        )
        for problem in selected
    ]
    print(
        f"{len(tasks)} HumanEval tasks x {args.trials} trials with {args.model}",
        flush=True,
    )

    grader = SubprocessGrader(
        [sys.executable, str(Path(__file__).with_name("grade_humaneval.py"))],
        timeout_s=max(30.0, args.timeout * 2),
        name="humaneval-exec",
    )
    agent = make_agent(args.model, args.host, args.temperature, args.max_tokens)

    total = len(tasks) * args.trials
    done = 0
    passed = 0
    failures: Counter[str] = Counter()
    failure_lock = threading.Lock()

    def on_result(result) -> None:
        nonlocal done, passed
        with failure_lock:
            done += 1
            if result.passed:
                passed += 1
            elif result.error:
                failures["agent error"] += 1
            elif result.grades:
                rationale = result.grades[0].rationale or "failed"
                key = rationale.split(":")[0][:80]
                failures[key] += 1
            if done == total or done % 5 == 0:
                print(f"  {done}/{total} graded, {passed} passed", flush=True)

    started = time.perf_counter()
    run = run_suite(
        tasks,
        agent,
        [grader],
        suite_name="humaneval",
        agent_name=f"ollama-chat:{args.model}",
        trials=args.trials,
        concurrency=args.concurrency,
        on_result=on_result,
        metadata={
            "model": args.model,
            "benchmark": "HumanEval",
            "subset_size": len(tasks),
            "subset_seed": args.seed,
            "temperature": args.temperature,
            "max_tokens": args.max_tokens,
            "concurrency": args.concurrency,
            "provider": "ollama-local-cpu",
            "grader": "subprocess-execution",
            "denied_imports": "subprocess,socket,shutil,pathlib,ctypes,importlib,multiprocessing,signal",
        },
    )
    elapsed = time.perf_counter() - started

    run_path = save_run(run, artifacts_dir / f"humaneval-{run.run_id}.json")
    stamp = run.run_id
    html_path = artifacts_dir / f"humaneval-{stamp}.html"
    md_path = artifacts_dir / f"humaneval-{stamp}.md"
    html_path.write_text(run_to_html(run), encoding="utf-8")
    md_path.write_text(run_to_markdown(run), encoding="utf-8")

    insights = run_insights(run)
    clusters: dict[str, list[float]] = {}
    score_clusters: dict[str, list[float]] = {}
    for result in run.results:
        clusters.setdefault(result.task_id, []).append(1.0 if result.passed else 0.0)
        score_clusters.setdefault(result.task_id, []).append(float(result.score))
    cluster_ci = cluster_bootstrap_ci(clusters)
    cluster_score_ci = cluster_bootstrap_ci(score_clusters)
    validation_path = out_dir / "VALIDATION.md"
    validation_path.write_text(
        build_validation_markdown(
            run,
            insights,
            model=args.model,
            baseline=args.reported_pass1,
            baseline_source=args.reported_source,
            cluster_ci=cluster_ci,
            cluster_score_ci=cluster_score_ci,
            elapsed_s=elapsed,
            subset=len(tasks),
            seed=args.seed,
            trials=args.trials,
            temperature=args.temperature,
            failures=failures,
            artifacts={
                "json": display_path(run_path),
                "html": display_path(html_path),
                "markdown": display_path(md_path),
            },
        ),
        encoding="utf-8",
    )

    summary = run.summary()
    print("\nRESULT")
    print(json.dumps(
        {
            "run_id": run.run_id,
            "tasks": len(tasks),
            "trials": args.trials,
            "pass_rate": summary["pass_rate"],
            "pass_rate_ci": summary["pass_rate_ci"],
            "pass_rate_cluster_ci": [round(value, 4) for value in cluster_ci],
            "baseline_inside_cluster_ci": cluster_ci[0]
            <= args.reported_pass1
            <= cluster_ci[1],
            "pass_at_k": summary["pass_at_k"],
            "pass_hat_k": summary["pass_hat_k"],
            "mean_score": summary["mean_score"],
            "total_tokens": summary["total_tokens"],
            "elapsed_s": round(elapsed, 1),
            "seconds_per_pass": round(elapsed / passed, 1) if passed else None,
            "baseline": args.reported_pass1,
            "delta_pp": round((summary["pass_rate"] - args.reported_pass1) * 100, 1),
            "failures": dict(failures.most_common(10)),
            "artifacts": {
                "json": str(run_path),
                "html": str(html_path),
                "validation": str(validation_path),
            },
        },
        indent=2,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
