from __future__ import annotations

import pytest

from src.fantasy.splash.contest_sizing import (
    conservative_field_size,
    field_size_at_fraction,
    is_resizable,
    scale_payout_ladder,
)
from src.fantasy.splash.models import SplashContest, SplashPayout, SplashRosterRule


def _roster_rule() -> SplashRosterRule:
    return SplashRosterRule(
        expected_picks_count=6,
        number_of_tiers=6,
        number_per_tier=1,
        drop_worst_count=0,
        metric_name=None,
        score_type="golf_score",
        description=None,
        inputs_hash="roster",
    )


def _contest(
    *,
    resizing_mode: str | None,
    filled_entries: int | None,
    max_entries: int | None,
    payout_ladder: tuple[SplashPayout, ...] = (),
) -> SplashContest:
    return SplashContest(
        splash_id="contest-1",
        name="Test Contest",
        contest_type="player_tier",
        status="SCHEDULED",
        entry_fee_cents=1000,
        entry_fee_dollars=10.0,
        prize_pool_cents=875000,
        prize_pool_dollars=8750.0,
        filled_entries=filled_entries,
        max_entries=max_entries,
        max_entries_per_user=30,
        resizing_mode=resizing_mode,
        payout_ladder=payout_ladder,
        scoring_rules=(),
        roster_rule=_roster_rule(),
        slates=(),
        tiers=(),
        inputs_hash="contest",
    )


def _payout(rank: int, amount_cents: int) -> SplashPayout:
    return SplashPayout(
        label=f"{rank}th",
        start_rank=rank,
        end_rank=rank,
        amount_cents=amount_cents,
        order=rank,
        inputs_hash="payout",
    )


# ---------------------------------------------------------------------------
# is_resizable
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("resizing_mode", "expected"),
    [
        ("RESIZABLE", True),
        ("GUARANTEED", False),
        (None, False),
        ("SOMETHING_ELSE", False),
    ],
)
def test_is_resizable(resizing_mode: str | None, expected: bool) -> None:
    contest = _contest(resizing_mode=resizing_mode, filled_entries=100, max_entries=1000)
    assert is_resizable(contest) == expected


# ---------------------------------------------------------------------------
# conservative_field_size
# ---------------------------------------------------------------------------


def test_conservative_field_size_uses_filled_entries_for_resizable_contest() -> None:
    contest = _contest(resizing_mode="RESIZABLE", filled_entries=148, max_entries=1000)
    assert conservative_field_size(contest, fallback=999) == 148


def test_conservative_field_size_falls_back_to_cap_for_guaranteed_contest() -> None:
    contest = _contest(resizing_mode="GUARANTEED", filled_entries=148, max_entries=1000)
    assert conservative_field_size(contest, fallback=999) == 1000


def test_conservative_field_size_falls_back_to_cap_when_resizable_but_no_fill_count() -> None:
    contest = _contest(resizing_mode="RESIZABLE", filled_entries=None, max_entries=1000)
    assert conservative_field_size(contest, fallback=999) == 1000


def test_conservative_field_size_falls_back_to_fallback_when_no_cap_or_fill() -> None:
    contest = _contest(resizing_mode="RESIZABLE", filled_entries=None, max_entries=None)
    assert conservative_field_size(contest, fallback=42) == 42


def test_conservative_field_size_treats_zero_fill_as_missing() -> None:
    # filled_entries=0 is falsy; a contest with nobody in it yet should not
    # be priced as a zero-opponent field.
    contest = _contest(resizing_mode="RESIZABLE", filled_entries=0, max_entries=1000)
    assert conservative_field_size(contest, fallback=999) == 1000


# ---------------------------------------------------------------------------
# field_size_at_fraction
# ---------------------------------------------------------------------------


def test_field_size_at_fraction_interpolates_between_filled_and_cap() -> None:
    contest = _contest(resizing_mode="RESIZABLE", filled_entries=100, max_entries=1000)
    assert field_size_at_fraction(contest, 0.0, fallback=0) == 100
    assert field_size_at_fraction(contest, 1.0, fallback=0) == 1000
    assert field_size_at_fraction(contest, 0.5, fallback=0) == 550


def test_field_size_at_fraction_is_constant_for_guaranteed_contest() -> None:
    contest = _contest(resizing_mode="GUARANTEED", filled_entries=100, max_entries=1000)
    assert field_size_at_fraction(contest, 0.0, fallback=0) == 1000
    assert field_size_at_fraction(contest, 1.0, fallback=0) == 1000


# ---------------------------------------------------------------------------
# scale_payout_ladder
# ---------------------------------------------------------------------------


def test_scale_payout_ladder_scales_amounts_proportionally() -> None:
    ladder = (_payout(1, 10_000), _payout(2, 5_000))
    scaled = scale_payout_ladder(ladder, assumed_field_size=500, max_entries=1000)
    assert [p.amount_cents for p in scaled] == [5_000, 2_500]
    # rank structure is preserved
    assert [p.label for p in scaled] == ["1th", "2th"]
    assert [p.start_rank for p in scaled] == [1, 2]


def test_scale_payout_ladder_noop_when_assumed_meets_cap() -> None:
    ladder = (_payout(1, 10_000),)
    assert scale_payout_ladder(ladder, assumed_field_size=1000, max_entries=1000) == ladder
    assert scale_payout_ladder(ladder, assumed_field_size=1500, max_entries=1000) == ladder


def test_scale_payout_ladder_noop_when_max_entries_unknown() -> None:
    ladder = (_payout(1, 10_000),)
    assert scale_payout_ladder(ladder, assumed_field_size=10, max_entries=None) == ladder
    assert scale_payout_ladder(ladder, assumed_field_size=10, max_entries=0) == ladder


def test_scale_payout_ladder_changes_inputs_hash() -> None:
    ladder = (_payout(1, 10_000),)
    scaled = scale_payout_ladder(ladder, assumed_field_size=500, max_entries=1000)
    assert scaled[0].inputs_hash != ladder[0].inputs_hash
