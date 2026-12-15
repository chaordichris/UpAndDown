from dataclasses import replace

import pytest

from src.fantasy.splash.joint_model import (
    JointGolferAnchor,
    JointScoreConfig,
    cut_survivors,
    simulate_joint_prior,
)


def config(**kwargs):
    return replace(JointScoreConfig(4, 2, 2, 8, 0.25, 0.3, 3, 8, 10, (0, 0, 0, 0)), **kwargs)


def run(cfg=None, anchors=None, **overrides):
    data = dict(
        anchors=anchors or tuple(JointGolferAnchor(str(i), 2 - i, 3, 0.5) for i in range(4)),
        expected_field_ids=("0", "1", "2", "3"),
        config=cfg or config(),
        event_id="synthetic",
        snapshot_hash="synthetic-test-snapshot",
        forecast_available_at="2026-01-01T10:00:00Z",
        decision_at="2026-01-01T12:00:00Z",
        lock_at="2026-01-02T12:00:00Z",
    )
    return simulate_joint_prior(**{**data, **overrides})


def test_nested_draw_axes_cut_coherence_and_deterministic_anchor_order():
    first = run()
    anchors = tuple(reversed(tuple(JointGolferAnchor(str(i), 2 - i, 3, 0.5) for i in range(4))))
    assert first == run(anchors=anchors)
    assert first["historical_profitability_evidence"] is False
    assert first["predictive_state"] == "prior_predictive_no_calibration_data_fitted"
    for player in first["score_samples"]:
        assert len(first["score_samples"][player]) == 3
        assert all(len(row) == 8 for row in first["score_samples"][player])
    for outer in range(3):
        for inner in range(8):
            assert sum(first["made_cut"][key][outer][inner] for key in first["made_cut"]) >= 2


def test_cut_keeps_ties_and_does_not_use_independent_flags():
    assert cut_survivors({"a": -4, "b": 0, "c": 0, "d": 1}, 2) == {"a", "b", "c"}
    a = tuple(JointGolferAnchor(str(i), 2 - i, 3, 0) for i in range(4))
    b = tuple(replace(row, make_cut_probability=1) for row in a)
    assert run(anchors=a)["made_cut"] == run(anchors=b)["made_cut"]


def test_inner_count_preserves_parameter_worlds_and_existing_tournaments():
    a, b = run(config(inner_draws=4)), run(config(inner_draws=9))
    assert a["latent_skill_sg"] == b["latent_skill_sg"]
    for key in a["score_samples"]:
        assert a["score_samples"][key] == [row[:4] for row in b["score_samples"][key]]


def test_zero_uncertainty_keeps_datagolf_means_and_full_form_is_persistent():
    result = run(config(prior_skill_sd=0, form_variance_fraction=1))
    for i in range(4):
        key = str(i)
        assert result["latent_skill_sg"][key] == [2 - i] * 3
        for outer in range(3):
            for inner in range(8):
                score = result["score_samples"][key][outer][inner]
                if result["made_cut"][key][outer][inner]:
                    assert score % 4 == 0
                else:
                    assert (score - 16) % 2 == 0


def test_course_to_par_offset_changes_made_and_missed_cut_totals_differently():
    base = run()
    shifted = run(config(round_mean_relative_to_par=(1, 1, 1, 1)))
    assert base["made_cut"] == shifted["made_cut"]
    for key in base["score_samples"]:
        for outer in range(3):
            for inner in range(8):
                delta = (
                    shifted["score_samples"][key][outer][inner]
                    - base["score_samples"][key][outer][inner]
                )
                assert delta == (4 if base["made_cut"][key][outer][inner] else 2)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"expected_field_ids": ("0", "1", "2", "3", "unmapped")},
        {"forecast_available_at": "2026-01-01T13:00:00Z"},
        {"decision_at": "2026-01-03T00:00:00Z"},
        {"decision_at": "2026-01-01T12:00:00"},
    ],
)
def test_incomplete_field_and_late_or_ambiguous_evidence_rejected(kwargs):
    with pytest.raises(ValueError):
        run(**kwargs)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"outer_draws": 0},
        {"cut_top_n": 5},
        {"cut_rounds": 4},
        {"form_variance_fraction": 1.1},
        {"prior_skill_sd": float("nan")},
        {"missed_round_penalty": -1},
        {"round_mean_relative_to_par": (0, 0)},
    ],
)
def test_invalid_model_assumptions_rejected(kwargs):
    with pytest.raises(ValueError):
        run(config(**kwargs))


@pytest.mark.parametrize(
    "change",
    [
        {"skill_scale": -1},
        {"skill_scale": 1.1},
        {"sd_scale": 0},
        {"sd_scale": float("nan")},
        {"cut_top_n": 0},
        {"cut_top_n": 9},
        {"round_mean_relative_to_par": (0,)},
    ],
)
def test_invalid_model_stress_rejected(change):
    from dataclasses import replace

    from src.fantasy.splash.joint_model import JointModelStress, apply_joint_stress

    anchors = (JointGolferAnchor("a", 1, 3, 0.5), JointGolferAnchor("b", 0, 3, 0.5))
    config = JointScoreConfig(4, 2, 1, 8, 0.25, 0.25, 2, 2, 1, (0, 0, 0, 0))
    with pytest.raises(ValueError):
        apply_joint_stress(
            anchors, config, replace(JointModelStress(1, 1, (0, 0, 0, 0), 1), **change)
        )
