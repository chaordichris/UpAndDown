"""Experimental nested DataGolf-anchored prior predictive tournament draws.

This is a model contract for research, not a fitted posterior or a live model.
The full declared field shares one coherent cut in each inner tournament.
"""

from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass, replace
from typing import Any

from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.decision_evidence import seal_artifact
from src.storage.hashing import stable_hash

MODEL_VERSION = "splash-joint-prior-predictive-v1"


@dataclass(frozen=True)
class JointGolferAnchor:
    player_id: str
    sg_per_round: float
    sd_per_round: float
    make_cut_probability: float


@dataclass(frozen=True)
class JointScoreConfig:
    tournament_rounds: int
    cut_rounds: int
    cut_top_n: int
    missed_round_penalty: float
    prior_skill_sd: float
    form_variance_fraction: float
    outer_draws: int
    inner_draws: int
    seed: int
    round_mean_relative_to_par: tuple[float, ...]


@dataclass(frozen=True)
class JointModelStress:
    skill_scale: float
    sd_scale: float
    round_mean_relative_to_par: tuple[float, ...]
    cut_top_n: int


def apply_joint_stress(
    anchors: tuple[JointGolferAnchor, ...],
    config: JointScoreConfig,
    stress: JointModelStress,
) -> tuple[tuple[JointGolferAnchor, ...], JointScoreConfig]:
    """Explicit conditional misspecification; never alter the source anchors."""
    if (
        not math.isfinite(stress.skill_scale)
        or not 0 <= stress.skill_scale <= 1
        or not math.isfinite(stress.sd_scale)
        or stress.sd_scale <= 0
        or type(stress.cut_top_n) is not int
        or not 0 < stress.cut_top_n <= len(anchors)
        or len(stress.round_mean_relative_to_par) != config.tournament_rounds
        or any(not math.isfinite(x) for x in stress.round_mean_relative_to_par)
    ):
        raise ValueError("invalid declared joint-model stress")
    return (
        tuple(
            replace(
                a,
                sg_per_round=a.sg_per_round * stress.skill_scale,
                sd_per_round=a.sd_per_round * stress.sd_scale,
            )
            for a in anchors
        ),
        replace(
            config,
            cut_top_n=stress.cut_top_n,
            round_mean_relative_to_par=stress.round_mean_relative_to_par,
        ),
    )


def cut_survivors(scores: dict[str, int], top_n: int) -> set[str]:
    """Top N and ties, in lower-is-better relative stroke units."""
    if type(top_n) is not int or not 0 < top_n <= len(scores):
        raise ValueError("cut size must fit the complete field")
    threshold = sorted(scores.values())[top_n - 1]
    return {key for key, score in scores.items() if score <= threshold}


def simulate_joint_prior(
    anchors: tuple[JointGolferAnchor, ...],
    *,
    expected_field_ids: tuple[str, ...],
    config: JointScoreConfig,
    event_id: str,
    snapshot_hash: str,
    forecast_available_at: str,
    decision_at: str,
    lock_at: str,
) -> dict[str, Any]:
    """Draw skill once per outer world and form once per inner tournament.

    DataGolf's marginal round variance is partitioned into persistent event
    form and independent round noise. Epistemic skill variance is additional,
    explicitly assumed sensitivity, not inferred from DataGolf sample counts.
    Cut flags follow rounded strokes, never independent Bernoulli draws.
    """
    ids = [row.player_id for row in anchors]
    if (
        not event_id
        or not snapshot_hash
        or not ids
        or any(not key for key in ids)
        or len(set(ids)) != len(ids)
        or len(set(expected_field_ids)) != len(expected_field_ids)
        or set(ids) != set(expected_field_ids)
    ):
        raise ValueError("unique anchors must cover the entire explicitly declared event field")
    if not (
        aware_timestamp(forecast_available_at)
        <= aware_timestamp(decision_at)
        <= aware_timestamp(lock_at)
    ):
        raise ValueError("forecast and decision must precede event lock")
    if (
        any(
            type(n) is not int or n <= 0
            for n in (
                config.tournament_rounds,
                config.cut_rounds,
                config.cut_top_n,
                config.outer_draws,
                config.inner_draws,
            )
        )
        or not config.cut_rounds < config.tournament_rounds
        or config.cut_top_n > len(ids)
        or len(config.round_mean_relative_to_par) != config.tournament_rounds
        or any(not math.isfinite(x) for x in config.round_mean_relative_to_par)
        or type(config.seed) is not int
        or config.prior_skill_sd < 0
        or config.missed_round_penalty < 0
        or not 0 <= config.form_variance_fraction <= 1
        or any(
            not math.isfinite(x)
            for x in (
                config.prior_skill_sd,
                config.missed_round_penalty,
                config.form_variance_fraction,
            )
        )
        or any(
            not all(
                math.isfinite(x)
                for x in (
                    row.sg_per_round,
                    row.sd_per_round,
                    row.make_cut_probability,
                )
            )
            or row.sd_per_round <= 0
            or not 0 <= row.make_cut_probability <= 1
            for row in anchors
        )
    ):
        raise ValueError("invalid joint predictive configuration or DataGolf moments")
    ordered = sorted(anchors, key=lambda row: row.player_id)

    def rng(scope: str, outer: int, inner: int = 0) -> random.Random:
        # Separate streams preserve the same outer worlds when inner counts
        # change, and permit independent selection/evaluation seed banks later.
        return random.Random(int(stable_hash([config.seed, scope, outer, inner]), 16))

    skill_draws = {key: [] for key in sorted(ids)}
    scores = {key: [] for key in sorted(ids)}
    made_cut = {key: [] for key in sorted(ids)}
    for outer in range(config.outer_draws):
        skill_rng = rng("skill", outer)
        skill = {
            row.player_id: skill_rng.gauss(row.sg_per_round, config.prior_skill_sd)
            for row in ordered
        }
        for key in skill:
            skill_draws[key].append(skill[key])
        inner_scores = {key: [] for key in skill}
        inner_flags = {key: [] for key in skill}
        for inner in range(config.inner_draws):
            tournament_rng = rng("tournament", outer, inner)
            rounds = {}
            for row in ordered:
                form = tournament_rng.gauss(
                    0, row.sd_per_round * math.sqrt(config.form_variance_fraction)
                )
                noise_sd = row.sd_per_round * math.sqrt(1 - config.form_variance_fraction)
                rounds[row.player_id] = [
                    round(
                        course_mean
                        - skill[row.player_id]
                        - form
                        + tournament_rng.gauss(0, noise_sd)
                    )
                    for course_mean in config.round_mean_relative_to_par
                ]
            before_cut = {key: sum(values[: config.cut_rounds]) for key, values in rounds.items()}
            survivors = cut_survivors(before_cut, config.cut_top_n)
            penalty = config.missed_round_penalty * (config.tournament_rounds - config.cut_rounds)
            for key, values in rounds.items():
                survived = key in survivors
                inner_flags[key].append(survived)
                inner_scores[key].append(sum(values) if survived else before_cut[key] + penalty)
        for key in skill:
            scores[key].append(inner_scores[key])
            made_cut[key].append(inner_flags[key])
    count = config.outer_draws * config.inner_draws
    return seal_artifact(
        {
            "artifact_type": "splash_joint_prior_predictive",
            "version": MODEL_VERSION,
            "evidence_kind": "conditional_simulation",
            "predictive_state": "prior_predictive_no_calibration_data_fitted",
            "event_id": event_id,
            "snapshot_hash": snapshot_hash,
            "forecast_available_at": forecast_available_at,
            "decision_at": decision_at,
            "lock_at": lock_at,
            "config": asdict(config),
            "anchors": [asdict(row) for row in ordered],
            "expected_field_ids": sorted(expected_field_ids),
            "axes": ["outer_parameter_draw", "inner_tournament_draw"],
            "latent_skill_sg": skill_draws,
            "score_samples": scores,
            "made_cut": made_cut,
            "cut_probability_diagnostics": {
                row.player_id: {
                    "datagolf_probability": row.make_cut_probability,
                    "simulated_probability": sum(sum(flags) for flags in made_cut[row.player_id])
                    / count,
                }
                for row in ordered
            },
            "historical_profitability_evidence": False,
            "limitations": [
                "skill uncertainty and form variance partition are assumed, not calibrated posteriors",
                "declared field completeness must be established by caller provenance",
                "normal relative scores rounded to strokes; no withdrawals, wave effects or special cut rules",
                "DataGolf cut probabilities are calibration diagnostics, not independently sampled cut flags",
                "no opponent model, lineup selection, hedge validation or live recommendation",
            ],
        }
    )
