"""Tests for Splash contest-series presets (SP-2)."""

from __future__ import annotations

import pytest

from src.fantasy.splash.series import RUNGOOD_SERIES, get_series


def test_get_series_returns_known_preset() -> None:
    assert get_series("rungood") is RUNGOOD_SERIES


def test_get_series_raises_on_unknown_name() -> None:
    with pytest.raises(ValueError, match="unknown contest series"):
        get_series("not-a-real-series")


def test_rungood_series_matches_generator_defaults() -> None:
    assert RUNGOOD_SERIES.name == "rungood"
    assert RUNGOOD_SERIES.max_entries_cap == 33

    conservative = RUNGOOD_SERIES.conservative
    assert conservative.minimum_marginal_ev_cents == 250.0
    assert conservative.max_golfer_exposure_count == 8
    assert conservative.max_shared_players_between_lineups == 3

    convex = RUNGOOD_SERIES.convex
    assert convex.minimum_marginal_ev_cents == 0.0
    assert convex.max_golfer_exposure_count == 14
    assert convex.max_shared_players_between_lineups == 4

    report = RUNGOOD_SERIES.report
    assert report.half_kelly_fraction == 0.5
    assert report.minimum_portfolio_ev_cents == 0.0
    assert report.minimum_ev_to_sd_ratio == 0.05
    assert report.max_ror_probability == 0.05
    assert report.ror_simulations == 2_000
