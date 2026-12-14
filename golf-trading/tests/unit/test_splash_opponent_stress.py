import copy
from dataclasses import replace

import pytest

from src.fantasy.splash.decision_evidence import seal_artifact
from src.fantasy.splash.joint_model import JointGolferAnchor, JointScoreConfig, simulate_joint_prior
from src.fantasy.splash.lineup_simulator import lineup_from_players
from src.fantasy.splash.models import SplashPayout
from src.fantasy.splash.opponent_stress import (
    OpponentStressScenario,
    evaluate_opponent_stress,
    freeze_opponent_stress,
)
from src.fantasy.splash.research_selector import (
    ResearchContest,
    ResearchSelectionConfig,
    freeze_research_selection,
)


def draws(seed):
    return simulate_joint_prior(
        tuple(JointGolferAnchor(k, sg, 0.01, 0.5) for k, sg in [("a", 15), ("b", 0), ("c", -15)]),
        expected_field_ids=("a", "b", "c"),
        config=JointScoreConfig(4, 2, 2, 8, 0, 0, 2, 8, seed, (0, 0, 0, 0)),
        event_id="toy",
        snapshot_hash="synthetic",
        forecast_available_at="2026-01-01T00:00:00Z",
        decision_at="2026-01-01T01:00:00Z",
        lock_at="2026-01-02T00:00:00Z",
    )


def plan():
    def make(key, player):
        return lineup_from_players(lineup_id=key, player_ids=(player,), entry_fee_cents=100)

    contest = ResearchContest(
        "toy-contest",
        "toy",
        tuple(make(f"public-{i}", "c") for i in range(4)),
        (SplashPayout("first", 1, 1, 400, 0, "toy"),),
        {k: 1 for k in "abc"},
        {1: 1},
        0,
        2,
    )
    config = ResearchSelectionConfig(2, 10, 100, 0, 100, 0, 0.5, 200, 100, 1, 20, 0.05)
    return freeze_research_selection(
        draws(1),
        contest=contest,
        candidates=(make("own-a", "a"), make("own-b", "b")),
        config=config,
        evaluation_seed=2,
    )


def scenarios():
    return (
        OpponentStressScenario("uniform", 2, 0, 1, 0),
        OpponentStressScenario("all_chalk", 2, 1, 100, 0),
    )


def freeze(**kwargs):
    values = dict(
        plan=plan(),
        rank_by_player={"a": 1, "b": 2, "c": 3},
        scenarios=scenarios(),
        max_scenarios=4,
        max_field_size=10,
    )
    return freeze_opponent_stress(**{**values, **kwargs})


def test_chalk_duplication_reduces_frozen_attack_without_reselecting():
    frozen = freeze()
    before = copy.deepcopy(frozen)
    result = evaluate_opponent_stress(frozen, draws(2))
    assert result["baseline"]["policies"]["attack_cash"]["target_probability"] == 1
    chalk = next(row for row in result["scenarios"] if row["name"] == "all_chalk")
    assert chalk["max_duplicate_count"] == 4
    assert chalk["evaluation"]["policies"]["attack_cash"]["target_probability"] == 0
    assert chalk["evaluation"]["policies"]["attack_cash"]["expected_profit_cents"] == 0
    assert chalk["evaluation"]["opponent_field_stress"] is True
    assert result["reselection_performed"] is False
    for row in result["scenarios"]:
        for name, ids in frozen["plan"]["policies"].items():
            assert row["evaluation"]["policies"][name]["lineup_ids"] == ids
        assert row["evaluation"]["policies"]["cash"]["expected_profit_cents"] == 0
    assert result["ownership_data_fitted"] is False
    assert result["historical_profitability_evidence"] is False
    assert frozen == before


def test_scenario_order_is_irrelevant_and_public_slot_ids_are_coupled():
    a = freeze()
    b = freeze(scenarios=tuple(reversed(scenarios())))
    assert a == b
    ids = sorted(row["lineup_id"] for row in a["plan"]["contest"]["public_field"])
    for row in a["scenarios"]:
        assert sorted(x["lineup_id"] for x in row["public_field"]) == ids


@pytest.mark.parametrize(
    "case", ["count", "field_size", "ranks", "duplicate_name", "nan", "negative", "empty"]
)
def test_invalid_opponent_assumptions_rejected(case):
    kwargs = {}
    if case == "count":
        kwargs["max_scenarios"] = 1
    elif case == "field_size":
        kwargs["max_field_size"] = 3
    elif case == "ranks":
        kwargs["rank_by_player"] = {"a": 1, "b": 2}
    elif case == "duplicate_name":
        kwargs["scenarios"] = (scenarios()[0], scenarios()[0])
    elif case == "nan":
        kwargs["scenarios"] = (replace(scenarios()[0], concentration=float("nan")),)
    elif case == "negative":
        kwargs["scenarios"] = (replace(scenarios()[0], uncertainty_sd=-1),)
    else:
        kwargs["scenarios"] = ()
    with pytest.raises(ValueError):
        freeze(**kwargs)


def test_wrong_evaluation_seed_and_mutated_stress_receipt_rejected():
    frozen = freeze()
    with pytest.raises(ValueError, match="seed"):
        evaluate_opponent_stress(frozen, draws(1))
    frozen["rank_by_player"]["a"] = 50
    with pytest.raises(ValueError, match="hashes"):
        evaluate_opponent_stress(frozen, draws(2))


def test_stress_cannot_change_field_size_even_when_resealed():
    frozen = freeze()
    frozen["scenarios"][0]["public_field"].pop()
    frozen = seal_artifact(
        {k: v for k, v in frozen.items() if k not in {"inputs_hash", "artifact_hash"}}
    )
    with pytest.raises(ValueError, match="field size"):
        evaluate_opponent_stress(frozen, draws(2))
