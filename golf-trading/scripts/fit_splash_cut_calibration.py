"""Freeze an earlier-event research cut fit before opening target outcomes."""

import argparse
import hashlib
import json
from pathlib import Path

from src.config import get_settings
from src.fantasy.splash.calibration import CutCalibrationConfig
from src.fantasy.splash.campaign import verify_source_files
from src.fantasy.splash.decision_evidence import DECISION_VERSION, seal_artifact, verify_artifact
from src.fantasy.splash.earlier_calibration import (
    CutCalibrationTarget,
    EarlierCalibrationConfig,
    earlier_event_from_evidence,
    evaluate_cut_offset,
    fit_earlier_cut_offset,
)


def write_new(path: Path, data: dict) -> None:
    with path.open("x") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--target-contest", required=True)
    parser.add_argument("--training-captures", type=Path, nargs="+", required=True)
    parser.add_argument("--evaluation-capture", type=Path, required=True)
    parser.add_argument("--mode", choices=["as_of", "retrospective_development"], required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output_root.exists():
            raise ValueError("fit records are immutable; choose a new output directory")
        universe = json.loads(args.decisions.read_text())
        verify_artifact(universe)
        decisions = {
            row["identity"]["contest_id"]: row
            for row in universe["decisions"]
            if row["status"] == "admitted"
        }
        target = decisions[args.target_contest]
        verify_artifact(target)
        if target["version"] != DECISION_VERSION:
            raise ValueError("current decision evidence required")
        verify_source_files(target["sources"])
        settings = get_settings()
        scoring = CutCalibrationConfig(**settings.splash.research_calibration)
        spec = dict(settings.splash.research_cut_fit)
        spec["offset_grid"] = tuple(spec["offset_grid"])
        config = EarlierCalibrationConfig(**spec)
        events = []
        for path in args.training_captures:
            capture = json.loads(path.read_text())
            events.append(
                earlier_event_from_evidence(decisions[capture["contest"]["id"]], capture, scoring)
            )
        identity = target["identity"]
        fit = fit_earlier_cut_offset(
            tuple(events),
            target=CutCalibrationTarget(
                identity["event_id"],
                identity["week_start"],
                identity["decision_at"],
                target["artifact_hash"],
            ),
            config=config,
            mode=args.mode,
        )
        root = Path(__file__).resolve().parents[1]
        code = [
            Path(__file__),
            *sorted((root / "src/fantasy/splash").glob("*.py")),
            root / "src/storage/hashing.py",
            root / "src/config.py",
            root / "config/settings.yaml",
        ]
        receipt = seal_artifact(
            {
                "artifact_type": "splash_earlier_cut_freeze",
                "fit_hash": fit["artifact_hash"],
                "target_decision_hash": target["artifact_hash"],
                "scoring_config": settings.splash.research_calibration,
                "mode": args.mode,
                "evaluation_capture_path": str(args.evaluation_capture.resolve()),
                "evaluation_outcomes_read": False,
                "files": [
                    {"path": str(p.resolve()), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                    for p in [args.decisions, *args.training_captures, *code]
                ],
                "historical_profitability_evidence": False,
            }
        )
        # Persist the fit and scoring protocol before reading target outcomes.
        # Failed evaluation deliberately leaves this freeze intact.
        args.output_root.mkdir(parents=True)
        write_new(args.output_root / "fit.json", fit)
        write_new(args.output_root / "freeze.json", receipt)
        capture = json.loads(args.evaluation_capture.read_text())
        evaluation = evaluate_cut_offset(fit, target, capture, scoring)
        evaluation = seal_artifact(
            {
                **{
                    k: v for k, v in evaluation.items() if k not in {"inputs_hash", "artifact_hash"}
                },
                "freeze_hash": receipt["artifact_hash"],
            }
        )
        write_new(args.output_root / "evaluation.json", evaluation)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(
        f"{args.mode}: {fit['training_week_count']} earlier weeks; offset {fit['posterior_mean_offset']:.6f}"
    )
    print(
        f"Brier vendor {evaluation['baseline']['metrics']['brier_score']:.6f}; adjusted {evaluation['adjusted_metrics']['brier_score']:.6f}"
    )
    print(f"Artifacts: {args.output_root}")


if __name__ == "__main__":
    main()
