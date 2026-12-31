"""Freeze a bounded broader search and diagnose paid-entry/hedge failures."""

import argparse
import json
import sys
from dataclasses import asdict, replace
from importlib.metadata import version
from pathlib import Path

from src.config import get_settings
from src.fantasy.splash.campaign import verify_source_files
from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact
from src.fantasy.splash.exact_search import ExactPayoutEngine, freeze_exact_search
from src.fantasy.splash.joint_model import (
    JointGolferAnchor,
    JointModelStress,
    JointScoreConfig,
    apply_joint_stress,
    simulate_joint_prior,
)
from src.fantasy.splash.lineup_simulator import lineup_from_players
from src.fantasy.splash.models import SplashLineup, SplashPayout
from src.fantasy.splash.research_selector import (
    ResearchContest,
    ResearchSelectionConfig,
    _hedge_diagnostics,
    _model_context,
    _score_bank,
    _validate,
)
from src.fantasy.splash.search_diagnostics import diagnose_search, expand_candidates
from src.fantasy.splash.season_trial import file_record
from src.storage.hashing import stable_hash


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-run", type=Path, required=True)
    parser.add_argument("--ownership-fit", type=Path, required=True)
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output_root.exists() or not args.experiment_id.strip():
            raise ValueError("immutable output and nonempty experiment ID required")

        def read(path):
            obj = json.loads(path.read_text())
            verify_artifact(obj)
            return obj

        experiment = read(args.source_run / "experiment-freeze.json")
        verify_source_files(experiment["files"])
        old_plan = read(args.source_run / "frozen-policies.json")
        fit = read(args.ownership_fit)
        fixture = experiment["fixture"]
        if (
            fixture["research_identity_hash"] != fit["target_identity_hash"]
            or fit["target_identity_hash"] != fit["target"]["artifact_hash"]
        ):
            raise ValueError("ownership fit differs from the source research pool")
        verify_source_files(fit["target"]["sources"])
        settings = get_settings().splash
        config = replace(
            ResearchSelectionConfig(**old_plan["config"]),
            max_candidates=settings.research_selection["max_candidates"],
            max_portfolios=settings.research_selection["max_portfolios"],
        )
        raw = old_plan["contest"]
        contest = ResearchContest(
            **{
                **raw,
                "public_field": tuple(SplashLineup(**r) for r in raw["public_field"]),
                "payout_ladder": tuple(SplashPayout(**r) for r in raw["payout_ladder"]),
                "tier_requirements": {int(k): v for k, v in raw["tier_requirements"].items()},
            }
        )
        expanded = expand_candidates(
            fixture, fit["predicted_probabilities"], max_candidates=config.max_candidates
        )
        candidates = tuple(
            lineup_from_players(
                lineup_id=r["lineup_id"],
                player_ids=tuple(r["player_ids"]),
                entry_fee_cents=fixture["contest"]["entry_fee_cents"],
            )
            for r in expanded
        )
        _validate(contest, candidates, config)

        def seed(role):
            return int(stable_hash([args.experiment_id, experiment["artifact_hash"], role]), 16)

        selection_seed, evaluation_seed = seed("selection"), seed("evaluation")
        fields = read(args.source_run / "opponent-fields-freeze.json")["fields"]
        if any(
            f.get("ownership_field", {}).get("fit_hash", fit["artifact_hash"])
            != fit["artifact_hash"]
            for f in fields
        ):
            raise ValueError("opponent fields differ from supplied ownership fit")
        contexts = [
            {"golf": g, "opponents": f}
            for g in experiment["specification"]["golf_scenarios"]
            for f in fields
        ][: settings.research_opponents["max_scenarios"]]
        if not contexts:
            raise ValueError("bounded evaluation contexts required")
        args.output_root.mkdir(parents=True)

        def write(name, data):
            with (args.output_root / name).open("x") as stream:
                json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
                stream.write("\n")

        root = Path(__file__).resolve().parents[1]
        inputs = [
            *sorted(args.source_run.glob("*-freeze.json")),
            args.source_run / "frozen-policies.json",
            args.source_run / "selection-draws.json",
            args.ownership_fit,
        ]
        code = [
            Path(__file__),
            root / "config/settings.yaml",
            root / "pyproject.toml",
            root / "src/config.py",
            root / "src/storage/hashing.py",
            *sorted((root / "src/fantasy/splash").glob("*.py")),
        ]
        freeze = seal_artifact(
            {
                "artifact_type": "splash_broader_search_freeze",
                "experiment_id": args.experiment_id,
                "source_experiment_hash": experiment["artifact_hash"],
                "candidate_construction": expanded,
                "config": asdict(config),
                "selection_seed": selection_seed,
                "evaluation_seed": evaluation_seed,
                "contexts": contexts,
                "files": [file_record(p) for p in inputs + code],
                "evaluation_generated": False,
                "runtime": {"python": sys.version.split()[0], "numpy": version("numpy")},
                "historical_profitability_evidence": False,
            }
        )
        write("freeze.json", freeze)
        old_candidates = tuple(SplashLineup(**r) for r in old_plan["candidates"])
        original_draws = read(args.source_run / "selection-draws.json")
        reproduced = freeze_exact_search(
            original_draws,
            contest=contest,
            candidates=old_candidates,
            config=ResearchSelectionConfig(**old_plan["config"]),
            evaluation_seed=old_plan["evaluation_seed"],
        )
        if stable_hash(reproduced) != stable_hash(old_plan):
            raise ValueError("vectorized evaluator differs from the frozen reference plan")
        write(
            "compatibility-proof.json",
            seal_artifact(
                {
                    "artifact_type": "splash_exact_evaluator_compatibility",
                    "reference_plan_hash": old_plan["artifact_hash"],
                    "reproduced_plan_hash": reproduced["artifact_hash"],
                    "full_artifact_equal": True,
                    "historical_profitability_evidence": False,
                }
            ),
        )
        original_diagnostic = diagnose_search(
            original_draws,
            contest=contest,
            candidates=old_candidates,
            config=ResearchSelectionConfig(**old_plan["config"]),
            frozen_plan=old_plan,
        )
        write("original-search-diagnostic.json", original_diagnostic)
        model = JointScoreConfig(**old_plan["model_context"]["config"], seed=selection_seed)
        anchors = tuple(JointGolferAnchor(**r) for r in fixture["anchors"])

        def draws(draw_seed, stress=None):
            current, cfg = (
                (anchors, replace(model, seed=draw_seed))
                if stress is None
                else apply_joint_stress(anchors, replace(model, seed=draw_seed), stress)
            )
            return simulate_joint_prior(
                current,
                expected_field_ids=tuple(fixture["expected_field_ids"]),
                config=cfg,
                event_id=fixture["event_id"],
                snapshot_hash=stable_hash(fixture),
                forecast_available_at=fixture["forecast_available_at"],
                decision_at=fixture["decision_at"],
                lock_at=fixture["lock_at"],
            )

        selection = draws(selection_seed)
        plan = freeze_exact_search(
            selection,
            contest=contest,
            candidates=candidates,
            config=config,
            evaluation_seed=evaluation_seed,
        )
        write("selection-draws.json", selection)
        write("frozen-policies.json", plan)
        diagnostic = diagnose_search(
            selection, contest=contest, candidates=candidates, config=config, frozen_plan=plan
        )
        write("search-diagnostic.json", diagnostic)
        forced = diagnostic["forced_control_plan"]
        write("forced-controls-plan.json", forced)
        print(
            "Frozen candidates:",
            len(candidates),
            "portfolios:",
            plan["portfolio_count_searched"],
            "policies:",
            plan["policies"],
            flush=True,
        )
        summaries = []
        cached_draws = {}
        for index, context in enumerate(contexts):
            golf = context["golf"]
            stress = JointModelStress(**{k: v for k, v in golf.items() if k != "name"})
            if golf["name"] not in cached_draws:
                cached_draws[golf["name"]] = draws(evaluation_seed, stress)
                write(f"{golf['name']}-evaluation-draws.json", cached_draws[golf["name"]])
            evaluation = cached_draws[golf["name"]]
            changed, stressed_cfg = apply_joint_stress(
                anchors, replace(model, seed=evaluation_seed), stress
            )
            expected = {
                **plan["model_context"],
                "anchors": [asdict(a) for a in changed],
                "config": {k: v for k, v in asdict(stressed_cfg).items() if k != "seed"},
            }
            if stable_hash(_model_context(evaluation)) != stable_hash(expected):
                raise ValueError("evaluation context differs from the frozen model")
            field = tuple(SplashLineup(**r) for r in context["opponents"]["public_field"])
            current = replace(contest, public_field=field)
            _validate(current, candidates, config)
            bank = _score_bank(evaluation, current, candidates)
            engine = ExactPayoutEngine(evaluation, current, config, bank)
            report_cache = {}
            results = {}
            for role, policy_plan in [("qualified", plan), ("forced_diagnostic", forced)]:
                results[role] = {}
                for name, ids in policy_plan["policies"].items():
                    key = tuple(ids)
                    if key not in report_cache:
                        report_cache[key] = engine.portfolio(key)
                    results[role][name] = report_cache[key]
            report = seal_artifact(
                {
                    "artifact_type": "splash_broader_search_evaluation",
                    "freeze_hash": freeze["artifact_hash"],
                    "plan_hash": plan["artifact_hash"],
                    "forced_plan_hash": forced["artifact_hash"],
                    "evaluation_hash": evaluation["artifact_hash"],
                    "context": context,
                    "policies": results,
                    "qualified_hedge_diagnostics": _hedge_diagnostics(
                        results["qualified"]["attack_cash"],
                        results["qualified"]["attack_hedge_or_cash"],
                        config,
                    ),
                    "forced_pair_contains_forced_attack": set(forced["policies"]["attack_cash"])
                    < set(forced["policies"]["joint"]),
                    "forced_pair_hedge_diagnostics": _hedge_diagnostics(
                        results["forced_diagnostic"]["attack_cash"],
                        results["forced_diagnostic"]["joint"],
                        config,
                    )
                    if set(forced["policies"]["attack_cash"]) < set(forced["policies"]["joint"])
                    else None,
                    "reselection_performed": False,
                    "historical_profitability_evidence": False,
                }
            )
            write(f"case-{index}.json", report)
            summaries.append(
                {
                    "golf": golf["name"],
                    "opponents": context["opponents"]["scenario"]["name"],
                    "case_hash": report["artifact_hash"],
                    "policies": {
                        role: {
                            name: {
                                k: v
                                for k, v in row.items()
                                if k
                                not in {
                                    "profit_samples_cents",
                                    "unallocated_cents_by_scenario",
                                    "conditional_expected_profit_by_outer_draw_cents",
                                    "target_probability_by_outer_draw",
                                }
                            }
                            for name, row in rows.items()
                        }
                        for role, rows in results.items()
                    },
                }
            )
            print(
                golf["name"],
                context["opponents"]["scenario"]["name"],
                "forced single EV cents:",
                round(results["forced_diagnostic"]["attack_cash"]["expected_profit_cents"], 2),
                flush=True,
            )
        write(
            "summary.json",
            seal_artifact(
                {
                    "artifact_type": "splash_broader_search_summary",
                    "freeze_hash": freeze["artifact_hash"],
                    "plan_hash": plan["artifact_hash"],
                    "scenarios": summaries,
                    "reselection_performed": False,
                    "historical_profitability_evidence": False,
                    "capital_gate_open": False,
                }
            ),
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(f"Artifacts: {args.output_root}")


if __name__ == "__main__":
    main()
