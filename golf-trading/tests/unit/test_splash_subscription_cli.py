import copy
import json
import sys
from types import SimpleNamespace

import pytest

from src.config import get_settings
from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact


@pytest.mark.parametrize("objective", ["cash_target", "subscription_target"])
@pytest.mark.parametrize("ownership", [False, True])
def test_cli_freezes_all_contexts_then_evaluates_without_outcomes(
    tmp_path, monkeypatch, objective, ownership, splash_conditional_decision
):
    from scripts import analyze_splash_subscription as cli

    d = splash_conditional_decision
    universe = tmp_path / "universe.json"
    universe.write_text(json.dumps(seal_artifact({"decisions": [d]})))
    current = get_settings().splash
    spec = copy.deepcopy(current.research_economics)
    spec.update(
        outer_draws=2,
        inner_draws=4,
        annual_trials=20,
        season_weeks=2,
        max_field_size=100,
        copycat_shares=[1.0],
    )
    spec["golf_scenarios"] = spec["golf_scenarios"][:2]
    for row in spec["golf_scenarios"]:
        row["cut_top_n"] = 5
    spec["opponent_scenarios"] = spec["opponent_scenarios"][:2]
    extra = []
    if ownership:
        from src.fantasy.splash.ownership_forecast import VERSION
        from src.fantasy.splash.ownership_identity import IDENTITY_VERSION

        identities = seal_artifact(
            {
                "version": IDENTITY_VERSION,
                "decision_hash": d["artifact_hash"],
                "identity": d["identity"],
                "sources": d["sources"],
                "players": [
                    {
                        **r,
                        "sg_per_round": 2 - int(r["datagolf_id"]) / 10,
                        "splash_datagolf_rank": None,
                    }
                    for r in d["features"]
                ],
            }
        )
        fit = seal_artifact(
            {
                "version": VERSION,
                "target": identities,
                "target_identity_hash": identities["artifact_hash"],
                "states": [{"family": "sg_rank", "alpha": 1.0, "weight": 1.0}],
            }
        )
        path = tmp_path / "fit.json"
        path.write_text(json.dumps(fit))
        extra = ["--ownership-fit", str(path)]
    monkeypatch.setattr(
        cli,
        "get_settings",
        lambda: SimpleNamespace(
            splash=SimpleNamespace(
                research_economics=spec,
                research_selection=current.research_selection,
                research_joint=current.research_joint,
            )
        ),
    )
    out = tmp_path / "experiment"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "analyze",
            "--decisions",
            str(universe),
            "--contest-id",
            "synthetic",
            "--output-root",
            str(out),
            "--objective",
            objective,
            *extra,
        ],
    )
    original = cli.evaluate_research_selection

    def checked(*args, **kwargs):
        assert (out / "experiment-freeze.json").exists()
        assert (out / "frozen-policies.json").exists()
        assert (out / "opponent-fields-freeze.json").exists()
        return original(*args, **kwargs)

    monkeypatch.setattr(cli, "evaluate_research_selection", checked)
    cli.main()
    report = json.loads((out / "summary.json").read_text())
    verify_artifact(report)
    plan = json.loads((out / "frozen-policies.json").read_text())
    assert (
        plan["config"]["target_profit_cents"]
        == spec["objectives"][objective]["target_profit_cents"]
    )
    assert plan["evaluation_seed"] == (
        spec["ownership_study"]["evaluation_seed"]
        if ownership
        else spec["objectives"][objective]["evaluation_seed"]
    )
    assert report["scenario_probabilities_assigned"] is False
    assert report["historical_profitability_evidence"] is False
    assert len(report["scenarios"]) >= 4
    assert len({row["case_hash"] for row in report["scenarios"]}) == len(report["scenarios"])
    for row in report["scenarios"]:
        assert row["policies"]["cash"]["annual"]["1"]["expected_net_after_data_cents"] == -27000
    with pytest.raises(SystemExit):
        cli.main()
