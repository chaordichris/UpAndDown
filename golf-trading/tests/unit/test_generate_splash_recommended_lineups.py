from __future__ import annotations

import json

from scripts import generate_splash_recommended_lineups as recs
from scripts import run_splash_week as week


def test_generate_recommended_lineups_runs_priority_and_play_small(tmp_path, monkeypatch) -> None:
    workflow_path = _seed_workflow(tmp_path)
    monkeypatch.setattr(recs, "config_from_settings", _fake_config)
    monkeypatch.setattr(recs, "run_splash_week", _fake_run_splash_week)

    artifact = recs.generate_recommended_lineups(
        workflow_json=workflow_path,
        artifact_dir=None,
        actions=("priority-play", "play-small"),
        bankroll_dollars=None,
        portfolio_name=None,
        simulations=25,
        sensitivity_simulations=10,
        max_candidates=50,
        sensitivity_seeds=(1,),
        sensitivity_candidate_caps=(25,),
        sensitivity_ownership_concentrations=(1.0,),
        start_stage="anchors",
        force_from=None,
        output=None,
        text_output=None,
    )

    assert artifact["contest_count"] == 2
    assert artifact["config"]["start_stage"] == "anchors"
    assert artifact["config"]["simulations"] == 25
    assert artifact["config"]["sensitivity_simulations"] == 10
    assert artifact["config"]["max_candidates"] == 50
    assert artifact["config"]["sensitivity_seeds"] == [1]
    assert artifact["config"]["sensitivity_candidate_caps"] == [25]
    assert artifact["config"]["sensitivity_ownership_concentrations"] == [1.0]
    assert artifact["entry_count"] == 4
    assert artifact["blocked_contest_count"] == 0
    assert [row["contest_id"] for row in artifact["contests"]] == ["priority-1", "small-1"]
    assert len(artifact["contests"][0]["lineups_to_enter"]) == 3
    assert len(artifact["contests"][1]["lineups_to_enter"]) == 1
    assert artifact["contests"][0]["lineups_to_enter"][0]["players"] == [
        "Player A1",
        "Player B1",
    ]
    assert (tmp_path / "recommended-lineups.json").exists()
    assert (tmp_path / "recommended-lineups.txt").exists()
    assert "Priority Contest" in (tmp_path / "recommended-lineups.txt").read_text()


def test_generate_recommended_lineups_records_blocked_contests(tmp_path, monkeypatch) -> None:
    workflow_path = _seed_workflow(tmp_path)
    monkeypatch.setattr(recs, "config_from_settings", _fake_config)
    monkeypatch.setattr(recs, "run_splash_week", _fake_blocked_run_splash_week)

    artifact = recs.generate_recommended_lineups(
        workflow_json=workflow_path,
        artifact_dir=None,
        actions=("priority-play",),
        bankroll_dollars=2_000,
        portfolio_name="convex",
        simulations=None,
        sensitivity_simulations=None,
        max_candidates=None,
        sensitivity_seeds=None,
        sensitivity_candidate_caps=None,
        sensitivity_ownership_concentrations=None,
        start_stage=None,
        force_from="portfolios",
        output=tmp_path / "custom.json",
        text_output=tmp_path / "custom.txt",
    )

    assert artifact["contest_count"] == 1
    assert artifact["entry_count"] == 0
    assert artifact["blocked_contest_count"] == 1
    assert artifact["config"]["bankroll_dollars"] == 2_000
    assert artifact["config"]["portfolio_name"] == "convex"
    assert artifact["config"]["force_from"] == "portfolios"
    assert artifact["contests"][0]["status"] == "blocked"
    assert "preflight" in artifact["contests"][0]["blocked_detail"]
    assert (tmp_path / "custom.json").exists()
    assert (tmp_path / "custom.txt").exists()


def test_render_recommended_lineups_summary() -> None:
    rendered = recs.render_recommended_lineups_summary(
        {"entry_count": 4, "contest_count": 2, "blocked_contest_count": 0}
    )

    assert rendered == "Recommended Splash lineups: 4 entries across 2 contests (0 blocked)."


def test_generate_recommended_lineups_blocks_single_failed_contest(tmp_path, monkeypatch) -> None:
    workflow_path = _seed_workflow(tmp_path)
    monkeypatch.setattr(recs, "config_from_settings", _fake_config)
    monkeypatch.setattr(recs, "run_splash_week", _fake_one_failed_run_splash_week)

    artifact = recs.generate_recommended_lineups(
        workflow_json=workflow_path,
        artifact_dir=None,
        actions=("priority-play", "play-small"),
        bankroll_dollars=None,
        portfolio_name=None,
        simulations=None,
        sensitivity_simulations=None,
        max_candidates=None,
        sensitivity_seeds=None,
        sensitivity_candidate_caps=None,
        sensitivity_ownership_concentrations=None,
        start_stage=None,
        force_from=None,
        output=None,
        text_output=None,
    )

    assert artifact["contest_count"] == 2
    assert artifact["entry_count"] == 1
    assert artifact["blocked_contest_count"] == 1
    assert artifact["contests"][0]["status"] == "blocked"
    assert "FileNotFoundError" in artifact["contests"][0]["blocked_detail"]
    assert artifact["contests"][1]["status"] == "completed"


def _seed_workflow(tmp_path):
    evaluation_path = tmp_path / "lobby-evaluation.json"
    workflow_path = tmp_path / "weekly-workflow.json"
    evaluation_path.write_text(
        json.dumps(
            {
                "artifact_hash": "evaluation-hash",
                "config": {"bankroll_dollars": 1_000},
            }
        )
    )
    workflow_path.write_text(
        json.dumps(
            {
                "artifact_hash": "workflow-hash",
                "artifacts": {
                    "artifact_dir": str(tmp_path),
                    "evaluation_json": str(evaluation_path),
                    "evaluation_artifact_hash": "evaluation-hash",
                },
                "capital_plan": {
                    "planned_contests": [
                        {
                            "contest_id": "priority-1",
                            "name": "Priority Contest",
                            "action": "priority-play",
                            "recommended_entries": 3,
                            "recommended_spend_dollars": 75,
                            "opportunity_score": 89,
                        },
                        {
                            "contest_id": "small-1",
                            "name": "Small Contest",
                            "action": "play-small",
                            "recommended_entries": 1,
                            "recommended_spend_dollars": 25,
                            "opportunity_score": 68,
                        },
                        {
                            "contest_id": "monitor-1",
                            "name": "Monitor Contest",
                            "action": "monitor",
                            "recommended_entries": 0,
                            "recommended_spend_dollars": 0,
                            "opportunity_score": 40,
                        },
                    ]
                },
            }
        )
    )
    return workflow_path


def _fake_config(overrides):
    return week.SplashRunConfig(
        bankroll_dollars=(overrides or {}).get("bankroll_dollars", 1_000),
        portfolio_name=(overrides or {}).get("portfolio_name", "conservative"),
        simulations=(overrides or {}).get("simulations", 10),
        sensitivity_simulations=(overrides or {}).get("sensitivity_simulations", 5),
        max_candidates=(overrides or {}).get("max_candidates", 2_000),
        sensitivity_seeds=(overrides or {}).get("sensitivity_seeds", (20260701, 20260708)),
        sensitivity_candidate_caps=(overrides or {}).get("sensitivity_candidate_caps", (250, 500)),
        sensitivity_ownership_concentrations=(overrides or {}).get(
            "sensitivity_ownership_concentrations",
            (0.75, 1.0, 1.25),
        ),
    )


def _fake_run_splash_week(*, contest_ref, week_dir, config, start_stage, force_from, overrides):
    assert start_stage == "anchors"
    card = {
        "artifact_hash": f"card-hash-{contest_ref}",
        "lineups": [
            {
                "entry_number": index,
                "lineup_id": f"{contest_ref}-lineup-{index}",
                "players": [f"Player A{index}", f"Player B{index}"],
                "player_ids": [f"a{index}", f"b{index}"],
                "expected_profit_cents": 1000 + index,
                "marginal_ev_cents": 500 + index,
            }
            for index in range(1, 5)
        ],
    }
    recs._write_json(week_dir / "lineup-card.json", card)
    (week_dir / "lineup-card.txt").write_text(f"Lineups for {contest_ref}\n")
    return {
        "status": "completed",
        "blocked_stage": None,
        "week_dir": str(week_dir),
        "stages": [],
    }


def _fake_blocked_run_splash_week(
    *,
    contest_ref,
    week_dir,
    config,
    start_stage,
    force_from,
    overrides,
):
    assert start_stage is None
    return {
        "status": "blocked",
        "blocked_stage": "preflight",
        "week_dir": str(week_dir),
        "stages": [{"name": "preflight", "status": "blocked", "detail": "missing anchors"}],
    }


def _fake_one_failed_run_splash_week(
    *,
    contest_ref,
    week_dir,
    config,
    start_stage,
    force_from,
    overrides,
):
    if contest_ref == "priority-1":
        raise FileNotFoundError("missing seeded outputs")
    card = {
        "artifact_hash": f"card-hash-{contest_ref}",
        "lineups": [
            {
                "entry_number": 1,
                "lineup_id": f"{contest_ref}-lineup-1",
                "players": ["Player A1", "Player B1"],
                "player_ids": ["a1", "b1"],
            }
        ],
    }
    recs._write_json(week_dir / "lineup-card.json", card)
    (week_dir / "lineup-card.txt").write_text(f"Lineups for {contest_ref}\n")
    return {
        "status": "completed",
        "blocked_stage": None,
        "week_dir": str(week_dir),
        "stages": [],
    }
