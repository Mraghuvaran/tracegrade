"""Aggregate the full-benchmark validation runs into one public report.

Reads the run artifacts produced by ``run_humaneval.py`` for each model,
recomputes task-cluster intervals, and writes ``FULL_VALIDATION.md`` plus
``results-full.json`` next to this script. Also reports a paired comparison
between the two models on shared tasks (sign-flip test on per-task pass-rate
deltas), so a model difference is never asserted from point estimates alone.

Usage::

    python validation/compare_full.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tracegrade import sign_flip_test  # noqa: E402
from tracegrade.insights import run_insights  # noqa: E402
from tracegrade.stats import bootstrap_ci, cluster_bootstrap_ci  # noqa: E402
from tracegrade.storage import load_run  # noqa: E402

BASELINE_SOURCE = (
    "Qwen2.5-Coder Technical Report (arXiv:2409.12186), Table 16 (EvalPlus protocol)"
)

MODELS = [
    {
        "label": "Qwen2.5-Coder-3B-Instruct",
        "local_tag": "qwen2.5-coder:3b",
        "directory": "full-qwen2.5-coder-3b",
        "baseline": 0.841,
        "reproduce": (
            "python validation/run_humaneval.py --limit 164 --trials 3 "
            "--concurrency 4 --out-dir validation/full-qwen2.5-coder-3b"
        ),
    },
    {
        "label": "Qwen2.5-Coder-7B-Instruct",
        "local_tag": "qwen2.5-coder:7b",
        "directory": "full-qwen2.5-coder-7b",
        "baseline": 0.884,
        "reproduce": (
            "python validation/run_humaneval.py --model qwen2.5-coder:7b "
            "--limit 164 --trials 3 --concurrency 4 --reported-pass1 0.884 "
            "--out-dir validation/full-qwen2.5-coder-7b"
        ),
    },
    {
        "label": "DeepSeek V4.1 Flash",
        "local_tag": "deepseek-v4.1-flash",
        "directory": "full-deepseek-v4.1-flash",
        "baseline": None,
        "reproduce": (
            "python validation/run_humaneval.py --provider go "
            "--model deepseek-v4.1-flash --limit 164 --trials 3 "
            "--concurrency 8 --max-tokens 3072 --reported-pass1 -1 "
            "--out-dir validation/full-deepseek-v4.1-flash"
        ),
    },
    {
        "label": "SubQ Savant 1.4 Free",
        "local_tag": "subq-savant-1.4-free",
        "directory": "full-subq-savant-1.4-free",
        "baseline": None,
        "reproduce": (
            "python validation/run_humaneval.py --provider go "
            "--model subq-savant-1.4-free --limit 164 --trials 3 "
            "--concurrency 8 --max-tokens 3072 --reported-pass1 -1 "
            "--out-dir validation/full-subq-savant-1.4-free"
        ),
    },
]

REGISTRY = {model["directory"]: model for model in MODELS}


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def latest_artifact(directory: Path) -> Path | None:
    artifacts = directory / "artifacts"
    if not artifacts.exists():
        return None
    candidates = sorted(artifacts.glob("*.json"), key=lambda p: p.stat().st_mtime)
    return candidates[-1] if candidates else None


def summarize_run(path: Path) -> dict[str, Any]:
    run = load_run(path)
    insights = run_insights(run)
    summary = run.summary()
    pass_clusters: dict[str, list[float]] = {}
    score_clusters: dict[str, list[float]] = {}
    for result in run.results:
        pass_clusters.setdefault(result.task_id, []).append(1.0 if result.passed else 0.0)
        score_clusters.setdefault(result.task_id, []).append(float(result.score))
    reliability = insights.get("reliability") or {}
    passes = sum(1 for result in run.results if result.passed)
    list_cost = sum(
        float(result.trajectory.metadata.get("list_cost") or 0.0)
        for result in run.results
    )
    return {
        "run_id": run.run_id,
        "artifact": path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path),
        "tasks": len(pass_clusters),
        "trials_per_task": run.metadata.get("trials") or _infer_trials(run),
        "graded": len(run.results),
        "passes": passes,
        "pass_rate": summary["pass_rate"],
        "cluster_ci": list(cluster_bootstrap_ci(pass_clusters)),
        "row_ci": list(summary["pass_rate_ci"]),
        "score_cluster_ci": list(cluster_bootstrap_ci(score_clusters)),
        "pass_at_k": summary["pass_at_k"],
        "pass_hat_k": summary["pass_hat_k"],
        "icc": reliability.get("icc") if reliability.get("available") else None,
        "tokens": int(summary["total_tokens"]),
        "tokens_per_pass": (int(summary["total_tokens"]) / passes) if passes else None,
        "duration_s": round(float(run.duration_s or 0.0), 1),
        "seconds_per_pass": round(float(run.duration_s or 0.0) / passes, 1) if passes else None,
        "list_cost": round(list_cost, 6),
        "provider": run.metadata.get("provider"),
        "per_task_pass_rate": {
            task_id: sum(values) / len(values) for task_id, values in pass_clusters.items()
        },
    }


def _infer_trials(run) -> int | None:
    counts = {}
    for result in run.results:
        counts[result.task_id] = counts.get(result.task_id, 0) + 1
    if not counts:
        return None
    values = set(counts.values())
    return values.pop() if len(values) == 1 else None


def paired_comparison(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Per-task pass-rate deltas (right - left) over shared tasks."""
    left_rates = left["per_task_pass_rate"]
    right_rates = right["per_task_pass_rate"]
    shared = sorted(set(left_rates) & set(right_rates))
    deltas = [right_rates[task_id] - left_rates[task_id] for task_id in shared]
    if not deltas:
        return {"shared_tasks": 0}
    mean_delta = sum(deltas) / len(deltas)
    ci = bootstrap_ci(deltas) if len(deltas) > 1 else (mean_delta, mean_delta)
    return {
        "shared_tasks": len(shared),
        "mean_delta_pp": mean_delta * 100,
        "ci_pp": [ci[0] * 100, ci[1] * 100],
        "sign_flip_p": sign_flip_test(deltas) if len(deltas) > 1 else None,
        "wins": sum(1 for d in deltas if d > 0),
        "losses": sum(1 for d in deltas if d < 0),
        "ties": sum(1 for d in deltas if d == 0),
    }


def build_markdown(entries: list[dict[str, Any]], paired: dict[str, Any] | None) -> str:
    lines = [
        "# Full-benchmark validation: HumanEval (164 tasks)",
        "",
        "Two models, three trials per task, execution grading through "
        "Tracegrade. Intervals are task-cluster bootstraps: whole tasks are "
        "resampled because repeated trials of one task are correlated.",
        "",
        "| Model | Pass@1 | Task-cluster 95% CI | Row bootstrap (reference) | "
        "ICC | Published | Delta | In interval |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for entry in entries:
        model = entry["model"]
        result = entry["result"]
        baseline = model["baseline"]
        if baseline is None:
            published_text = "n/a"
            delta_text = "n/a"
            inside_text = "n/a"
        else:
            inside = result["cluster_ci"][0] <= baseline <= result["cluster_ci"][1]
            published_text = pct(baseline)
            delta_text = f"{(result['pass_rate'] - baseline) * 100:+.1f} pp"
            inside_text = "yes" if inside else "no"
        icc_text = f"{result['icc']:.3f}" if result["icc"] is not None else "n/a"
        lines.append(
            f"| {model['label']} (`{model['local_tag']}`) | "
            f"{pct(result['pass_rate'])} | {pct(result['cluster_ci'][0])} - "
            f"{pct(result['cluster_ci'][1])} | {pct(result['row_ci'][0])} - "
            f"{pct(result['row_ci'][1])} | {icc_text} | "
            f"{published_text} | {delta_text} | {inside_text} |"
        )
    published = [
        f"{entry['model']['label']} {pct(entry['model']['baseline'])}"
        for entry in entries
        if entry["model"]["baseline"] is not None
    ]
    lines += [
        "",
        (
            f"Published baselines: {BASELINE_SOURCE}: {', '.join(published)}."
            if published
            else "No verified published HumanEval baselines for these hosted "
            "models; absolute estimates with intervals only."
        ),
        "",
        "## Cost and reliability",
        "",
        "| Model | Tokens | Tokens / pass | Wall clock | s / pass | API spend |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for entry in entries:
        result = entry["result"]
        tokens_per_pass = (
            f"{result['tokens_per_pass']:.0f}" if result["tokens_per_pass"] else "n/a"
        )
        seconds_per_pass = (
            f"{result['seconds_per_pass']:.1f}" if result["seconds_per_pass"] else "n/a"
        )
        spend_text = (
            f"${result['list_cost']:.4f} list cost"
            if result.get("list_cost")
            else "$0.00 (local CPU)"
        )
        lines.append(
            f"| {entry['model']['label']} | {result['tokens']:,} | "
            f"{tokens_per_pass} | {result['duration_s'] / 60:.1f} min | "
            f"{seconds_per_pass} | {spend_text} |"
        )
    lines += [
        "",
        "## Paired model comparison",
        "",
    ]
    if paired and paired.get("shared_tasks"):
        left_label = paired.get("left_label") or "left"
        right_label = paired.get("right_label") or "right"
        lines += [
            f"- Shared tasks: {paired['shared_tasks']}",
            f"- Mean per-task pass-rate delta ({right_label} - {left_label}): "
            f"{paired['mean_delta_pp']:+.1f} pp "
            f"(95% CI {paired['ci_pp'][0]:+.1f} to {paired['ci_pp'][1]:+.1f} pp)",
            f"- Sign-flip permutation p: "
            f"{paired['sign_flip_p']:.3f}" if paired["sign_flip_p"] is not None else "- Sign-flip permutation p: n/a",
            f"- Per-task record: {paired['wins']} wins, {paired['losses']} losses, "
            f"{paired['ties']} ties ({right_label} vs {left_label})",
            "",
            (
                "The paired delta is not statistically reliable at this sample size; "
                "treat the ordering as provisional."
                if (paired["sign_flip_p"] is None or paired["sign_flip_p"] >= 0.05
                    or paired["ci_pp"][0] <= 0 <= paired["ci_pp"][1])
                else "The paired delta clears the resampling tests; see the interval above."
            ),
            "",
        ]
    else:
        lines += ["- No shared tasks between the two runs; no paired comparison is possible.", ""]

    lines += [
        "## Caveats (still apply at full scale)",
        "",
        "1. **Serving** - local quantized weights or hosted endpoint routing "
        "may differ from the full-precision checkpoints behind published numbers.",
        "2. **Sampling** - temperature 0.2 with 3 trials, not greedy decoding.",
        "3. **Prompting** - a chat system prompt asking for code only, not the "
        "EvalPlus raw-completion protocol.",
        "4. **Grading** - execution with a 10 s timeout and a denied-import guard "
        "(process/network/filesystem modules blocked; `os`/`sys` allowed).",
        "5. **Contamination** - Qwen reports 10-gram decontamination of HumanEval "
        "(arXiv:2409.12186).",
        "",
        "A point estimate above a published baseline, with the baseline inside "
        "the task-cluster interval, is consistency — not a demonstrated win.",
        "",
        "## Artifacts",
        "",
    ]
    for entry in entries:
        lines.append(f"- {entry['model']['label']}: `{entry['result']['artifact']}`")
    lines += [
        "",
        "Reproduce:",
        "",
        "```bash",
        *[entry["model"]["reproduce"] for entry in entries],
        (
            "python validation/compare_full.py "
            f"--left {entries[0]['model']['directory']} "
            f"--right {entries[1]['model']['directory']}"
            if len(entries) == 2
            else "python validation/compare_full.py"
        ),
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--left",
        default="full-deepseek-v4.1-flash",
        choices=sorted(REGISTRY),
        help="Baseline-side model directory (under validation/).",
    )
    parser.add_argument(
        "--right",
        default="full-subq-savant-1.4-free",
        choices=sorted(REGISTRY),
        help="Candidate-side model directory (under validation/).",
    )
    args = parser.parse_args()

    base = Path(__file__).resolve().parent
    entries: list[dict[str, Any]] = []
    missing: list[str] = []
    for directory in (args.left, args.right):
        model = REGISTRY[directory]
        artifact = latest_artifact(base / directory)
        if artifact is None:
            missing.append(directory)
            continue
        entries.append({"model": model, "result": summarize_run(artifact)})
    if missing:
        print(f"missing artifacts for: {', '.join(missing)}", file=sys.stderr)
        return 2
    if len(entries) < 2:
        print("need at least two completed model runs", file=sys.stderr)
        return 2

    paired = paired_comparison(entries[0]["result"], entries[1]["result"])
    paired["left_label"] = entries[0]["model"]["label"]
    paired["right_label"] = entries[1]["model"]["label"]
    has_baseline = any(entry["model"]["baseline"] is not None for entry in entries)
    report = {
        "benchmark": "HumanEval",
        "tasks": entries[0]["result"]["tasks"],
        "trials_per_task": entries[0]["result"]["trials_per_task"],
        "baseline_source": BASELINE_SOURCE if has_baseline else None,
        "models": [
            {
                "label": entry["model"]["label"],
                "local_tag": entry["model"]["local_tag"],
                "baseline": entry["model"]["baseline"],
                **{
                    key: value
                    for key, value in entry["result"].items()
                    if key != "per_task_pass_rate"
                },
            }
            for entry in entries
        ],
        "paired": paired,
    }
    (base / "FULL_VALIDATION.md").write_text(build_markdown(entries, paired), encoding="utf-8")
    (base / "results-full.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps(
        {
            "models": [
                {
                    "label": entry["model"]["label"],
                    "pass_rate": entry["result"]["pass_rate"],
                    "cluster_ci": entry["result"]["cluster_ci"],
                    "baseline": entry["model"]["baseline"],
                    "baseline_inside": (
                        entry["result"]["cluster_ci"][0]
                        <= entry["model"]["baseline"]
                        <= entry["result"]["cluster_ci"][1]
                        if entry["model"]["baseline"] is not None
                        else None
                    ),
                }
                for entry in entries
            ],
            "paired": paired,
        },
        indent=2,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
