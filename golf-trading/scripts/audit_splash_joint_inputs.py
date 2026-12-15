"""Report archived joint-field readiness; missing course/cut evidence stays blocked."""

import argparse
import json
from pathlib import Path

from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact
from src.fantasy.splash.joint_readiness import audit_joint_readiness


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("readiness reports are immutable; choose a new output")
        universe = json.loads(args.decisions.read_text())
        verify_artifact(universe)
        cases = [
            audit_joint_readiness(row)
            for row in universe["decisions"]
            if row["status"] == "admitted"
        ]
        report = seal_artifact(
            {
                "artifact_type": "splash_joint_readiness_campaign",
                "version": "splash-joint-readiness-v1",
                "universe_hash": universe["artifact_hash"],
                "cases": cases,
                "ready_count": sum(row["ready_for_joint_replay"] for row in cases),
                "historical_profitability_evidence": False,
            }
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x") as stream:
            json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    for row in cases:
        print(
            row["identity"]["contest_id"],
            "blocked:",
            ", ".join(key for key, value in row["gates"].items() if not value),
        )
    print(f"Artifact: {args.output}")
    if not cases or report["ready_count"] != len(cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
