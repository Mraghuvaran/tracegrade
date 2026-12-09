import pytest

from tracegrade import stats


def test_mean_and_stdev_edge_cases():
    assert stats.mean([]) == 0.0
    assert stats.mean([1, 2, 3]) == 2.0
    assert stats.stdev([3]) == 0.0
    assert stats.stdev([1, 2, 3]) == pytest.approx(1.0)


def test_percentile_interpolates():
    values = [1, 2, 3, 4]
    assert stats.percentile(values, 0) == 1
    assert stats.percentile(values, 50) == pytest.approx(2.5)
    assert stats.percentile(values, 100) == 4
    assert stats.percentile([], 50) == 0.0
    assert stats.percentile([7], 95) == 7


def test_bootstrap_ci_is_deterministic_and_bounded():
    values = [0, 1, 1, 1, 0, 1, 1, 0, 1, 1]
    first = stats.bootstrap_ci(values, seed=7)
    second = stats.bootstrap_ci(values, seed=7)
    assert first == second
    low, high = first
    assert 0 <= low <= high <= 1
    assert low <= stats.mean(values) <= high


def test_bootstrap_ci_empty():
    assert stats.bootstrap_ci([]) == (0.0, 0.0)


def test_pass_hat_k():
    assert stats.pass_hat_k([True, True]) == 1.0
    assert stats.pass_hat_k([True, False]) == 0.0
    assert stats.pass_hat_k([]) == 0.0


def test_pass_at_k_estimator():
    passes = [True, False]
    assert stats.pass_at_k(passes, k=1) == pytest.approx(0.5)
    assert stats.pass_at_k(passes, k=2) == pytest.approx(1.0)
    assert stats.pass_at_k([True, True, True]) == 1.0
    assert stats.pass_at_k([False, False]) == 0.0
    with pytest.raises(ValueError):
        stats.pass_at_k(passes, k=3)


def test_clamp():
    assert stats.clamp(2) == 1.0
    assert stats.clamp(-1) == 0.0
    assert stats.clamp(float("nan")) == 0.0
    assert stats.clamp(0.5) == 0.5


def test_summarize():
    summary = stats.summarize([1, 2, 3])
    assert summary["n"] == 3
    assert summary["mean"] == 2
    assert "ci_low" in summary and "ci_high" in summary


def test_bootstrap_p_value():
    assert stats.bootstrap_p_value([]) == 1.0
    assert stats.bootstrap_p_value([0, 0, 0]) == 1.0
    assert stats.bootstrap_p_value([1.0] * 8) < 0.05
    assert stats.bootstrap_p_value([0.2, -0.1, 0.15, -0.12]) > 0.05


def test_minimum_detectable_effect_and_required_trials():
    values = [0.0, 1.0] * 10
    mde = stats.minimum_detectable_effect(values)
    assert mde > 0
    # The inversion is approximate and rounds up: it lands on the sample size, ±1.
    assert 19 <= stats.required_trials(mde, values) <= 21
    assert stats.minimum_detectable_effect([1]) == 0.0
    assert stats.required_trials(1.0, [1]) == 1
    with pytest.raises(ValueError):
        stats.required_trials(0, values)


def test_cluster_bootstrap_is_deterministic_and_bounded():
    clusters = {"a": [1.0, 1.0], "b": [1.0, 0.0], "c": [0.0, 0.0]}
    low, high = stats.cluster_bootstrap_ci(clusters, n_resamples=2000)
    assert 0.0 <= low <= high <= 1.0
    assert low < 0.5 < high
    assert stats.cluster_bootstrap_ci(clusters) == stats.cluster_bootstrap_ci(clusters)


def test_cluster_bootstrap_edge_cases():
    assert stats.cluster_bootstrap_ci({}) == (0.0, 0.0)
    assert stats.cluster_bootstrap_ci({"empty": []}) == (0.0, 0.0)
    assert stats.cluster_bootstrap_ci({"only": [1.0, 1.0]}) == (1.0, 1.0)


def test_cluster_bootstrap_is_wider_than_row_bootstrap_when_trials_correlate():
    # Nine mostly-passing tasks and one failing task, ten trials each: trials are
    # replicates, so the effective sample size is ten tasks, not one hundred rows.
    clusters = {f"t{i}": [1.0] * 9 + [0.0] for i in range(9)}
    clusters["bad"] = [0.0] * 10
    rows = [value for values in clusters.values() for value in values]
    cluster_low, cluster_high = stats.cluster_bootstrap_ci(clusters, seed=1)
    row_low, row_high = stats.bootstrap_ci(rows, seed=1)
    assert (cluster_high - cluster_low) > (row_high - row_low)
