import math

import pytest

from tracegrade.inference import (
    alpha_spending,
    paired_deltas,
    sequential_decision,
    sign_flip_test,
    stratified_bootstrap_ci,
    tost_equivalence,
)


def test_paired_deltas():
    assert paired_deltas([1, 2], [1.5, 1.0]) == [0.5, -1.0]
    with pytest.raises(ValueError):
        paired_deltas([1], [1, 2])
    with pytest.raises(ValueError):
        paired_deltas([], [])


def test_sign_flip_detects_consistent_improvement():
    # Eight tasks, every one improved: the exact minimum two-sided p is 2/256.
    p = sign_flip_test([0.2] * 8, n_resamples=20000)
    assert p < 0.01
    assert sign_flip_test([0.2, -0.2, 0.2, -0.2], n_resamples=4000) > 0.5


def test_sign_flip_all_zero_is_uninformative():
    assert sign_flip_test([0.0, 0.0, 0.0]) == 1.0


def test_sign_flip_validation_and_determinism():
    with pytest.raises(ValueError):
        sign_flip_test([])
    with pytest.raises(ValueError):
        sign_flip_test([0.1], n_resamples=0)
    first = sign_flip_test([0.1, 0.3, -0.1, 0.2], n_resamples=500)
    second = sign_flip_test([0.1, 0.3, -0.1, 0.2], n_resamples=500)
    assert first == second


def test_tost_equivalent_when_delta_is_inside_margin():
    deltas = [0.01, -0.01, 0.0, 0.02, -0.02, 0.005, -0.005, 0.0]
    result = tost_equivalence(deltas=deltas, margin=0.05)
    assert result.equivalent is True
    assert result.p_value < 0.05
    assert result.ci[0] > -0.05 and result.ci[1] < 0.05
    assert result.n == len(deltas)
    assert result.to_dict()["equivalent"] is True


def test_tost_not_equivalent_when_delta_exceeds_margin():
    deltas = [0.12, 0.10, 0.14, 0.11, 0.13, 0.09]
    result = tost_equivalence(deltas=deltas, margin=0.05)
    assert result.equivalent is False
    assert result.p_value > 0.05


def test_tost_accepts_paired_sequences():
    baseline = [0.5, 0.6, 0.55, 0.52, 0.58]
    candidate = [0.51, 0.59, 0.56, 0.53, 0.57]
    result = tost_equivalence(baseline, candidate, margin=0.05)
    assert result.equivalent is True
    assert result.observed_delta == pytest.approx(0.002)


def test_tost_zero_variance_path():
    result = tost_equivalence(deltas=[0.01, 0.01, 0.01], margin=0.05)
    assert result.standard_error == 0.0
    assert result.equivalent is True
    outside = tost_equivalence(deltas=[0.2, 0.2, 0.2], margin=0.05)
    assert outside.equivalent is False


def test_tost_validation():
    with pytest.raises(ValueError):
        tost_equivalence(deltas=[0.1], margin=0.05)
    with pytest.raises(ValueError):
        tost_equivalence(deltas=[0.1, 0.2], margin=0.0)
    with pytest.raises(ValueError):
        tost_equivalence(deltas=[0.1, 0.2], alpha=0.7)
    with pytest.raises(ValueError):
        tost_equivalence()


def test_stratified_bootstrap_preserves_strata():
    strata = {"easy": [1.0] * 60, "hard": [0.0] * 10}
    result = stratified_bootstrap_ci(strata, n_resamples=400)
    # Pooled mean is 60/70 ≈ 0.857, and the CI must sit around it.
    assert result["estimate"] == pytest.approx(60 / 70)
    low, high = result["ci"]
    assert low <= result["estimate"] <= high
    assert result["strata"]["hard"]["n"] == 10
    assert result["strata"]["easy"]["mean"] == 1.0


def test_stratified_bootstrap_handles_tiny_strata_and_validation():
    result = stratified_bootstrap_ci({"only": [0.5]}, n_resamples=50)
    assert result["ci"] == (0.5, 0.5)
    with pytest.raises(ValueError):
        stratified_bootstrap_ci({})
    with pytest.raises(ValueError):
        stratified_bootstrap_ci({"empty": []})


def test_alpha_spending_boundaries():
    obf_first = alpha_spending(0.5, alpha=0.05, method="obrien-fleming")
    obf_last = alpha_spending(1.0, alpha=0.05, method="obrien-fleming")
    pocock_first = alpha_spending(0.5, alpha=0.05, method="pocock")
    assert 0 < obf_first < 0.05
    assert obf_last == pytest.approx(0.05)
    assert obf_first < pocock_first  # OBF demands stronger early evidence
    assert alpha_spending(0.25) < obf_first
    with pytest.raises(ValueError):
        alpha_spending(0.0)
    with pytest.raises(ValueError):
        alpha_spending(1.5)
    with pytest.raises(ValueError):
        alpha_spending(0.5, method="nope")


def test_sequential_decision():
    early = sequential_decision(0.03, look=1, planned_looks=4)
    assert early.stop is False  # 0.03 does not clear the early OBF boundary
    final = sequential_decision(0.01, look=4, planned_looks=4)
    assert final.stop is True
    assert final.nominal_alpha == pytest.approx(0.05)
    pocock = sequential_decision(0.01, look=2, planned_looks=4, method="pocock")
    assert pocock.to_dict()["method"] == "pocock"
    with pytest.raises(ValueError):
        sequential_decision(0.1, look=0, planned_looks=4)
    with pytest.raises(ValueError):
        sequential_decision(0.1, look=5, planned_looks=4)
    with pytest.raises(ValueError):
        sequential_decision(1.5, look=1, planned_looks=4)


def test_obf_boundary_matches_closed_form():
    alpha = 0.05
    z = 1.959963984540054  # two-sided 5%
    expected = 2 * (1 - 0.5 * (1 + math.erf((z / math.sqrt(0.5)) / math.sqrt(2))))
    assert alpha_spending(0.5, alpha=alpha) == pytest.approx(expected)
