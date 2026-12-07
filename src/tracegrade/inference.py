"""Statistical inference for agent evals.

A p-value on its own is a poor decision tool. This module adds the four
procedures a serious eval lab needs:

- **Sign-flip permutation test** - distribution-free, exact under exchangeability,
  and honest with small task counts (unlike a t-test on 12 tasks).
- **TOST equivalence** - proving *no meaningful change* is a different claim from
  failing to prove a change; two one-sided tests settle it.
- **Stratified bootstrap** - resample within task category so a suite dominated
  by easy tasks cannot wash out a regression in a hard stratum.
- **Group-sequential boundaries** - O'Brien-Fleming or Pocock alpha spending, so
  you can look at results early without inflating Type I error.

Example::

    from tracegrade import tost_equivalence, sign_flip_test, sequential_decision

    deltas = [c - b for b, c in zip(baseline_scores, candidate_scores)]
    sign_flip_test(deltas)                       # 0.041
    tost_equivalence(deltas, margin=0.05)        # equivalent within ±0.05?
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import NormalDist

from . import stats

_NORMAL = NormalDist()


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def paired_deltas(baseline: Sequence[float], candidate: Sequence[float]) -> list[float]:
    """Candidate minus baseline for paired observations."""
    if len(baseline) != len(candidate):
        raise ValueError("baseline and candidate must have the same length")
    if not baseline:
        raise ValueError("paired deltas need at least one observation")
    return [float(c) - float(b) for b, c in zip(baseline, candidate, strict=True)]


# --------------------------------------------------------------------------- #
# Permutation inference
# --------------------------------------------------------------------------- #


def sign_flip_test(
    deltas: Sequence[float],
    *,
    n_resamples: int = 10_000,
    seed: int = 0,
) -> float:
    """Two-sided sign-flip permutation p-value for a mean difference.

    Under H0 the sign of each paired difference is exchangeable, so the
    distribution of the mean is symmetric about zero. Exact for small samples,
    no normality assumption, and deterministic for a fixed seed.
    """
    values = [float(d) for d in deltas]
    if not values:
        raise ValueError("sign_flip_test needs at least one delta")
    if n_resamples < 1:
        raise ValueError("n_resamples must be >= 1")
    observed = abs(_mean(values))
    if observed == 0.0:
        return 1.0
    rng = random.Random(seed)
    extreme = 0
    for _ in range(n_resamples):
        total = 0.0
        for value in values:
            total += value if rng.getrandbits(1) else -value
        if abs(total / len(values)) >= observed - 1e-12:
            extreme += 1
    # Add-one correction keeps the test valid at the boundary.
    return (extreme + 1) / (n_resamples + 1)


# --------------------------------------------------------------------------- #
# Equivalence (TOST)
# --------------------------------------------------------------------------- #


@dataclass
class EquivalenceResult:
    """Outcome of a two one-sided tests procedure."""

    margin: float
    observed_delta: float
    standard_error: float
    p_value: float
    equivalent: bool
    ci: tuple[float, float]
    alpha: float
    n: int

    def to_dict(self) -> dict[str, float | bool | int]:
        return {
            "margin": self.margin,
            "observed_delta": self.observed_delta,
            "standard_error": self.standard_error,
            "p_value": self.p_value,
            "equivalent": self.equivalent,
            "ci": list(self.ci),
            "alpha": self.alpha,
            "n": self.n,
        }


def tost_equivalence(
    baseline: Sequence[float] | None = None,
    candidate: Sequence[float] | None = None,
    *,
    margin: float = 0.05,
    alpha: float = 0.05,
    deltas: Sequence[float] | None = None,
) -> EquivalenceResult:
    """Test whether the mean paired difference lies within ``±margin``.

    Pass either paired sequences or pre-computed ``deltas``. ``alpha`` is the
    size of *each* one-sided test, so the reported interval is a
    ``1 - 2*alpha`` confidence interval, which is the correct interval to
    compare against the equivalence margin.
    """
    if margin <= 0:
        raise ValueError("margin must be > 0")
    if not 0 < alpha < 0.5:
        raise ValueError("alpha must be in (0, 0.5)")
    if deltas is None:
        if baseline is None or candidate is None:
            raise ValueError("provide either deltas or both baseline and candidate")
        values = paired_deltas(baseline, candidate)
    else:
        values = [float(d) for d in deltas]
    n = len(values)
    if n < 2:
        raise ValueError("TOST needs at least two paired observations")

    observed = _mean(values)
    standard_error = stats.stdev(values) / math.sqrt(n)
    if standard_error == 0.0:
        # Zero variance: equivalence is decided by the point estimate alone.
        p_value = 0.0 if abs(observed) < margin else 1.0
        ci = (observed, observed)
    else:
        z_low = (observed + margin) / standard_error
        z_high = (margin - observed) / standard_error
        p_low = 1.0 - _NORMAL.cdf(z_low)
        p_high = 1.0 - _NORMAL.cdf(z_high)
        p_value = max(p_low, p_high)
        z_alpha = _NORMAL.inv_cdf(1.0 - alpha)
        half = z_alpha * standard_error
        ci = (observed - half, observed + half)

    return EquivalenceResult(
        margin=margin,
        observed_delta=observed,
        standard_error=standard_error,
        p_value=p_value,
        equivalent=p_value < alpha,
        ci=ci,
        alpha=alpha,
        n=n,
    )


# --------------------------------------------------------------------------- #
# Stratified bootstrap
# --------------------------------------------------------------------------- #


def stratified_bootstrap_ci(
    strata: Mapping[str, Sequence[float]],
    *,
    statistic=stats.mean,
    n_resamples: int = 2_000,
    confidence: float = 0.95,
    seed: int = 0,
) -> dict[str, object]:
    """Bootstrap the pooled statistic by resampling **within** each stratum.

    Stratifying preserves the suite's composition, so a category with few but
    hard tasks keeps its weight instead of vanishing into a pooled resample.
    """
    groups = {str(name): [float(v) for v in values] for name, values in strata.items() if values}
    if not groups:
        raise ValueError("stratified bootstrap needs at least one non-empty stratum")
    rng = random.Random(seed)
    samples: list[float] = []
    for _ in range(n_resamples):
        pooled: list[float] = []
        for values in groups.values():
            pooled.extend(values[rng.randrange(len(values))] for _ in range(len(values)))
        samples.append(float(statistic(pooled)))
    samples.sort()
    tail = (1.0 - stats.clamp(confidence, 0.0, 1.0)) / 2.0
    low = stats.percentile(samples, tail * 100.0)
    high = stats.percentile(samples, (1.0 - tail) * 100.0)
    pooled_all = [value for values in groups.values() for value in values]
    return {
        "estimate": float(statistic(pooled_all)),
        "ci": (low, high),
        "strata": {name: {"n": len(values), "mean": stats.mean(values)} for name, values in groups.items()},
        "n_resamples": n_resamples,
        "confidence": confidence,
    }


# --------------------------------------------------------------------------- #
# Group-sequential testing
# --------------------------------------------------------------------------- #


def alpha_spending(
    information_fraction: float,
    *,
    alpha: float = 0.05,
    method: str = "obrien-fleming",
) -> float:
    """Cumulative Type I error to spend by an interim look.

    ``information_fraction`` is the share of planned data seen so far (0, 1].
    O'Brien-Fleming is conservative early and near-nominal at the end, which is
    the usual choice when an early stop should require overwhelming evidence.
    """
    if not 0.0 < information_fraction <= 1.0:
        raise ValueError("information_fraction must be in (0, 1]")
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha must be in (0, 1)")
    if method == "obrien-fleming":
        z = _NORMAL.inv_cdf(1.0 - alpha / 2.0)
        return 2.0 * (1.0 - _NORMAL.cdf(z / math.sqrt(information_fraction)))
    if method == "pocock":
        return alpha * math.log(1.0 + (math.e - 1.0) * information_fraction)
    raise ValueError("method must be 'obrien-fleming' or 'pocock'")


@dataclass
class SequentialDecision:
    """Whether an interim look may stop the experiment."""

    look: int
    planned_looks: int
    information_fraction: float
    nominal_alpha: float
    p_value: float
    stop: bool
    method: str

    def to_dict(self) -> dict[str, object]:
        return {
            "look": self.look,
            "planned_looks": self.planned_looks,
            "information_fraction": self.information_fraction,
            "nominal_alpha": self.nominal_alpha,
            "p_value": self.p_value,
            "stop": self.stop,
            "method": self.method,
        }


def sequential_decision(
    p_value: float,
    look: int,
    planned_looks: int,
    *,
    alpha: float = 0.05,
    method: str = "obrien-fleming",
) -> SequentialDecision:
    """Decide whether to stop at interim look ``look`` of ``planned_looks``.

    Compares the current p-value against the alpha spent at this look. Use a
    p-value computed on the data seen so far (e.g. :func:`sign_flip_test`).
    """
    if planned_looks < 1:
        raise ValueError("planned_looks must be >= 1")
    if not 1 <= look <= planned_looks:
        raise ValueError("look must be between 1 and planned_looks")
    if not 0.0 <= p_value <= 1.0:
        raise ValueError("p_value must be in [0, 1]")
    fraction = look / planned_looks
    nominal = alpha_spending(fraction, alpha=alpha, method=method)
    return SequentialDecision(
        look=look,
        planned_looks=planned_looks,
        information_fraction=fraction,
        nominal_alpha=nominal,
        p_value=p_value,
        stop=p_value < nominal,
        method=method,
    )
