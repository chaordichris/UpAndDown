"""Audit archived DataGolf cut probabilities against reconciled, classified final outcomes."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from src.config import get_settings
from src.fantasy.splash.calibration import CutCalibrationConfig, audit_cut_calibration
from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--captures", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("calibration records are immutable; choose a new output")
        universe = json.loads(args.decisions.read_text())
        verify_artifact(universe)
        decisions = {
            row["identity"]["contest_id"]: row
            for row in universe["decisions"]
            if row["status"] == "admitted"
        }
        config = CutCalibrationConfig(**get_settings().splash.research_calibration)
        reports = []
        seen = set()
        for path in args.captures:
            capture = json.loads(path.read_text())
            if capture["slate_id"] in seen:
                raise ValueError("duplicate tournament slate in calibration cases")
            seen.add(capture["slate_id"])
            reports.append(
                audit_cut_calibration(decisions[capture["contest"]["id"]], capture, config)
            )
        root = Path(__file__).resolve().parents[1]
        code = [
            Path(__file__),
            *sorted((root / "src/fantasy/splash").glob("*.py")),
            root / "src/storage/hashing.py",
            root / "src/config.py",
        ]
        report = seal_artifact(
            {
                "artifact_type": "splash_cut_calibration_campaign",
                "evidence_kind": "development_diagnostics",
                "cases": reports,
                "event_count": len(seen),
                "tournament_week_count": len({row["week_start"] for row in reports}),
                "parameters_fitted": False,
                "historical_profitability_evidence": False,
                "python_version": sys.version.split()[0],
                "files": [
                    {"path": str(p.resolve()), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                    for p in [args.decisions, *args.captures, *code]
                ],
            }
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x") as stream:
            json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
    for row in reports:
        print(
            row["event_id"],
            row["status"],
            f"classified {len(row['classified_records'])}/{row['forecast_count']}",
            row["metrics"] and f"Brier {row['metrics']['brier_score']:.6f}",
        )
    print(f"Artifact: {args.output}")
    if any(row["metrics"] is None for row in reports):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
