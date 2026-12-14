"""Run the offline nested prior-predictive research contract on an explicit field."""

import argparse
import json
from pathlib import Path

from src.config import get_settings
from src.fantasy.splash.joint_model import JointGolferAnchor, JointScoreConfig, simulate_joint_prior
from src.storage.hashing import stable_hash


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError("research records are immutable; choose a new output path")
        fixture = json.loads(args.fixture.read_text())
        config = JointScoreConfig(
            **get_settings().splash.research_joint, **fixture["scoring_rules"]
        )
        report = simulate_joint_prior(
            tuple(JointGolferAnchor(**row) for row in fixture["anchors"]),
            expected_field_ids=tuple(fixture["expected_field_ids"]),
            config=config,
            event_id=fixture["event_id"],
            snapshot_hash=stable_hash(fixture),
            forecast_available_at=fixture["forecast_available_at"],
            decision_at=fixture["decision_at"],
            lock_at=fixture["lock_at"],
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x") as stream:
            json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(
        f"{report['predictive_state']}: {config.outer_draws} parameter worlds, {config.inner_draws} tournaments each"
    )
    print(f"Artifact: {args.output}")


if __name__ == "__main__":
    main()
