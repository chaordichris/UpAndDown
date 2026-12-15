import copy
import math
from dataclasses import replace

import pytest

from src.fantasy.splash.decision_evidence import seal_artifact
from src.fantasy.splash.ownership_forecast import (
    OwnershipFitConfig,
    evaluate_ownership,
    fit_ownership,
    ownership_probabilities,
    ownership_scores,
)
from src.fantasy.splash.ownership_identity import IDENTITY_VERSION, OBSERVATION_VERSION


def cfg(**changes):
    return replace(OwnershipFitConfig((0.0, 1.0), 0.0, 1.0, 1.0), **changes)


def players():
    return [
        dict(player_id="s1", datagolf_id="a", tier_id=1, sg_per_round=1.0, splash_datagolf_rank=1),
        dict(
            player_id="s2", datagolf_id="b", tier_id=1, sg_per_round=0.0, splash_datagolf_rank=None
        ),
    ]


def target(event="target", week="2026-08-03", decision="2026-08-05T12:00:00Z"):
    return seal_artifact(
        dict(
            version=IDENTITY_VERSION,
            identity=dict(event_id=event, week_start=week, decision_at=decision),
            players=players(),
            sources=[],
        )
    )


def observation(event="earlier", week="2026-07-13", end="2026-07-19T20:00:00Z", counts=(100, 0)):
    identity = target(event, week, "2026-07-15T12:00:00Z")
    return seal_artifact(
        dict(
            version=OBSERVATION_VERSION,
            status="eligible",
            identity_artifact=identity,
            identity_hash=identity["artifact_hash"],
            event_id=event,
            week_start=week,
            event_end_at=end,
            captured_at="2026-12-14T12:00:00Z",
            evidence_kind="synthetic_contract",
            players=[{**r, "pick_count": c} for r, c in zip(players(), counts, strict=True)],
            submitted_entries=sum(counts),
            max_submitted_lineup_duplicates=2,
        )
    )


def rehash(data):
    return seal_artifact(
        {k: v for k, v in data.items() if k not in {"artifact_hash", "inputs_hash"}}
    )


def test_rank_probabilities_ties_missing_ranks_and_fractional_counts():
    q = ownership_probabilities(players(), "sg_rank", 1)
    assert q == pytest.approx({"a": 2 / 3, "b": 1 / 3})
    assert ownership_probabilities(players(), "splash_rank", 1) == q
    assert ownership_probabilities(players(), "sg_rank", 0) == {"a": 0.5, "b": 0.5}
    tied = players()
    tied[1]["sg_per_round"] = 1
    assert ownership_probabilities(tied, "sg_rank", 3) == {"a": 0.5, "b": 0.5}
    tied[0]["splash_datagolf_rank"] = None
    assert ownership_probabilities(tied, "splash_rank", 3) == {"a": 0.5, "b": 0.5}
    rows = [{**r, "pick_count": c} for r, c in zip(players(), (3, 1), strict=True)]
    score = ownership_scores(rows, {"a": 0.5, "b": 0.5})
    assert score["mean_log_loss"] == pytest.approx(math.log(2))
    assert score["mean_multiclass_brier"] == 0.5
    assert score["mean_total_variation"] == 0.25
    perfect_frequency = ownership_scores(rows, {"a": 0.75, "b": 0.25})
    assert perfect_frequency["mean_multiclass_brier"] == 0.375
    assert perfect_frequency["mean_total_variation"] == 0


def test_closed_form_week_power_posterior_and_count_scale_invariance():
    fit = fit_ownership((observation(),), target(), cfg())
    mass = sum(s["weight"] for s in fit["states"] if s["alpha"] == 1)
    ratio = math.exp(-0.5) * (4 / 3)
    assert mass == pytest.approx(ratio / (1 + ratio))
    assert fit["predicted_probabilities"]["a"] == pytest.approx((1 - mass) * 0.5 + mass * (2 / 3))
    larger = fit_ownership((observation(counts=(1000, 0)),), target(), cfg())
    assert [s["weight"] for s in fit["states"]] == pytest.approx(
        [s["weight"] for s in larger["states"]]
    )
    same_week = fit_ownership((observation(), observation(event="other")), target(), cfg())
    assert [s["weight"] for s in fit["states"]] == pytest.approx(
        [s["weight"] for s in same_week["states"]]
    )
    assert fit["training_week_count"] == 1
    assert fit["late_captured_training_events"] == ["earlier"]
    assert fit["evidence_kind"] == "synthetic_contract"


@pytest.mark.parametrize(
    "change",
    [
        dict(event="target"),
        dict(week="2026-08-03"),
        dict(week="2026-08-10"),
        dict(end="2026-08-05T12:00:00Z"),
    ],
)
def test_target_and_later_data_rejected(change):
    with pytest.raises(ValueError, match="target or later"):
        fit_ownership((observation(**change),), target(), cfg())


@pytest.mark.parametrize(
    "change",
    [
        dict(alpha_grid=()),
        dict(alpha_grid=(0, 0)),
        dict(alpha_grid=(-1, 0)),
        dict(prior_alpha_sd=0),
        dict(prior_alpha_sd=1e-300),
        dict(week_likelihood_weight=0),
    ],
)
def test_invalid_prior_or_grid_rejected(change):
    with pytest.raises(ValueError):
        fit_ownership((observation(),), target(), cfg(**change))


def test_feature_binding_and_duplicate_training_fail_closed():
    event = observation()
    event["players"][0]["sg_per_round"] = 999
    with pytest.raises(ValueError, match="features differ"):
        fit_ownership((rehash(event),), target(), cfg())
    with pytest.raises(ValueError):
        fit_ownership((observation(), observation()), target(), cfg())
    event = observation()
    event["captured_at"] = "2026-07-18T00:00:00Z"
    with pytest.raises(ValueError):
        fit_ownership((rehash(event),), target(), cfg())


def test_evaluation_is_frozen_and_predictive_fields_are_reproducible():
    fit = fit_ownership((observation(),), target(), cfg())
    before = copy.deepcopy(fit)
    observed = observation(
        event="target", week="2026-08-03", end="2026-08-09T20:00:00Z", counts=(3, 1)
    )
    observed["identity_artifact"] = target()
    observed["identity_hash"] = target()["artifact_hash"]
    observed = rehash(observed)
    first = evaluate_ownership(fit, observed, predictive_fields=50, seed=123)
    assert evaluate_ownership(fit, observed, predictive_fields=50, seed=123) == first
    assert first["parameters_refitted"] is False
    assert first["historical_profitability_evidence"] is False
    assert fit == before
    observed["players"][0]["sg_per_round"] = 999
    with pytest.raises(ValueError):
        evaluate_ownership(fit, rehash(observed), predictive_fields=50, seed=123)


@pytest.mark.parametrize(
    "bad", [{"a": 0, "b": 1}, {"a": 0.5, "b": 0.4}, {"a": float("nan"), "b": 0.5}]
)
def test_invalid_probability_tables_rejected(bad):
    with pytest.raises(ValueError):
        ownership_scores([{**r, "pick_count": 1} for r in players()], bad)


def test_observed_event_label_cannot_be_changed_independently_of_identity():
    event = observation()
    event["event_id"] = "relabeled"
    with pytest.raises(ValueError, match="event/week differs"):
        fit_ownership((rehash(event),), target(), cfg())
