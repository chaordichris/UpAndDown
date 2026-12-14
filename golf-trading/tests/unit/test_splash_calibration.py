import hashlib
import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.calibration import (
    BinaryForecastObservation,
    CutCalibrationConfig,
    audit_cut_calibration,
    binary_calibration,
    classify_cut_outcome,
)
from src.fantasy.splash.decision_evidence import DECISION_VERSION, seal_artifact


def cfg(**overrides):
    return replace(CutCalibrationConfig((0, 0.2, 0.4, 0.6, 0.8, 1), 0.9, 0.5), **overrides)


def rehash(data):
    return seal_artifact(
        {k: v for k, v in data.items() if k not in {"inputs_hash", "artifact_hash"}}
    )


def case(tmp_path):
    capture = json.loads(
        (
            Path(__file__).parents[1] / "fixtures/splash/tourchamp-55-final.normalized.json"
        ).read_text()
    )
    capture["version"] = "splash-final-capture-v3"
    capture["evidence_kind"] = "synthetic_contract"
    for p in capture["players"]:
        p["competing_status"] = None
    next(p for p in capture["players"] if p["name"] == "J.J. Spaun")["competing_status"] = "WD"
    path = tmp_path / "pre-tournament.json"
    path.write_text(
        json.dumps(
            {
                "baseline": [
                    {"dg_id": str(i), "player_name": p["name"], "make_cut": 0.8}
                    for i, p in enumerate(capture["players"])
                ]
            }
        )
    )
    lock = aware_timestamp(capture["contest"]["start_date"])
    decision = seal_artifact(
        {
            "version": DECISION_VERSION,
            "status": "admitted",
            "evidence_kind": "local_archive",
            "identity": {
                "contest_id": capture["contest"]["id"],
                "event_id": capture["slate_id"],
                "forecast_published_at": (lock - timedelta(days=1)).isoformat(),
                "decision_at": (lock - timedelta(hours=1)).isoformat(),
                "lock_at": lock.isoformat(),
                "week_start": "2026-08-24",
                "probability_unit": "fraction",
                "provider_odds_format": "percent",
            },
            "sources": [
                {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            ],
        }
    )
    return decision, rehash(capture)


def test_binary_proper_score_and_closed_upper_bin_boundary():
    perfect = (BinaryForecastObservation("a", 0, False), BinaryForecastObservation("b", 1, True))
    assert binary_calibration(perfect, cfg())["brier_score"] == 0
    wrong = tuple(replace(p, probability=1 - p.probability) for p in perfect)
    assert binary_calibration(wrong, cfg())["brier_score"] == 1
    r = binary_calibration((*perfect, BinaryForecastObservation("c", 0.2, True)), cfg())
    assert sum(x["count"] for x in r["reliability_bins"]) == 3
    assert r["reliability_bins"][0]["count"] == 1
    assert r["reliability_bins"][1]["count"] == 1
    assert r["reliability_bins"][-1]["count"] == 1
    assert r["reference_brier_score"] == 0.25


@pytest.mark.parametrize(
    "status,complete,outcome",
    [
        ("CUT", False, False),
        (None, True, True),
        ("WD", True, None),
        ("DQ", False, None),
        (None, False, None),
        ("UNKNOWN", True, None),
    ],
)
def test_cut_labels_do_not_invent_outcomes_from_missing_rounds(status, complete, outcome):
    rounds = [{"thru": 18}] * 4 if complete else None
    assert (
        classify_cut_outcome({"rounds": rounds, "competing_status": status}, expected_rounds=4)[0]
        is outcome
    )


def test_contradictory_cut_label_rejected():
    with pytest.raises(ValueError, match="contradicts"):
        classify_cut_outcome(
            {"rounds": [{"thru": 18}] * 4, "competing_status": "CUT"}, expected_rounds=4
        )


def test_partial_schedule_cannot_prove_a_made_cut():
    assert (
        classify_cut_outcome(
            {"rounds": [{"thru": 18}] * 2, "competing_status": None}, expected_rounds=4
        )[0]
        is None
    )


def test_archived_case_hashes_coverage_and_no_fit(tmp_path):
    decision, capture = case(tmp_path)
    r = audit_cut_calibration(decision, capture, cfg())
    assert r["status"] == "classified_subset_scored"
    assert r["metrics"]["count"] == 29
    assert r["metrics"]["brier_score"] == pytest.approx(0.04)
    assert r["evidence_kind"] == "synthetic_contract"
    assert r["parameters_fitted"] is False
    assert r["historical_profitability_evidence"] is False
    blocked = audit_cut_calibration(decision, capture, cfg(minimum_classified_fraction=1))
    assert blocked["metrics"] is None
    assert blocked["status"] == "insufficient_label_coverage"
    assert len(blocked["classified_records"]) == 29


@pytest.mark.parametrize(
    "problem",
    [
        "source_bytes",
        "identity",
        "late_decision",
        "mismatched_settlement",
        "ambiguous_name",
        "fraction_below_one_percent",
        "comma_order",
    ],
)
def test_calibration_source_and_identity_contracts(tmp_path, problem):
    decision, capture = case(tmp_path)
    path = Path(decision["sources"][0]["path"])
    if problem == "source_bytes":
        path.write_text(path.read_text() + "\n")
    elif problem == "identity":
        decision["identity"]["event_id"] = "other"
    elif problem == "late_decision":
        decision["identity"]["decision_at"] = "2030-01-01T00:00:00Z"
    elif problem == "mismatched_settlement":
        capture["entries"][0]["observed_payout_cents"] += 1
    else:
        forecast = json.loads(path.read_text())
        if problem == "ambiguous_name":
            forecast["baseline"][1]["player_name"] = forecast["baseline"][0]["player_name"]
        elif problem == "comma_order":
            first, last = forecast["baseline"][0]["player_name"].rsplit(" ", 1)
            forecast["baseline"][0]["player_name"] = f"{last}, {first}"
        else:
            forecast["baseline"][0]["make_cut"] = 0.005
        path.write_text(json.dumps(forecast))
        decision["sources"][0]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    if problem in {"ambiguous_name", "fraction_below_one_percent", "comma_order"}:
        r = audit_cut_calibration(rehash(decision), rehash(capture), cfg())
        if problem == "ambiguous_name":
            assert (
                sum(
                    row["reason"] == "missing_or_ambiguous_name_identity" for row in r["exclusions"]
                )
                == 2
            )
        elif problem == "comma_order":
            assert r["metrics"]["count"] == 29
        else:
            assert r["classified_records"][0]["probability"] == 0.005
    else:
        with pytest.raises(ValueError):
            audit_cut_calibration(rehash(decision), rehash(capture), cfg())


@pytest.mark.parametrize("problem", ["bins", "probability", "duplicate", "nonbinary"])
def test_invalid_calibration_math_rejected(problem):
    config = cfg()
    pairs = (BinaryForecastObservation("a", 0.5, True),)
    if problem == "bins":
        config = cfg(bin_edges=(0, 0.5, 0.5, 1))
    elif problem == "probability":
        pairs = (BinaryForecastObservation("a", 1.1, True),)
    elif problem == "duplicate":
        pairs = pairs + pairs
    else:
        pairs = (BinaryForecastObservation("a", 0.5, 1),)
    with pytest.raises(ValueError):
        binary_calibration(pairs, config)
