"""Earlier-event generalized Bayesian forecasts of within-tier public ownership."""

from __future__ import annotations

import math
import random
from collections import Counter
from dataclasses import asdict, dataclass
from statistics import fmean
from typing import Any

from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.campaign import verify_source_files
from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact
from src.fantasy.splash.ownership_identity import IDENTITY_VERSION, OBSERVATION_VERSION

VERSION = "splash-earlier-ownership-v1"


@dataclass(frozen=True)
class OwnershipFitConfig:
    alpha_grid: tuple[float, ...]
    prior_alpha_mean: float
    prior_alpha_sd: float
    week_likelihood_weight: float


def _tiers(players: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    if not players or len({r["datagolf_id"] for r in players}) != len(players):
        raise ValueError("unique ownership choices required")
    result = {}
    for r in sorted(players, key=lambda r: r["datagolf_id"]):
        if not math.isfinite(r["sg_per_round"]) or (
            r["splash_datagolf_rank"] is not None
            and (type(r["splash_datagolf_rank"]) is not int or r["splash_datagolf_rank"] <= 0)
        ):
            raise ValueError("invalid ownership features")
        result.setdefault(r["tier_id"], []).append(r)
    return result


def ownership_probabilities(
    players: list[dict[str, Any]], family: str, alpha: float
) -> dict[str, float]:
    if family not in {"sg_rank", "splash_rank"} or not math.isfinite(alpha) or alpha < 0:
        raise ValueError("invalid ownership state")
    result = {}
    for group in _tiers(players).values():
        values = [
            -r["sg_per_round"]
            if family == "sg_rank"
            else r["splash_datagolf_rank"]
            if r["splash_datagolf_rank"] is not None
            else math.inf
            for r in group
        ]
        ranks = [
            1 + sum(x < v for x in values) + (sum(x == v for x in values) - 1) / 2 for v in values
        ]
        logs = [-alpha * math.log(rank) for rank in ranks]
        maximum = max(logs)
        weights = [math.exp(x - maximum) for x in logs]
        total = sum(weights)
        result.update({r["datagolf_id"]: w / total for r, w in zip(group, weights, strict=True)})
    return result


def ownership_scores(
    players: list[dict[str, Any]], probabilities: dict[str, float]
) -> dict[str, Any]:
    rows = []
    if set(probabilities) != {r["datagolf_id"] for r in players}:
        raise ValueError("ownership probability support differs")
    for tier, group in _tiers(players).items():
        if any(type(r["pick_count"]) is not int or r["pick_count"] < 0 for r in group):
            raise ValueError("ownership counts must be nonnegative integers")
        total = sum(r["pick_count"] for r in group)
        q = [probabilities[r["datagolf_id"]] for r in group]
        if (
            total <= 0
            or any(not math.isfinite(x) or x <= 0 for x in q)
            or not math.isclose(sum(q), 1, abs_tol=1e-10)
        ):
            raise ValueError("positive normalized ownership probabilities required")
        p = [r["pick_count"] / total for r in group]
        rows.append(
            {
                "tier_id": tier,
                "observed_picks": total,
                "log_loss": -sum(a * math.log(b) for a, b in zip(p, q, strict=True)),
                "multiclass_brier": 1
                + sum(x * x for x in q)
                - 2 * sum(a * b for a, b in zip(p, q, strict=True)),
                "total_variation": sum(abs(a - b) for a, b in zip(p, q, strict=True)) / 2,
            }
        )
    return {
        "mean_log_loss": fmean(r["log_loss"] for r in rows),
        "mean_multiclass_brier": fmean(r["multiclass_brier"] for r in rows),
        "mean_total_variation": fmean(r["total_variation"] for r in rows),
        "tiers": rows,
    }


def _bound_observation(event: dict[str, Any]) -> None:
    verify_artifact(event)
    identity = event["identity_artifact"]
    verify_artifact(identity)
    verify_source_files(identity["sources"])
    if (
        event["version"] != OBSERVATION_VERSION
        or event["status"] != "eligible"
        or event["identity_hash"] != identity["artifact_hash"]
    ):
        raise ValueError("eligible reconciled ownership required")
    if (
        identity["version"] != IDENTITY_VERSION
        or event["event_id"] != identity["identity"]["event_id"]
        or event["week_start"] != identity["identity"]["week_start"]
    ):
        raise ValueError("ownership observation event/week differs from identity sources")
    features = sorted(
        ({k: v for k, v in r.items() if k != "pick_count"} for r in event["players"]),
        key=lambda r: r["player_id"],
    )
    if features != sorted(identity["players"], key=lambda r: r["player_id"]):
        raise ValueError("ownership features differ from reconciled identity sources")


def fit_ownership(
    training: tuple[dict[str, Any], ...], target: dict[str, Any], config: OwnershipFitConfig
) -> dict[str, Any]:
    verify_artifact(target)
    if target["version"] != IDENTITY_VERSION:
        raise ValueError("ownership target identities required")
    verify_source_files(target["sources"])
    grid = config.alpha_grid
    if (
        not training
        or not grid
        or len(grid) != len(set(grid))
        or list(grid) != sorted(grid)
        or any(not math.isfinite(a) or a < 0 for a in grid)
        or not math.isfinite(config.prior_alpha_mean)
        or not math.isfinite(config.prior_alpha_sd)
        or config.prior_alpha_sd <= 0
        or not math.isfinite(config.week_likelihood_weight)
        or config.week_likelihood_weight <= 0
        or len({r["event_id"] for r in training}) != len(training)
    ):
        raise ValueError("invalid ownership fit specification")
    cutoff = aware_timestamp(target["identity"]["decision_at"])
    by_week = {}
    for event in training:
        _bound_observation(event)
        if (
            event["event_id"] == target["identity"]["event_id"]
            or event["week_start"] >= target["identity"]["week_start"]
            or aware_timestamp(event["event_end_at"]) >= cutoff
        ):
            raise ValueError("target or later event cannot train ownership")
        if aware_timestamp(event["captured_at"]) < aware_timestamp(event["event_end_at"]):
            raise ValueError("final capture precedes event end")
        by_week.setdefault(event["week_start"], []).append(event)
    states = []
    for family in ("sg_rank", "splash_rank"):
        for alpha in grid:
            try:
                prior = -0.5 * ((alpha - config.prior_alpha_mean) / config.prior_alpha_sd) ** 2
            except OverflowError as error:
                raise ValueError("ownership prior scale is numerically unusable") from error
            if not math.isfinite(prior):
                raise ValueError("ownership prior scale is numerically unusable")
            loss = sum(
                fmean(
                    ownership_scores(
                        e["players"], ownership_probabilities(e["players"], family, alpha)
                    )["mean_log_loss"]
                    for e in events
                )
                for events in by_week.values()
            )
            states.append(
                {
                    "family": family,
                    "alpha": alpha,
                    "log_prior": prior,
                    "training_mean_week_log_loss_sum": loss,
                    "log_weight": prior - config.week_likelihood_weight * loss,
                }
            )
    maximum = max(s["log_weight"] for s in states)
    weights = [math.exp(s["log_weight"] - maximum) for s in states]
    total = sum(weights)
    if not math.isfinite(total) or total <= 0:
        raise ValueError("ownership posterior is numerically unusable")
    for state, weight in zip(states, weights, strict=True):
        state["weight"] = weight / total
    predicted = {r["datagolf_id"]: 0.0 for r in target["players"]}
    for state in states:
        for key, q in ownership_probabilities(
            target["players"], state["family"], state["alpha"]
        ).items():
            predicted[key] += state["weight"] * q
    return seal_artifact(
        {
            "artifact_type": "splash_earlier_ownership_fit",
            "version": VERSION,
            "evidence_kind": "synthetic_contract"
            if any(e.get("evidence_kind") == "synthetic_contract" for e in training)
            else "retrospective_development_fit",
            "target_identity_hash": target["artifact_hash"],
            "target": target,
            "config": asdict(config),
            "training_observation_hashes": [e["artifact_hash"] for e in training],
            "training_events": [e["event_id"] for e in training],
            "training_week_count": len(by_week),
            "late_captured_training_events": [
                e["event_id"] for e in training if aware_timestamp(e["captured_at"]) > cutoff
            ],
            "states": states,
            "predicted_probabilities": predicted,
            "parameters_fitted": True,
            "historical_profitability_evidence": False,
            "limitations": [
                "generalized posterior uses declared effective week power, not independent entry counts or calibrated credible uncertainty",
                "one or few inspected weeks cannot establish between-event generalization",
                "missing Splash world ranks share the worst tied ordinal rank; no ranks invented for production",
                "tier probabilities ignore entrant-specific styles and account-level multi-entry dependence",
                "retrospective identity and final capture vintages cannot establish an as-of ownership prediction",
            ],
        }
    )


def evaluate_ownership(
    fit: dict[str, Any], observed: dict[str, Any], *, predictive_fields: int, seed: int
) -> dict[str, Any]:
    verify_artifact(fit)
    _bound_observation(observed)
    if (
        fit["version"] != VERSION
        or observed["status"] != "eligible"
        or observed["identity_hash"] != fit["target_identity_hash"]
    ):
        raise ValueError("ownership evaluation differs from frozen target")
    if type(predictive_fields) is not int or predictive_fields <= 0 or type(seed) is not int:
        raise ValueError("invalid field diagnostic settings")
    verify_artifact(observed["identity_artifact"])
    verify_source_files(observed["identity_artifact"]["sources"])
    if observed["identity_artifact"]["artifact_hash"] != fit["target_identity_hash"] or sorted(
        ({k: v for k, v in r.items() if k != "pick_count"} for r in observed["players"]),
        key=lambda r: r["player_id"],
    ) != sorted(fit["target"]["players"], key=lambda r: r["player_id"]):
        raise ValueError("ownership evaluation features differ from frozen target")
    players = observed["players"]
    models = {
        "posterior_predictive": fit["predicted_probabilities"],
        "uniform": ownership_probabilities(players, "sg_rank", 0),
        "sg_rank_1": ownership_probabilities(players, "sg_rank", 1),
        "splash_rank_1": ownership_probabilities(players, "splash_rank", 1),
        "sg_rank_3": ownership_probabilities(players, "sg_rank", 3),
    }
    scores = {name: ownership_scores(players, q) for name, q in models.items()}
    rng = random.Random(seed)
    maxima = []
    states = fit["states"]
    groups = _tiers(players)
    for _ in range(predictive_fields):
        state = rng.choices(states, weights=[s["weight"] for s in states], k=1)[0]
        probabilities = ownership_probabilities(players, state["family"], state["alpha"])
        columns = [
            rng.choices(
                [r["datagolf_id"] for r in group],
                weights=[probabilities[r["datagolf_id"]] for r in group],
                k=observed["submitted_entries"],
            )
            for group in groups.values()
        ]
        maxima.append(max(Counter(zip(*columns, strict=True)).values()))
    ordered = sorted(maxima)
    return seal_artifact(
        {
            "artifact_type": "splash_ownership_evaluation",
            "version": VERSION,
            "evidence_kind": "chronological_inspected_development_diagnostic",
            "fit_hash": fit["artifact_hash"],
            "observations_hash": observed["artifact_hash"],
            "scores": scores,
            "log_loss_delta_vs_sg_rank_1": scores["posterior_predictive"]["mean_log_loss"]
            - scores["sg_rank_1"]["mean_log_loss"],
            "duplicate_check": {
                "observed_max_submitted_duplicates": observed["max_submitted_lineup_duplicates"],
                "predictive_fields": predictive_fields,
                "seed": seed,
                "maxima": maxima,
                "p10": ordered[int(0.1 * (len(ordered) - 1))],
                "median": ordered[len(ordered) // 2],
                "p90": ordered[int(0.9 * (len(ordered) - 1))],
            },
            "parameters_refitted": False,
            "historical_profitability_evidence": False,
            "limitations": fit["limitations"],
        }
    )
