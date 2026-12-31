"""Vectorized integer-cent settlement; compatible with the frozen v1 selector."""

from __future__ import annotations

import itertools
from dataclasses import asdict
from statistics import fmean
from typing import Any

import numpy as np

from src.fantasy.splash.backtest import empirical_tail_loss
from src.fantasy.splash.campaign import replacement_order
from src.fantasy.splash.decision_evidence import seal_artifact
from src.fantasy.splash.history import settle_published_scoreboard
from src.fantasy.splash.models import SplashLineup
from src.fantasy.splash.research_selector import (
    SELECTOR_VERSION,
    ResearchContest,
    ResearchSelectionConfig,
    _cluster_se,
    _hedge_diagnostics,
    _model_context,
    _score_bank,
    _validate,
)


class ExactPayoutEngine:
    """Reuse public score arrays; count ranks/ties without Python entry objects."""

    def __init__(
        self,
        joint: dict[str, Any],
        contest: ResearchContest,
        config: ResearchSelectionConfig,
        bank: dict[str, tuple[float, ...]],
    ):
        self.joint, self.contest, self.config, self.bank = joint, contest, config, bank
        self.order = replacement_order(
            [{"entry_id": r.lineup_id} for r in contest.public_field],
            contest_id=contest.contest_id,
            seed=config.replacement_seed,
        )
        # Shared reference validation pins legal nonoverlapping integer ladders.
        settle_published_scoreboard(
            scores={key: bank[key][0] for key in self.order}, payout_ladder=contest.payout_ladder
        )
        total = sum((r.end_rank - r.start_rank + 1) * r.amount_cents for r in contest.payout_ladder)
        if (
            total > np.iinfo(np.int64).max
            or config.max_entries * contest.public_field[0].entry_fee_cents > np.iinfo(np.int64).max
        ):
            raise ValueError("settlement exceeds exact integer array range")
        prizes = np.zeros(len(self.order), dtype=np.int64)
        for r in contest.payout_ladder:
            prizes[r.start_rank - 1 : r.end_rank] = r.amount_cents
        self.prefix = np.concatenate(([0], np.cumsum(prizes)))
        self.public = {}

    def portfolio(self, ids: tuple[str, ...]) -> dict[str, Any]:
        cfg, joint, contest, bank = self.config, self.joint, self.contest, self.bank
        outer, inner = joint["config"]["outer_draws"], joint["config"]["inner_draws"]
        if (
            len(set(ids)) != len(ids)
            or len(ids) > cfg.max_entries
            or any(key in self.order or key not in bank for key in ids)
        ):
            raise ValueError("invalid own entry set")
        fee = contest.public_field[0].entry_fee_cents
        if len(ids) not in self.public:
            self.public[len(ids)] = np.asarray(
                [bank[k] for k in self.order[len(ids) :]], dtype=float
            ).reshape(len(self.order) - len(ids), outer * inner)
        public = self.public[len(ids)]
        own = np.asarray([bank[k] for k in ids], dtype=float).reshape(len(ids), outer * inner)
        profits = np.full(outer * inner, -fee * len(ids), dtype=np.int64)
        wins, solo = np.zeros(outer * inner, dtype=bool), np.zeros(outer * inner, dtype=bool)
        for score in own:
            start = (public < score).sum(axis=0) + (own < score).sum(axis=0)
            ties = (public == score).sum(axis=0) + (own == score).sum(axis=0)
            profits += (self.prefix[start + ties] - self.prefix[start]) // ties
            wins |= start == 0
            solo |= (start == 0) & (ties == 1)
        # Every tie group gets floor(pool / count). Compute all-group remainders
        # too, so compatibility covers published cent allocation, not just own EV.
        scores = np.sort(np.concatenate((public, own)), axis=0)
        n = len(scores)
        positions = np.arange(n)[:, None]
        first = np.concatenate((np.ones((1, outer * inner), dtype=bool), scores[1:] != scores[:-1]))
        last = np.concatenate((scores[:-1] != scores[1:], np.ones((1, outer * inner), dtype=bool)))
        starts = np.maximum.accumulate(np.where(first, positions, 0), axis=0)
        ends = np.minimum.accumulate(np.where(last, positions + 1, n)[::-1], axis=0)[::-1]
        shares = (self.prefix[ends] - self.prefix[starts]) // (ends - starts)
        remainders = (self.prefix[-1] - shares.sum(axis=0)).tolist()
        profits, wins, solo = profits.tolist(), wins.tolist(), solo.tolist()
        matrix = [profits[start : start + inner] for start in range(0, len(profits), inner)]
        means = [fmean(row) for row in matrix]
        mean = fmean(profits)
        target_by_outer = [fmean(x >= cfg.target_profit_cents for x in row) for row in matrix]
        return {
            "lineup_ids": ids,
            "entry_fees_cents": fee * len(ids),
            "retained_cash_cents": fee * (cfg.max_entries - len(ids)),
            "expected_profit_cents": mean,
            "target_probability": fmean(target_by_outer),
            "probability_any_first": fmean(wins),
            "probability_solo_first": fmean(solo),
            "probability_tied_first_only": fmean(
                w and not s for w, s in zip(wins, solo, strict=True)
            ),
            "probability_loss": fmean(x < 0 for x in profits),
            "probability_losing_all_fees": fmean(x == -fee * len(ids) for x in profits)
            if ids
            else 0,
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


def freeze_exact_search(
    selection: dict[str, Any],
    *,
    contest: ResearchContest,
    candidates: tuple[SplashLineup, ...],
    config: ResearchSelectionConfig,
    evaluation_seed: int,
) -> dict[str, Any]:
    """V1 selection rules with a separate evaluator, preserving frozen sources.

    Full-artifact equivalence against freeze_research_selection is tested. Keep
    this compatibility copy version-pinned; changes must pass that contract.
    """
    _validate(contest, candidates, config)
    if type(evaluation_seed) is not int or evaluation_seed == selection["config"]["seed"]:
        raise ValueError("selection and evaluation seeds must be distinct integers")
    bank = _score_bank(selection, contest, candidates)
    engine = ExactPayoutEngine(selection, contest, config, bank)
    ids = sorted(r.lineup_id for r in candidates)
    reports = {
        c: engine.portfolio(c)
        for size in range(min(config.max_entries, len(ids)) + 1)
        for c in itertools.combinations(ids, size)
    }

    def feasible(c):
        r = reports[c]
        return not c or (
            r["expected_profit_cents"] >= config.min_expected_profit_cents
            and r["tail_loss_cents"] <= config.max_tail_loss_cents
        )

    def key(c):
        r = reports[c]
        return (-r["target_probability"], -r["expected_profit_cents"], r["entry_fees_cents"], c)

    attack = min((c for c in reports if len(c) <= 1 and feasible(c)), key=key)
    joint = min((c for c in reports if feasible(c)), key=key)
    hedges = [
        c
        for c in reports
        if attack
        and set(attack) < set(c)
        and feasible(c)
        and _hedge_diagnostics(reports[attack], reports[c], config)["hedge_gate_passed"]
    ]
    hedge = min(hedges, key=key) if hedges else attack
    policies = {
        "cash": (),
        "mean_score_one": (min(ids, key=lambda x: (fmean(bank[x]), x)),),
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
            "candidates": [asdict(r) for r in sorted(candidates, key=lambda r: r.lineup_id)],
            "policies": policies,
            "portfolio_count_searched": len(reports),
            "selection_reports": {name: reports[c] for name, c in policies.items()},
            "selection_hedge_diagnostics": _hedge_diagnostics(
                reports[attack], reports[hedge], config
            ),
            "objective": "maximize target net-profit probability; tie-break by EV, fees, then IDs",
            "hedge_rule": "strictly reduce tail loss and recover attack losses within predeclared EV/probability costs; otherwise cash",
            "historical_profitability_evidence": False,
        }
    )
