from __future__ import annotations

import copy
import json
import random
from dataclasses import replace
from pathlib import Path
from statistics import fmean

import pytest

from scripts.backtest_splash import audit_archive
from src.fantasy.splash.backtest import (
    binomial_interval,
    empirical_tail_loss,
    run_splash_scenario_replay,
)
from src.fantasy.splash.lineup_simulator import (
    lineup_from_players,
    simulate_lineup_outcomes,
    simulate_lineup_scenarios,
)
from src.fantasy.splash.models import SplashPayout

FIXTURE = Path(__file__).parents[1] / "fixtures/splash/strategy-scenario-replay.json"


@pytest.fixture
def fixture():
    return json.loads(FIXTURE.read_text())


def policies(artifact):
    return {row["policy"]["name"]: row for row in artifact["portfolios"]}


def test_joint_payoffs_distinguish_real_offset_from_same_outcome_clone(fixture):
    result = run_splash_scenario_replay(fixture)
    rows = policies(result)
    attack = rows["attack-plus-cash"]
    offset = rows["attack-plus-offset"]
    clone = rows["attack-plus-clone"]
    assert attack["profit_samples_cents"] == (200, 200, -100, -100)
    assert attack["expected_profit_cents"] == 50
    assert attack["retained_cash_cents"] == 100
    assert offset["profit_samples_cents"] == (100, 100, 100, 100)
    assert offset["profit_variance_cents_squared"] == 0
    assert offset["stabilizer_profitable_given_attack_loss"] == 1
    assert offset["combined_loss_given_attack_loss_cents"] == 0
    assert offset["probability_major_payout"] == 1
    assert offset["probability_solo_first"] == 1
    assert clone["profit_samples_cents"] == (200, 200, -200, -200)
    # Individual profit variances would sum to 20,000. The actual joint
    # variance is 40,000 because these entries fail together, despite no overlap.
    assert clone["profit_variance_cents_squared"] == 40_000
    assert clone["stabilizer_profitable_given_attack_loss"] == 0
    assert clone["combined_loss_given_attack_loss_cents"] == 200
    assert clone["probability_solo_first"] == 0
    assert clone["probability_tied_first"] == 0.5
    assert clone["tail_loss_cents"] == 200
    assert clone["probability_losing_all_fees"] == 0.5
    cash = rows["cash"]
    assert cash["retained_cash_cents"] == 200
    assert cash["expected_profit_cents"] == cash["tail_loss_cents"] == 0
    assert cash["probability_losing_all_fees"] == 0
    assert cash["stabilizer_profitable_given_attack_loss"] is None
    assert result["historical_profitability_evidence"] is False
    assert result == run_splash_scenario_replay(fixture)
    comparisons = {row["policy"]: row for row in result["comparisons"]}
    assert comparisons["attack-plus-offset"]["paired_mean_profit_delta_cents"] == 50
    assert comparisons["attack-plus-offset"]["paired_mc_standard_error_cents"] == pytest.approx(
        (90_000 / 12) ** 0.5
    )
    assert comparisons["attack-plus-offset"]["tail_loss_delta_cents"] == -100


def test_unselected_candidates_and_policy_order_do_not_change_payoffs(fixture):
    before = policies(run_splash_scenario_replay(fixture))
    after_fixture = copy.deepcopy(fixture)
    after_fixture["candidates"].append(
        {
            "lineup_id": "unselected",
            "player_ids": ["b"],
            "entry_fee_cents": 100,
        }
    )
    after_fixture["candidates"].reverse()
    after_fixture["policies"].reverse()
    after = policies(run_splash_scenario_replay(after_fixture))
    for name, row in before.items():
        assert row["inputs_hash"] != after[name]["inputs_hash"]
        assert {key: value for key, value in row.items() if key != "inputs_hash"} == {
            key: value for key, value in after[name].items() if key != "inputs_hash"
        }


@pytest.mark.parametrize(
    ("profits", "tail", "expected"),
    [
        ((-100, -100, 0, 200), 0.25, 100),
        ((-100, -100, 0, 200), 0.625, 80),
        ((-100, 0, 100), 0.5, 100 / 1.5),
        ((10, 20), 1, 0),
        ((-100, 0), 1, 50),
    ],
)
def test_tail_loss_handles_fractional_probability_mass_and_ties(profits, tail, expected):
    assert empirical_tail_loss(profits, tail) == pytest.approx(expected)


def test_no_wins_does_not_produce_a_zero_upper_probability_bound():
    lower, upper = binomial_interval(0, 1000, 0.95)
    assert lower == pytest.approx(0)
    assert 0.003 < upper < 0.004
    lower_all, upper_all = binomial_interval(1000, 1000, 0.95)
    assert lower_all == pytest.approx(1 - upper)
    assert upper_all == pytest.approx(1)


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("evidence_kind", "historical", "not historical"),
        ("forecast_available_at", "2026-07-02T11:00:00Z", "available by decision"),
        ("policy_frozen_at", "2026-07-02T11:00:00Z", "available by decision"),
        ("decision_at", "2026-07-03T00:00:00Z", "before lock"),
        ("decision_at", "2026-07-01T11:00:00", "time zone"),
        ("baseline_policy", "missing", "baseline_policy"),
        ("field_size", 3, "public_field"),
    ],
)
def test_replay_rejects_leakage_ambiguous_times_and_unsupported_evidence(
    fixture, field, value, error
):
    fixture[field] = value
    with pytest.raises(ValueError, match=error):
        run_splash_scenario_replay(fixture)


@pytest.mark.parametrize(
    "mutation",
    [
        "budget",
        "duplicate_selection",
        "unknown_selection",
        "nan",
        "overlap_payouts",
        "fractional_fee",
    ],
)
def test_invalid_money_field_and_policy_inputs_fail_closed(fixture, mutation):
    if mutation == "budget":
        fixture["evaluation_config"]["fee_budget_cents"] = 50
    elif mutation == "duplicate_selection":
        fixture["policies"][1]["stabilizer_ids"] = ["attack"]
    elif mutation == "unknown_selection":
        fixture["policies"][1]["attack_ids"] = ["unknown"]
    elif mutation == "nan":
        fixture["golfer_outcomes"]["a"][0] = float("nan")
    elif mutation == "fractional_fee":
        for row in fixture["candidates"] + fixture["public_field"]:
            row["entry_fee_cents"] = 100.5
    else:
        fixture["payout_ladder"].append({"start_rank": 2, "end_rank": 3, "amount_cents": 50})
    with pytest.raises(ValueError):
        run_splash_scenario_replay(fixture)


def contest_inputs():
    return {
        "lineups": (
            lineup_from_players(lineup_id="volatile", player_ids=("a", "b"), entry_fee_cents=100),
            lineup_from_players(lineup_id="steady", player_ids=("c", "d"), entry_fee_cents=100),
        ),
        "sampled_golfer_outcomes": {"a": (0, 8), "b": (9, 8), "c": (4, 4), "d": (4, 4)},
        "player_tiers": {"a": 1, "b": 2, "c": 1, "d": 2},
        "tier_requirements": {1: 1, 2: 1},
        "drop_worst_count": 1,
        "payout_ladder": (SplashPayout("first", 1, 1, 200, 0, "fixture"),),
        "field_size": 2,
    }


def test_scenario_drop_rule_payout_conservation_and_aggregate_parity():
    inputs = contest_inputs()
    rows = simulate_lineup_scenarios(**inputs)
    assert rows[0].scores == (0, 8)
    assert rows[0].payouts_cents == (200, 0)
    assert rows[1].payouts_cents == (0, 200)
    for index in range(2):
        assert sum(row.payouts_cents[index] for row in rows) == 200
    aggregate = simulate_lineup_outcomes(**inputs, scoring_rules=())
    assert aggregate[0].expected_payout_cents == fmean(rows[0].payouts_cents)
    assert aggregate[0].profit_variance_cents == 10_000
    inputs["drop_worst_count"] = 0
    no_drop = simulate_lineup_scenarios(**inputs)
    assert no_drop[0].payouts_cents == (0, 0)


def test_ties_across_paid_boundary_split_only_occupied_prizes():
    inputs = contest_inputs()
    inputs["sampled_golfer_outcomes"] = {key: (4, 4) for key in ("a", "b", "c", "d")}
    rows = simulate_lineup_scenarios(**inputs)
    assert all(row.payouts_cents == (100, 100) for row in rows)
    inputs["lineups"] = (inputs["lineups"][0], replace(inputs["lineups"][1], lineup_id="volatile"))
    with pytest.raises(ValueError, match="unique"):
        simulate_lineup_scenarios(**inputs)


def test_scenario_provenance_tracks_opponents_even_when_own_payoff_is_unchanged():
    inputs = contest_inputs()
    before = simulate_lineup_scenarios(**inputs)[0]
    inputs["sampled_golfer_outcomes"]["c"] = (5, 5)
    inputs["sampled_golfer_outcomes"]["d"] = (5, 5)
    after = simulate_lineup_scenarios(**inputs)[0]
    assert (before.scores, before.payouts_cents, before.ranks) == (
        after.scores, after.payouts_cents, after.ranks
    )
    assert before.inputs_hash != after.inputs_hash


def test_payout_conservation_and_order_invariance_across_integer_score_fields():
    rng = random.Random(20261213)
    for field_size in range(2, 9):
        # Repeated player selections create identical lineups and frequent ties.
        lineups = tuple(
            lineup_from_players(
                lineup_id=f"entry-{index}",
                player_ids=(f"p{index % 3}", "shared"),
                entry_fee_cents=100,
            )
            for index in range(field_size)
        )
        ladder = tuple(
            SplashPayout(
                str(rank),
                rank,
                rank,
                (field_size - rank) * 100,
                rank,
                "test",
            )
            for rank in range(1, field_size + 1)
        )
        inputs = {
            "lineups": lineups,
            "sampled_golfer_outcomes": {
                key: tuple(rng.randint(-5, 5) for _ in range(40))
                for key in ("p0", "p1", "p2", "shared")
            },
            "player_tiers": {"p0": 1, "p1": 1, "p2": 1, "shared": 2},
            "tier_requirements": {1: 1, 2: 1},
            "drop_worst_count": 1,
            "payout_ladder": ladder,
            "field_size": field_size,
        }
        rows = simulate_lineup_scenarios(**inputs)
        for index in range(40):
            assert sum(row.payouts_cents[index] for row in rows) == pytest.approx(
                sum(payout.amount_cents for payout in ladder)
            )
        inputs["lineups"] = tuple(reversed(lineups))
        reversed_rows = simulate_lineup_scenarios(**inputs)
        assert {row.lineup_id: row for row in rows} == {row.lineup_id: row for row in reversed_rows}


def test_archive_audit_flags_postlock_manifest_without_claiming_underlying_leakage(tmp_path):
    week = tmp_path / "week"
    week.mkdir()
    (week / "contest-detail.json").write_text(
        json.dumps(
            {
                "id": "contest",
                "start_date": "2026-07-02T10:00:00Z",
                "status": "FINALIZED",
            }
        )
    )
    (week / "week-manifest.json").write_text(json.dumps({"generated_at": "2026-07-03T00:00:00Z"}))
    (week / "splash-results-ledger.json").write_text(
        json.dumps(
            {
                "lineup_entries": [{"notes": "do not export operator notes"}],
                "results": [],
            }
        )
    )
    result = audit_archive(tmp_path)
    assert result["summary"] == {
        "week_directories": 1,
        "unique_contest_ids": 1,
        "logged_entries": 1,
        "settled_results": 0,
        "postlock_manifests": 1,
    }
    assert result["readiness"] == "requires_evidence_review"
    assert result["weeks"][0]["manifest_prelock"] is False
    assert "do not export" not in json.dumps(result)
    assert result == audit_archive(tmp_path)
