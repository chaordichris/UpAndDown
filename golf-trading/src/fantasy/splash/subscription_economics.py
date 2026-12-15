"""Conditional subscription recovery from jointly settled weekly portfolios."""

from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass
from statistics import fmean
from typing import Any

from src.fantasy.splash.decision_evidence import seal_artifact
from src.storage.hashing import stable_hash


@dataclass(frozen=True)
class SubscriptionSeasonConfig:
    weeks: int
    contests_per_week: int
    trials: int
    seed: int
    data_cost_cents: int


def project_subscription_season(
    profit_samples_cents: tuple[tuple[float, ...], ...],
    *,
    entry_fees_cents: int,
    config: SubscriptionSeasonConfig,
) -> dict[str, Any]:
    """Keep one outer parameter world all year; couple copies within each week."""
    if (
        any(
            type(x) is not int or x <= 0
            for x in (config.weeks, config.contests_per_week, config.trials)
        )
        or type(config.seed) is not int
        or type(config.data_cost_cents) is not int
        or config.data_cost_cents < 0
        or type(entry_fees_cents) is not int
        or entry_fees_cents < 0
        or not profit_samples_cents
        or not profit_samples_cents[0]
        or any(len(row) != len(profit_samples_cents[0]) for row in profit_samples_cents)
        or any(
            not math.isfinite(x) or x < -entry_fees_cents
            for row in profit_samples_cents
            for x in row
        )
    ):
        raise ValueError("invalid annual projection samples or settings")
    rng = random.Random(config.seed)
    samples = []
    for _ in range(config.trials):
        # Epistemic uncertainty persists across weeks. Do not diversify it away.
        world = rng.choice(profit_samples_cents)
        gross = sum(rng.choices(world, k=config.weeks)) * config.contests_per_week
        samples.append(gross - config.data_cost_cents)
    samples.sort()
    turnover = config.weeks * config.contests_per_week * entry_fees_cents
    mean_week = fmean(fmean(row) for row in profit_samples_cents)
    probability = fmean(x >= 0 for x in samples)
    return seal_artifact(
        {
            "artifact_type": "splash_subscription_season",
            "version": "splash-subscription-season-v2",
            "weekly_profit_samples_hash": stable_hash(profit_samples_cents),
            "evidence_kind": "conditional_repeated_contest_archetype",
            "config": asdict(config),
            "entry_fees_per_contest_cents": entry_fees_cents,
            "annual_entry_fees_cents": turnover,
            "expected_net_after_data_cents": mean_week * config.weeks * config.contests_per_week
            - config.data_cost_cents,
            "required_net_contest_roi": config.data_cost_cents / turnover if turnover else None,
            "modeled_net_contest_roi": mean_week / entry_fees_cents if entry_fees_cents else None,
            "probability_recover_data_cost": probability,
            "annual_resampling_mc_standard_error": math.sqrt(
                probability * (1 - probability) / config.trials
            ),
            "p10_net_after_data_cents": samples[int(0.1 * (len(samples) - 1))],
            "median_net_after_data_cents": samples[len(samples) // 2],
            "p90_net_after_data_cents": samples[int(0.9 * (len(samples) - 1))],
            "historical_profitability_evidence": False,
            "limitations": [
                "same contest archetype repeated across weeks, not an observed schedule",
                "same-week contest copies share the identical portfolio payoff; no within-week independence benefit",
                "one outer parameter draw persists all year; weeks are conditionally independent within that world",
                "simulation and resampling uncertainty do not validate assumed skill, ownership or real-world ROI",
                "no capital constraints or adaptive stopping; maximum fee loss is the declared turnover plus data cost",
            ],
        }
    )
