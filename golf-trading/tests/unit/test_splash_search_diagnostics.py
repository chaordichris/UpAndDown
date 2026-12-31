import copy
import math

import pytest

from src.fantasy.splash.conditional_archive import (
    ConditionalArchiveConfig,
    conditional_archive_fixture,
)
from src.fantasy.splash.search_diagnostics import expand_candidates


def test_expansion_preserves_originals_and_adds_unique_bounded_ownership_swaps(
    splash_conditional_decision,
):
    fixture = conditional_archive_fixture(
        splash_conditional_decision,
        ConditionalArchiveConfig(5, 2, (-2,) * 4, 0.5, (1, 3, 5), 6, 100),
    )
    tiers = fixture["contest"]["player_tiers"]
    probabilities = {key: 0.8 if int(key) % 2 else 0.2 for key in tiers}
    before = copy.deepcopy(fixture)
    result = expand_candidates(fixture, probabilities, max_candidates=12)
    assert len(result) == 12
    rosters = {tuple(sorted(r["player_ids"])) for r in result}
    assert len(rosters) == 12
    assert {tuple(sorted(r["player_ids"])) for r in fixture["candidates"]} <= rosters
    assert any(r["origin"].startswith("ownership_combination") for r in result)
    assert fixture == before
    assert (
        expand_candidates(fixture, dict(reversed(list(probabilities.items()))), max_candidates=12)
        == result
    )
    with pytest.raises(ValueError, match="sum to one"):
        expand_candidates(fixture, {k: 0.7 for k in tiers}, max_candidates=12)
    with pytest.raises(ValueError, match="support"):
        expand_candidates(fixture, probabilities, max_candidates=1)
    with pytest.raises(ValueError, match="positive"):
        expand_candidates(
            fixture, {**probabilities, next(iter(tiers)): math.nan}, max_candidates=12
        )
