"""Freeze payout-aware research policies before drawing independent evaluation outcomes."""

import argparse
import hashlib
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

from src.config import get_settings
from src.fantasy.splash.decision_evidence import seal_artifact
from src.fantasy.splash.joint_model import JointGolferAnchor, JointScoreConfig, simulate_joint_prior
from src.fantasy.splash.lineup_simulator import lineup_from_players
from src.fantasy.splash.models import SplashLineup, SplashPayout
from src.fantasy.splash.opponent_stress import (
    OpponentStressScenario,
    evaluate_opponent_stress,
    freeze_opponent_stress,
)
from src.fantasy.splash.research_selector import (
    ResearchContest,
    ResearchSelectionConfig,
    evaluate_research_selection,
    freeze_research_selection,
)
from src.storage.hashing import stable_hash


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output_root.exists():
            raise ValueError("research runs are immutable; choose a new output root")
        fixture = json.loads(args.fixture.read_text())
        if fixture["evidence_kind"] not in {"synthetic", "conditional_simulation"}:
            raise ValueError("this research command does not admit historical profitability claims")
        settings = get_settings().splash
        controls = dict(settings.research_selection)
        selection_seed = controls.pop("selection_seed")
        evaluation_seed = controls.pop("evaluation_seed")
        config = ResearchSelectionConfig(**controls)
        joint_config = replace(
            JointScoreConfig(**settings.research_joint, **fixture["scoring_rules"]),
            seed=selection_seed,
        )
        anchors = tuple(JointGolferAnchor(**row) for row in fixture["anchors"])

        def draws(cfg: JointScoreConfig) -> dict[str, Any]:
            return simulate_joint_prior(
                anchors,
                expected_field_ids=tuple(fixture["expected_field_ids"]),
                config=cfg,
                event_id=fixture["event_id"],
                snapshot_hash=stable_hash(fixture),
                forecast_available_at=fixture["forecast_available_at"],
                decision_at=fixture["decision_at"],
                lock_at=fixture["lock_at"],
            )

        def lineups(rows: list[dict[str, Any]]) -> tuple[SplashLineup, ...]:
            return tuple(
                lineup_from_players(
                    lineup_id=row["lineup_id"],
                    player_ids=tuple(row["player_ids"]),
                    entry_fee_cents=fixture["contest"]["entry_fee_cents"],
                )
                for row in rows
            )

        raw = fixture["contest"]
        contest = ResearchContest(
            contest_id=raw["contest_id"],
            event_id=fixture["event_id"],
            public_field=lineups(raw["public_field"]),
            payout_ladder=tuple(
                SplashPayout(
                    str(i),
                    row["start_rank"],
                    row["end_rank"],
                    row["amount_cents"],
                    i,
                    stable_hash(row),
                )
                for i, row in enumerate(raw["payout_ladder"])
            ),
            player_tiers=raw["player_tiers"],
            tier_requirements={int(k): v for k, v in raw["tier_requirements"].items()},
            drop_worst_count=raw["drop_worst_count"],
            max_entries_per_user=raw["max_entries_per_user"],
        )
        selection = draws(joint_config)
        plan = freeze_research_selection(
            selection,
            contest=contest,
            candidates=lineups(fixture["candidates"]),
            config=config,
            evaluation_seed=evaluation_seed,
        )
        stress_settings = settings.research_opponents
        stress_freeze = freeze_opponent_stress(
            plan,
            rank_by_player=fixture["opponent_rank_priors"],
            scenarios=tuple(OpponentStressScenario(**row) for row in stress_settings["scenarios"]),
            max_scenarios=stress_settings["max_scenarios"],
            max_field_size=stress_settings["max_field_size"],
        )
        args.output_root.mkdir(parents=True)

        def write(name: str, data: dict[str, Any]) -> None:
            with (args.output_root / name).open("x") as stream:
                json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
                stream.write("\n")

        write("selection-draws.json", selection)
        write("frozen-selection.json", plan)
        write("opponent-stress-freeze.json", stress_freeze)
        root = Path(__file__).resolve().parents[1]
        code = [
            Path(__file__),
            *sorted((root / "src/fantasy/splash").glob("*.py")),
            root / "src/storage/hashing.py",
            root / "src/config.py",
        ]
        write(
            "run-freeze.json",
            seal_artifact(
                {
                    "fixture_hash": stable_hash(fixture),
                    "source_evidence_kind": fixture["evidence_kind"],
                    "python_version": sys.version.split()[0],
                    "plan_hash": plan["artifact_hash"],
                    "opponent_freeze_hash": stress_freeze["artifact_hash"],
                    "selection_hash": selection["artifact_hash"],
                    "code": [
                        {
                            "path": str(p.relative_to(root)),
                            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                        }
                        for p in code
                    ],
                }
            ),
        )
        # The plan and code receipt exist on disk before evaluation is generated.
        evaluation = draws(replace(joint_config, seed=evaluation_seed))
        report = evaluate_research_selection(plan, evaluation)
        write("evaluation-draws.json", evaluation)
        write("evaluation.json", report)
        write(
            "opponent-stress-evaluation.json", evaluate_opponent_stress(stress_freeze, evaluation)
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(
        f"Frozen {plan['portfolio_count_searched']} candidate portfolios; independent conditional evaluation completed"
    )
    for name, result in report["policies"].items():
        print(
            f"{name}: target probability {result['target_probability']:.4f}; expected net {result['expected_profit_cents']:.2f} cents"
        )
    print(f"Artifacts: {args.output_root}")


if __name__ == "__main__":
    main()
