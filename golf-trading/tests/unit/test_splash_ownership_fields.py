from dataclasses import replace

import pytest

from src.fantasy.splash.decision_evidence import seal_artifact
from src.fantasy.splash.ownership_fields import (
    OwnershipFieldConfig,
    duplication_counts,
    generate_ownership_field,
)
from src.fantasy.splash.ownership_forecast import VERSION


def fit():
    target = seal_artifact(
        {
            "sources": [],
            "players": [
                {
                    "datagolf_id": key,
                    "tier_id": tier,
                    "sg_per_round": sg,
                    "splash_datagolf_rank": None,
                }
                for tier, key, sg in [(1, "a", 1), (1, "b", 0), (2, "c", 1), (2, "d", 0)]
            ],
        }
    )
    return seal_artifact(
        {
            "version": VERSION,
            "target": target,
            "target_identity_hash": target["artifact_hash"],
            "states": [{"family": "sg_rank", "alpha": 1.0, "weight": 1.0}],
        }
    )


def test_rank_copula_preserves_marginals_and_changes_joint_choices():
    cfg = OwnershipFieldConfig(10000, 123, 0)
    independent = generate_ownership_field(fit(), cfg)
    shared = generate_ownership_field(fit(), replace(cfg, shared_quantile_share=1))
    assert shared == generate_ownership_field(fit(), replace(cfg, shared_quantile_share=1))
    assert shared["conditional_tier_probabilities"] == independent["conditional_tier_probabilities"]
    for sample in (independent, shared):
        for key in ("a", "c"):
            assert sum(key in row for row in sample["lineups"]) / cfg.entries == pytest.approx(
                2 / 3, abs=0.02
            )
    assert {tuple(r) for r in shared["lineups"]} == {("a", "c"), ("b", "d")}
    assert len({tuple(r) for r in independent["lineups"]}) == 4
    assert shared["dependence_calibrated"] is False


def test_pairs_count_all_pairs_and_ignore_order():
    assert duplication_counts([["a", "b"], ["b", "a"], ["a", "b"], ["c", "d"]]) == {
        "max_group": 3,
        "duplicate_pairs": 3,
        "unique_lineups": 2,
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"entries": 0},
        {"seed": 1.5},
        {"shared_quantile_share": -1},
        {"shared_quantile_share": float("nan")},
    ],
)
def test_invalid_settings_fail(changes):
    with pytest.raises(ValueError):
        generate_ownership_field(fit(), replace(OwnershipFieldConfig(10, 123, 0), **changes))
