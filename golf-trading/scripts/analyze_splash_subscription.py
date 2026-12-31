"""Freeze DataGolf-derived portfolios and stress conditional subscription recovery."""

import argparse
import hashlib
import json
from dataclasses import asdict, replace
from pathlib import Path

from src.config import get_settings
from src.fantasy.splash.conditional_archive import (
    ConditionalArchiveConfig,
    conditional_archive_fixture,
)
from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact
from src.fantasy.splash.joint_model import (
    JointGolferAnchor,
    JointModelStress,
    JointScoreConfig,
    apply_joint_stress,
    simulate_joint_prior,
)
from src.fantasy.splash.lineup_simulator import lineup_from_players
from src.fantasy.splash.models import (
    SplashLineup,
    SplashOpponentLineupAssumptions,
    SplashPayout,
    SplashPlayer,
)
from src.fantasy.splash.opponent_lineups import generate_opponent_lineup_pool
from src.fantasy.splash.opponent_stress import OpponentStressScenario, freeze_opponent_stress
from src.fantasy.splash.ownership_fields import OwnershipFieldConfig, generate_ownership_field
from src.fantasy.splash.research_selector import (
    ResearchContest,
    ResearchSelectionConfig,
    evaluate_research_selection,
    freeze_research_selection,
)
from src.fantasy.splash.subscription_economics import (
    SubscriptionSeasonConfig,
    project_subscription_season,
)
from src.storage.hashing import stable_hash


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--contest-id", required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--ownership-fit", type=Path, help="Frozen research fit and repaired pool")
    parser.add_argument(
        "--objective", choices=["cash_target", "subscription_target"], default="cash_target"
    )
    args = parser.parse_args()
    try:
        if args.output_root.exists():
            raise ValueError("research runs are immutable; choose a new directory")
        universe = json.loads(args.decisions.read_text())
        verify_artifact(universe)
        decision = next(
            row
            for row in universe["decisions"]
            if row["status"] == "admitted" and row["identity"]["contest_id"] == args.contest_id
        )
        settings = get_settings().splash
        spec = {
            **settings.research_economics,
            **settings.research_economics["objectives"][args.objective],
            "objective": args.objective,
        }
        fit = json.loads(args.ownership_fit.read_text()) if args.ownership_fit else None
        if fit is not None:
            verify_artifact(fit)
            spec = {**spec, **spec["ownership_study"]}
        golf = [
            (row["name"], JointModelStress(**{k: v for k, v in row.items() if k != "name"}))
            for row in spec["golf_scenarios"]
        ]
        opponents = tuple(OpponentStressScenario(**row) for row in spec["opponent_scenarios"])
        if (
            not golf
            or golf[0][0] != "baseline"
            or len({n for n, _ in golf}) != len(golf)
            or not spec["contests_per_week"]
            or any(type(x) is not int or x <= 0 for x in spec["contests_per_week"])
            or any(not 0 < x <= 1 for x in spec["copycat_shares"])
        ):
            raise ValueError("invalid declared sensitivity grid")
        fixture = conditional_archive_fixture(
            decision,
            ConditionalArchiveConfig(
                golf[0][1].cut_top_n,
                spec["cut_rounds"],
                tuple(golf[0][1].round_mean_relative_to_par),
                spec["candidate_sd_weight"],
                tuple(spec["swap_tiers"]),
                spec["max_candidates"],
                spec["max_field_size"],
            ),
            research_identities=fit["target"] if fit else None,
        )
        raw = fixture["contest"]
        ranks = fixture["opponent_rank_priors"]
        baseline = next(o for o in opponents if o.name == spec["baseline_opponent"])
        groups = {
            tier: tuple(
                SplashPlayer(
                    key,
                    key,
                    fixture["event_id"],
                    key,
                    tier,
                    ranks[key],
                    None,
                    None,
                    None,
                    True,
                    {},
                    stable_hash([key, tier, ranks[key]]),
                )
                for key in sorted(
                    (key for key in raw["player_tiers"] if raw["player_tiers"][key] == tier),
                    key=lambda key: (ranks[key], key),
                )
            )
            for tier in sorted(raw["tier_requirements"])
        }
        pool = generate_opponent_lineup_pool(
            players_by_tier=groups,
            tier_requirements=raw["tier_requirements"],
            entry_fee_cents=raw["entry_fee_cents"],
            assumptions=SplashOpponentLineupAssumptions(
                public_contest_size=raw["field_size"],
                seed=baseline.seed,
                datagolf_rank_weight=baseline.rank_weight,
                tier_position_weight=0,
                ownership_concentration=baseline.concentration,
                ownership_uncertainty_sd=baseline.uncertainty_sd,
            ),
        )
        public = tuple(
            replace(row, lineup_id=f"public-{i:04d}") for i, row in enumerate(pool.lineups)
        )
        ownership_fields = []
        if fit is not None:
            field_spec = spec["ownership_fields"]
            if (
                not field_spec
                or len(field_spec) > spec["max_ownership_fields"]
                or len({r["name"] for r in field_spec}) != len(field_spec)
            ):
                raise ValueError("invalid bounded ownership field grid")
            for row in field_spec:
                sampled = generate_ownership_field(
                    fit,
                    OwnershipFieldConfig(
                        raw["field_size"], row["seed"], row["shared_quantile_share"]
                    ),
                    fixed_sg_rank=row["fixed_sg_rank"],
                )
                ownership_fields.append(
                    {
                        "scenario": row,
                        "ownership_field": sampled,
                        "public_field": [
                            asdict(
                                lineup_from_players(
                                    lineup_id=f"public-{i:04d}",
                                    player_ids=tuple(ids),
                                    entry_fee_cents=raw["entry_fee_cents"],
                                )
                            )
                            for i, ids in enumerate(sampled["lineups"])
                        ],
                    }
                )
            public = tuple(SplashLineup(**r) for r in ownership_fields[0]["public_field"])
        contest = ResearchContest(
            raw["contest_id"],
            fixture["event_id"],
            public,
            tuple(
                SplashPayout(
                    str(i), p["start_rank"], p["end_rank"], p["amount_cents"], i, stable_hash(p)
                )
                for i, p in enumerate(raw["payout_ladder"])
            ),
            raw["player_tiers"],
            raw["tier_requirements"],
            raw["drop_worst_count"],
            raw["max_entries_per_user"],
        )
        candidates = tuple(
            lineup_from_players(
                lineup_id=r["lineup_id"],
                player_ids=tuple(r["player_ids"]),
                entry_fee_cents=raw["entry_fee_cents"],
            )
            for r in fixture["candidates"]
        )
        controls = {
            k: v
            for k, v in settings.research_selection.items()
            if k not in {"selection_seed", "evaluation_seed"}
        }
        for key in (
            "target_profit_cents",
            "max_tail_loss_cents",
            "attack_loss_threshold_cents",
            "max_expected_hedge_cost_cents",
            "max_candidates",
        ):
            controls[key] = spec[key]
        cfg = ResearchSelectionConfig(**controls)
        model = JointScoreConfig(
            **{
                **settings.research_joint,
                **fixture["scoring_rules"],
                "outer_draws": spec["outer_draws"],
                "inner_draws": spec["inner_draws"],
                "seed": spec["selection_seed"],
            }
        )
        anchors = tuple(JointGolferAnchor(**r) for r in fixture["anchors"])

        def draws(stress, seed):
            changed, config = apply_joint_stress(anchors, replace(model, seed=seed), stress)
            return simulate_joint_prior(
                changed,
                expected_field_ids=tuple(fixture["expected_field_ids"]),
                config=config,
                event_id=fixture["event_id"],
                snapshot_hash=stable_hash(fixture),
                forecast_available_at=fixture["forecast_available_at"],
                decision_at=fixture["decision_at"],
                lock_at=fixture["lock_at"],
            )

        args.output_root.mkdir(parents=True)

        def write(name, data):
            with (args.output_root / name).open("x") as stream:
                json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
                stream.write("\n")

        root = Path(__file__).resolve().parents[1]
        code = [
            Path(__file__),
            *sorted((root / "src/fantasy/splash").glob("*.py")),
            root / "src/config.py",
            root / "src/storage/hashing.py",
            root / "config/settings.yaml",
            args.decisions,
            *([args.ownership_fit] if args.ownership_fit else []),
        ]
        write(
            "experiment-freeze.json",
            seal_artifact(
                {
                    "artifact_type": "splash_subscription_experiment",
                    "specification": spec,
                    "fixture": fixture,
                    "sources": decision["sources"],
                    "files": [
                        {
                            "path": str(p.resolve()),
                            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                        }
                        for p in code
                    ],
                    "evaluation_outcomes_generated": False,
                    "historical_profitability_evidence": False,
                }
            ),
        )
        selection = draws(golf[0][1], spec["selection_seed"])
        plan = freeze_research_selection(
            selection,
            contest=contest,
            candidates=candidates,
            config=cfg,
            evaluation_seed=spec["evaluation_seed"],
        )
        write("selection-draws.json", selection)
        write("frozen-policies.json", plan)
        if fit is None:
            fields = freeze_opponent_stress(
                plan,
                rank_by_player=ranks,
                scenarios=opponents,
                max_scenarios=len(opponents),
                max_field_size=spec["max_field_size"],
            )
            frozen_fields = list(fields["scenarios"])
        else:
            frozen_fields = ownership_fields
        attack_ids = plan["policies"]["attack_cash"]
        if attack_ids:
            attack = next(row for row in candidates if row.lineup_id == attack_ids[0])
            for share in spec["copycat_shares"]:
                count = round(share * len(public))
                mixed = tuple(
                    replace(slot, player_ids=attack.player_ids) if i < count else slot
                    for i, slot in enumerate(public)
                )
                frozen_fields.append(
                    {
                        "scenario": {"name": f"attack_copycat_{share:g}"},
                        "public_field": [asdict(row) for row in mixed],
                        "copycat_count": count,
                        "copycat_share": share,
                    }
                )
        write(
            "opponent-fields-freeze.json",
            seal_artifact(
                {
                    "plan_hash": plan["artifact_hash"],
                    "fields": frozen_fields,
                    "copycat_control_generated": bool(attack_ids),
                    "evaluation_outcomes_generated": False,
                }
            ),
        )
        print("Frozen policies:", plan["policies"], flush=True)
        summaries = []
        for name, stress in golf:
            evaluation = draws(stress, spec["evaluation_seed"])
            write(f"{name}-golf-draws.json", evaluation)
            for field in frozen_fields:
                field_name = field["scenario"]["name"]
                public_stress = tuple(SplashLineup(**r) for r in field["public_field"])
                report = evaluate_research_selection(
                    plan, evaluation, stress_public_field=public_stress, model_stress=stress
                )
                annual = {}
                cache = {}
                for policy, r in report["policies"].items():
                    annual[policy] = {}
                    for copies in spec["contests_per_week"]:
                        key = (tuple(r["lineup_ids"]), copies)
                        if key not in cache:
                            cache[key] = project_subscription_season(
                                tuple(tuple(row) for row in r["profit_samples_cents"]),
                                entry_fees_cents=r["entry_fees_cents"],
                                config=SubscriptionSeasonConfig(
                                    spec["season_weeks"],
                                    copies,
                                    spec["annual_trials"],
                                    spec["annual_seed"],
                                    spec["data_cost_cents"],
                                ),
                            )
                        annual[policy][str(copies)] = cache[key]
                case = seal_artifact(
                    {
                        "artifact_type": "splash_subscription_scenario",
                        "golf_scenario": name,
                        "opponent_scenario": field_name,
                        "plan_hash": plan["artifact_hash"],
                        "evaluation": report,
                        "annual": annual,
                        "historical_profitability_evidence": False,
                    }
                )
                write(f"{name}-{field_name}-evaluation.json", case)
                summaries.append(
                    {
                        "golf": name,
                        "opponents": field_name,
                        "case_hash": case["artifact_hash"],
                        "policies": {
                            p: {
                                "entry_fees_cents": r["entry_fees_cents"],
                                "weekly_expected_profit_cents": r["expected_profit_cents"],
                                "weekly_cluster_mc_se_cents": r[
                                    "outer_cluster_profit_mc_standard_error_cents"
                                ],
                                "annual": annual[p],
                            }
                            for p, r in report["policies"].items()
                        },
                        "hedge_diagnostics": report["evaluation_hedge_diagnostics"],
                    }
                )
                print(
                    name,
                    field_name,
                    "attack EV cents",
                    round(report["policies"]["attack_cash"]["expected_profit_cents"], 2),
                    flush=True,
                )
        summary = seal_artifact(
            {
                "artifact_type": "splash_subscription_sensitivity",
                "evidence_kind": "conditional_assumption_grid",
                "specification": spec,
                "plan_hash": plan["artifact_hash"],
                "fixture_limitations": fixture["limitations"],
                "scenarios": summaries,
                "scenario_probabilities_assigned": False,
                "historical_profitability_evidence": False,
            }
        )
        write("summary.json", summary)
    except (OSError, ValueError, KeyError, TypeError, StopIteration) as error:
        parser.error(str(error))
    print(f"Artifacts: {args.output_root}", flush=True)


if __name__ == "__main__":
    main()
