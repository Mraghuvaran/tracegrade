"""Tests for the full-benchmark aggregation helpers."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "compare_full", ROOT / "validation" / "compare_full.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _result(pass_rate, cluster_ci, per_task):
    return {
        "artifact": "validation/fake.json",
        "tasks": len(per_task),
        "pass_rate": pass_rate,
        "cluster_ci": cluster_ci,
        "row_ci": [pass_rate, pass_rate],
        "score_cluster_ci": [pass_rate, pass_rate],
        "icc": 1.0,
        "tokens": 1000,
        "tokens_per_pass": 100.0,
        "duration_s": 600.0,
        "seconds_per_pass": 60.0,
        "per_task_pass_rate": per_task,
    }


def test_paired_comparison_counts_and_sign():
    module = _load()
    left = _result(0.5, [0.4, 0.6], {"a": 0.0, "b": 1.0, "c": 0.5})
    right = _result(0.5, [0.4, 0.6], {"a": 1.0, "b": 1.0, "c": 0.0, "d": 1.0})
    paired = module.paired_comparison(left, right)
    assert paired["shared_tasks"] == 3
    assert paired["wins"] == 1
    assert paired["losses"] == 1
    assert paired["ties"] == 1
    assert paired["mean_delta_pp"] == 16.666666666666664


def test_build_markdown_states_baseline_inside_interval():
    module = _load()
    entries = [
        {
            "model": module.MODELS[0],
            "result": _result(0.9, [0.767, 1.0], {"a": 1.0}),
        },
        {
            "model": module.MODELS[1],
            "result": _result(0.88, [0.80, 0.95], {"a": 1.0}),
        },
    ]
    text = module.build_markdown(entries, {"shared_tasks": 0})
    assert "76.7%" in text or "76.7" in text
    assert "yes" in text  # baseline inside interval for at least the 3B row
    assert "not a demonstrated win" in text
    assert "beats" not in text.lower()
    assert "outperform" not in text.lower()
