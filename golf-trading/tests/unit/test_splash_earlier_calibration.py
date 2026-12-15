import math
from dataclasses import replace

import pytest

from src.fantasy.splash.calibration import BinaryForecastObservation
from src.fantasy.splash.decision_evidence import seal_artifact
from src.fantasy.splash.earlier_calibration import (
    CutCalibrationTarget,
    EarlierCalibrationConfig,
    EarlierCutEvent,
    apply_cut_offset,
    evaluate_cut_offset,
    fit_earlier_cut_offset,
)


def config(**overrides):
    return replace(EarlierCalibrationConfig((-1.0, 0.0, 1.0), 1.0, 1.0, 1, 9), **overrides)


def target(**overrides):
    return replace(
        CutCalibrationTarget("target", "2026-08-03", "2026-08-05T12:00:00Z", "decision-sha"),
        **overrides,
    )


def event(**overrides):
    return replace(
        EarlierCutEvent(
            "earlier",
            "2026-07-13",
            "2026-07-19T20:00:00Z",
            "2026-07-20T12:00:00Z",
            (BinaryForecastObservation("a", 0.5, True),),
            "audit-sha",
            "capture-sha",
            "synthetic_contract",
        ),
        **overrides,
    )


def fit(events=None, **overrides):
    kwargs = dict(target=target(), config=config(), mode="as_of")
    kwargs.update(overrides)
    return fit_earlier_cut_offset((event(),) if events is None else events, **kwargs)


def test_closed_form_generalized_posterior_and_predictive():
    result = fit()
    raw = [math.exp(-0.5 * x * x) / (1 + math.exp(-x)) for x in (-1, 0, 1)]
    expected = [x / sum(raw) for x in raw]
    assert result["posterior_weights"] == pytest.approx(expected)
    assert result["posterior_weights"][2] / result["posterior_weights"][0] == pytest.approx(math.e)
    assert apply_cut_offset(result, 0.5) == pytest.approx(
        sum(w / (1 + math.exp(-x)) for w, x in zip(expected, (-1, 0, 1)))
    )
    assert apply_cut_offset(result, 0) == 0
    assert apply_cut_offset(result, 1) == pytest.approx(1)
    assert result["evidence_kind"] == "synthetic_contract"
    assert result["historical_profitability_evidence"] is False


def test_golfers_and_same_week_events_do_not_inflate_sample_size():
    base = fit()
    duplicated = event(
        observations=tuple(BinaryForecastObservation(str(i), 0.5, True) for i in range(100))
    )
    assert fit((duplicated,))["posterior_weights"] == pytest.approx(base["posterior_weights"])
    same_week = fit((event(), event(event_id="another")))
    assert same_week["training_week_count"] == 1
    assert same_week["posterior_weights"] == pytest.approx(base["posterior_weights"])
    earlier_week = fit(
        (
            event(),
            event(event_id="another", week_start="2026-07-06", event_end_at="2026-07-12T20:00:00Z"),
        )
    )
    assert earlier_week["posterior_mean_offset"] > base["posterior_mean_offset"]


@pytest.mark.parametrize("probability", [0, 0.005, 0.5, 0.999, 1])
def test_insufficient_weeks_keeps_exact_vendor_anchor(probability):
    result = fit(config=config(minimum_training_weeks=2))
    assert result["parameters_fitted"] is False
    assert apply_cut_offset(result, probability) == probability
    assert fit(())["parameters_fitted"] is False


@pytest.mark.parametrize(
    "change",
    [
        {"event_id": "target"},
        {"week_start": "2026-08-03"},
        {"week_start": "2026-08-10"},
        {"event_end_at": "2026-08-05T12:00:00Z", "captured_at": "2026-08-06T00:00:00Z"},
        {"captured_at": "2026-07-18T00:00:00Z"},
        {"audit_hash": ""},
        {"capture_hash": ""},
        {"week_start": "2026-07-14"},
        {"event_end_at": "2026-07-12T00:00:00Z"},
    ],
)
def test_reject_leakage_and_invalid_event_provenance(change):
    with pytest.raises(ValueError):
        fit((event(**change),))


def test_capture_vintage_requires_explicit_retrospective_mode():
    late = event(
        captured_at="2026-12-14T12:00:00Z", evidence_kind="observed_development_diagnostic"
    )
    with pytest.raises(ValueError, match="as_of"):
        fit((late,))
    result = fit((late,), mode="retrospective_development")
    assert result["point_in_time_training_vintage"] is False
    assert result["late_captured_training_events"] == ["earlier"]
    assert result["evidence_kind"] == "retrospective_development_fit"


@pytest.mark.parametrize(
    "change",
    [
        {"offset_grid": (-1, 1)},
        {"offset_grid": (-1, 0, 2)},
        {"offset_grid": (0, 0)},
        {"offset_grid": (-math.inf, 0, math.inf)},
        {"prior_sd": 0},
        {"prior_sd": math.nan},
        {"week_likelihood_weight": 0},
        {"minimum_training_weeks": 0},
        {"max_grid_points": 2},
    ],
)
def test_invalid_fit_controls_rejected(change):
    with pytest.raises(ValueError):
        fit(config=config(**change))


def test_duplicate_event_and_invalid_labels_rejected():
    with pytest.raises(ValueError):
        fit((event(), event()))
    for rows in [
        (),
        (BinaryForecastObservation("a", 0, True),),
        (BinaryForecastObservation("a", 1.1, False),),
        (BinaryForecastObservation("a", 0.5, 1),),
        event().observations * 2,
    ]:
        with pytest.raises(ValueError):
            fit((event(observations=rows),))


def test_frozen_target_binds_entire_decision_before_evaluation():
    changed = seal_artifact(
        {
            "identity": {
                "event_id": "target",
                "week_start": "2026-08-03",
                "decision_at": target().decision_at,
            }
        }
    )
    with pytest.raises(ValueError, match="target differs"):
        evaluate_cut_offset(fit(), changed, {}, None)
    broken = fit()
    broken["posterior_weights"][0] += 0.01
    with pytest.raises(ValueError):
        apply_cut_offset(broken, 0.5)
