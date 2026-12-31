import copy
import json
import math
from dataclasses import replace

import pytest

from src.fantasy.splash.decision_evidence import seal_artifact
from src.fantasy.splash.joint_model import JointGolferAnchor, JointScoreConfig, simulate_joint_prior
from src.fantasy.splash.lineup_simulator import lineup_from_players
from src.fantasy.splash.models import SplashPayout
from src.fantasy.splash.research_selector import (
    ResearchContest,
    ResearchSelectionConfig,
    evaluate_research_selection,
    freeze_research_selection,
)


def cfg(**overrides):
    return replace(
        ResearchSelectionConfig(2, 10, 100, 0, 100, 0, 0.5, 200, 100, 1, 20, 0.05), **overrides
    )


def data(seed=1, a=(-10, 10, -10, 10), b=(10, -10, 10, -10)):
    joint = simulate_joint_prior(
        tuple(JointGolferAnchor(key, 0, 3, 0.5) for key in "abcde"),
        expected_field_ids=tuple("abcde"),
        config=JointScoreConfig(4, 2, 2, 8, 0.2, 0.3, 2, 2, seed, (0, 0, 0, 0)),
        event_id="toy",
        snapshot_hash="synthetic-controlled-score-table",
        forecast_available_at="2026-01-01T00:00:00Z",
        decision_at="2026-01-01T01:00:00Z",
        lock_at="2026-01-02T00:00:00Z",
    )
    # Deliberately controlled toy scores isolate settlement/selection math;
    # they are not observations or calibration evidence.
    joint["score_samples"] = {
        key: [list(values[:2]), list(values[2:])]
        for key, values in dict(a=a, b=b, c=(0,) * 4, d=(0,) * 4, e=(0,) * 4).items()
    }
    return rehash(joint)


def rehash(value):
    return seal_artifact(
        {k: v for k, v in value.items() if k not in {"inputs_hash", "artifact_hash"}}
    )


def lineup(key):
    return lineup_from_players(lineup_id=key, player_ids=(key,), entry_fee_cents=100)


def contest():
    return ResearchContest(
        "toy-contest",
        "toy",
        tuple(lineup(k) for k in "cde"),
        (SplashPayout("first", 1, 1, 300, 0, "toy"),),
        {k: 1 for k in "abcde"},
        {1: 1},
        0,
        2,
    )


def freeze(selection=None, config=None, players=None, field=None):
    return freeze_research_selection(
        selection or data(),
        contest=field or contest(),
        candidates=players or (lineup("a"), lineup("b")),
        config=config or cfg(),
        evaluation_seed=2,
    )


def test_complementary_hedge_earns_role_and_joint_payout_is_recomputed():
    plan = freeze()
    assert plan["portfolio_count_searched"] == 4
    assert plan["policies"]["attack_cash"] == ("a",)
    assert plan["policies"]["joint"] == ("a", "b")
    assert plan["policies"]["attack_hedge_or_cash"] == ("a", "b")
    a, h = (
        plan["selection_reports"]["attack_cash"],
        plan["selection_reports"]["attack_hedge_or_cash"],
    )
    assert a["expected_profit_cents"] == 50
    assert a["probability_any_first"] == 0.5
    assert h["expected_profit_cents"] == 100
    assert h["target_probability"] == 1
    assert h["tail_loss_cents"] == 0
    assert (
        plan["selection_hedge_diagnostics"]["conditional_incremental_profit_vs_attack_cash_cents"]
        == 200
    )
    # Cash is the same entry-fee budget and retains everything.
    assert plan["selection_reports"]["cash"]["retained_cash_cents"] == 200


@pytest.mark.parametrize("correlated", [False, True])
def test_search_diagnostic_exposes_hedge_gates_and_full_fee_tail_obstruction(correlated):
    from src.fantasy.splash.search_diagnostics import diagnose_search

    joint = data(b=(-10, 10, -10, 10)) if correlated else data()
    plan = freeze(joint)
    before = copy.deepcopy(plan)
    diagnostic = diagnose_search(
        joint,
        contest=contest(),
        candidates=(lineup("a"), lineup("b")),
        config=cfg(),
        frozen_plan=plan,
    )
    assert len(diagnostic["portfolios"]) == 4
    assert len(diagnostic["hedges"]) == 2
    for hedge in diagnostic["hedges"]:
        assert hedge["sample_tail_obstruction"] is correlated
        assert hedge["hedge_gate_passed"] is not correlated
        assert ("strict_tail_reduction" in hedge["failed_hedge_gates"]) is correlated
    assert plan == before
    assert diagnostic["forced_control_plan"]["diagnostic_forced_entries"] is True


def test_rejection_audit_does_not_hide_negative_entries_or_relax_gates():
    from src.fantasy.splash.search_diagnostics import diagnose_search

    joint = data(a=(10,) * 4, b=(10,) * 4)
    plan = freeze(joint)
    diagnostic = diagnose_search(
        joint,
        contest=contest(),
        candidates=(lineup("a"), lineup("b")),
        config=cfg(),
        frozen_plan=plan,
    )
    paid = [r for r in diagnostic["portfolios"] if r["lineup_ids"]]
    assert len(paid) == 3
    assert all(r["rejection_reasons"] == ["expected_profit_below_floor"] for r in paid)
    assert all(not r["feasible"] for r in paid)
    assert plan["policies"]["attack_cash"] == ()
    assert diagnostic["forced_control_plan"]["policies"]["attack_cash"]
    assert diagnostic["forced_control_plan"]["capital_gate_open"] is False
    with pytest.raises(ValueError, match="differ"):
        diagnose_search(
            joint,
            contest=contest(),
            candidates=(lineup("a"), lineup("b")),
            config=cfg(target_profit_cents=101),
            frozen_plan=plan,
        )


def test_correlated_second_entry_loses_to_cash_and_own_entries_split_ties():
    plan = freeze(data(b=(-10, 10, -10, 10)))
    assert plan["policies"]["joint"] == ("a",)
    assert plan["policies"]["attack_hedge_or_cash"] == ("a",)
    assert plan["selection_hedge_diagnostics"]["hedge_gate_passed"] is False
    assert plan["selection_reports"]["attack_cash"]["expected_profit_cents"] == 50
    # Force a valid frozen pair as a control to check self-competition.
    plan["policies"]["joint"] = ("a", "b")
    report = evaluate_research_selection(rehash(plan), data(2, b=(-10, 10, -10, 10)))
    pair = report["policies"]["joint"]
    assert pair["profit_samples_cents"] == [[100, -200], [100, -200]]
    assert pair["probability_tied_first_only"] == 0.5


def test_evaluation_does_not_reselect_after_attack_reverses():
    plan = freeze(data(a=(-10,) * 4, b=(10,) * 4))
    before = copy.deepcopy(plan)
    result = evaluate_research_selection(
        json.loads(json.dumps(plan)), data(2, a=(10,) * 4, b=(-10,) * 4)
    )
    assert result["policies"]["attack_cash"]["lineup_ids"] == ("a",)
    assert result["policies"]["attack_cash"]["expected_profit_cents"] == -100
    assert result["reselection_performed"] is False
    assert result["historical_profitability_evidence"] is False
    assert plan == before


def test_outer_world_variance_is_separate_from_within_world_randomness():
    report = freeze(data(a=(-10, -10, 10, 10), b=(10, 10, -10, -10)))["selection_reports"][
        "attack_cash"
    ]
    assert report["mean_within_outer_profit_variance"] == 0
    assert report["variance_of_outer_expected_profit_estimates"] == 22500
    assert report["model_profit_variance"] == 22500
    assert report["outer_cluster_profit_mc_standard_error_cents"] == 150
    assert report["outer_cluster_target_mc_standard_error"] == 0.5
    r = freeze()["selection_reports"]["attack_cash"]
    assert math.isclose(
        r["model_profit_variance"],
        r["mean_within_outer_profit_variance"] + r["variance_of_outer_expected_profit_estimates"],
    )


def test_candidates_and_opponent_response_order_do_not_change_selection():
    a = freeze()
    assert a == freeze(players=(lineup("b"), lineup("a")))
    reversed_field = replace(contest(), public_field=tuple(reversed(contest().public_field)))
    b = freeze(field=reversed_field)
    assert a["policies"] == b["policies"]
    assert a["selection_reports"] == b["selection_reports"]


@pytest.mark.parametrize("issue", ["same_seed", "context", "shape", "hash", "policy"])
def test_independent_evaluation_rejects_invalid_or_modified_contracts(issue):
    plan, evaluation = freeze(), data(2)
    if issue == "same_seed":
        evaluation = data(1)
    elif issue == "context":
        evaluation["snapshot_hash"] = "different source"
        evaluation = rehash(evaluation)
    elif issue == "shape":
        evaluation["score_samples"]["a"][0].pop()
        evaluation = rehash(evaluation)
    elif issue == "hash":
        plan["policies"]["joint"] = ()
    else:
        plan["policies"]["attack_cash"] = ("c",)
        plan = rehash(plan)
    with pytest.raises(ValueError):
        evaluate_research_selection(plan, evaluation)


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_portfolios": 2},
        {"max_candidates": 1},
        {"max_entries": 4},
        {"tail_probability": 0},
        {"min_conditional_recovery_cents": 0},
    ],
)
def test_exact_search_and_risk_bounds_are_enforced(overrides):
    with pytest.raises(ValueError):
        freeze(config=cfg(**overrides))


def test_selection_rejects_reused_future_seed_and_duplicate_candidates():
    with pytest.raises(ValueError, match="distinct integers"):
        freeze(data(2))
    with pytest.raises(ValueError, match="unique"):
        freeze(players=(lineup("a"), lineup("a")))


def test_objective_can_prefer_win_probability_over_mean_score_and_over_ev():
    plan = freeze(data(a=(-100, 1, 1, 1), b=(-1, -1, -1, 1)))
    assert plan["policies"]["mean_score_one"] == ("a",)
    assert plan["policies"]["attack_cash"] == ("b",)
    plan = freeze(data(a=(-10, -10, -10, 10), b=(10, 10, 10, -10)))
    assert plan["selection_reports"]["attack_cash"]["expected_profit_cents"] == 125
    assert plan["selection_reports"]["joint"]["expected_profit_cents"] == 100
    assert plan["policies"]["joint"] == ("a", "b")


def test_negative_incremental_ev_hedge_requires_predeclared_cost_allowance():
    scores = data(a=(-10, -10, -10, 10), b=(10, 10, 10, -10))
    assert freeze(scores)["policies"]["attack_hedge_or_cash"] == ("a",)
    allowed = freeze(scores, config=cfg(max_expected_hedge_cost_cents=25))
    assert allowed["policies"]["attack_hedge_or_cash"] == ("a", "b")
    assert (
        allowed["selection_hedge_diagnostics"]["expected_profit_delta_vs_attack_cash_cents"] == -25
    )


def test_paid_hedge_can_fail_on_independent_evaluation_without_reselection():
    plan = freeze()
    result = evaluate_research_selection(plan, data(2, b=(-10, 10, -10, 10)))
    assert result["policies"]["attack_hedge_or_cash"]["lineup_ids"] == ("a", "b")
    assert result["evaluation_hedge_diagnostics"]["hedge_gate_passed"] is False


def test_identical_frozen_controls_have_zero_paired_mc_error():
    result = evaluate_research_selection(freeze(), data(2))
    r = result["policies"]["attack_cash"]
    assert r["paired_target_probability_delta_vs_attack_cash"] == 0
    assert r["paired_target_delta_outer_cluster_mc_se"] == 0
    assert r["paired_profit_delta_outer_cluster_mc_se_cents"] == 0


def test_explicit_model_stress_preserves_source_identity_and_frozen_policies():
    from dataclasses import asdict

    from src.fantasy.splash.joint_model import JointModelStress, apply_joint_stress

    plan = freeze()
    before = copy.deepcopy(plan)
    stress = JointModelStress(0.5, 1.25, (-2, -2, -2, -2), 3)
    evaluation = data(seed=2)
    anchors, config = apply_joint_stress(
        tuple(JointGolferAnchor(**r) for r in evaluation["anchors"]),
        JointScoreConfig(**evaluation["config"]),
        stress,
    )
    # Controlled draws isolate context admission; they do not assert forecasts.
    evaluation["anchors"] = [asdict(a) for a in anchors]
    evaluation["config"] = asdict(config)
    evaluation = rehash(evaluation)
    with pytest.raises(ValueError, match="differ"):
        evaluate_research_selection(plan, evaluation)
    report = evaluate_research_selection(plan, evaluation, model_stress=stress)
    assert report["model_stress"] == asdict(stress)
    assert report["reselection_performed"] is False
    assert plan == before
    assert report["plan_hash"] == plan["artifact_hash"]
    for key in ("snapshot_hash", "event_id", "decision_at"):
        bad = copy.deepcopy(evaluation)
        bad[key] = "changed"
        with pytest.raises(ValueError):
            evaluate_research_selection(plan, rehash(bad), model_stress=stress)
    bad = copy.deepcopy(evaluation)
    bad["anchors"][0]["make_cut_probability"] = 0.1
    with pytest.raises(ValueError):
        evaluate_research_selection(plan, rehash(bad), model_stress=stress)


def test_every_opponent_copying_attack_restores_average_fee_drag():
    field = replace(
        contest(), payout_ladder=(SplashPayout("first", 1, 1, 270, 0, "synthetic-10pct-fee"),)
    )
    plan = freeze(field=field)
    assert plan["policies"]["attack_cash"] == ("a",)
    copies = tuple(replace(row, player_ids=("a",)) for row in field.public_field)
    report = evaluate_research_selection(plan, data(seed=2), stress_public_field=copies)
    attack = report["policies"]["attack_cash"]
    assert attack["expected_profit_cents"] == -10
    assert all(value == -10 for row in attack["profit_samples_cents"] for value in row)
    assert attack["probability_any_first"] == 1
    assert attack["probability_solo_first"] == 0
    assert report["reselection_performed"] is False


def test_broader_search_cli_freezes_both_policy_banks_before_evaluation(tmp_path, monkeypatch):
    import sys
    from dataclasses import asdict
    from types import SimpleNamespace

    from scripts import diagnose_splash_search as cli
    from src.fantasy.splash.campaign import verify_source_files
    from src.fantasy.splash.decision_evidence import verify_artifact

    source = tmp_path / "source"
    source.mkdir()
    selection = data()
    plan = freeze(selection)
    target = seal_artifact({"sources": []})
    fit = seal_artifact(
        {
            "target": target,
            "target_identity_hash": target["artifact_hash"],
            "predicted_probabilities": {"a": 0.4, "b": 0.3, "c": 0.1, "d": 0.1, "e": 0.1},
        }
    )
    fit_path = tmp_path / "fit.json"
    fit_path.write_text(json.dumps(fit))
    fixture = {
        "research_identity_hash": target["artifact_hash"],
        "anchors": selection["anchors"],
        "contest": {"player_tiers": contest().player_tiers, "entry_fee_cents": 100},
        "candidates": [
            {"lineup_id": r.lineup_id, "player_ids": r.player_ids}
            for r in (lineup("a"), lineup("b"))
        ],
        **{
            k: selection[k]
            for k in (
                "expected_field_ids",
                "event_id",
                "forecast_available_at",
                "decision_at",
                "lock_at",
            )
        },
    }
    golf = [
        {
            "name": name,
            "skill_scale": scale,
            "sd_scale": 1,
            "cut_top_n": 2,
            "round_mean_relative_to_par": (0,) * 4,
        }
        for name, scale in [("baseline", 1), ("half_skill", 0.5)]
    ]
    experiment = seal_artifact(
        {"files": [], "fixture": fixture, "specification": {"golf_scenarios": golf}}
    )
    fields = seal_artifact(
        {
            "fields": [
                {
                    "scenario": {"name": "toy"},
                    "public_field": [asdict(r) for r in contest().public_field],
                }
            ]
        }
    )
    for name, artifact in [
        ("experiment-freeze.json", experiment),
        ("frozen-policies.json", plan),
        ("selection-draws.json", selection),
        ("opponent-fields-freeze.json", fields),
    ]:
        (source / name).write_text(json.dumps(artifact))
    monkeypatch.setattr(
        cli,
        "get_settings",
        lambda: SimpleNamespace(
            splash=SimpleNamespace(
                research_selection={"max_candidates": 3, "max_portfolios": 100},
                research_opponents={"max_scenarios": 6},
            )
        ),
    )
    output = tmp_path / "run"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "diagnose",
            "--source-run",
            str(source),
            "--ownership-fit",
            str(fit_path),
            "--experiment-id",
            "toy-broader",
            "--output-root",
            str(output),
        ],
    )
    original = cli.simulate_joint_prior
    calls = 0

    def checked(*args, **kwargs):
        nonlocal calls
        calls += 1
        assert (output / "freeze.json").exists()
        if calls > 1:
            assert (output / "frozen-policies.json").exists()
            assert (output / "forced-controls-plan.json").exists()
        return original(*args, **kwargs)

    monkeypatch.setattr(cli, "simulate_joint_prior", checked)
    cli.main()
    result = json.loads((output / "summary.json").read_text())
    verify_artifact(result)
    assert len(result["scenarios"]) == 2
    assert result["reselection_performed"] is False
    assert result["capital_gate_open"] is False
    assert result["historical_profitability_evidence"] is False
    frozen = json.loads((output / "freeze.json").read_text())
    verify_source_files(frozen["files"])
    with pytest.raises(SystemExit):
        cli.main()
