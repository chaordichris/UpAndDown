"""Wiring tests: does generate_portfolios price conservative vs convex legs
correctly for RESIZABLE contests, per src/fantasy/splash/contest_sizing.py?

Uses the existing small "rungood" test fixtures purely as structurally-valid
inputs (they hit the hard-review gate on their own, which we bypass here via
monkeypatch, and produce zero real candidate lineups) — what's under test is
the field-size/payout-ladder selection passed into evaluate_lineup_candidates
for each leg, not portfolio math itself (that's covered by
test_splash_contest_sizing.py and test_splash_portfolio_optimizer.py).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import scripts.generate_splash_portfolios as gsp
from src.fantasy.splash.series import get_series

FIXTURES = Path(__file__).resolve().parents[2] / "docs" / "fixtures" / "splash"
TEST_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "splash"


def _write_contest_fixture(tmp_path: Path, *, resizing_mode: str, filled_entries: int) -> Path:
    payload = json.loads((FIXTURES / "contest-detail.redacted.json").read_text())
    payload["response_body"]["resizing_mode"] = resizing_mode
    payload["response_body"]["entries"]["filled"] = filled_entries
    out = tmp_path / "contest.json"
    out.write_text(json.dumps(payload))
    return out


def _spy_evaluate_lineup_candidates(monkeypatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake(**kwargs):
        calls.append(kwargs)
        return ()

    monkeypatch.setattr(gsp, "_hard_review_items", lambda *args, **kwargs: [])
    # The fixtures' player pool doesn't have enough anchored players per tier
    # to satisfy the real lineup generator (that's exactly why they normally
    # hit the hard-review gate above); stub it out since this test only
    # cares about what gets passed into evaluate_lineup_candidates.
    monkeypatch.setattr(gsp, "generate_tier_valid_lineups", lambda **kwargs: ())
    monkeypatch.setattr(gsp, "generate_projected_tier_valid_lineups", lambda **kwargs: ())
    monkeypatch.setattr(gsp, "evaluate_lineup_candidates", fake)
    return calls


def _generate(contest_fixture: Path, **overrides: Any) -> dict[str, Any]:
    kwargs = dict(
        root=Path(__file__).resolve().parents[2],
        series=get_series("rungood"),
        contest_fixture=contest_fixture,
        player_pools_fixture=TEST_FIXTURES / "rungood-player-pools-by-tier.json",
        datagolf_ranks_fixture=TEST_FIXTURES / "rungood-datagolf-player-ranks.json",
        score_anchors_fixture=TEST_FIXTURES / "rungood-datagolf-score-anchors.json",
        fantasy_projections_fixture=None,
        bankroll_cents=1_000_000,
        simulations=5,
        seed=1,
        max_candidates=50,
        evaluation_batch_size=10,
        lineup_id_prefix="test",
        ownership_concentration=1.0,
        ownership_uncertainty_sd=0.25,
        candidate_generation="deterministic",
    )
    kwargs.update(overrides)
    return gsp.generate_portfolios(**kwargs)


def test_resizable_contest_conservative_leg_prices_off_filled_entries(monkeypatch, tmp_path) -> None:
    calls = _spy_evaluate_lineup_candidates(monkeypatch)
    contest_fixture = _write_contest_fixture(tmp_path, resizing_mode="RESIZABLE", filled_entries=100)

    artifact = _generate(contest_fixture)

    assert artifact["status"] == "generated"
    assert len(calls) == 2
    conservative_call, convex_call = calls

    assert conservative_call["opponent_assumptions"].public_contest_size == 100
    assert convex_call["opponent_assumptions"].public_contest_size == 1112  # contest max_entries

    conservative_total = sum(p.amount_cents for p in conservative_call["payout_ladder"])
    convex_total = sum(p.amount_cents for p in convex_call["payout_ladder"])
    assert conservative_total < convex_total  # scaled down for the smaller assumed field

    assert artifact["contest"]["resizing_mode"] == "RESIZABLE"
    assert artifact["contest"]["conservative_assumed_field_size"] == 100
    assert artifact["contest"]["convex_assumed_field_size"] == 1112


def test_guaranteed_contest_both_legs_price_off_max_entries(monkeypatch, tmp_path) -> None:
    calls = _spy_evaluate_lineup_candidates(monkeypatch)
    contest_fixture = _write_contest_fixture(tmp_path, resizing_mode="GUARANTEED", filled_entries=100)

    artifact = _generate(contest_fixture)

    conservative_call, convex_call = calls
    assert conservative_call["opponent_assumptions"].public_contest_size == 1112
    assert convex_call["opponent_assumptions"].public_contest_size == 1112
    assert conservative_call["payout_ladder"] == convex_call["payout_ladder"]

    assert artifact["contest"]["conservative_assumed_field_size"] == 1112
    assert artifact["contest"]["convex_assumed_field_size"] == 1112


def test_resizable_field_size_fraction_override_applies_to_both_legs(monkeypatch, tmp_path) -> None:
    calls = _spy_evaluate_lineup_candidates(monkeypatch)
    contest_fixture = _write_contest_fixture(tmp_path, resizing_mode="RESIZABLE", filled_entries=100)

    _generate(contest_fixture, resizable_field_size_fraction=0.5)

    conservative_call, convex_call = calls
    expected = round(100 + 0.5 * (1112 - 100))
    assert conservative_call["opponent_assumptions"].public_contest_size == expected
    assert convex_call["opponent_assumptions"].public_contest_size == expected
    assert conservative_call["payout_ladder"] == convex_call["payout_ladder"]
