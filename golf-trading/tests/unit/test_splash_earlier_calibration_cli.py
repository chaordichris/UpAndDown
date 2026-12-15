"""Synthetic chronology exercises real admission/scoring and freeze-before-read order."""

import hashlib
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from scripts import fit_splash_cut_calibration as cli
from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.decision_evidence import DECISION_VERSION, seal_artifact, verify_artifact


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return path


def fixture(root, name, week, start, end):
    capture = json.loads(
        (
            Path(__file__).parents[1] / "fixtures/splash/tourchamp-55-final.normalized.json"
        ).read_text()
    )
    capture["version"] = "splash-final-capture-v3"
    capture["evidence_kind"] = "synthetic_contract"
    capture["contest"].update(id=name, start_date=start, end_date=end)
    capture["contest"]["slates"][0].update(id=name, start_date=start, end_date=end)
    capture["slate_id"] = name
    for player in capture["players"]:
        player["competing_status"] = None if player["rounds"] else "WD"
    capture = seal_artifact(
        {k: v for k, v in capture.items() if k not in {"artifact_hash", "inputs_hash"}}
    )
    forecast = write(
        root / name / "pre-tournament.json",
        {
            "baseline": [
                {"dg_id": i, "player_name": p["name"], "make_cut": 0.8}
                for i, p in enumerate(capture["players"])
            ]
        },
    )
    lock = aware_timestamp(start)
    decision = seal_artifact(
        {
            "version": DECISION_VERSION,
            "status": "admitted",
            "evidence_kind": "local_archive",
            "identity": {
                "contest_id": name,
                "event_id": name,
                "forecast_published_at": (lock - timedelta(days=1)).isoformat(),
                "decision_at": (lock - timedelta(hours=1)).isoformat(),
                "lock_at": start,
                "week_start": week,
                "probability_unit": "fraction",
                "provider_odds_format": "percent",
            },
            "sources": [
                {"path": str(forecast), "sha256": hashlib.sha256(forecast.read_bytes()).hexdigest()}
            ],
        }
    )
    return decision, write(root / f"{name}-capture.json", capture)


def run_args(tmp_path, monkeypatch, *, mode, evaluation_valid=True):
    earlier, earlier_path = fixture(
        tmp_path, "earlier", "2026-07-13", "2026-07-16T05:00:00Z", "2026-07-19T20:00:00Z"
    )
    target, target_path = fixture(
        tmp_path, "target", "2026-08-03", "2026-08-06T05:00:00Z", "2026-08-09T20:00:00Z"
    )
    universe = write(tmp_path / "universe.json", seal_artifact({"decisions": [earlier, target]}))
    output = tmp_path / "output"
    if not evaluation_valid:
        target_path.unlink()
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "fit",
            "--decisions",
            str(universe),
            "--target-contest",
            "target",
            "--training-captures",
            str(earlier_path),
            "--evaluation-capture",
            str(target_path),
            "--mode",
            mode,
            "--output-root",
            str(output),
        ],
    )
    return output


def test_real_synthetic_fit_freeze_and_evaluation(tmp_path, monkeypatch):
    output = run_args(tmp_path, monkeypatch, mode="retrospective_development")
    cli.main()
    fit, freeze, evaluation = [
        json.loads((output / name).read_text())
        for name in ("fit.json", "freeze.json", "evaluation.json")
    ]
    for artifact in (fit, freeze, evaluation):
        verify_artifact(artifact)
    assert fit["evidence_kind"] == "synthetic_contract"
    assert fit["late_captured_training_events"] == ["earlier"]
    assert freeze["evaluation_outcomes_read"] is False
    assert freeze["fit_hash"] == evaluation["fit_hash"] == fit["artifact_hash"]
    assert evaluation["freeze_hash"] == freeze["artifact_hash"]
    assert evaluation["parameters_refitted"] is False
    assert evaluation["baseline"]["metrics"]["count"] == 29
    with pytest.raises(SystemExit):
        cli.main()  # No overwriting an inspected fit.


def test_failed_evaluation_preserves_preceding_freeze(tmp_path, monkeypatch):
    output = run_args(
        tmp_path, monkeypatch, mode="retrospective_development", evaluation_valid=False
    )
    with pytest.raises(SystemExit):
        cli.main()
    assert (output / "fit.json").exists()
    assert (output / "freeze.json").exists()
    assert not (output / "evaluation.json").exists()


def test_asof_vintage_failure_creates_no_fit(tmp_path, monkeypatch):
    output = run_args(tmp_path, monkeypatch, mode="as_of")
    with pytest.raises(SystemExit):
        cli.main()
    assert not output.exists()
