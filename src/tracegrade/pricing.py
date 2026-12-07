"""Cost tracking: what a run costs, and what each success costs.

Agent evals are not free: a run that buys +2% accuracy for 10x the tokens is
usually a bad trade. This module prices a run from its recorded token usage so
reports can show cost per trial and, more importantly, cost per *passed* trial.

Prices are approximate first-party list prices in USD per million tokens and
will drift; pass your own table or override the model price when it matters::

    from tracegrade import run_cost
    cost = run_cost(run, "gpt-4o-mini")
    cost.total_cost, cost.cost_per_passed_trial
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .models import RunResult


@dataclass(frozen=True)
class ModelPrice:
    """USD per million tokens."""

    input_per_million: float
    output_per_million: float


# Approximate first-party list prices, USD per 1M tokens. Override freely.
MODEL_PRICES: dict[str, ModelPrice] = {
    "gpt-4o": ModelPrice(2.50, 10.00),
    "gpt-4o-mini": ModelPrice(0.15, 0.60),
    "gpt-4.1": ModelPrice(2.00, 8.00),
    "gpt-4.1-mini": ModelPrice(0.40, 1.60),
    "gpt-4.1-nano": ModelPrice(0.10, 0.40),
    "o3": ModelPrice(2.00, 8.00),
    "o4-mini": ModelPrice(1.10, 4.40),
    "gpt-5": ModelPrice(1.25, 10.00),
    "gpt-5-mini": ModelPrice(0.25, 2.00),
    "gpt-5-nano": ModelPrice(0.05, 0.40),
    "claude-3-5-sonnet": ModelPrice(3.00, 15.00),
    "claude-3-5-haiku": ModelPrice(0.80, 4.00),
    "claude-sonnet-4": ModelPrice(3.00, 15.00),
    "claude-opus-4": ModelPrice(15.00, 75.00),
    "gemini-1.5-pro": ModelPrice(1.25, 5.00),
    "gemini-1.5-flash": ModelPrice(0.075, 0.30),
}


def canonical_model(model: str, prices: dict[str, ModelPrice] | None = None) -> str | None:
    """Resolve a model label to a priced model name, or ``None``.

    Handles provider prefixes (``openai/gpt-4o-mini``), dated snapshots
    (``gpt-4o-2024-08-06``) and prefers the longest match, so
    ``gpt-4o-mini`` never resolves to ``gpt-4o``.
    """
    table = prices or MODEL_PRICES
    if model in table:
        return model
    short = model.rsplit("/", 1)[-1]
    if short in table:
        return short
    for candidate in sorted(table, key=len, reverse=True):
        if model.startswith(candidate) or short.startswith(candidate):
            return candidate
    contained = [name for name in table if name in model]
    return max(contained, key=len) if contained else None


def price_for(model: str, prices: dict[str, ModelPrice] | None = None) -> ModelPrice:
    """Resolve a model name, allowing provider prefixes and dated suffixes."""
    table = prices or MODEL_PRICES
    name = canonical_model(model, table)
    if name is None:
        known = ", ".join(sorted(table))
        raise ValueError(f"unknown model {model!r} for pricing; known models: {known}")
    return table[name]


def cost_of(
    usage: dict[str, int],
    model: str,
    prices: dict[str, ModelPrice] | None = None,
) -> float:
    """USD cost for a usage mapping with input/output token counts."""
    price = price_for(model, prices)
    input_tokens = int(usage.get("input_tokens", 0))
    output_tokens = int(usage.get("output_tokens", 0))
    return (
        input_tokens * price.input_per_million + output_tokens * price.output_per_million
    ) / 1_000_000


@dataclass
class RunCost:
    """A run's spend, plus the unit economics that matter for adoption."""

    model: str
    price: ModelPrice
    total_cost: float
    total_tokens: int
    trials: int
    passed_trials: int

    @property
    def cost_per_trial(self) -> float:
        return self.total_cost / self.trials if self.trials else 0.0

    @property
    def cost_per_passed_trial(self) -> float | None:
        if not self.passed_trials:
            return None
        return self.total_cost / self.passed_trials

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "price_per_million": {
                "input": self.price.input_per_million,
                "output": self.price.output_per_million,
            },
            "total_cost_usd": self.total_cost,
            "cost_per_trial_usd": self.cost_per_trial,
            "cost_per_passed_trial_usd": self.cost_per_passed_trial,
            "total_tokens": self.total_tokens,
            "trials": self.trials,
            "passed_trials": self.passed_trials,
        }


def run_cost(
    run: RunResult,
    model: str,
    prices: dict[str, ModelPrice] | None = None,
) -> RunCost:
    """Price every trial in a run from its recorded usage."""
    table = prices or MODEL_PRICES
    resolved = canonical_model(model, table) or model
    price = price_for(model, table)
    total = 0.0
    tokens = 0
    for result in run.results:
        usage = result.trajectory.usage
        total += cost_of(usage, model, table)
        tokens += result.trajectory.total_tokens
    return RunCost(
        model=resolved,
        price=price,
        total_cost=total,
        total_tokens=tokens,
        trials=len(run.results),
        passed_trials=sum(1 for result in run.results if result.passed),
    )
