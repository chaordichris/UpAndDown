"""Frozen, chronological, zero-fit DataGolf baseline campaigns.

Slot replacement is a stated fixed-field counterfactual. It is selected by ID
hash, never score/rank. No Bayesian policy is fitted or promoted by this module.
"""

from __future__ import annotations

import hashlib
import heapq
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from statistics import fmean
from typing import Any

from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.decision_evidence import DECISION_VERSION, seal_artifact, verify_artifact
from src.fantasy.splash.history import (
    ALLOCATION_RULE,
    reconcile_final_capture,
    settle_published_scoreboard,
)
from src.fantasy.splash.lineup_simulator import lineup_from_players, score_lineup
from src.fantasy.splash.parser import parse_contest_detail
from src.storage.hashing import stable_hash

CAMPAIGN_VERSION = "splash-baseline-campaign-v1"


@dataclass(frozen=True)
class SplashCampaignConfig:
    fee_budget_entries: int
    baseline_entry_counts: tuple[int, ...]
    replacement_seeds: tuple[int, ...]
    cut_rounds: int
    missed_cut_relative_score_mean: float
    minimum_training_weeks: int
    validation_weeks: int
    test_weeks: int
    final_holdout_weeks: int
    embargo_weeks: int
    development_slates: tuple[str, ...]
    primary_policy: str


def validate_config(config: SplashCampaignConfig) -> None:
    positive = (
        config.fee_budget_entries,
        config.cut_rounds,
        config.validation_weeks,
        config.test_weeks,
        config.final_holdout_weeks,
        *config.baseline_entry_counts,
    )
    if (
        any(type(value) is not int or value <= 0 for value in positive)
        or not config.baseline_entry_counts
        or not config.replacement_seeds
        or len(set(config.baseline_entry_counts)) != len(config.baseline_entry_counts)
        or len(set(config.replacement_seeds)) != len(config.replacement_seeds)
        or any(type(seed) is not int for seed in config.replacement_seeds)
        or any(count > config.fee_budget_entries for count in config.baseline_entry_counts)
        or any(
            type(value) is not int or value < 0
            for value in (config.minimum_training_weeks, config.embargo_weeks)
        )
        or not math.isfinite(config.missed_cut_relative_score_mean)
    ):
        raise ValueError("invalid frozen campaign settings")
    if config.primary_policy not in {
        "cash",
        *(f"dg_mean_{n}" for n in config.baseline_entry_counts),
    }:
        raise ValueError("primary policy is not in the predeclared baseline bank")


def chronological_splits(weeks: list[str], config: SplashCampaignConfig) -> list[dict[str, Any]]:
    """Expanding chronology; all contests in one UTC Monday week stay together."""
    validate_config(config)
    weeks = sorted(set(weeks))
    for week in weeks:
        if datetime.strptime(week, "%Y-%m-%d").weekday() != 0:
            raise ValueError("campaign week IDs must be Monday dates")
    start = config.minimum_training_weeks + config.validation_weeks + config.embargo_weeks
    final_start = len(weeks) - config.final_holdout_weeks
    if final_start < start:
        raise ValueError("insufficient untouched tournament weeks for the declared split")

    def fold(name: str, test_start: int, test_end: int) -> dict[str, Any]:
        validation_end = test_start - config.embargo_weeks
        train_end = validation_end - config.validation_weeks
        return {
            "name": name,
            "training": weeks[:train_end],
            "validation": weeks[train_end:validation_end],
            "embargo": weeks[validation_end:test_start],
            "test": weeks[test_start:test_end],
        }

    result = [
        fold(f"fold-{index}", offset, min(offset + config.test_weeks, final_start))
        for index, offset in enumerate(range(start, final_start, config.test_weeks))
    ]
    result.append(fold("final-holdout", final_start, len(weeks)))
    return result


def mean_baseline_lineups(
    decision: dict[str, Any], config: SplashCampaignConfig
) -> list[tuple[str, ...]]:
    """Top K projected-score surrogate lineups without enumerating the full grid.

    Sorting within tiers makes the drop-worst mean surrogate monotone in every
    coordinate. Best-first neighbors therefore enumerate its exact top K,
    including deterministic ties. This is a baseline, not a payout optimizer.
    """
    identity = decision["identity"]
    rounds = identity["rounds"]
    if not 0 < config.cut_rounds < rounds:
        raise ValueError("baseline cut rounds must be within tournament rounds")
    tiers = []
    for tier in identity["tiers"]:
        candidates = []
        for row in decision["features"]:
            if row["tier_id"] != tier:
                continue
            p, sg = row["make_cut_probability"], row["sg_per_round"]
            mean = p * (-sg * rounds) + (1 - p) * (
                config.missed_cut_relative_score_mean
                - sg * config.cut_rounds
                + identity["missed_round_penalty"] * (rounds - config.cut_rounds)
            )
            candidates.append((mean, row["player_id"]))
        if not candidates:
            raise ValueError("no priced baseline candidate in a tier")
        tiers.append(sorted(candidates))
    drop = identity["drop_worst_count"]
    if not 0 <= drop < len(tiers):
        raise ValueError("invalid baseline drop rule")

    def objective(indices: tuple[int, ...]) -> float:
        means = sorted(tiers[axis][index][0] for axis, index in enumerate(indices))
        return sum(means[: len(means) - drop])

    origin = (0,) * len(tiers)
    pending = [(objective(origin), origin)]
    visited = {origin}
    selected = []
    while pending and len(selected) < max(config.baseline_entry_counts):
        _, indices = heapq.heappop(pending)
        selected.append(tuple(tiers[axis][index][1] for axis, index in enumerate(indices)))
        for axis, index in enumerate(indices):
            if index + 1 >= len(tiers[axis]):
                continue
            neighbor = (*indices[:axis], index + 1, *indices[axis + 1 :])
            if neighbor not in visited:
                visited.add(neighbor)
                heapq.heappush(pending, (objective(neighbor), neighbor))
    if len(selected) < max(config.baseline_entry_counts):
        raise ValueError("insufficient unique lineups for all declared baseline policies")
    return selected


def verify_source_files(records: list[dict[str, Any]]) -> None:
    for record in records:
        if hashlib.sha256(Path(record["path"]).read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError(f"frozen source file changed: {record['path']}")


def freeze_campaign(
    decisions: list[dict[str, Any]],
    *,
    config: SplashCampaignConfig,
    outcome_root: Path,
    code_paths: tuple[Path, ...],
    frozen_at: str,
    history_capture_config: dict[str, Any],
) -> dict[str, Any]:
    """Bind the universe, exclusions, policy bank, code and splits before capture."""
    validate_config(config)
    aware_timestamp(frozen_at)
    if not decisions:
        raise ValueError("campaign requires an explicit decision universe")
    ids = [row["identity"].get("contest_id", row["identity"]["directory"]) for row in decisions]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate contest in campaign universe")
    for decision in decisions:
        verify_artifact(decision)
        if (
            decision["version"] != DECISION_VERSION
            or decision["evidence_kind"] not in {"local_archive", "synthetic_contract"}
            or decision["status"] not in {"admitted", "blocked"}
            or (decision["status"] == "admitted") != (not decision["reasons"])
        ):
            raise ValueError("invalid decision admission contract")
        verify_source_files(decision["sources"])
    development_weeks = {
        row["identity"].get("week_start")
        for row in decisions
        if row["identity"].get("event_id") in config.development_slates
    }
    accepted, excluded = [], []
    for decision in decisions:
        identity = decision["identity"]
        reasons = list(decision["reasons"])
        if identity.get("week_start") in development_weeks:
            reasons.append("previously_inspected_development_week")
        if reasons:
            excluded.append({"identity": identity, "reasons": reasons})
            continue
        if (
            identity["max_entries_per_user"] is None
            or max(config.baseline_entry_counts) > identity["max_entries_per_user"]
        ):
            raise ValueError("policy bank exceeds a prelock contest entry limit")
        lineups = mean_baseline_lineups(decision, config)
        policies = {"cash": []}
        policies.update(
            {f"dg_mean_{count}": lineups[:count] for count in config.baseline_entry_counts}
        )
        path = outcome_root / identity["contest_id"] / "final-capture.json"
        if path.exists():
            raise ValueError(
                "an evaluation outcome already exists at the declared path; do not refreeze it as untouched"
            )
        accepted.append(
            {"decision": decision, "policies": policies, "outcome_path": str(path.resolve())}
        )
    weeks = sorted({row["decision"]["identity"]["week_start"] for row in accepted})
    folds = chronological_splits(weeks, config)
    code = [
        {"path": str(path.resolve()), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        for path in code_paths
    ]
    if not code:
        raise ValueError("freeze must bind the executable policy/evaluator code")
    return seal_artifact(
        {
            "artifact_type": "splash_frozen_baseline_campaign",
            "version": CAMPAIGN_VERSION,
            "frozen_at": frozen_at,
            "config": asdict(config),
            "cases": accepted,
            "history_capture_config": history_capture_config,
            "universe": decisions,
            "exclusions": excluded,
            "folds": folds,
            "code": code,
            "policy_fitting": "zero-fit controls only; no Bayesian training or validation-driven tuning",
            "replacement": "fixed-field slots selected by ID hash, independent of ranks/scores",
            "outcome_path_absence_is_not_external_attestation": True,
        }
    )


def verify_campaign(campaign: dict[str, Any]) -> None:
    verify_source_files(campaign["code"])
    _verify_campaign_inputs(campaign)


def _verify_campaign_inputs(campaign: dict[str, Any]) -> None:
    verify_artifact(campaign)
    if campaign["version"] != CAMPAIGN_VERSION:
        raise ValueError("unsupported campaign version")
    config = SplashCampaignConfig(**campaign["config"])
    validate_config(config)
    aware_timestamp(campaign["frozen_at"])
    for case in campaign["cases"]:
        verify_artifact(case["decision"])
        if case["decision"]["version"] != DECISION_VERSION:
            raise ValueError(
                "obsolete decision probability contract; re-admit inputs before a new development experiment"
            )
        verify_source_files(case["decision"]["sources"])
        lineups = mean_baseline_lineups(case["decision"], config)
        expected = {
            "cash": [],
            **{f"dg_mean_{n}": lineups[:n] for n in config.baseline_entry_counts},
        }
        if stable_hash(expected) != stable_hash(case["policies"]):
            raise ValueError("frozen policy does not reproduce from its pre-event inputs")
    weeks = sorted({case["decision"]["identity"]["week_start"] for case in campaign["cases"]})
    if campaign["folds"] != chronological_splits(weeks, config):
        raise ValueError("frozen chronological splits do not reproduce")


def replacement_order(entries: list[dict[str, Any]], *, contest_id: str, seed: int) -> list[str]:
    return sorted(
        (row["entry_id"] for row in entries),
        key=lambda entry_id: stable_hash(
            {
                "contest_id": contest_id,
                "entry_id": entry_id,
                "seed": seed,
            }
        ),
    )


def replay_observed_case(
    case: dict[str, Any],
    capture: dict[str, Any],
    *,
    config: SplashCampaignConfig,
) -> dict[str, Any]:
    reconciliation = reconcile_final_capture(capture)
    if reconciliation["status"] == "mismatch":
        raise ValueError("published field does not reconcile")
    identity = case["decision"]["identity"]
    if (
        capture["contest"]["id"] != identity["contest_id"]
        or capture["slate_id"] != identity["event_id"]
        or capture["contest"]["entry_fee"] != identity["entry_fee_cents"]
    ):
        raise ValueError("outcome identity or fee differs from the admitted decision")
    contest = parse_contest_detail(capture["contest"])
    penalties = [
        row.points
        for row in contest.scoring_rules
        if "missed or incomplete rounds" in row.description.lower()
    ]
    if (
        contest.roster_rule.drop_worst_count != identity["drop_worst_count"]
        or contest.roster_rule.score_type != "golf_score"
        or contest.roster_rule.number_per_tier != 1
        or contest.roster_rule.number_of_tiers != len(identity["tiers"])
        or len(capture["contest"]["slates"][0]["round_numbers"]) != identity["rounds"]
        or penalties != [identity["missed_round_penalty"]]
    ):
        raise ValueError("final scoring rules differ from prelock rules")
    players = {row["player_id"]: row for row in capture["players"]}
    samples = {key: (row["score"],) for key, row in players.items()}
    feature_tiers = {row["player_id"]: row["tier_id"] for row in case["decision"]["features"]}
    public_scores = {row["entry_id"]: row["observed_score"] for row in capture["entries"]}
    reports = {}
    for name, lineups in case["policies"].items():
        if len(lineups) > len(public_scores):
            raise ValueError("own counterfactual entries exceed the observed field")
        own = {}
        for index, ids in enumerate(lineups):
            if any(
                key not in players
                or players[key]["tier_id"] != feature_tiers[key]
                or players[key]["rounds"] is None
                for key in ids
            ):
                raise ValueError(
                    "selected golfer missing, lacks rounds, or changed tier in final results"
                )
            entry_id = f"research-{name}-{index}"
            own[entry_id] = score_lineup(
                lineup=lineup_from_players(
                    lineup_id=entry_id,
                    player_ids=tuple(ids),
                    entry_fee_cents=identity["entry_fee_cents"],
                ),
                sampled_golfer_outcomes=samples,
                simulation_index=0,
                drop_worst_count=identity["drop_worst_count"],
            )
        profits, removed_by_seed, remainders = [], [], []
        fees = len(lineups) * identity["entry_fee_cents"]
        for seed in config.replacement_seeds:
            removed = replacement_order(
                capture["entries"], contest_id=identity["contest_id"], seed=seed
            )[: len(lineups)]
            field = {key: score for key, score in public_scores.items() if key not in set(removed)}
            field.update(own)
            settlement = settle_published_scoreboard(
                scores=field, payout_ladder=contest.payout_ladder
            )
            profits.append(
                sum(row.payout_cents for row in settlement.entries if row.entry_id in own) - fees
            )
            remainders.append(settlement.unallocated_cents)
            removed_by_seed.append({"seed": seed, "entry_ids": removed})
        reports[name] = {
            "entry_fees_cents": fees,
            "retained_cash_cents": config.fee_budget_entries * identity["entry_fee_cents"] - fees,
            "counterfactual_profit_cents": fmean(profits),
            "profit_by_replacement_seed_cents": profits,
            "replacement_sensitivity_range_cents": [min(profits), max(profits)],
            "removed_entries": removed_by_seed,
            "unallocated_cents_by_replacement_seed": remainders,
        }
    return {
        "identity": identity,
        "policies": reports,
        "capture_hash": capture["artifact_hash"],
        "source_evidence_kind": capture["evidence_kind"],
        "source_score_exception_count": len(reconciliation["source_score_exceptions"]),
        "unreconstructed_golfer_exceptions": reconciliation["unreconstructed_golfer_exceptions"],
        "allocation_rule": ALLOCATION_RULE,
    }


def run_frozen_campaign(campaign: dict[str, Any]) -> dict[str, Any]:
    verify_campaign(campaign)
    return _run_campaign(campaign)


def run_development_campaign(campaign: dict[str, Any], *, outcome_root: Path) -> dict[str, Any]:
    """Replay frozen policies with repaired code; never relabel as untouched."""
    _verify_campaign_inputs(campaign)
    return _run_campaign(campaign, development_outcome_root=outcome_root)


def _run_campaign(
    campaign: dict[str, Any], *, development_outcome_root: Path | None = None
) -> dict[str, Any]:
    development = development_outcome_root is not None
    config = SplashCampaignConfig(**campaign["config"])
    validate_config(config)
    completed, blocked = [], []
    for case in campaign["cases"]:
        identity = case["decision"]["identity"]
        try:
            path = (
                development_outcome_root / identity["contest_id"] / "final-capture.json"
                if development_outcome_root is not None
                else Path(case["outcome_path"])
            )
            capture = json.loads(path.read_text())
            if capture["capture_config"] != campaign["history_capture_config"]:
                raise ValueError(
                    "outcome capture configuration differs from the frozen source settings"
                )
            if aware_timestamp(capture["capture_started_at"]) < aware_timestamp(
                campaign["frozen_at"]
            ):
                raise ValueError("outcome capture predates the campaign freeze")
            completed.append(replay_observed_case(case, capture, config=config))
        except (OSError, ValueError, KeyError, TypeError) as error:
            blocked.append({"contest_id": identity["contest_id"], "reason": str(error)})
    test_weeks = sorted({week for fold in campaign["folds"] for week in fold["test"]})
    weekly = []
    for week in test_weeks:
        cases = [row for row in completed if row["identity"]["week_start"] == week]
        expected = sum(
            case["decision"]["identity"]["week_start"] == week for case in campaign["cases"]
        )
        if len(cases) != expected:
            continue
        policies = {
            name: {
                "counterfactual_profit_cents": sum(
                    row["policies"][name]["counterfactual_profit_cents"] for row in cases
                ),
                "entry_fees_cents": sum(row["policies"][name]["entry_fees_cents"] for row in cases),
            }
            for name in cases[0]["policies"]
        }
        weekly.append({"week_start": week, "contest_count": len(cases), "policies": policies})
    # A blocked validation/training case prevents presenting a complete test result.
    summary = {}
    if not blocked and len(weekly) == len(test_weeks):
        for name in weekly[0]["policies"]:
            profits = [row["policies"][name]["counterfactual_profit_cents"] for row in weekly]
            fees = sum(row["policies"][name]["entry_fees_cents"] for row in weekly)
            cumulative = peak = drawdown = 0.0
            for profit in profits:
                cumulative += profit
                peak = max(peak, cumulative)
                drawdown = max(drawdown, peak - cumulative)
            summary[name] = {
                "net_profit_cents": sum(profits),
                "entry_fees_cents": fees,
                "return_on_deployed_fees": sum(profits) / fees if fees else None,
                "week_close_max_drawdown_cents": drawdown,
            }
    return seal_artifact(
        {
            "artifact_type": "splash_chronological_baseline_report",
            "version": CAMPAIGN_VERSION,
            "campaign_hash": campaign["artifact_hash"],
            "status": "incomplete"
            if blocked
            else ("completed_development_replay" if development else "completed_baseline_smoke"),
            "folds": campaign["folds"],
            "cases": completed,
            "blocked_cases": blocked,
            "test_weeks": weekly,
            "test_week_count": len(weekly),
            "test_summary": summary,
            "primary_policy": config.primary_policy,
            "evidence_kind": (
                "synthetic_contract"
                if any(
                    case["decision"]["evidence_kind"] != "local_archive"
                    for case in campaign["cases"]
                )
                else "development_observed_field_counterfactual"
                if development
                else "observed_field_counterfactual"
            ),
            "development_evaluation": development,
            "allocation_rule": ALLOCATION_RULE,
            "evaluator_version": "splash-campaign-evaluator-v2",
            "evaluated_code": [
                {
                    "path": row["path"],
                    "sha256": hashlib.sha256(Path(row["path"]).read_bytes()).hexdigest(),
                }
                for row in campaign["code"]
            ],
            "fitted_model_training_performed": False,
            "strategy_profitability_established": False,
            "limitations": [
                "fixed-field replacement, not added entries or resized counterfactual prizes",
                "replacement seeds are sensitivity samples, not extra tournament weeks",
                "published final allocations, not verified cash transfers or as-traded returns",
                "zero-fit baseline controls; Bayesian attack/hedge policies remain future challengers",
                "local prelock archive claims and current final-result vintages; no external timestamp attestation",
            ],
        }
    )
