from __future__ import annotations

import copy
import hashlib
import itertools
import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from src.fantasy.splash.campaign import (
    SplashCampaignConfig,
    chronological_splits,
    freeze_campaign,
    mean_baseline_lineups,
    replacement_order,
    run_development_campaign,
    run_frozen_campaign,
    verify_campaign,
)
from src.fantasy.splash.decision_evidence import (
    BOUND_FILES,
    admit_decision_directory,
    seal_artifact,
)
from src.fantasy.splash.history import normalize_final_capture
from src.storage.hashing import stable_hash

CAPTURE_CONFIG = {
    "api_base_url": "https://public.example.test/contests",
    "leaderboards_api_base_url": "https://public.example.test/leaderboards",
    "page_size": 100,
    "max_pages": 2,
    "timeout_seconds": 5,
}


def config(**overrides):
    return replace(
        SplashCampaignConfig(
            fee_budget_entries=2,
            baseline_entry_counts=(1, 2),
            replacement_seeds=(0, 1, 2),
            cut_rounds=2,
            missed_cut_relative_score_mean=2,
            minimum_training_weeks=0,
            validation_weeks=1,
            test_weeks=1,
            final_holdout_weeks=1,
            embargo_weeks=0,
            development_slates=(),
            primary_policy="dg_mean_1",
        ),
        **overrides,
    )


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def refresh_manifest(root):
    path = root / "week-manifest.json"
    manifest = json.loads(path.read_text())
    for stage in manifest["stages"]:
        for record in stage["outputs"].values():
            record["hash"] = hashlib.sha256(Path(record["path"]).read_bytes()).hexdigest()
    manifest.pop("artifact_hash", None)
    manifest["artifact_hash"] = stable_hash(
        {k: v for k, v in manifest.items() if k != "generated_at"}
    )
    write_json(path, manifest)


def archive(root, token="one", week="2026-01-05"):
    root.mkdir(parents=True, exist_ok=True)
    monday = date.fromisoformat(week)
    lock = f"{monday + timedelta(days=3)}T12:00:00Z"
    observed = f"{monday + timedelta(days=2)}T11:00:00Z"
    captured = f"{monday + timedelta(days=2)}T10:00:00Z"
    published = f"{monday + timedelta(days=2)} 09:00:00 UTC"
    contest = {
        "id": f"contest-{token}",
        "name": "Synthetic contest",
        "contest_type": "player_tier",
        "status": "SCHEDULED",
        "is_private": False,
        "start_date": lock,
        "end_date": lock,
        "entry_fee": 100,
        "entry_fee_in_dollars": 1,
        "prize_pool": 200,
        "prize_pool_in_dollars": 2,
        "entries": {"filled": 3, "max": 10, "max_per_user": 2},
        "resizing_mode": "GUARANTEED",
        "settings": {"expectedPicksCount": 1, "scoreType": "golf_score", "dropWorstCount": 0},
        "tier_rules_settings": {
            "numberOfTiers": 1,
            "numberPerTier": 1,
            "metricName": "datagolf_rank",
        },
        "rules": "-1 fantasy points for each stroke under par\n0 fantasy points for a par\n1 fantasy point for each stroke over par\n8 fantasy points for missed or incomplete rounds",
        "roster_requirements": "one golfer",
        "payout_schedule": [
            {"label": "1st", "value": "$1.50", "order": 0},
            {"label": "2nd", "value": "$0.50", "order": 1},
        ],
        "slates": [
            {
                "id": f"event-{token}",
                "name": "Synthetic Open",
                "status": "SCHEDULED",
                "start_date": lock,
                "end_date": lock,
                "games": [
                    {
                        "state": {
                            "sport": "golf",
                            "league": "pga",
                            "rounds": [{"number": n} for n in range(1, 5)],
                        }
                    }
                ],
            }
        ],
    }
    pools = {
        "1": {
            "response_body": {
                "data": [
                    {
                        "id": "row-" + key,
                        "playerId": key,
                        "slateId": f"event-{token}",
                        "name": name,
                        "attributes": {"datagolf_rank": n},
                        "isPlayerSelectable": True,
                    }
                    for n, key, name in [(1, "a", "Alpha Golfer"), (2, "b", "Bravo Golfer")]
                ],
                "total": 2,
            }
        }
    }
    ranks = [
        {
            "player_id": key,
            "player_name": name,
            "raw_datagolf_player_name": name,
            "datagolf_rank": n,
            "splash_player_id": key,
        }
        for n, key, name in [(1, "a", "Alpha Golfer"), (2, "b", "Bravo Golfer")]
    ]
    forecast = {
        "event_name": "Synthetic Open",
        "last_updated": published,
        "baseline": [
            {"dg_id": "a", "player_name": "Alpha Golfer", "make_cut": 0.005},
            {"dg_id": "b", "player_name": "Bravo Golfer", "make_cut": 0.8},
        ],
    }
    moments = {
        "event_name": "Synthetic Open",
        "last_updated": published,
        "players": [
            {"dg_id": key, "player_name": name, "final_pred": sg, "std_deviation": 3}
            for key, name, sg in [("a", "Alpha Golfer", 2), ("b", "Bravo Golfer", 1)]
        ],
    }
    for name, data in [
        ("contest-detail.json", contest),
        ("player-pools-by-tier.json", pools),
        ("datagolf-player-ranks.json", ranks),
        ("pre-tournament.json", forecast),
        ("player-decompositions.json", moments),
    ]:
        write_json(root / name, data)
    enrichment = {
        "captured_at": captured,
        "captures": [
            {
                "label": "pre_tournament",
                "endpoint": "/preds/pre-tournament",
                "params": {"odds_format": "percent"},
            }
        ],
    }
    enrichment["artifact_hash"] = stable_hash(enrichment)
    write_json(root / "datagolf-enrichment/manifest.json", enrichment)
    manifest = {
        "generated_at": observed,
        "status": "completed",
        "stages": [
            {
                "name": stage,
                "outputs": {
                    label: {"path": str((root / filename).resolve()), "hash": ""}
                    for label, filename in files.items()
                },
            }
            for stage, files in BOUND_FILES.items()
        ],
    }
    write_json(root / "week-manifest.json", manifest)
    refresh_manifest(root)
    return contest


def decision(root):
    result = admit_decision_directory(root, max_forecast_age_hours=72)
    base = {
        key: value for key, value in result.items() if key not in {"inputs_hash", "artifact_hash"}
    }
    base["evidence_kind"] = "synthetic_contract"
    return seal_artifact(base)


def trial_example(root):
    from src.fantasy.splash.ownership_forecast import VERSION
    from src.fantasy.splash.ownership_identity import reconcile_research_identities
    from src.fantasy.splash.research_selector import SELECTOR_VERSION
    from src.fantasy.splash.season_trial import (
        OpeningTrialConfig,
        audit_capture,
        file_record,
        freeze_protocol,
    )

    contest = archive(root)
    enrich_dir = root / "datagolf-enrichment"
    for name in ("pre-tournament.json", "player-decompositions.json"):
        (enrich_dir / name).write_bytes((root / name).read_bytes())
    write_json(
        enrich_dir / "field-updates.json",
        {"event_name": "Synthetic Open", "field": [{"dg_id": k} for k in ("a", "b")]},
    )
    enrich = json.loads((enrich_dir / "manifest.json").read_text())
    original = enrich["captures"][0]
    enrich["captures"] = [
        {
            **(original if label == "pre_tournament" else {}),
            "label": label,
            "file_sha256": file_record(enrich_dir / name)["sha256"],
            "response_status": 200,
        }
        for label, name in [
            ("pre_tournament", "pre-tournament.json"),
            ("player_decompositions", "player-decompositions.json"),
            ("field_updates", "field-updates.json"),
        ]
    ]
    enrich.pop("artifact_hash")
    enrich["artifact_hash"] = stable_hash(enrich)
    write_json(enrich_dir / "manifest.json", enrich)
    path = root / "week-manifest.json"
    manifest = json.loads(path.read_text())
    manifest["stages"][1]["outputs"].update(
        {
            label: {"path": str(enrich_dir / name), "hash": ""}
            for label, name in [
                ("field_updates", "field-updates.json"),
                ("enrichment_manifest", "manifest.json"),
            ]
        }
    )
    write_json(path, manifest)
    refresh_manifest(root)
    audit = audit_capture(root, max_forecast_age_hours=72)
    assert audit["status"] == "ready", audit["reasons"]
    d = audit["decision"]
    target = reconcile_research_identities(d, ())
    fit = seal_artifact(
        {
            "version": VERSION,
            "target": target,
            "target_identity_hash": target["artifact_hash"],
            "late_captured_training_events": [],
            "states": [{"family": "sg_rank", "alpha": 1.0, "weight": 1.0}],
            "predicted_probabilities": {"a": 2 / 3, "b": 1 / 3},
            "limitations": [],
        }
    )
    policies = {
        "cash": [],
        "mean_score_one": ["a"],
        "attack_cash": ["a"],
        "joint": ["a", "b"],
        "attack_hedge_or_cash": ["a"],
    }
    context = {k: d["identity"][k] for k in ("event_id", "decision_at", "lock_at")}
    context["anchors"] = [
        {"player_id": k, "sg_per_round": sg, "sd_per_round": 3} for k, sg in [("a", 2), ("b", 1)]
    ]
    plan = seal_artifact(
        {
            "version": SELECTOR_VERSION,
            "model_context": context,
            "contest": {"contest_id": d["identity"]["contest_id"]},
            "config": {"target_profit_cents": 27000},
            "candidates": [
                {"lineup_id": key, "player_ids": [key], "entry_fee_cents": 100}
                for key in ("a", "b")
            ],
            "policies": policies,
            "selection_reports": {
                name: {
                    "expected_profit_cents": 0,
                    "target_probability": 0,
                    "probability_any_first": 0,
                }
                for name in policies
            },
        }
    )
    code = root / "code.py"
    code.write_text("# frozen contract\n")
    protocol = freeze_protocol(
        OpeningTrialConfig(4, 2, 72, "attack_cash", 27000, tuple(policies)),
        frozen_at="2026-01-01T00:00:00Z",
        code_paths=(code,),
    )
    return contest, protocol, audit, plan, fit


def test_trial_packet_to_scorecard_reuses_reconciled_settlement_and_tracks_every_policy(tmp_path):
    from src.fantasy.splash.calibration import CutCalibrationConfig
    from src.fantasy.splash.season_trial import freeze_week, summarize_scorecards, weekly_scorecard

    contest, protocol, audit, plan, fit = trial_example(tmp_path)
    packet = freeze_week(protocol, audit, plan, fit, frozen_at="2026-01-07T12:00:00Z")
    packet = json.loads(json.dumps(packet))
    capture = outcome(contest)
    card = weekly_scorecard(
        packet,
        capture,
        replay_config=config(),
        calibration_config=CutCalibrationConfig((0, 0.5, 1), 0.9, 0.5),
        predictive_fields=10,
        seed=123,
    )
    assert set(card["payouts"]["policies"]) == set(plan["policies"])
    assert card["payouts"]["policies"]["cash"]["entry_fees_cents"] == 0
    assert card["payouts"]["policies"]["joint"]["entry_fees_cents"] == 200
    assert card["capital_gate_open"] is False
    assert card["calibration"]["metrics"] is not None
    assert card["observed_duplication"]["duplicate_pairs"] == 0
    assert summarize_scorecards([card])["policies"]["joint"]["entry_fees_cents"] == 200
    with pytest.raises(ValueError, match="one protocol"):
        summarize_scorecards([card, card])


def test_trial_scorecard_cli_writes_json_and_human_report(tmp_path, monkeypatch):
    import sys

    from scripts import prepare_splash_season as cli
    from src.fantasy.splash.season_trial import freeze_week

    contest, protocol, audit, plan, fit = trial_example(tmp_path)
    packet = freeze_week(protocol, audit, plan, fit, frozen_at="2026-01-07T12:00:00Z")
    write_json(tmp_path / "packet.json", packet)
    write_json(tmp_path / "capture.json", outcome(contest))
    output = tmp_path / "scorecard.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "prepare",
            "scorecard",
            "--packet",
            str(tmp_path / "packet.json"),
            "--capture",
            str(tmp_path / "capture.json"),
            "--output",
            str(output),
        ],
    )
    cli.main()
    assert json.loads(output.read_text())["capital_gate_open"] is False
    assert "Counterfactual paper results" in output.with_suffix(".md").read_text()
    with pytest.raises(SystemExit):
        cli.main()


@pytest.mark.parametrize(
    "profits,expected_profit,expected_drawdown",
    [([100, -150, 20], -30, 150), ([-100, -50, 200], 50, 150), ([10, 20, 30], 60, 0)],
)
def test_trial_summary_accumulates_fees_and_drawdown_without_promoting_capital(
    profits, expected_profit, expected_drawdown
):
    from src.fantasy.splash.season_trial import summarize_scorecards

    cards = [
        seal_artifact(
            {
                "protocol_hash": "protocol",
                "trial_config": {"diagnostic_weeks": 3},
                "event_id": str(i),
                "week_start": f"2027-01-{i + 1:02d}",
                "payouts": {
                    "policies": {
                        "attack_cash": {
                            "entry_fees_cents": 100,
                            "counterfactual_profit_cents": value,
                        }
                    }
                },
            }
        )
        for i, value in enumerate(profits)
    ]
    report = summarize_scorecards(cards)
    assert report["policies"]["attack_cash"]["paper_profit_cents"] == expected_profit
    assert report["policies"]["attack_cash"]["paper_max_drawdown_cents"] == expected_drawdown
    assert report["policies"]["attack_cash"]["entry_fees_cents"] == 300
    assert report["diagnostic_review_due"] is True
    assert report["capital_gate_open"] is False


@pytest.mark.parametrize(
    "problem", ["late", "training", "rules", "code", "anchors", "capture_bytes"]
)
def test_trial_freeze_fails_closed(tmp_path, problem):
    from src.fantasy.splash.season_trial import freeze_week

    contest, protocol, audit, plan, fit = trial_example(tmp_path)
    when = "2026-01-07T12:00:00Z"
    if problem == "late":
        when = contest["start_date"]
    elif problem == "training":
        fit["late_captured_training_events"] = ["earlier"]
    elif problem == "rules":
        plan["config"]["target_profit_cents"] = 1000
    elif problem == "anchors":
        plan["model_context"]["anchors"][0]["sg_per_round"] = 99
    elif problem == "code":
        (tmp_path / "code.py").write_text("changed")
    else:
        (tmp_path / "datagolf-enrichment/field-updates.json").write_text("{}")

    def rehash(row):
        return seal_artifact(
            {k: v for k, v in row.items() if k not in {"inputs_hash", "artifact_hash"}}
        )

    with pytest.raises(ValueError):
        freeze_week(protocol, audit, rehash(plan), rehash(fit), frozen_at=when)


def test_capture_rehearsal_rejects_legacy_unbound_fields_and_changed_membership(tmp_path):
    from src.fantasy.splash.season_trial import audit_capture

    archive(tmp_path)
    assert audit_capture(tmp_path, max_forecast_age_hours=72)["status"] == "blocked"
    trial_example(tmp_path)
    field = tmp_path / "datagolf-enrichment/field-updates.json"
    field.write_text('{"field": [{"dg_id": "unexpected"}]}')
    assert audit_capture(tmp_path, max_forecast_age_hours=72)["status"] == "blocked"


def test_admission_binds_full_files_and_normalizes_sub_one_percent_probabilities(tmp_path):
    archive(tmp_path)
    result = decision(tmp_path)
    assert result["status"] == "admitted", result["reasons"]
    assert result["features"][0]["make_cut_probability"] == 0.005
    assert result["identity"]["vendor_model_version"] is None
    assert len(result["identity"]["snapshot_identity"]) == 64
    assert len(result["sources"]) == 7
    assert mean_baseline_lineups(result, config())[0] == ("b",)
    assert result == decision(tmp_path)
    p = tmp_path / "player-decompositions.json"
    p.write_text(p.read_text().replace('"final_pred": 2', '"final_pred": 9'))
    assert "full-file hash mismatch" in decision(tmp_path)["reasons"][0]


def test_actual_datagolf_percent_format_is_fractional_not_percentage_points(tmp_path):
    fixture = json.loads(
        (
            Path(__file__).parents[1] / "fixtures/splash/datagolf-probability-contract.json"
        ).read_text()
    )
    archive(tmp_path)
    path = tmp_path / "pre-tournament.json"
    payload = json.loads(path.read_text())
    expected = fixture["player"]["make_cut"]
    payload["baseline"][0]["make_cut"] = expected
    write_json(path, payload)
    refresh_manifest(tmp_path)
    admitted = decision(tmp_path)
    assert admitted["status"] == "admitted"
    assert admitted["identity"]["provider_odds_format"] == "percent"
    assert admitted["identity"]["probability_unit"] == "fraction"
    assert (
        next(row for row in admitted["features"] if row["player_id"] == "a")["make_cut_probability"]
        == expected
    )
    payload["baseline"][0]["make_cut"] = 80
    write_json(path, payload)
    refresh_manifest(tmp_path)
    assert decision(tmp_path)["status"] == "blocked"


def test_obsolete_scaled_decision_contract_cannot_be_replayed_as_valid(tmp_path):
    campaign, _ = freeze_example(tmp_path)
    for entry in campaign["cases"]:
        entry["decision"]["version"] = "splash-decision-evidence-v1"
        entry["decision"] = seal_artifact(
            {
                k: v
                for k, v in entry["decision"].items()
                if k not in {"inputs_hash", "artifact_hash"}
            }
        )
    campaign = seal_artifact(
        {k: v for k, v in campaign.items() if k not in {"inputs_hash", "artifact_hash"}}
    )
    with pytest.raises(ValueError, match="obsolete decision probability contract"):
        run_development_campaign(campaign, outcome_root=tmp_path / "outcomes")


@pytest.mark.parametrize(
    "problem", ["late_manifest", "late_publication", "stale", "wrong_event", "dollars", "bad_id"]
)
def test_admission_rejects_semantic_leakage_and_identity_errors(tmp_path, problem):
    archive(tmp_path)
    if problem == "late_manifest":
        p = tmp_path / "week-manifest.json"
        d = json.loads(p.read_text())
        d["generated_at"] = "2026-01-09T00:00:00Z"
    elif problem in {"late_publication", "stale", "wrong_event"}:
        p = tmp_path / "pre-tournament.json"
        d = json.loads(p.read_text())
        if problem == "wrong_event":
            d["event_name"] = "Another Open"
        else:
            d["last_updated"] = (
                "2026-01-08 13:00:00 UTC"
                if problem == "late_publication"
                else "2025-01-07 09:00:00 UTC"
            )
    elif problem == "dollars":
        p = tmp_path / "contest-detail.json"
        d = json.loads(p.read_text())
        d["settings"]["scoreType"] = "dollars"
    else:
        p = tmp_path / "player-decompositions.json"
        d = json.loads(p.read_text())
        d["players"][0]["player_name"] = "Different Golfer"
    write_json(p, d)
    refresh_manifest(tmp_path)
    result = decision(tmp_path)
    assert result["status"] == "blocked"
    assert result["reasons"]
    assert result["features"] == []


def test_chronological_folds_keep_holdout_out_of_training_and_validation():
    weeks = [(date(2026, 1, 5) + timedelta(weeks=n)).isoformat() for n in range(6)]
    folds = chronological_splits(weeks, config(minimum_training_weeks=1, embargo_weeks=1))
    assert folds[0] == {
        "name": "fold-0",
        "training": weeks[:1],
        "validation": weeks[1:2],
        "embargo": weeks[2:3],
        "test": weeks[3:4],
    }
    assert folds[-1]["test"] == weeks[-1:]
    for fold in folds:
        roles = [set(fold[key]) for key in ("training", "validation", "embargo", "test")]
        assert all(not (a & b) for a, b in itertools.combinations(roles, 2))
        assert weeks[-1] not in fold["training"] + fold["validation"]
    with pytest.raises(ValueError, match="insufficient"):
        chronological_splits([weeks[0], weeks[0]], config())


@pytest.mark.parametrize("drop", [0, 1, 2])
def test_best_first_baseline_matches_exhaustive_small_grid(drop):
    features = [
        {"player_id": f"{tier}-{i}", "tier_id": tier, "make_cut_probability": 1, "sg_per_round": sg}
        for tier in range(1, 4)
        for i, sg in enumerate([2, 1])
    ]
    d = {
        "identity": {
            "tiers": [1, 2, 3],
            "rounds": 4,
            "drop_worst_count": drop,
            "missed_round_penalty": 8,
        },
        "features": features,
    }
    expected = sorted(
        itertools.product(range(2), repeat=3),
        key=lambda indices: (
            sum(sorted(-4 * [2, 1][i] for i in indices)[: 3 - drop]),
            indices,
        ),
    )[:4]
    actual = mean_baseline_lineups(d, config(fee_budget_entries=4, baseline_entry_counts=(1, 4)))
    assert actual == [
        tuple(f"{axis + 1}-{i}" for axis, i in enumerate(indices)) for indices in expected
    ]


def test_replacement_is_independent_of_rank_score_and_response_order():
    rows = [{"entry_id": str(n), "rank": n, "score": n} for n in range(20)]
    before = replacement_order(rows, contest_id="c", seed=1)
    changed = [
        {**row, "rank": 100 - row["rank"], "score": -999 * row["score"]} for row in reversed(rows)
    ]
    assert before == replacement_order(changed, contest_id="c", seed=1)
    assert before != replacement_order(rows, contest_id="c", seed=2)


def freeze_example(tmp_path):
    decisions = []
    contests = []
    for token, week in [("one", "2026-01-05"), ("two", "2026-01-12")]:
        root = tmp_path / token
        contests.append(archive(root, token, week))
        decisions.append(decision(root))
    code = tmp_path / "frozen-code.py"
    code.write_text("# synthetic contract\n")
    frozen = freeze_campaign(
        decisions,
        config=config(),
        outcome_root=tmp_path / "outcomes",
        code_paths=(code,),
        frozen_at="2026-12-13T00:00:00Z",
        history_capture_config=CAPTURE_CONFIG,
    )
    return frozen, contests


def outcome(contest):
    contest = copy.deepcopy(contest)
    contest["status"] = "FINALIZED"
    board = {"data": [], "total": 3}
    for index, (key, score, payout) in enumerate([("a", -4, 150), ("b", 0, 50), (None, 32, 0)]):
        board["data"].append(
            {
                "entryId": f"public-{index}",
                "contestId": contest["id"],
                "slateId": contest["slates"][0]["id"],
                "leaderboardType": "CUMULATIVE",
                "score": score,
                "rank": index,
                "isTie": False,
                "payout": payout,
                "payoutInDollars": payout / 100,
                "picks": {"playerPicks": [] if key is None else [{"playerId": key}]},
            }
        )
    players = {
        "data": [
            {
                "playerId": key,
                "name": name,
                "tierId": 1,
                "score": score,
                "picksCount": 1,
                "playerActivities": {
                    "rounds": [{"round": n, "score": score / 4, "thru": 18} for n in range(1, 5)]
                },
            }
            for key, name, score in [("a", "Alpha Golfer", -4), ("b", "Bravo Golfer", 0)]
        ],
        "total": 2,
    }
    return normalize_final_capture(
        contest=contest,
        leaderboard=board,
        players=players,
        captured_at="2026-12-14T00:00:01Z",
        capture_started_at="2026-12-14T00:00:00Z",
        sources=[
            {
                "label": name,
                "url": "https://public.example.test/" + name,
                "params": {},
                "response_body_hash": stable_hash(body),
            }
            for name, body in [("contest", contest), ("leaderboard", board), ("players", players)]
        ],
        capture_config=CAPTURE_CONFIG,
        evidence_kind="synthetic_contract",
    )


def test_frozen_campaign_round_trip_and_complete_week_summary(tmp_path):
    campaign, contests = freeze_example(tmp_path)
    campaign = json.loads(json.dumps(campaign))
    verify_campaign(campaign)
    before = run_frozen_campaign(campaign)
    assert before["status"] == "incomplete"
    assert before["test_summary"] == {}
    for case, contest in zip(campaign["cases"], contests, strict=True):
        write_json(Path(case["outcome_path"]), outcome(contest))
    report = run_frozen_campaign(campaign)
    assert report["status"] == "completed_baseline_smoke", report["blocked_cases"]
    assert report["test_week_count"] == 1
    assert len(report["cases"]) == 2
    assert report["test_summary"]["cash"]["net_profit_cents"] == 0
    assert report["evidence_kind"] == "synthetic_contract"
    assert report["strategy_profitability_established"] is False
    assert report == run_frozen_campaign(campaign)
    for case in report["cases"]:
        for row in case["policies"].values():
            assert row["counterfactual_profit_cents"] >= -row["entry_fees_cents"]
    Path(campaign["cases"][0]["outcome_path"]).unlink()
    partial = run_frozen_campaign(campaign)
    assert partial["status"] == "incomplete"
    assert partial["test_summary"] == {}


@pytest.mark.parametrize("what", ["code", "source", "policy", "split"])
def test_frozen_campaign_rejects_changed_code_sources_and_resealed_policies(tmp_path, what):
    campaign, _ = freeze_example(tmp_path)
    if what == "code":
        Path(campaign["code"][0]["path"]).write_text("changed")
    elif what == "source":
        Path(campaign["cases"][0]["decision"]["sources"][0]["path"]).write_text("changed")
    elif what == "policy":
        campaign["cases"][0]["policies"]["dg_mean_1"] = [("a",)]
    else:
        campaign["folds"][0]["test"] = ["2026-01-05"]
    if what in {"policy", "split"}:
        campaign = seal_artifact(
            {k: v for k, v in campaign.items() if k not in {"inputs_hash", "artifact_hash"}}
        )
    with pytest.raises(ValueError):
        verify_campaign(campaign)


def test_freeze_refuses_existing_declared_outcome(tmp_path):
    campaign, _ = freeze_example(tmp_path)
    write_json(Path(campaign["cases"][0]["outcome_path"]), {})
    with pytest.raises(ValueError, match="already exists"):
        freeze_campaign(
            campaign["universe"],
            config=config(),
            outcome_root=tmp_path / "outcomes",
            code_paths=(Path(campaign["code"][0]["path"]),),
            frozen_at="2026-12-14T00:00:00Z",
            history_capture_config=CAPTURE_CONFIG,
        )


def test_development_replay_preserves_freeze_and_records_changed_code(tmp_path):
    campaign, contests = freeze_example(tmp_path)
    before = copy.deepcopy(campaign)
    for case, contest in zip(campaign["cases"], contests, strict=True):
        write_json(Path(case["outcome_path"]), outcome(contest))
    Path(campaign["code"][0]["path"]).write_text("# repaired evaluator\n")
    with pytest.raises(ValueError, match="source file changed"):
        run_frozen_campaign(campaign)
    report = run_development_campaign(campaign, outcome_root=tmp_path / "outcomes")
    assert report["status"] == "completed_development_replay"
    assert report["development_evaluation"] is True
    assert report["evaluated_code"] != campaign["code"]
    assert report["campaign_hash"] == before["artifact_hash"]
    assert campaign == before
    # Development mode still rejects mutations to the archived decision inputs.
    Path(campaign["cases"][0]["decision"]["sources"][0]["path"]).write_text("changed")
    with pytest.raises(ValueError, match="source file changed"):
        run_development_campaign(campaign, outcome_root=tmp_path / "outcomes")


def test_counterfactual_policy_cannot_use_unreconstructed_golfer(tmp_path):
    campaign, contests = freeze_example(tmp_path)
    for case, contest in zip(campaign["cases"], contests, strict=True):
        capture = outcome(contest)
        # a and b are observed; introduce an unpicked missing-round candidate.
        # Reuse b's tier/score but change all frozen b selections to this ID.
        unknown = {**capture["players"][1], "player_id": "unknown", "pick_count": 0, "rounds": None}
        capture["players"].append(unknown)
        capture["player_total"] += 1
        base = {k: v for k, v in capture.items() if k not in {"inputs_hash", "artifact_hash"}}
        write_json(Path(case["outcome_path"]), seal_artifact(base))
        # Invoke the case evaluator directly: original frozen campaign policies
        # remain immutable; this tests the score-availability gate itself.
        from src.fantasy.splash.campaign import replay_observed_case

        case_copy = copy.deepcopy(case)
        case_copy["decision"]["features"].append({"player_id": "unknown", "tier_id": 1})
        case_copy["policies"] = {"research": [("unknown",)]}
        with pytest.raises(ValueError, match="lacks rounds"):
            replay_observed_case(case_copy, seal_artifact(base), config=config())
