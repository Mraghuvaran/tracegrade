import pytest

from tracegrade import (
    GradeResult,
    ModelPrice,
    RunResult,
    TaskResult,
    Trajectory,
    cost_of,
    price_for,
    run_cost,
)
from tracegrade.pricing import MODEL_PRICES, canonical_model


def test_price_for_exact_prefix_and_unknown():
    assert price_for("gpt-4o") == MODEL_PRICES["gpt-4o"]
    assert price_for("gpt-4o-2024-08-06") == MODEL_PRICES["gpt-4o"]
    # Longest prefix wins: mini is cheaper than 4o.
    assert price_for("gpt-4o-mini-2024-07-18") == MODEL_PRICES["gpt-4o-mini"]
    custom = {"my-model": ModelPrice(1.0, 2.0)}
    assert price_for("my-model-v2", custom) == custom["my-model"]
    with pytest.raises(ValueError):
        price_for("definitely-not-a-model")


def test_canonical_model_normalizes_labels():
    assert canonical_model("gpt-4o") == "gpt-4o"
    assert canonical_model("openai/gpt-4o-mini") == "gpt-4o-mini"
    assert canonical_model("gpt-4o-mini-2024-07-18") == "gpt-4o-mini"
    assert canonical_model("anthropic/claude-3-5-haiku-20241022") == "claude-3-5-haiku"
    assert canonical_model("gpt-5-mini") == "gpt-5-mini"
    assert canonical_model("gpt-5-mini-2025-08-07") == "gpt-5-mini"
    assert canonical_model("definitely-not-a-model") is None
    assert canonical_model("mine-v2", {"mine": ModelPrice(1.0, 1.0)}) == "mine"


def test_cost_of():
    usage = {"input_tokens": 1000, "output_tokens": 500}
    assert cost_of(usage, "gpt-4o-mini") == pytest.approx(1000 * 0.15 / 1e6 + 500 * 0.60 / 1e6)
    assert cost_of({}, "gpt-4o-mini") == 0.0
    assert cost_of(usage, "custom", {"custom": ModelPrice(1.0, 2.0)}) == pytest.approx(
        1000 * 1.0 / 1e6 + 500 * 2.0 / 1e6
    )


def _run():
    results = [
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
    ]
    return RunResult(run_id="r", results=results)


def test_run_cost_unit_economics():
    report = run_cost(_run(), "gpt-4o-mini")
    expected = (3000 * 0.15 + 1500 * 0.60) / 1e6
    assert report.total_cost == pytest.approx(expected)
    assert report.total_tokens == 4500
    assert report.trials == 2
    assert report.passed_trials == 1
    assert report.cost_per_trial == pytest.approx(expected / 2)
    assert report.cost_per_passed_trial == pytest.approx(expected)
    payload = report.to_dict()
    assert payload["model"] == "gpt-4o-mini"
    assert payload["cost_per_passed_trial_usd"] == pytest.approx(expected)


def test_run_cost_without_passes_has_no_cost_per_success():
    run = RunResult(
        run_id="r",
        results=[TaskResult(task_id="a", grades=[GradeResult("g", 0.0, False, "")])],
    )
    report = run_cost(run, "gpt-4o-mini")
    assert report.total_cost == 0.0
    assert report.cost_per_passed_trial is None
    with pytest.raises(ValueError):
        run_cost(run, "definitely-not-a-model")
