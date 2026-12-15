"""Bounded exact payout-aware research selection; never used by live defaults."""

from __future__ import annotations

import itertools
import math
from dataclasses import asdict, dataclass, replace
from statistics import fmean
from typing import Any

from src.fantasy.splash.backtest import empirical_tail_loss
from src.fantasy.splash.campaign import replacement_order
from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact
from src.fantasy.splash.history import ALLOCATION_RULE, settle_published_scoreboard
from src.fantasy.splash.joint_model import (
    MODEL_VERSION,
    JointGolferAnchor,
    JointModelStress,
    JointScoreConfig,
    apply_joint_stress,
)
from src.fantasy.splash.lineup_simulator import simulate_lineup_scenarios
from src.fantasy.splash.models import SplashLineup, SplashPayout
from src.storage.hashing import stable_hash

SELECTOR_VERSION = "splash-exact-research-selector-v1"


def _cluster_se(values: list[float]) -> float | None:
    count = len(values)
    if count < 2:
        return None
    mean = fmean(values)
    return math.sqrt(sum((x - mean) ** 2 for x in values) / (count * (count - 1)))


@dataclass(frozen=True)
class ResearchContest:
    contest_id: str
    event_id: str
    public_field: tuple[SplashLineup, ...]
    payout_ladder: tuple[SplashPayout, ...]
    player_tiers: dict[str, int]
    tier_requirements: dict[int, int]
    drop_worst_count: int
    max_entries_per_user: int


@dataclass(frozen=True)
class ResearchSelectionConfig:
    max_entries: int
    max_candidates: int
    max_portfolios: int
    replacement_seed: int
    target_profit_cents: float
    min_expected_profit_cents: float
    tail_probability: float
    max_tail_loss_cents: float
    attack_loss_threshold_cents: float
    min_conditional_recovery_cents: float
    max_expected_hedge_cost_cents: float
    max_target_probability_cost: float


def _model_context(joint: dict[str, Any]) -> dict[str, Any]:
    verify_artifact(joint)
    if joint["version"] != MODEL_VERSION or joint["evidence_kind"] != "conditional_simulation":
        raise ValueError("research selection requires the versioned joint simulation contract")
    return {
        key: joint[key]
        for key in (
            "version",
            "event_id",
            "snapshot_hash",
            "forecast_available_at",
            "decision_at",
            "lock_at",
            "anchors",
            "expected_field_ids",
            "axes",
            "predictive_state",
        )
    } | {"config": {k: v for k, v in joint["config"].items() if k != "seed"}}


def _validate(
    contest: ResearchContest, candidates: tuple[SplashLineup, ...], cfg: ResearchSelectionConfig
) -> None:
    if (
        any(
            type(n) is not int or n <= 0
            for n in (
                cfg.max_entries,
                cfg.max_candidates,
                cfg.max_portfolios,
                contest.max_entries_per_user,
            )
        )
        or type(cfg.replacement_seed) is not int
        or not candidates
        or len(candidates) > cfg.max_candidates
        or not contest.public_field
        or cfg.max_entries > min(contest.max_entries_per_user, len(contest.public_field))
        or not 0 < cfg.tail_probability <= 1
        or not 0 <= cfg.max_target_probability_cost <= 1
        or any(not math.isfinite(x) for x in asdict(cfg).values())
        or any(
            x < 0
            for x in (
                cfg.min_expected_profit_cents,
                cfg.max_tail_loss_cents,
                cfg.max_expected_hedge_cost_cents,
            )
        )
        or any(
            x <= 0
            for x in (
                cfg.target_profit_cents,
                cfg.attack_loss_threshold_cents,
                cfg.min_conditional_recovery_cents,
            )
        )
    ):
        raise ValueError("invalid bounded research search or risk settings")
    count = sum(
        math.comb(len(candidates), n) for n in range(min(cfg.max_entries, len(candidates)) + 1)
    )
    if count > cfg.max_portfolios:
        raise ValueError("exact search exceeds the predeclared portfolio limit")
    all_lineups = candidates + contest.public_field
    if (
        len({row.lineup_id for row in all_lineups}) != len(all_lineups)
        or len({tuple(sorted(row.player_ids)) for row in candidates}) != len(candidates)
        or len({row.entry_fee_cents for row in all_lineups}) != 1
        or any(
            type(row.entry_fee_cents) is not int or row.entry_fee_cents <= 0 for row in all_lineups
        )
    ):
        raise ValueError(
            "lineup IDs must be unique, candidates distinct, and fees common integer cents"
        )


def _score_bank(
    joint: dict[str, Any], contest: ResearchContest, candidates: tuple[SplashLineup, ...]
) -> dict[str, tuple[float, ...]]:
    _model_context(joint)
    if joint["event_id"] != contest.event_id:
        raise ValueError("contest and joint event identities differ")
    outer, inner = joint["config"]["outer_draws"], joint["config"]["inner_draws"]
    if (
        type(outer) is not int
        or type(inner) is not int
        or min(outer, inner) <= 0
        or set(joint["score_samples"]) != set(joint["expected_field_ids"])
        or any(
            len(rows) != outer or any(len(row) != inner for row in rows)
            for rows in joint["score_samples"].values()
        )
    ):
        raise ValueError("joint draw axes or full-field coverage are incomplete")
    scores = {
        key: tuple(x for row in rows for x in row) for key, rows in joint["score_samples"].items()
    }
    # Empty payouts score/validate every lineup once, without letting unselected
    # candidates compete in any actual contest settlement.
    results = simulate_lineup_scenarios(
        lineups=tuple(sorted(candidates + contest.public_field, key=lambda row: row.lineup_id)),
        sampled_golfer_outcomes=scores,
        player_tiers=contest.player_tiers,
        tier_requirements=contest.tier_requirements,
        drop_worst_count=contest.drop_worst_count,
        payout_ladder=(),
        field_size=len(candidates) + len(contest.public_field),
    )
    return {row.lineup_id: row.scores for row in results}


def _portfolio(
    ids: tuple[str, ...],
    joint: dict[str, Any],
    contest: ResearchContest,
    cfg: ResearchSelectionConfig,
    bank: dict[str, tuple[float, ...]],
) -> dict[str, Any]:
    outer, inner = joint["config"]["outer_draws"], joint["config"]["inner_draws"]
    fee = contest.public_field[0].entry_fee_cents
    order = replacement_order(
        [{"entry_id": row.lineup_id} for row in contest.public_field],
        contest_id=contest.contest_id,
        seed=cfg.replacement_seed,
    )
    field_ids = tuple(order[len(ids) :]) + ids
    profits, wins, solo, remainders = [], [], [], []
    for index in range(outer * inner):
        settlement = settle_published_scoreboard(
            scores={key: bank[key][index] for key in field_ids},
            payout_ladder=contest.payout_ladder,
        )
        own = [row for row in settlement.entries if row.entry_id in ids]
        profits.append(sum(row.payout_cents for row in own) - fee * len(ids))
        wins.append(any(row.rank == 1 for row in own))
        solo.append(any(row.rank == 1 and row.tie_count == 1 for row in own))
        remainders.append(settlement.unallocated_cents)
    matrix = [profits[start : start + inner] for start in range(0, len(profits), inner)]
    means = [fmean(row) for row in matrix]
    mean = fmean(profits)
    target_by_outer = [fmean(x >= cfg.target_profit_cents for x in row) for row in matrix]
    target = fmean(target_by_outer)
    return {
        "lineup_ids": ids,
        "entry_fees_cents": fee * len(ids),
        "retained_cash_cents": fee * (cfg.max_entries - len(ids)),
        "expected_profit_cents": mean,
        "target_probability": target,
        "probability_any_first": fmean(wins),
        "probability_solo_first": fmean(solo),
        "probability_tied_first_only": fmean(w and not s for w, s in zip(wins, solo, strict=True)),
        "probability_loss": fmean(x < 0 for x in profits),
        "probability_losing_all_fees": fmean(x == -fee * len(ids) for x in profits) if ids else 0,
        "tail_loss_cents": empirical_tail_loss(tuple(profits), cfg.tail_probability),
        "profit_samples_cents": matrix,
        "conditional_expected_profit_by_outer_draw_cents": means,
        "target_probability_by_outer_draw": target_by_outer,
        "target_hit_count": sum(x >= cfg.target_profit_cents for x in profits),
        "outer_cluster_target_mc_standard_error": _cluster_se(target_by_outer),
        "outer_cluster_profit_mc_standard_error_cents": _cluster_se(means),
        "model_profit_variance": fmean((x - mean) ** 2 for x in profits),
        "mean_within_outer_profit_variance": fmean(
            fmean((x - m) ** 2 for x in row) for row, m in zip(matrix, means, strict=True)
        ),
        "variance_of_outer_expected_profit_estimates": fmean((m - mean) ** 2 for m in means),
        "unallocated_cents_by_scenario": remainders,
    }


def _hedge_diagnostics(
    base: dict[str, Any], combined: dict[str, Any], cfg: ResearchSelectionConfig
) -> dict[str, Any]:
    a = [x for row in base["profit_samples_cents"] for x in row]
    b = [x for row in combined["profit_samples_cents"] for x in row]
    losses = [i for i, x in enumerate(a) if x <= -cfg.attack_loss_threshold_cents]
    recovery = fmean(b[i] - a[i] for i in losses) if losses else None
    passed = (
        bool(set(combined["lineup_ids"]) - set(base["lineup_ids"]))
        and bool(losses)
        and recovery >= cfg.min_conditional_recovery_cents
        and combined["tail_loss_cents"] < base["tail_loss_cents"]
        and combined["expected_profit_cents"]
        >= base["expected_profit_cents"] - cfg.max_expected_hedge_cost_cents
        and combined["target_probability"]
        >= base["target_probability"] - cfg.max_target_probability_cost
    )
    return {
        "attack_loss_scenario_count": len(losses),
        "conditional_incremental_profit_vs_attack_cash_cents": recovery,
        "expected_profit_delta_vs_attack_cash_cents": combined["expected_profit_cents"]
        - base["expected_profit_cents"],
        "tail_loss_delta_vs_attack_cash_cents": combined["tail_loss_cents"]
        - base["tail_loss_cents"],
        "hedge_gate_passed": bool(passed),
    }


def freeze_research_selection(
    selection: dict[str, Any],
    *,
    contest: ResearchContest,
    candidates: tuple[SplashLineup, ...],
    config: ResearchSelectionConfig,
    evaluation_seed: int,
) -> dict[str, Any]:
    """Select using only the selection bank; bind the independent future seed."""
    _validate(contest, candidates, config)
    if type(evaluation_seed) is not int or evaluation_seed == selection["config"]["seed"]:
        raise ValueError("selection and evaluation seeds must be distinct integers")
    bank = _score_bank(selection, contest, candidates)
    ids = sorted(row.lineup_id for row in candidates)
    reports = {
        choice: _portfolio(choice, selection, contest, config, bank)
        for size in range(min(config.max_entries, len(ids)) + 1)
        for choice in itertools.combinations(ids, size)
    }

    def feasible(choice: tuple[str, ...]) -> bool:
        r = reports[choice]
        return not choice or (
            r["expected_profit_cents"] >= config.min_expected_profit_cents
            and r["tail_loss_cents"] <= config.max_tail_loss_cents
        )

    def key(choice: tuple[str, ...]) -> tuple[float, float, int, tuple[str, ...]]:
        r = reports[choice]
        return (
            -r["target_probability"],
            -r["expected_profit_cents"],
            r["entry_fees_cents"],
            choice,
        )

    attack = min((choice for choice in reports if len(choice) <= 1 and feasible(choice)), key=key)
    joint = min((choice for choice in reports if feasible(choice)), key=key)
    hedges = [
        choice
        for choice in reports
        if attack
        and set(attack) < set(choice)
        and feasible(choice)
        and _hedge_diagnostics(reports[attack], reports[choice], config)["hedge_gate_passed"]
    ]
    hedge = min(hedges, key=key) if hedges else attack
    mean_control = (min(ids, key=lambda x: (fmean(bank[x]), x)),)
    policies = {
        "cash": (),
        "mean_score_one": mean_control,
        "attack_cash": attack,
        "joint": joint,
        "attack_hedge_or_cash": hedge,
    }
    return seal_artifact(
        {
            "artifact_type": "splash_frozen_research_selection",
            "version": SELECTOR_VERSION,
            "evidence_kind": "conditional_simulation",
            "selection_hash": selection["artifact_hash"],
            "selection_seed": selection["config"]["seed"],
            "evaluation_seed": evaluation_seed,
            "model_context": _model_context(selection),
            "config": asdict(config),
            "contest": asdict(contest),
            "candidates": [
                asdict(row) for row in sorted(candidates, key=lambda row: row.lineup_id)
            ],
            "policies": policies,
            "portfolio_count_searched": len(reports),
            "selection_reports": {name: reports[choice] for name, choice in policies.items()},
            "selection_hedge_diagnostics": _hedge_diagnostics(
                reports[attack], reports[hedge], config
            ),
            "objective": "maximize target net-profit probability; tie-break by EV, fees, then IDs",
            "hedge_rule": "strictly reduce tail loss and recover attack losses within predeclared EV/probability costs; otherwise cash",
            "historical_profitability_evidence": False,
        }
    )


def evaluate_research_selection(
    plan: dict[str, Any],
    evaluation: dict[str, Any],
    *,
    stress_public_field: tuple[SplashLineup, ...] | None = None,
    model_stress: JointModelStress | None = None,
) -> dict[str, Any]:
    """Score frozen policies once on independent draws, with no reselection."""
    verify_artifact(plan)
    if plan["version"] != SELECTOR_VERSION:
        raise ValueError("unsupported selector version")
    if (
        evaluation["config"]["seed"] != plan["evaluation_seed"]
        or evaluation["config"]["seed"] == plan["selection_seed"]
    ):
        raise ValueError("evaluation must use the predeclared independent seed")
    expected_context = plan["model_context"]
    if model_stress is not None:
        anchors, config = apply_joint_stress(
            tuple(JointGolferAnchor(**row) for row in expected_context["anchors"]),
            JointScoreConfig(**expected_context["config"], seed=plan["evaluation_seed"]),
            model_stress,
        )
        expected_context = {
            **expected_context,
            "anchors": [asdict(a) for a in anchors],
            "config": {k: v for k, v in asdict(config).items() if k != "seed"},
        }
    if stable_hash(_model_context(evaluation)) != stable_hash(expected_context):
        raise ValueError("evaluation model, source or event settings differ from the freeze")
    data = plan["contest"]
    contest = ResearchContest(
        **{
            **data,
            "public_field": tuple(SplashLineup(**row) for row in data["public_field"]),
            "payout_ladder": tuple(SplashPayout(**row) for row in data["payout_ladder"]),
            "tier_requirements": {int(k): v for k, v in data["tier_requirements"].items()},
        }
    )
    original_field_hash = stable_hash(contest.public_field)
    if stress_public_field is not None:
        if len(stress_public_field) != len(contest.public_field):
            raise ValueError("opponent field stress must preserve fixed field size")
        contest = replace(contest, public_field=stress_public_field)
    candidates = tuple(SplashLineup(**row) for row in plan["candidates"])
    cfg = ResearchSelectionConfig(**plan["config"])
    _validate(contest, candidates, cfg)
    known = {row.lineup_id for row in candidates}
    if (
        set(plan["policies"])
        != {"cash", "mean_score_one", "attack_cash", "joint", "attack_hedge_or_cash"}
        or plan["policies"]["cash"]
        or len(plan["policies"]["attack_cash"]) > 1
        or not set(plan["policies"]["attack_cash"]) <= set(plan["policies"]["attack_hedge_or_cash"])
        or any(
            len(ids) > cfg.max_entries or len(set(ids)) != len(ids) or not set(ids) <= known
            for ids in plan["policies"].values()
        )
    ):
        raise ValueError("frozen policies violate the candidate, role or entry-budget contract")
    bank = _score_bank(evaluation, contest, candidates)
    reports = {
        name: _portfolio(tuple(ids), evaluation, contest, cfg, bank)
        for name, ids in plan["policies"].items()
    }
    base = reports["attack_cash"]
    for report in reports.values():
        deltas = [
            b - a
            for ar, br in zip(
                base["profit_samples_cents"], report["profit_samples_cents"], strict=True
            )
            for a, b in zip(ar, br, strict=True)
        ]
        report["paired_expected_profit_delta_vs_attack_cash_cents"] = fmean(deltas)
        outer_deltas = [
            b - a
            for a, b in zip(
                base["conditional_expected_profit_by_outer_draw_cents"],
                report["conditional_expected_profit_by_outer_draw_cents"],
                strict=True,
            )
        ]
        target_deltas = [
            b - a
            for a, b in zip(
                base["target_probability_by_outer_draw"],
                report["target_probability_by_outer_draw"],
                strict=True,
            )
        ]
        report["paired_profit_delta_outer_cluster_mc_se_cents"] = _cluster_se(outer_deltas)
        report["paired_target_probability_delta_vs_attack_cash"] = fmean(target_deltas)
        report["paired_target_delta_outer_cluster_mc_se"] = _cluster_se(target_deltas)
    return seal_artifact(
        {
            "artifact_type": "splash_independent_research_evaluation",
            "version": SELECTOR_VERSION,
            "evidence_kind": "conditional_simulation",
            "plan_hash": plan["artifact_hash"],
            "evaluation_hash": evaluation["artifact_hash"],
            "opponent_field_stress": stress_public_field is not None,
            "model_stress": asdict(model_stress) if model_stress is not None else None,
            "original_field_hash": original_field_hash,
            "evaluated_field_hash": stable_hash(contest.public_field),
            "policies": reports,
            "evaluation_hedge_diagnostics": _hedge_diagnostics(
                base, reports["attack_hedge_or_cash"], cfg
            ),
            "allocation_rule": ALLOCATION_RULE,
            "reselection_performed": False,
            "historical_profitability_evidence": False,
            "limitations": [
                "fixed assumed opponent field and fixed-field slot replacement, not observed ownership",
                "candidate-pool exact optimum only; candidate generation is external and bounded",
                "outer conditional means still contain finite inner Monte Carlo noise",
                "cluster MC errors are conditional on this model; zero hits or zero estimated error do not establish zero tail risk",
                "independent draws are model validation, not independent historical weeks or a calibrated posterior",
                "paid hedge selection gates may fail on evaluation; the frozen policy is never retuned here",
            ],
        }
    )
