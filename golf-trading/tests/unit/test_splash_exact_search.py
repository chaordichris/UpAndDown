from dataclasses import replace

import pytest

from src.fantasy.splash.models import SplashPayout
from tests.unit.test_splash_research_selector import cfg, contest, data, freeze, lineup, rehash


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("prizes", [(300, 0), (151, 51), (0, 0)])
def test_vectorized_settlement_and_entire_plan_match_frozen_reference(seed, prizes):
    import random

    from src.fantasy.splash.exact_search import ExactPayoutEngine, freeze_exact_search
    from src.fantasy.splash.research_selector import _portfolio, _score_bank

    rng = random.Random(seed)
    joint = data()
    joint["score_samples"] = {
        key: [[rng.choice((-2, 0, 2)) for _ in range(2)] for _ in range(2)] for key in "abcde"
    }
    joint = rehash(joint)
    field = replace(
        contest(),
        payout_ladder=tuple(
            SplashPayout(str(i), i + 1, i + 1, amount, i, "test") for i, amount in enumerate(prizes)
        ),
    )
    candidates = (lineup("a"), lineup("b"))
    bank = _score_bank(joint, field, candidates)
    engine = ExactPayoutEngine(joint, field, cfg(), bank)
    for ids in ((), ("a",), ("b",), ("a", "b")):
        assert engine.portfolio(ids) == _portfolio(ids, joint, field, cfg(), bank)
    assert freeze_exact_search(
        joint, contest=field, candidates=candidates, config=cfg(), evaluation_seed=2
    ) == freeze(joint, field=field)


def test_exact_settlement_preserves_full_copy_ties_and_multirank_remainders():
    from src.fantasy.splash.exact_search import ExactPayoutEngine
    from src.fantasy.splash.research_selector import _portfolio, _score_bank

    field = replace(
        contest(),
        public_field=tuple(replace(r, player_ids=("a",)) for r in contest().public_field),
        payout_ladder=(SplashPayout("two", 1, 2, 101, 0, "synthetic"),),
    )
    joint = data(a=(-10,) * 4, b=(-10,) * 4)
    candidates = (lineup("a"), lineup("b"))
    bank = _score_bank(joint, field, candidates)
    engine = ExactPayoutEngine(joint, field, cfg(), bank)
    for ids in ((), ("a",), ("a", "b")):
        report = engine.portfolio(ids)
        assert report == _portfolio(ids, joint, field, cfg(), bank)
        assert report["unallocated_cents_by_scenario"] == [1] * 4
