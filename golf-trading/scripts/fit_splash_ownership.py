"""Reconcile research identities, freeze earlier-event ownership, then score target."""

import argparse
import hashlib
import json
from pathlib import Path

from src.config import get_settings
from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact
from src.fantasy.splash.ownership_forecast import (
    OwnershipFitConfig,
    evaluate_ownership,
    fit_ownership,
)
from src.fantasy.splash.ownership_identity import (
    ResearchIdentityAlias,
    observe_ownership,
    reconcile_research_identities,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--training-capture", type=Path, required=True)
    parser.add_argument("--target-contest", required=True)
    parser.add_argument("--target-capture", type=Path)
    parser.add_argument(
        "--fit-only",
        action="store_true",
        help="Freeze a future target without opening its outcomes",
    )
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        if not args.fit_only and args.target_capture is None:
            raise ValueError("--target-capture is required unless --fit-only")
        if args.fit_only and args.target_capture is not None:
            raise ValueError("--fit-only does not accept target outcomes")
        if args.output_root.exists():
            raise ValueError("ownership runs are immutable; choose a new directory")
        universe = json.loads(args.decisions.read_text())
        verify_artifact(universe)
        decisions = {
            r["identity"]["contest_id"]: r
            for r in universe["decisions"]
            if r["status"] == "admitted"
        }
        spec = get_settings().splash.research_ownership
        aliases = tuple(ResearchIdentityAlias(**r) for r in spec["aliases"])
        training_capture = json.loads(args.training_capture.read_text())
        train_ids = reconcile_research_identities(
            decisions[training_capture["contest"]["id"]], aliases
        )
        target_ids = reconcile_research_identities(decisions[args.target_contest], aliases)
        training = observe_ownership(
            train_ids, training_capture, minimum_coverage=spec["minimum_coverage"]
        )
        fit = fit_ownership(
            (training,),
            target_ids,
            OwnershipFitConfig(
                tuple(spec["alpha_grid"]),
                spec["prior_alpha_mean"],
                spec["prior_alpha_sd"],
                spec["week_likelihood_weight"],
            ),
        )
        root = Path(__file__).resolve().parents[1]
        files = [
            args.decisions,
            args.training_capture,
            Path(__file__),
            *sorted((root / "src/fantasy/splash").glob("*.py")),
            root / "src/config.py",
            root / "src/storage/hashing.py",
            root / "config/settings.yaml",
        ]
        receipt = seal_artifact(
            {
                "artifact_type": "splash_ownership_freeze",
                "fit_hash": fit["artifact_hash"],
                "evaluation_settings": {
                    "minimum_coverage": spec["minimum_coverage"],
                    "predictive_fields": spec["predictive_fields"],
                    "seed": spec["seed"],
                },
                "target_capture_path": str(args.target_capture.resolve())
                if args.target_capture
                else None,
                "target_ownership_read": False,
                "files": [
                    {"path": str(p.resolve()), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                    for p in files
                ],
                "historical_profitability_evidence": False,
            }
        )
        args.output_root.mkdir(parents=True)

        def write(name, data):
            with (args.output_root / name).open("x") as stream:
                json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
                stream.write("\n")

        for name, data in [
            ("training-identities.json", train_ids),
            ("target-identities.json", target_ids),
            ("training-observations.json", training),
            ("fit.json", fit),
            ("freeze.json", receipt),
        ]:
            write(name, data)
        if args.fit_only:
            print(f"Frozen ownership fit without target outcomes: {args.output_root}")
            return
        # Evaluation labels are first opened after the fit/protocol exist on disk.
        target = observe_ownership(
            target_ids,
            json.loads(args.target_capture.read_text()),
            minimum_coverage=spec["minimum_coverage"],
        )
        write("target-observations.json", target)
        result = evaluate_ownership(
            fit, target, predictive_fields=spec["predictive_fields"], seed=spec["seed"]
        )
        result = seal_artifact(
            {
                **{k: v for k, v in result.items() if k not in {"inputs_hash", "artifact_hash"}},
                "freeze_hash": receipt["artifact_hash"],
            }
        )
        write("evaluation.json", result)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
    for name, obs in [("training", training), ("target", target)]:
        print(
            name,
            "mapped",
            len(obs["players"]),
            "submitted",
            obs["submitted_entries"],
            "empty",
            obs["empty_entries"],
            "max duplicates",
            obs["max_submitted_lineup_duplicates"],
        )
    print(
        "Target log-loss delta versus SG rank-1:", round(result["log_loss_delta_vs_sg_rank_1"], 6)
    )
    print(
        "Target duplicates:",
        result["duplicate_check"]["observed_max_submitted_duplicates"],
        "predictive p10/p90:",
        result["duplicate_check"]["p10"],
        result["duplicate_check"]["p90"],
    )
    print(f"Artifacts: {args.output_root}")


if __name__ == "__main__":
    main()
