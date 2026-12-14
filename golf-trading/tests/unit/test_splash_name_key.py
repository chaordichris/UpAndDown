"""Name folding for Splash <-> DataGolf matching.

Every case below is a real disagreement observed in the 2026 Rocket Classic
capture, where 9 players failed to map and blocked the weekly preflight gate.
The split matters: orthography folds automatically, identity does not.
"""

from __future__ import annotations

import pytest

from src.fantasy.splash.mapping import name_key


def _datagolf_display(name: str) -> str:
    """DataGolf ships 'Last, First'; the fixture builder flips it before folding."""
    if "," not in name:
        return " ".join(name.split())
    last, first = (part.strip() for part in name.split(",", 1))
    return " ".join(f"{first} {last}".split())


# Splash spelling, DataGolf spelling — these are the same golfer and must fold
# to one key. Pure orthography: no human judgement required.
ORTHOGRAPHIC_MATCHES = [
    ("Nicolai Højgaard", "Hojgaard, Nicolai"),
    ("Rasmus Højgaard", "Hojgaard, Rasmus"),
    ("Thorbjørn Olesen", "Olesen, Thorbjorn"),
    ("Hao-Tong Li", "Li, Haotong"),
    ("Jordan L. Smith", "Smith, Jordan"),
    ("J.T. Poston", "Poston, J.T."),
    ("Ludvig Åberg", "Aberg, Ludvig"),
    ("Seamus Power", "Power, Séamus"),
    ("Rory McIlroy", "McIlroy, Rory"),
]


@pytest.mark.parametrize(("splash", "datagolf"), ORTHOGRAPHIC_MATCHES)
def test_orthographic_variants_fold_to_the_same_key(splash: str, datagolf: str) -> None:
    assert name_key(splash) == name_key(_datagolf_display(datagolf))


# Nicknames are a different name, not a different spelling. Folding these
# automatically would mean the system asserting an identity nobody checked, so
# they must stay unmatched and go through an explicit rank override.
NICKNAME_PAIRS = [
    ("Matthew McCarty", "McCarty, Matt"),
    ("Zachary Bauchou", "Bauchou, Zach"),
    ("Nicolas Echavarria", "Echavarria, Nico"),
    ("Kris Ventura", "Ventura, Kristoffer"),
]


@pytest.mark.parametrize(("splash", "datagolf"), NICKNAME_PAIRS)
def test_nicknames_are_deliberately_not_folded(splash: str, datagolf: str) -> None:
    assert name_key(splash) != name_key(_datagolf_display(datagolf))


# Distinct golfers must never collide, or the builder would pick a wrong
# single candidate instead of raising a review item.
DISTINCT_PAIRS = [
    ("Nicolai Højgaard", "Rasmus Højgaard"),
    ("Tom Kim", "Si Woo Kim"),
    ("Jordan Smith", "Jordan Spieth"),
    ("Scottie Scheffler", "Adam Scott"),
    ("Matt Fitzpatrick", "Alex Fitzpatrick"),
]


@pytest.mark.parametrize(("first", "second"), DISTINCT_PAIRS)
def test_distinct_players_do_not_collide(first: str, second: str) -> None:
    assert name_key(first) != name_key(second)


def test_folding_is_idempotent() -> None:
    for splash, _ in ORTHOGRAPHIC_MATCHES:
        assert name_key(name_key(splash)) == name_key(splash)


def test_single_letter_tokens_are_dropped_symmetrically() -> None:
    # "L." carries no identity once both sides are folded the same way.
    assert name_key("Jordan L. Smith") == "jordan smith"
    # But "J.T." survives as a two-letter token rather than collapsing the name
    # to a bare surname, which would collide with any other Poston.
    assert name_key("J.T. Poston") == "jt poston"
    assert name_key("J.T. Poston") != name_key("Sam Poston")


def test_the_rank_fixture_builder_uses_this_exact_function() -> None:
    """The builder used to keep a byte-identical private copy.

    Both sides of a match key have to fold identically, so a drifting duplicate
    silently breaks every mapping at once.
    """
    from scripts.build_splash_datagolf_rank_fixture import _name_key

    assert _name_key is name_key
