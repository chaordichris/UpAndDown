"""Fixed-policy scenario replays for Splash strategy research.

Synthetic and assumed-field runs are explicitly separated from historical
evidence. This module does not select lineups or fit a model on its test set.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import datetime
from statistics import NormalDist, fmean
from typing import Any

from src.fantasy.splash.lineup_simulator import lineup_from_players, simulate_lineup_scenarios
from src.fantasy.splash.models import SplashPayout
from src.storage.hashing import stable_hash

REPLAY_VERSION = "splash-scenario-replay-v1"


@dataclass(frozen=True)
class SplashReplayConfig:
    fee_budget_cents: int
    target_profit_cents: float
    loss_tail_probability: float
    attack_loss_threshold_cents: float
    mc_confidence_level: float


@dataclass(frozen=True)
class SplashReplayPolicy:
    name: str
    attack_ids: tuple[str, ...]
    stabilizer_ids: tuple[str, ...]


def aware_timestamp(value: str) -> datetime:
    """Require explicit time zones in decision-time evidence."""
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.utcoffset() is None:
        raise ValueError("timestamps must include a time zone")
    return result


def empirical_tail_loss(profits: tuple[float, ...], probability: float) -> float:
    """Mean nonnegative loss in the worst probability mass, including partial atoms."""
    if not profits or not 0 < probability <= 1:
        raise ValueError("tail loss needs samples and a probability in (0, 1]")
    if any(not math.isfinite(value) for value in profits):
        raise ValueError("profits must be finite")
    losses = sorted((max(-value, 0.0) for value in profits), reverse=True)
    mass = len(losses) * probability
    whole = math.floor(mass)
    fraction = mass - whole
    total = sum(losses[:whole])
    if fraction:
        total += fraction * losses[whole]
    return total / mass


def binomial_interval(hits: int, trials: int, confidence: float) -> tuple[float, float]:
    """Wilson interval conditional on independent, fixed-model scenarios."""
    if trials <= 0 or not 0 <= hits <= trials or not 0 < confidence < 1:
        raise ValueError("invalid binomial sample or confidence")
    p = hits / trials
    z = NormalDist().inv_cdf((1 + confidence) / 2)
    denominator = 1 + z * z / trials
    center = (p + z * z / (2 * trials)) / denominator
    radius = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / denominator
    return max(0.0, center - radius), min(1.0, center + radius)


def run_splash_scenario_replay(fixture: dict[str, Any]) -> dict[str, Any]:
    """Replay fixed portfolios against the same outcomes and public-field prefix.

    A policy with m own entries replaces the last m entries in the ordered
    public field. Unselected candidate lineups never participate. All scores
    are already transformed to the contest's lower-is-better score units.
    """
    kind = fixture["evidence_kind"]
    if kind not in {"synthetic", "conditional_simulation"}:
        raise ValueError("v1 supports synthetic or conditional_simulation, not historical claims")
    lock = aware_timestamp(fixture["lock_at"])
    decision = aware_timestamp(fixture["decision_at"])
    forecast = aware_timestamp(fixture["forecast_available_at"])
    frozen = aware_timestamp(fixture["policy_frozen_at"])
    if not forecast <= decision <= lock or frozen > decision:
        raise ValueError("forecasts and policy must be available by decision time, before lock")
    config = SplashReplayConfig(**fixture["evaluation_config"])
    if (
        config.fee_budget_cents <= 0
        or config.target_profit_cents <= 0
        or config.attack_loss_threshold_cents <= 0
        or not 0 < config.loss_tail_probability <= 1
        or not 0 < config.mc_confidence_level < 1
        or any(not math.isfinite(value) for value in asdict(config).values())
    ):
        raise ValueError(
            "evaluation budget, target, loss threshold and tail probability must be valid"
        )
    policies = tuple(
        SplashReplayPolicy(row["name"], tuple(row["attack_ids"]), tuple(row["stabilizer_ids"]))
        for row in fixture["policies"]
    )
    if (
        not policies
        or any(not row.name for row in policies)
        or len({row.name for row in policies}) != len(policies)
    ):
        raise ValueError("policy names must be unique and nonempty")
    candidates = tuple(
        lineup_from_players(
            lineup_id=row["lineup_id"],
            player_ids=tuple(row["player_ids"]),
            entry_fee_cents=row["entry_fee_cents"],
        )
        for row in fixture["candidates"]
    )
    public = tuple(
        lineup_from_players(
            lineup_id=row["lineup_id"],
            player_ids=tuple(row["player_ids"]),
            entry_fee_cents=row["entry_fee_cents"],
        )
        for row in fixture["public_field"]
    )
    if any(
        type(value) is not int or value <= 0
        for value in (
            config.fee_budget_cents,
            *(row.entry_fee_cents for row in candidates + public),
        )
    ):
        raise ValueError("entry fees and budget must be positive integer cents")
    if not public or len(public) != fixture["field_size"]:
        raise ValueError("public_field must contain field_size ordered entries")
    all_ids = [row.lineup_id for row in candidates + public]
    if len(set(all_ids)) != len(all_ids):
        raise ValueError("candidate and public lineup IDs must be unique")
    if len({row.entry_fee_cents for row in candidates + public}) != 1:
        raise ValueError("one contest must have one entry fee")
    by_id = {row.lineup_id: row for row in candidates}
    payouts = tuple(
        SplashPayout(
            label=str(row["start_rank"]),
            start_rank=row["start_rank"],
            end_rank=row["end_rank"],
            amount_cents=row["amount_cents"],
            order=index,
            inputs_hash=stable_hash(row),
        )
        for index, row in enumerate(fixture["payout_ladder"])
    )
    if any(row.end_rank > len(public) for row in payouts):
        raise ValueError("payout ladder must fit the contest field")
    scores = {key: tuple(value) for key, value in fixture["golfer_outcomes"].items()}
    reports = []
    for policy in policies:
        selected_ids = policy.attack_ids + policy.stabilizer_ids
        if len(set(selected_ids)) != len(selected_ids) or not set(selected_ids) <= by_id.keys():
            raise ValueError("policy entry IDs must be distinct known candidates")
        if len(selected_ids) > len(public):
            raise ValueError("own entries exceed the contest field")
        selected = tuple(by_id[key] for key in selected_ids)
        fees = sum(row.entry_fee_cents for row in selected)
        if fees > config.fee_budget_cents:
            raise ValueError("policy exceeds the common entry-fee budget")
        field = selected + public[: len(public) - len(selected)]
        scenarios = simulate_lineup_scenarios(
            lineups=field,
            sampled_golfer_outcomes=scores,
            player_tiers=fixture["player_tiers"],
            tier_requirements={
                int(key): value for key, value in fixture["tier_requirements"].items()
            },
            drop_worst_count=fixture["drop_worst_count"],
            payout_ladder=payouts,
            field_size=len(public),
        )
        aligned = {row.lineup_id: row for row in scenarios}
        count = len(scenarios[0].scores)

        def profit(ids: tuple[str, ...], index: int) -> float:
            return sum(
                aligned[key].payouts_cents[index] - by_id[key].entry_fee_cents for key in ids
            )

        profits = tuple(profit(selected_ids, index) for index in range(count))
        attack = tuple(profit(policy.attack_ids, index) for index in range(count))
        stabilizer = tuple(profit(policy.stabilizer_ids, index) for index in range(count))
        loss_indices = [
            index
            for index in range(count)
            if policy.attack_ids and attack[index] <= -config.attack_loss_threshold_cents
        ]
        first_counts = [sum(row.ranks[index] == 1 for row in scenarios) for index in range(count)]
        own_first = [
            any(aligned[key].ranks[index] == 1 for key in selected_ids) for index in range(count)
        ]
        major = fmean(value >= config.target_profit_cents for value in profits)
        expected_profit = fmean(profits)
        report = {
            "policy": asdict(policy),
            "scenario_count": count,
            "entry_fees_cents": fees,
            "retained_cash_cents": config.fee_budget_cents - fees,
            "expected_profit_cents": expected_profit,
            "profit_samples_cents": profits,
            "profit_variance_cents_squared": fmean(
                (value - expected_profit) ** 2 for value in profits
            ),
            "probability_profit": fmean(value > 0 for value in profits),
            "probability_loss": fmean(value < 0 for value in profits),
            "probability_losing_all_fees": fmean(value == -fees for value in profits)
            if fees
            else 0.0,
            "probability_major_payout": major,
            "major_payout_mc_standard_error": math.sqrt(major * (1 - major) / count),
            "major_payout_mc_interval": binomial_interval(
                sum(value >= config.target_profit_cents for value in profits),
                count,
                config.mc_confidence_level,
            ),
            "probability_any_first": fmean(own_first),
            "probability_solo_first": fmean(
                own_first[i] and first_counts[i] == 1 for i in range(count)
            ),
            "probability_tied_first": fmean(
                own_first[i] and first_counts[i] > 1 for i in range(count)
            ),
            "worst_loss_cents": max(max(-value, 0.0) for value in profits),
            "tail_loss_cents": empirical_tail_loss(profits, config.loss_tail_probability),
            "attack_loss_scenario_count": len(loss_indices),
            "stabilizer_profitable_given_attack_loss": (
                fmean(stabilizer[i] > 0 for i in loss_indices)
                if loss_indices and policy.stabilizer_ids
                else None
            ),
            "combined_loss_given_attack_loss_cents": (
                fmean(max(-profits[i], 0.0) for i in loss_indices) if loss_indices else None
            ),
            "inputs_hash": stable_hash({"fixture": fixture, "policy": policy}),
        }
        reports.append(report)
    by_name = {row["policy"]["name"]: row for row in reports}
    baseline_name = fixture["baseline_policy"]
    if baseline_name not in by_name:
        raise ValueError("baseline_policy must identify an evaluated policy")
    baseline = by_name[baseline_name]
    comparisons = []
    for report in reports:
        deltas = tuple(
            value - base
            for value, base in zip(
                report["profit_samples_cents"],
                baseline["profit_samples_cents"],
                strict=True,
            )
        )
        delta_mean = fmean(deltas)
        comparisons.append(
            {
                "policy": report["policy"]["name"],
                "baseline": baseline_name,
                "paired_mean_profit_delta_cents": delta_mean,
                "paired_mc_standard_error_cents": (
                    math.sqrt(
                        sum((value - delta_mean) ** 2 for value in deltas)
                        / (len(deltas) * (len(deltas) - 1))
                    )
                    if len(deltas) > 1
                    else None
                ),
                "major_payout_probability_delta": report["probability_major_payout"]
                - baseline["probability_major_payout"],
                "tail_loss_delta_cents": report["tail_loss_cents"] - baseline["tail_loss_cents"],
            }
        )
    artifact = {
        "artifact_type": "splash_strategy_scenario_replay",
        "version": REPLAY_VERSION,
        "evidence_kind": kind,
        "historical_profitability_evidence": False,
        "case_id": fixture["case_id"],
        "event_id": fixture["event_id"],
        "evaluation_config": asdict(config),
        "field_comparison": "own_entries_replace_public_field_tail",
        "uncertainty_note": "MC standard errors assume independent scenarios and fixed parameters; zero estimated error at zero hits is not evidence of zero probability",
        "portfolios": reports,
        "comparisons": comparisons,
        "inputs_hash": stable_hash(fixture),
    }
    return {**artifact, "artifact_hash": stable_hash(artifact)}
