from dataclasses import replace

import pytest

from src.fantasy.splash.subscription_economics import (
    SubscriptionSeasonConfig,
    project_subscription_season,
)


def cfg(**changes):
    return replace(SubscriptionSeasonConfig(40, 5, 2000, 42, 27000), **changes)


def test_exact_fixed_profit_and_data_cost_including_cash():
    result = project_subscription_season(((100,),), entry_fees_cents=500, config=cfg())
    assert result["expected_net_after_data_cents"] == -7000
    assert result["annual_entry_fees_cents"] == 100000
    assert result["required_net_contest_roi"] == 0.27
    assert result["modeled_net_contest_roi"] == 0.2
    assert result["probability_recover_data_cost"] == 0
    assert result["p10_net_after_data_cents"] == result["p90_net_after_data_cents"] == -7000
    cash = project_subscription_season(((0,),), entry_fees_cents=0, config=cfg())
    assert cash["expected_net_after_data_cents"] == -27000
    assert cash["modeled_net_contest_roi"] is None
    assert cash["probability_recover_data_cost"] == 0


def test_perfect_within_week_coupling_and_persistent_worlds():
    result = project_subscription_season(
        ((-100,), (100,)), entry_fees_cents=100, config=cfg(data_cost_cents=0)
    )
    assert result["expected_net_after_data_cents"] == 0
    assert result["p10_net_after_data_cents"] == -20000
    assert result["p90_net_after_data_cents"] == 20000
    assert result["probability_recover_data_cost"] == pytest.approx(0.5, abs=0.04)
    # Persistent uncertainty cannot average to zero by drawing worlds each week.
    single = project_subscription_season(
        ((-100,), (100,)), entry_fees_cents=100, config=cfg(data_cost_cents=0, contests_per_week=1)
    )
    assert result["probability_recover_data_cost"] == single["probability_recover_data_cost"]
    assert result["p10_net_after_data_cents"] == 5 * single["p10_net_after_data_cents"]
    assert result["historical_profitability_evidence"] is False


@pytest.mark.parametrize("rows", [(), ((),), ((1,), (1, 2)), ((float("nan"),),), ((-501,),)])
def test_invalid_or_impossible_profit_samples_rejected(rows):
    with pytest.raises(ValueError):
        project_subscription_season(rows, entry_fees_cents=500, config=cfg())


@pytest.mark.parametrize(
    "change",
    [
        {"weeks": 0},
        {"contests_per_week": 0},
        {"trials": 0},
        {"seed": True},
        {"data_cost_cents": -1},
    ],
)
def test_invalid_projection_controls_rejected(change):
    with pytest.raises(ValueError):
        project_subscription_season(((0,),), entry_fees_cents=500, config=cfg(**change))


def test_season_artifact_binds_source_samples_even_when_outputs_are_equal():
    first = project_subscription_season(((0,),), entry_fees_cents=500, config=cfg())
    second = project_subscription_season(((0, 0),), entry_fees_cents=500, config=cfg())
    assert first["expected_net_after_data_cents"] == second["expected_net_after_data_cents"]
    assert first["weekly_profit_samples_hash"] != second["weekly_profit_samples_hash"]
    assert first["artifact_hash"] != second["artifact_hash"]
