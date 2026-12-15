"""Earlier-event, week-balanced generalized Bayes cut calibration for research."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import UTC, date, timedelta
from statistics import fmean
from typing import Any

from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.calibration import (
    BinaryForecastObservation,
    CutCalibrationConfig,
    audit_cut_calibration,
    binary_calibration,
)
from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact

FIT_VERSION = "splash-earlier-cut-offset-v1"


@dataclass(frozen=True)
class EarlierCutEvent:
    event_id: str
    week_start: str
    event_end_at: str
    captured_at: str
    observations: tuple[BinaryForecastObservation, ...]
    audit_hash: str
    capture_hash: str
    evidence_kind: str


@dataclass(frozen=True)
class CutCalibrationTarget:
    event_id: str
    week_start: str
    decision_at: str
    decision_hash: str


@dataclass(frozen=True)
class EarlierCalibrationConfig:
    offset_grid: tuple[float, ...]
    prior_sd: float
    week_likelihood_weight: float
    minimum_training_weeks: int
    max_grid_points: int


def earlier_event_from_evidence(
    decision: dict[str, Any], capture: dict[str, Any], config: CutCalibrationConfig
) -> EarlierCutEvent:
    audit = audit_cut_calibration(decision, capture, config)
    if audit["metrics"] is None:
        raise ValueError("training event failed classified-coverage gate")
    lock = aware_timestamp(capture["contest"]["start_date"]).astimezone(UTC)
    week = (lock.date() - timedelta(days=lock.weekday())).isoformat()
    if week != audit["week_start"]:
        raise ValueError("training week differs from verified event timing")
    return EarlierCutEvent(
        audit["event_id"],
        week,
        capture["contest"]["end_date"],
        capture["captured_at"],
        tuple(
            BinaryForecastObservation(row["datagolf_id"], row["probability"], row["outcome"])
            for row in audit["classified_records"]
        ),
        audit["artifact_hash"],
        capture["artifact_hash"],
        audit["evidence_kind"],
    )


def _shift(p: float, offset: float) -> float:
    if p in {0, 1} or offset == 0:
        return p
    z = math.log(p) - math.log1p(-p) + offset
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


def _log_likelihood(row: BinaryForecastObservation, offset: float) -> float:
    p = row.probability
    if p in {0, 1}:
        if p != row.outcome:
            raise ValueError("endpoint forecast contradicts outcome at every offset")
        return 0.0
    z = math.log(p) - math.log1p(-p) + offset
    if row.outcome:
        return -math.log1p(math.exp(-z)) if z >= 0 else z - math.log1p(math.exp(z))
    return -z - math.log1p(math.exp(-z)) if z >= 0 else -math.log1p(math.exp(z))


def fit_earlier_cut_offset(
    events: tuple[EarlierCutEvent, ...],
    *,
    target: CutCalibrationTarget,
    config: EarlierCalibrationConfig,
    mode: str,
) -> dict[str, Any]:
    """Reject target/later events; retrospective capture vintage stays explicit.

    Each week contributes an average Bernoulli log score, multiplied by the
    declared power. This is generalized Bayes, not 143 independent golfers.
    """
    grid = config.offset_grid
    if (
        mode not in {"as_of", "retrospective_development"}
        or type(config.minimum_training_weeks) is not int
        or config.minimum_training_weeks < 1
        or type(config.max_grid_points) is not int
        or config.max_grid_points < 1
        or not grid
        or len(grid) > config.max_grid_points
        or len(set(grid)) != len(grid)
        or list(grid) != sorted(grid)
        or 0 not in grid
        or set(grid) != {-x for x in grid}
        or any(not math.isfinite(x) for x in grid)
        or not math.isfinite(config.prior_sd)
        or config.prior_sd <= 0
        or not math.isfinite(config.week_likelihood_weight)
        or config.week_likelihood_weight <= 0
        or not target.event_id
        or not target.week_start
        or not target.decision_hash
        or len({e.event_id for e in events}) != len(events)
    ):
        raise ValueError("invalid earlier-event calibration specification")

    def monday(value: str) -> date:
        result = date.fromisoformat(value)
        if result.isoformat() != value or result.weekday() != 0:
            raise ValueError("week_start must be an ISO Monday")
        return result

    monday(target.week_start)
    cutoff = aware_timestamp(target.decision_at)
    by_week: dict[str, list[EarlierCutEvent]] = {}
    late_captures = []
    for event in events:
        monday(event.week_start)
        end = aware_timestamp(event.event_end_at)
        captured = aware_timestamp(event.captured_at)
        if end.date() < monday(event.week_start):
            raise ValueError("event end precedes its training week")
        if (
            event.event_id == target.event_id
            or event.week_start >= target.week_start
            or end >= cutoff
        ):
            raise ValueError("target or later event cannot enter training")
        if captured < end:
            raise ValueError("final observations cannot precede event end")
        if captured > cutoff:
            late_captures.append(event.event_id)
            if mode == "as_of":
                raise ValueError("as_of training capture is after the target decision")
        if not event.audit_hash or not event.capture_hash:
            raise ValueError("training provenance hashes are required")
        # Reuse proper-score validation for finite probabilities, binary labels
        # and unique golfer IDs; do not fit thresholds or bins here.
        binary_calibration(event.observations, CutCalibrationConfig((0, 1), 1, 0.5))
        by_week.setdefault(event.week_start, []).append(event)
    prior_logs = []
    try:
        prior_logs = [-0.5 * (x / config.prior_sd) ** 2 for x in grid]
    except OverflowError as error:
        raise ValueError("prior scale is numerically unusable") from error
    if any(not math.isfinite(x) for x in prior_logs):
        raise ValueError("prior scale is numerically unusable")
    fitted = len(by_week) >= config.minimum_training_weeks
    logs = list(prior_logs)
    for i, offset in enumerate(grid):
        scores = [
            fmean(fmean(_log_likelihood(row, offset) for row in e.observations) for e in group)
            for group in by_week.values()
        ]
        if fitted:
            logs[i] += config.week_likelihood_weight * sum(scores)

    def normalize(values: list[float]) -> list[float]:
        if any(not math.isfinite(value) for value in values):
            raise ValueError("nonfinite posterior log weight")
        maximum = max(values)
        weights = [math.exp(x - maximum) for x in values]
        total = sum(weights)
        return [x / total for x in weights]

    posterior = normalize(logs)
    return seal_artifact(
        {
            "artifact_type": "splash_earlier_cut_fit",
            "version": FIT_VERSION,
            "evidence_kind": "synthetic_contract"
            if any(e.evidence_kind == "synthetic_contract" for e in events)
            else "retrospective_development_fit"
            if mode == "retrospective_development"
            else "as_of_research_fit",
            "mode": mode,
            "target": asdict(target),
            "config": asdict(config),
            "training_events": [
                asdict(e) for e in sorted(events, key=lambda e: (e.week_start, e.event_id))
            ],
            "training_week_count": len(by_week),
            "late_captured_training_events": late_captures,
            "point_in_time_training_vintage": not late_captures,
            "status": "fitted_earlier_events"
            if fitted
            else "no_adjustment_insufficient_earlier_weeks",
            "parameters_fitted": fitted,
            "prior_weights": normalize(prior_logs),
            "posterior_weights": posterior,
            "posterior_mean_offset": sum(x * w for x, w in zip(grid, posterior, strict=True))
            if fitted
            else 0,
            "historical_profitability_evidence": False,
            "limitations": [
                "discrete generalized posterior under a week-balanced power likelihood, not calibrated credible uncertainty",
                "classified subsets exclude WD/DQ and unmatched identities non-randomly",
                "retrospective final snapshots can be revised; earlier event dates do not establish as-of data availability",
                "marginal cut calibration only; not coherent joint tournament calibration or a lineup policy",
            ],
        }
    )


def apply_cut_offset(fit: dict[str, Any], probability: float) -> float:
    verify_artifact(fit)
    if fit["version"] != FIT_VERSION or not math.isfinite(probability) or not 0 <= probability <= 1:
        raise ValueError("invalid frozen fit or probability")
    if not fit["parameters_fitted"] or probability in {0, 1}:
        return probability
    return sum(
        w * _shift(probability, x)
        for x, w in zip(fit["config"]["offset_grid"], fit["posterior_weights"], strict=True)
    )


def evaluate_cut_offset(
    fit: dict[str, Any],
    target_decision: dict[str, Any],
    target_capture: dict[str, Any],
    config: CutCalibrationConfig,
) -> dict[str, Any]:
    verify_artifact(fit)
    target = fit["target"]
    if (
        target_decision["artifact_hash"] != target["decision_hash"]
        or target_decision["identity"]["event_id"] != target["event_id"]
        or target_decision["identity"]["decision_at"] != target["decision_at"]
        or target_decision["identity"]["week_start"] != target["week_start"]
    ):
        raise ValueError("evaluation target differs from frozen fit")
    baseline = audit_cut_calibration(target_decision, target_capture, config)
    if baseline["metrics"] is None:
        raise ValueError("evaluation failed classified-coverage gate")
    adjusted = tuple(
        BinaryForecastObservation(
            row["datagolf_id"], apply_cut_offset(fit, row["probability"]), row["outcome"]
        )
        for row in baseline["classified_records"]
    )
    metrics = binary_calibration(adjusted, config)
    return seal_artifact(
        {
            "artifact_type": "splash_earlier_cut_evaluation",
            "version": FIT_VERSION,
            "evidence_kind": "development_calibration_comparison",
            "fit_hash": fit["artifact_hash"],
            "target_audit_hash": baseline["artifact_hash"],
            "baseline": baseline,
            "adjusted_metrics": metrics,
            "brier_delta_vs_vendor": metrics["brier_score"] - baseline["metrics"]["brier_score"],
            "parameters_refitted": False,
            "historical_profitability_evidence": False,
            "limitations": fit["limitations"],
        }
    )
