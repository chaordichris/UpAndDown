"""Descriptive, development-only calibration of archived DataGolf cut forecasts."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean
from typing import Any

from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.campaign import verify_source_files
from src.fantasy.splash.decision_evidence import DECISION_VERSION, seal_artifact, verify_artifact
from src.fantasy.splash.history import reconcile_final_capture
from src.fantasy.splash.mapping import name_key

CALIBRATION_VERSION = "splash-cut-calibration-v1"


@dataclass(frozen=True)
class CutCalibrationConfig:
    bin_edges: tuple[float, ...]
    minimum_classified_fraction: float
    reference_probability: float


@dataclass(frozen=True)
class BinaryForecastObservation:
    player_id: str
    probability: float
    outcome: bool


def _forecast_name_key(name: str) -> str:
    # DataGolf publishes Last, First; Splash publishes First Last. Do not
    # sort arbitrary tokens or introduce nickname/fuzzy identity guesses.
    if "," in name:
        parts = name.split(",")
        if len(parts) != 2 or not all(part.strip() for part in parts):
            raise ValueError("unsupported DataGolf name ordering")
        name = f"{parts[1].strip()} {parts[0].strip()}"
    return name_key(name)


def _validate_config(config: CutCalibrationConfig) -> None:
    edges = config.bin_edges
    if (
        len(edges) < 2
        or edges[0] != 0
        or edges[-1] != 1
        or any(not math.isfinite(x) for x in edges)
        or any(a >= b for a, b in zip(edges, edges[1:]))
        or not 0 < config.minimum_classified_fraction <= 1
        or not math.isfinite(config.reference_probability)
        or not 0 <= config.reference_probability <= 1
    ):
        raise ValueError("invalid calibration settings or predeclared bins")


def binary_calibration(
    pairs: tuple[BinaryForecastObservation, ...], config: CutCalibrationConfig
) -> dict[str, Any]:
    _validate_config(config)
    if (
        not pairs
        or len({row.player_id for row in pairs}) != len(pairs)
        or any(
            not row.player_id
            or type(row.outcome) is not bool
            or not math.isfinite(row.probability)
            or not 0 <= row.probability <= 1
            for row in pairs
        )
    ):
        raise ValueError("invalid binary calibration records")
    edges = config.bin_edges
    bins = []
    for index, (low, high) in enumerate(zip(edges, edges[1:])):
        rows = [
            row
            for row in pairs
            if low <= row.probability < high or (index == len(edges) - 2 and row.probability == 1)
        ]
        bins.append(
            {
                "lower": low,
                "upper": high,
                "count": len(rows),
                "mean_probability": fmean(row.probability for row in rows) if rows else None,
                "observed_rate": fmean(row.outcome for row in rows) if rows else None,
            }
        )
    brier = fmean((row.probability - row.outcome) ** 2 for row in pairs)
    reference = fmean((config.reference_probability - row.outcome) ** 2 for row in pairs)
    return {
        "count": len(pairs),
        "positive_count": sum(row.outcome for row in pairs),
        "brier_score": brier,
        "reference_brier_score": reference,
        "brier_delta_vs_reference": brier - reference,
        "mean_probability": fmean(row.probability for row in pairs),
        "observed_rate": fmean(row.outcome for row in pairs),
        "reliability_bins": bins,
    }


def classify_cut_outcome(
    player: dict[str, Any], *, expected_rounds: int
) -> tuple[bool | None, str]:
    """No cut inference from absent rounds, WD, DQ, or unrecognized statuses."""
    rounds = player["rounds"]
    if type(expected_rounds) is not int or expected_rounds <= 0:
        raise ValueError("explicit positive scheduled round count is required")
    completed = (
        bool(rounds) and len(rounds) == expected_rounds and all(row["thru"] == 18 for row in rounds)
    )
    status = player.get("competing_status")
    if status == "CUT":
        if completed:
            raise ValueError("CUT status contradicts completion of every event round")
        return False, "explicit_cut_status"
    if status in {"WD", "DQ"}:
        return None, "withdrawal_or_disqualification"
    if status is not None:
        return None, "unrecognized_competing_status"
    if completed:
        return True, "completed_all_rounds"
    return None, "cut_label_unavailable"


def audit_cut_calibration(
    decision: dict[str, Any], capture: dict[str, Any], config: CutCalibrationConfig
) -> dict[str, Any]:
    """Audit a matched pre-lock forecast/final capture; fit no parameters."""
    _validate_config(config)
    verify_artifact(decision)
    if (
        decision["version"] != DECISION_VERSION
        or decision["status"] != "admitted"
        or decision["evidence_kind"] != "local_archive"
    ):
        raise ValueError("calibration requires an admitted archived decision")
    verify_source_files(decision["sources"])
    reconciliation = reconcile_final_capture(capture)
    if reconciliation["status"] == "mismatch":
        raise ValueError("final capture must reconcile before calibration")
    identity = decision["identity"]
    if (
        identity["contest_id"] != capture["contest"]["id"]
        or identity["event_id"] != capture["slate_id"]
    ):
        raise ValueError("forecast and final event identities differ")
    if not (
        aware_timestamp(identity["forecast_published_at"])
        <= aware_timestamp(identity["decision_at"])
        <= aware_timestamp(identity["lock_at"])
        <= aware_timestamp(capture["capture_started_at"])
    ):
        raise ValueError("forecast/decision/capture chronology does not verify")
    paths = [
        Path(row["path"])
        for row in decision["sources"]
        if Path(row["path"]).name == "pre-tournament.json"
    ]
    if len(paths) != 1:
        raise ValueError("one byte-bound forecast source is required")
    forecast = json.loads(paths[0].read_text())["baseline"]
    if not forecast or len({str(row["dg_id"]) for row in forecast}) != len(forecast):
        raise ValueError("duplicate forecast golfer identities")
    unit = identity["probability_unit"]
    if unit != "fraction" or identity["provider_odds_format"] != "percent":
        raise ValueError("DataGolf percent-format payloads must have numeric fraction units")
    by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    forecast_names: dict[str, int] = defaultdict(int)
    for row in capture["players"]:
        by_name[name_key(row["name"])].append(row)
    for row in forecast:
        forecast_names[_forecast_name_key(row["player_name"])] += 1
    pairs, exclusions, matches = [], [], []
    matched_ids = set()
    for row in forecast:
        probability = float(row["make_cut"])
        if not math.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError("forecast probability is outside its declared unit range")
        key = _forecast_name_key(row["player_name"])
        targets = by_name[key]
        reason = ""
        if len(targets) != 1 or forecast_names[key] != 1:
            reason = "missing_or_ambiguous_name_identity"
        else:
            player = targets[0]
            matched_ids.add(player["player_id"])
            outcome, reason = classify_cut_outcome(
                player, expected_rounds=len(capture["contest"]["slates"][0]["round_numbers"])
            )
            if outcome is not None:
                pairs.append(BinaryForecastObservation(str(row["dg_id"]), probability, outcome))
                matches.append(
                    {
                        "datagolf_id": str(row["dg_id"]),
                        "splash_player_id": player["player_id"],
                        "probability": probability,
                        "outcome": outcome,
                        "label_source": reason,
                    }
                )
                continue
        exclusions.append({"datagolf_id": str(row["dg_id"]), "reason": reason})
    fraction = len(pairs) / len(forecast) if forecast else 0
    # Validate/compute descriptive pairs even when coverage fails, but never
    # present their score as an eligible aggregate in that case.
    metrics = binary_calibration(tuple(pairs), config) if pairs else None
    eligible = metrics is not None and fraction >= config.minimum_classified_fraction
    return seal_artifact(
        {
            "artifact_type": "splash_datagolf_cut_calibration",
            "version": CALIBRATION_VERSION,
            "evidence_kind": "observed_development_diagnostic"
            if capture["evidence_kind"] == "observed_public_snapshot"
            else "synthetic_contract",
            "status": "classified_subset_scored" if eligible else "insufficient_label_coverage",
            "forecast_kind": "datagolf_baseline_make_cut",
            "event_id": identity["event_id"],
            "week_start": identity["week_start"],
            "decision_hash": decision["artifact_hash"],
            "capture_hash": capture["artifact_hash"],
            "config": {
                "bin_edges": config.bin_edges,
                "minimum_classified_fraction": config.minimum_classified_fraction,
                "reference_probability": config.reference_probability,
            },
            "forecast_count": len(forecast),
            "final_golfer_count": len(capture["players"]),
            "classified_fraction": fraction,
            "matched_count": len(matched_ids),
            "unmatched_final_ids": [
                row["player_id"]
                for row in capture["players"]
                if row["player_id"] not in matched_ids
            ],
            "exclusions": exclusions,
            "classified_records": matches,
            "metrics": metrics if eligible else None,
            "parameters_fitted": False,
            "historical_profitability_evidence": False,
            "limitations": [
                "conditional on classified golfers; WD/DQ and ambiguous identities are excluded, not random missingness",
                "explicit DataGolf Last, First reordering plus orthographic normalization; unique matches required on both sides",
                "cross-sectional descriptive scores, not independent weeks or a strategy profit estimate",
                "development-inspected outcomes; no calibration adjustment fitted or promoted",
            ],
        }
    )
