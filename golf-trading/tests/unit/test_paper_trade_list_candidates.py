"""list-candidates must show player names, not raw DataGolf IDs.

The candidate rows carry player_id_1/player_id_2 foreign keys, so the names are
always reachable; the listing used to print only the opaque `side` ID, which is
the one command an operator reads a bet off of before placing it.
"""

from __future__ import annotations

from argparse import Namespace
from datetime import UTC, datetime

from scripts.paper_trade import (
    _create_sample_candidate,
    _get_or_create_player,
    run_list_candidates,
)
from src.storage.db import get_session, init_db
from src.storage.models import BetCandidate


def test_list_candidates_prints_both_player_names_for_a_matchup(tmp_path, capsys) -> None:
    database_url = f"sqlite:///{tmp_path / 'paper.db'}"
    init_db(database_url)
    with get_session(database_url) as session:
        _create_sample_candidate(session)

    run_list_candidates(Namespace(database_url=database_url, open_only=False))

    out = capsys.readouterr().out
    assert "player=Scottie Scheffler" in out
    assert "vs=Rory McIlroy" in out
    # The DataGolf ID stays on the line as the provenance anchor.
    assert "side=scheffler" in out


def test_list_candidates_omits_versus_for_one_sided_markets(tmp_path, capsys) -> None:
    database_url = f"sqlite:///{tmp_path / 'paper.db'}"
    init_db(database_url)
    with get_session(database_url) as session:
        candidate = _create_sample_candidate(session)
        player = _get_or_create_player(session, "spaun", "J.J. Spaun")
        session.add(
            BetCandidate(
                tournament_id=candidate.tournament_id,
                market_type="top_10",
                side="spaun",
                player_id_1=player.player_id,
                player_id_2=None,
                book="draftkings",
                fair_prob=0.30,
                book_prob=0.26,
                book_american_odds=280,
                edge_pct=0.04,
                confidence_score=1.0,
                staleness_flag=False,
                inputs_hash="one-sided-listing-test",
                created_at=datetime.now(UTC),
            )
        )

    run_list_candidates(Namespace(database_url=database_url, open_only=False))

    lines = [
        line
        for line in capsys.readouterr().out.splitlines()
        if "market=top_10" in line
    ]
    assert len(lines) == 1
    assert "player=J.J. Spaun" in lines[0]
    # No opponent exists for top_10; the line must not invent one.
    assert "vs=" not in lines[0]


# Note: the `.get(..., candidate.side)` fallback in run_list_candidates is not
# tested here because a dangling player_id_1 cannot be inserted — the
# bet_candidates -> players foreign key is enforced. The fallback stays as cheap
# insurance so one odd row degrades to printing an ID rather than raising a
# KeyError that kills the whole listing mid-review.
