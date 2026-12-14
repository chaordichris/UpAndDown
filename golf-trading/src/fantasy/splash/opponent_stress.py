"""Freeze explicit ownership scenarios and stress fixed research policies."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact
from src.fantasy.splash.lineup_simulator import lineup_from_players
from src.fantasy.splash.models import SplashLineup, SplashOpponentLineupAssumptions, SplashPlayer
from src.fantasy.splash.opponent_lineups import generate_opponent_lineup_pool
from src.fantasy.splash.research_selector import evaluate_research_selection
from src.storage.hashing import stable_hash

STRESS_VERSION = "splash-fixed-policy-opponent-stress-v1"


@dataclass(frozen=True)
class OpponentStressScenario:
    name: str
    seed: int
    rank_weight: float
    concentration: float
    uncertainty_sd: float


def freeze_opponent_stress(
    plan: dict[str, Any],
    *,
    rank_by_player: dict[str, int],
    scenarios: tuple[OpponentStressScenario, ...],
    max_scenarios: int,
    max_field_size: int,
) -> dict[str, Any]:
    """Generate assumed public fields before evaluation; fit no ownership data."""
    verify_artifact(plan)
    contest = plan["contest"]
    tiers = contest["player_tiers"]
    field = sorted(contest["public_field"], key=lambda row: row["lineup_id"])
    if (
        type(max_scenarios) is not int
        or max_scenarios <= 0
        or type(max_field_size) is not int
        or max_field_size <= 0
        or not field
        or not scenarios
        or len(scenarios) > max_scenarios
        or len(field) > max_field_size
        or len({row.name for row in scenarios}) != len(scenarios)
        or set(rank_by_player) != set(tiers)
        or any(type(rank) is not int or rank <= 0 for rank in rank_by_player.values())
        or any(
            not s.name
            or type(s.seed) is not int
            or not all(math.isfinite(x) for x in (s.rank_weight, s.concentration, s.uncertainty_sd))
            or s.rank_weight < 0
            or s.concentration <= 0
            or s.uncertainty_sd < 0
            for s in scenarios
        )
    ):
        raise ValueError("invalid bounded opponent scenarios or complete rank priors")
    fee = field[0]["entry_fee_cents"]
    players_by_tier = {}
    for tier in sorted({int(value) for value in tiers.values()}):
        players_by_tier[tier] = tuple(
            SplashPlayer(
                key,
                key,
                contest["event_id"],
                key,
                tier,
                rank_by_player[key],
                None,
                None,
                None,
                True,
                {},
                stable_hash([key, rank_by_player[key], tier]),
            )
            for key in sorted(
                (key for key in tiers if tiers[key] == tier),
                key=lambda key: (rank_by_player[key], key),
            )
        )
    frozen = []
    for scenario in sorted(scenarios, key=lambda row: row.name):
        pool = generate_opponent_lineup_pool(
            players_by_tier=players_by_tier,
            tier_requirements={int(k): v for k, v in contest["tier_requirements"].items()},
            entry_fee_cents=fee,
            assumptions=SplashOpponentLineupAssumptions(
                public_contest_size=len(field),
                seed=scenario.seed,
                datagolf_rank_weight=scenario.rank_weight,
                tier_position_weight=0,
                ownership_concentration=scenario.concentration,
                ownership_uncertainty_sd=scenario.uncertainty_sd,
            ),
        )
        # Identical slot IDs couple replacements across all stress contexts.
        lineups = tuple(
            lineup_from_players(
                lineup_id=slot["lineup_id"], player_ids=row.player_ids, entry_fee_cents=fee
            )
            for slot, row in zip(field, pool.lineups, strict=True)
        )
        frozen.append(
            {
                "scenario": asdict(scenario),
                "public_field": [asdict(row) for row in lineups],
                "generator_inputs_hash": pool.inputs_hash,
                "max_duplicate_count": pool.max_duplicate_count,
                "duplicated_entry_share": pool.duplicated_entry_share,
            }
        )
    return seal_artifact(
        {
            "artifact_type": "splash_frozen_opponent_stress",
            "version": STRESS_VERSION,
            "evidence_kind": "assumed_opponent_sensitivity",
            "plan": plan,
            "plan_hash": plan["artifact_hash"],
            "rank_by_player": rank_by_player,
            "scenarios": frozen,
            "limits": {"max_scenarios": max_scenarios, "max_field_size": max_field_size},
            "ownership_data_fitted": False,
            "historical_profitability_evidence": False,
        }
    )


def evaluate_opponent_stress(freeze: dict[str, Any], evaluation: dict[str, Any]) -> dict[str, Any]:
    """Use the same independent golf outcomes everywhere; never reselect policies."""
    verify_artifact(freeze)
    if (
        freeze["version"] != STRESS_VERSION
        or freeze["plan_hash"] != freeze["plan"]["artifact_hash"]
    ):
        raise ValueError("opponent stress version or parent plan does not verify")
    plan = freeze["plan"]
    if not freeze["scenarios"] or len(freeze["scenarios"]) > freeze["limits"]["max_scenarios"]:
        raise ValueError("frozen opponent scenarios exceed the declared limits")
    baseline = evaluate_research_selection(plan, evaluation)
    cases = []
    for row in freeze["scenarios"]:
        field = tuple(SplashLineup(**item) for item in row["public_field"])
        result = evaluate_research_selection(plan, evaluation, stress_public_field=field)
        cases.append(
            {
                "name": row["scenario"]["name"],
                "max_duplicate_count": row["max_duplicate_count"],
                "duplicated_entry_share": row["duplicated_entry_share"],
                "evaluation": result,
            }
        )
    summary = {}
    for name in baseline["policies"]:
        reports = [row["evaluation"]["policies"][name] for row in cases]
        summary[name] = {
            "target_probability_range": [
                min(r["target_probability"] for r in reports),
                max(r["target_probability"] for r in reports),
            ],
            "expected_profit_cents_range": [
                min(r["expected_profit_cents"] for r in reports),
                max(r["expected_profit_cents"] for r in reports),
            ],
            "worst_tail_loss_cents": max(r["tail_loss_cents"] for r in reports),
        }
    return seal_artifact(
        {
            "artifact_type": "splash_opponent_stress_evaluation",
            "version": STRESS_VERSION,
            "evidence_kind": "assumed_opponent_sensitivity",
            "freeze_hash": freeze["artifact_hash"],
            "plan_hash": plan["artifact_hash"],
            "evaluation_hash": evaluation["artifact_hash"],
            "baseline": baseline,
            "scenarios": cases,
            "policy_ranges": summary,
            "paid_hedge_selected": plan["policies"]["attack_hedge_or_cash"]
            != plan["policies"]["attack_cash"],
            "hedge_gate_scenario_count": sum(
                row["evaluation"]["evaluation_hedge_diagnostics"]["hedge_gate_passed"]
                for row in cases
            ),
            "reselection_performed": False,
            "ownership_data_fitted": False,
            "historical_profitability_evidence": False,
            "limitations": [
                "scenario ranges are sensitivity bounds over assumed fields, not a posterior or confidence interval",
                "rank-based ownership and lognormal weight uncertainty are uncalibrated assumptions",
                "fixed field size and payout ladder; cross-tier entrant styles and multi-entry accounts are not modeled",
            ],
        }
    )
