"""Development-only candidate expansion and transparent exact-search rejection audit."""

from __future__ import annotations

import itertools
import math
from typing import Any

from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact
from src.fantasy.splash.exact_search import ExactPayoutEngine
from src.fantasy.splash.models import SplashLineup
from src.fantasy.splash.research_selector import (
    ResearchContest,
    ResearchSelectionConfig,
    _hedge_diagnostics,
    _score_bank,
    _validate,
)
from src.storage.hashing import stable_hash


def expand_candidates(
    fixture: dict[str, Any], probabilities: dict[str, float], *, max_candidates: int
) -> tuple[dict[str, Any], ...]:
    """Preserve originals, then add ownership-efficient tier swaps and combinations.

    Efficiency is SG sacrificed per log ownership reduction relative to the
    best-SG player. It is a proposal heuristic, not an expected-return estimate.
    No final outcomes or simulated evaluation scores enter this construction.
    """
    tiers = fixture["contest"]["player_tiers"]
    anchors = {r["player_id"]: r for r in fixture["anchors"]}
    if (
        type(max_candidates) is not int
        or max_candidates < len(fixture["candidates"])
        or set(tiers) != set(probabilities)
    ):
        raise ValueError("candidate bound/support differs from the declared pool")
    if any(not math.isfinite(q) or q <= 0 for q in probabilities.values()):
        raise ValueError("positive finite ownership probabilities required")
    groups = {
        t: sorted(
            (k for k in tiers if tiers[k] == t), key=lambda k: (-anchors[k]["sg_per_round"], k)
        )
        for t in sorted(set(tiers.values()))
    }
    if any(
        not math.isclose(sum(probabilities[k] for k in keys), 1, abs_tol=1e-10)
        for keys in groups.values()
    ):
        raise ValueError("ownership probabilities must sum to one in every tier")
    base = {t: keys[0] for t, keys in groups.items()}
    result = []
    seen = set()

    def add(ids, origin):
        key = tuple(sorted(ids))
        if key not in seen and len(result) < max_candidates:
            seen.add(key)
            result.append(
                {
                    "lineup_id": f"search-{len(result):03d}",
                    "player_ids": tuple(ids),
                    "origin": origin,
                }
            )

    for row in fixture["candidates"]:
        add(row["player_ids"], f"original:{row['lineup_id']}")
    alternatives = {}
    for tier, keys in groups.items():
        best = base[tier]
        less_owned = [k for k in keys if probabilities[k] < probabilities[best]]
        if less_owned:

            def efficiency(k):
                return (
                    (anchors[best]["sg_per_round"] - anchors[k]["sg_per_round"])
                    / (math.log(probabilities[best]) - math.log(probabilities[k])),
                    k,
                )

            alternatives[tier] = min(less_owned, key=efficiency)
    for tier in alternatives:
        add(
            tuple(alternatives[t] if t == tier else base[t] for t in groups),
            f"ownership_swap:{tier}",
        )
    add(tuple(alternatives.get(t, base[t]) for t in groups), "combined_ownership_swaps")
    add(
        tuple(
            min(keys, key=lambda k: (probabilities[k], -anchors[k]["sg_per_round"], k))
            for keys in groups.values()
        ),
        "least_owned_control",
    )
    for count in range(2, len(alternatives) + 1):
        for changed in itertools.combinations(alternatives, count):
            add(
                tuple(alternatives[t] if t in changed else base[t] for t in groups),
                f"ownership_combination:{changed}",
            )
            if len(result) == max_candidates:
                return tuple(result)
    return tuple(result)


def diagnose_search(
    selection: dict[str, Any],
    *,
    contest: ResearchContest,
    candidates: tuple[SplashLineup, ...],
    config: ResearchSelectionConfig,
    frozen_plan: dict[str, Any],
) -> dict[str, Any]:
    """Audit all candidates, and every directional one-plus-one hedge, without retuning."""
    verify_artifact(frozen_plan)
    _validate(contest, candidates, config)
    if (
        frozen_plan["selection_hash"] != selection["artifact_hash"]
        or stable_hash(frozen_plan["contest"]) != stable_hash(contest)
        or stable_hash(frozen_plan["candidates"])
        != stable_hash(sorted(candidates, key=lambda r: r.lineup_id))
        or stable_hash(frozen_plan["config"]) != stable_hash(config)
    ):
        raise ValueError("diagnostic inputs differ from frozen selection")
    bank = _score_bank(selection, contest, candidates)
    engine = ExactPayoutEngine(selection, contest, config, bank)
    cached = {tuple(r["lineup_ids"]): r for r in frozen_plan["selection_reports"].values()}
    ids = sorted(r.lineup_id for r in candidates)
    reports = {}
    rows = []
    for size in range(min(config.max_entries, len(ids)) + 1):
        for choice in itertools.combinations(ids, size):
            report = cached[choice] if choice in cached else engine.portfolio(choice)
            reports[choice] = report
            reasons = []
            if choice and report["expected_profit_cents"] < config.min_expected_profit_cents:
                reasons.append("expected_profit_below_floor")
            if choice and report["tail_loss_cents"] > config.max_tail_loss_cents:
                reasons.append("tail_loss_exceeds_limit")
            rows.append(
                {
                    **{
                        key: value
                        for key, value in report.items()
                        if key
                        not in {
                            "profit_samples_cents",
                            "unallocated_cents_by_scenario",
                            "conditional_expected_profit_by_outer_draw_cents",
                            "target_probability_by_outer_draw",
                        }
                    },
                    "feasible": not reasons,
                    "rejection_reasons": reasons,
                }
            )
    hedges = []
    for choice, pair in reports.items():
        if len(choice) != 2:
            continue
        for attack in choice:
            base = reports[(attack,)]
            diagnostic = _hedge_diagnostics(base, pair, config)
            gates = {
                "attack_loss_observed": diagnostic["attack_loss_scenario_count"] > 0,
                "conditional_recovery": diagnostic[
                    "conditional_incremental_profit_vs_attack_cash_cents"
                ]
                is not None
                and diagnostic["conditional_incremental_profit_vs_attack_cash_cents"]
                >= config.min_conditional_recovery_cents,
                "strict_tail_reduction": pair["tail_loss_cents"] < base["tail_loss_cents"],
                "expected_hedge_cost": diagnostic["expected_profit_delta_vs_attack_cash_cents"]
                >= -config.max_expected_hedge_cost_cents,
                "target_probability_cost": pair["target_probability"]
                >= base["target_probability"] - config.max_target_probability_cost,
            }
            # With nonnegative payouts, the attack can lose at most its fee.
            # If the pair loses ALL fees over the entire tail mass, its tail
            # loss is twice that fee and strict downside improvement is impossible.
            full_fee_tail = pair["probability_losing_all_fees"] >= config.tail_probability
            hedges.append(
                {
                    "attack": attack,
                    "combined": choice,
                    **diagnostic,
                    "failed_hedge_gates": [k for k, passed in gates.items() if not passed],
                    "all_fee_loss_covers_tail_in_sample": full_fee_tail,
                    "sample_tail_obstruction": full_fee_tail
                    and pair["entry_fees_cents"] > base["entry_fees_cents"],
                    "attack_feasible": base["expected_profit_cents"]
                    >= config.min_expected_profit_cents
                    and base["tail_loss_cents"] <= config.max_tail_loss_cents,
                    "combined_feasible": pair["expected_profit_cents"]
                    >= config.min_expected_profit_cents
                    and pair["tail_loss_cents"] <= config.max_tail_loss_cents,
                    "qualified_paid_hedge": diagnostic["hedge_gate_passed"]
                    and base["expected_profit_cents"] >= config.min_expected_profit_cents
                    and base["tail_loss_cents"] <= config.max_tail_loss_cents
                    and pair["expected_profit_cents"] >= config.min_expected_profit_cents
                    and pair["tail_loss_cents"] <= config.max_tail_loss_cents,
                }
            )

    def key(choice):
        r = reports[choice]
        return (
            -r["target_probability"],
            -r["expected_profit_cents"],
            r["entry_fees_cents"],
            choice,
        )

    single = min((c for c in reports if len(c) == 1), key=key)
    pairs = [c for c in reports if len(c) == 2]
    joint = min(pairs, key=key) if pairs else single
    forced_policies = {
        "cash": (),
        "mean_score_one": tuple(frozen_plan["policies"]["mean_score_one"]),
        "attack_cash": single,
        "joint": joint,
        "attack_hedge_or_cash": single,
    }
    forced = seal_artifact(
        {
            **{
                k: v
                for k, v in frozen_plan.items()
                if k
                not in {
                    "inputs_hash",
                    "artifact_hash",
                    "policies",
                    "selection_reports",
                    "selection_hedge_diagnostics",
                }
            },
            "policies": forced_policies,
            "selection_reports": {name: reports[c] for name, c in forced_policies.items()},
            "selection_hedge_diagnostics": _hedge_diagnostics(
                reports[single], reports[single], config
            ),
            "diagnostic_forced_entries": True,
            "capital_gate_open": False,
            "objective": "forced nonempty singleton/pair controls; target probability then EV; eligibility deliberately not implied",
        }
    )
    return seal_artifact(
        {
            "artifact_type": "splash_search_rejection_diagnostic",
            "plan_hash": frozen_plan["artifact_hash"],
            "selection_hash": selection["artifact_hash"],
            "portfolios": rows,
            "hedges": hedges,
            "forced_control_plan": forced,
            "historical_profitability_evidence": False,
            "limitations": [
                "selection estimates are optimistic after search; no historical or prospective validation",
                "sample tail obstruction is conditional on these draws and field, not a population impossibility proof",
            ],
        }
    )
