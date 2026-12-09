"""Small, dependency-free statistics helpers used in run summaries.

Agent evals are noisy: a handful of tasks and a stochastic scaffold can move a
pass rate by ten points. Tracegrade reports bootstrap confidence intervals and
pass@k / pass^k alongside point estimates so a launch decision is not made on
noise alone.
"""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Callable, Mapping, Sequence
from statistics import NormalDist

Statistic = Callable[[Sequence[float]], float]


def mean(values: Sequence[float]) -> float:
    """Arithmetic mean; returns 0.0 for an empty sequence."""
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def stdev(values: Sequence[float]) -> float:
    """Sample standard deviation; returns 0.0 for fewer than two values."""
    values = list(values)
    return statistics.stdev(values) if len(values) > 1 else 0.0


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    """Clamp ``value`` into ``[low, high]``; NaN becomes ``low``."""
    value = float(value)
    if math.isnan(value):
        return low
    return max(low, min(high, value))


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile, ``q`` in ``[0, 100]``."""
    values = sorted(float(v) for v in values)
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    rank = (len(values) - 1) * clamp(q, 0.0, 100.0) / 100.0
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return values[low]
    fraction = rank - low
    return values[low] * (1.0 - fraction) + values[high] * fraction


def bootstrap_ci(
    values: Sequence[float],
    statistic: Statistic = mean,
    n_resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> tuple[float, float]:
    """Percentile bootstrap confidence interval for ``statistic``.

    Deterministic for a fixed ``seed`` so reports are reproducible.
    """
    values = [float(v) for v in values]
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)
    size = len(values)
    samples = [
        statistic([values[rng.randrange(size)] for _ in range(size)])
        for _ in range(n_resamples)
    ]
    samples.sort()
    alpha = (1.0 - clamp(confidence, 0.0, 1.0)) / 2.0
    return (percentile(samples, alpha * 100.0), percentile(samples, (1.0 - alpha) * 100.0))


def cluster_bootstrap_ci(
    clusters: Mapping[str, Sequence[float]],
    statistic: Statistic = mean,
    n_resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> tuple[float, float]:
    """Percentile bootstrap that resamples whole clusters (tasks), not rows.

    Repeated trials of one task are correlated, so resampling the pooled rows
    pretends there is more independent evidence than there is. Resampling
    clusters preserves that correlation and answers the question that matters:
    how much would this estimate move if the benchmark drew a different set of
    tasks?
    """
    groups = {
        str(name): [float(value) for value in values]
        for name, values in clusters.items()
        if values
    }
    if not groups:
        return (0.0, 0.0)
    names = list(groups)
    rng = random.Random(seed)
    samples: list[float] = []
    for _ in range(n_resamples):
        pooled: list[float] = []
        for _ in names:
            pooled.extend(groups[names[rng.randrange(len(names))]])
        samples.append(float(statistic(pooled)))
    samples.sort()
    alpha = (1.0 - clamp(confidence, 0.0, 1.0)) / 2.0
    return (percentile(samples, alpha * 100.0), percentile(samples, (1.0 - alpha) * 100.0))


def pass_hat_k(passes: Sequence[bool]) -> float:
    """``pass^k``: 1.0 only when every one of the k trials passed.

    This is the "reliability" metric (tau-bench style): it answers "would this
    task still pass if I ran it k times?" rather than "did it pass once?".
    """
    passes = list(passes)
    return 1.0 if passes and all(passes) else 0.0


def pass_at_k(passes: Sequence[bool], k: int | None = None) -> float:
    """Unbiased ``pass@k`` estimator: probability at least one of k draws passes.

    ``k`` defaults to the number of trials. With ``k == n`` this reduces to
    "at least one trial passed".
    """
    passes = list(passes)
    n = len(passes)
    if n == 0:
        return 0.0
    k = n if k is None else int(k)
    if k <= 0 or k > n:
        raise ValueError(f"k must be between 1 and {n}, got {k}")
    successes = sum(1 for p in passes if p)
    if n - successes < k:
        return 1.0
    return 1.0 - math.comb(n - successes, k) / math.comb(n, k)


def bootstrap_p_value(
    deltas: Sequence[float],
    n_resamples: int = 2000,
    seed: int = 0,
) -> float:
    """Two-sided bootstrap p-value for H0: mean(deltas) == 0.

    Percentile bootstrap of the mean, recentred under the null. Uses the
    standard ``(extreme + 1) / (n + 1)`` correction so the value is never 0.
    """
    deltas = [float(d) for d in deltas]
    if not deltas:
        return 1.0
    observed = mean(deltas)
    if observed == 0:
        return 1.0
    rng = random.Random(seed)
    size = len(deltas)
    extreme = 0
    for _ in range(n_resamples):
        resampled = mean([deltas[rng.randrange(size)] for _ in range(size)])
        if abs(resampled - observed) >= abs(observed):
            extreme += 1
    return min(1.0, (extreme + 1) / (n_resamples + 1))


def minimum_detectable_effect(
    values: Sequence[float],
    alpha: float = 0.05,
    power: float = 0.8,
) -> float:
    """Smallest mean difference detectable at ``alpha`` with ``power``.

    Normal approximation from the observed spread: agents are noisy, so a run
    with few trials can only honestly claim to detect large effects. Returns
    0.0 when there is not enough data to estimate noise.
    """
    values = [float(v) for v in values]
    n = len(values)
    spread = stdev(values)
    if n < 2 or spread == 0:
        return 0.0
    z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
    z_power = NormalDist().inv_cdf(power)
    return (z_alpha + z_power) * spread / math.sqrt(n)


def required_trials(
    effect: float,
    values: Sequence[float],
    alpha: float = 0.05,
    power: float = 0.8,
) -> int:
    """Trials needed to detect ``effect`` given the observed spread."""
    values = [float(v) for v in values]
    if effect <= 0:
        raise ValueError("effect must be positive")
    spread = stdev(values)
    if len(values) < 2 or spread == 0:
        return 1
    z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
    z_power = NormalDist().inv_cdf(power)
    return max(1, math.ceil(((z_alpha + z_power) * spread / effect) ** 2))


def summarize(values: Sequence[float], with_ci: bool = True) -> dict[str, float]:
    """Convenience summary: mean, std, p50, p95 and an optional 95% CI."""
    values = [float(v) for v in values]
    result = {
        "n": float(len(values)),
        "mean": mean(values),
        "std": stdev(values),
        "p50": percentile(values, 50),
        "p95": percentile(values, 95),
    }
    if with_ci and values:
        low, high = bootstrap_ci(values)
        result["ci_low"] = low
        result["ci_high"] = high
    return result
