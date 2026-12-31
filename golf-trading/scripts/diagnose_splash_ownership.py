"""Compare frozen field-style assumptions with inspected submitted rosters."""

import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path

from src.config import get_settings
from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact
from src.fantasy.splash.history import reconcile_final_capture
from src.fantasy.splash.ownership_fields import (
    OwnershipFieldConfig,
    duplication_counts,
    generate_ownership_field,
)
from src.fantasy.splash.ownership_identity import submitted_ownership


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fit", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        fit = json.loads(args.fit.read_text())
        verify_artifact(fit)
        capture = json.loads(args.capture.read_text())
        if (
            reconcile_final_capture(capture)["status"] == "mismatch"
            or capture["contest"]["id"] != fit["target"]["identity"]["contest_id"]
        ):
            raise ValueError("matched reconciled final capture required")
        tiers = {r["tier_id"] for r in fit["target"]["players"]}
        actual = submitted_ownership(capture, tiers)
        spec = get_settings().splash.research_economics["ownership_study"]
        count = get_settings().splash.research_ownership["predictive_fields"]
        rows = []
        for scenario in spec["ownership_fields"]:
            cfg = OwnershipFieldConfig(
                len(actual.lineups), scenario["seed"], scenario["shared_quantile_share"]
            )
            samples = [
                generate_ownership_field(
                    fit, replace(cfg, seed=cfg.seed + i), fixed_sg_rank=scenario["fixed_sg_rank"]
                )["duplication"]
                for i in range(count)
            ]
            rows.append(
                {
                    "scenario": scenario,
                    "samples": samples,
                    "quantiles": {
                        metric: {
                            name: sorted(r[metric] for r in samples)[int(p * (count - 1))]
                            for name, p in [("p10", 0.1), ("median", 0.5), ("p90", 0.9)]
                        }
                        for metric in ("max_group", "duplicate_pairs", "unique_lineups")
                    },
                }
            )
        report = seal_artifact(
            {
                "artifact_type": "splash_joint_ownership_diagnostic",
                "fit_hash": fit["artifact_hash"],
                "capture_hash": capture["artifact_hash"],
                "observed": duplication_counts([list(r) for r in actual.lineups]),
                "submitted_entries": len(actual.lineups),
                "empty_entries": actual.empty_count,
                "scenarios": rows,
                "predictive_fields": count,
                "evidence_kind": "inspected_development_sensitivity",
                "parameters_refitted": False,
                "dependence_calibrated": False,
                "historical_profitability_evidence": False,
                "files": [
                    {"path": str(p.resolve()), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                    for p in (
                        Path(__file__),
                        args.fit,
                        args.capture,
                        Path(__file__).resolve().parents[1] / "config/settings.yaml",
                        Path(__file__).resolve().parents[1]
                        / "src/fantasy/splash/ownership_fields.py",
                        Path(__file__).resolve().parents[1]
                        / "src/fantasy/splash/ownership_forecast.py",
                    )
                ],
            }
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x") as stream:
            json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.error(str(error))
    print("Observed:", report["observed"])
    for row in rows:
        print(row["scenario"]["name"], row["quantiles"])


if __name__ == "__main__":
    main()
