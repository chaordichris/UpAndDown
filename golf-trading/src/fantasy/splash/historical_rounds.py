"""Bounded, credential-safe historical round captures for retrospective research."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import fmean
from typing import Any

import httpx

from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.decision_evidence import seal_artifact

BASE_URL = "https://feeds.datagolf.com"
VERSION = "splash-historical-rounds-v1"


@dataclass(frozen=True)
class HistoricalRoundRequest:
    event_id: int
    year: int
    tour: str = "pga"


@dataclass(frozen=True)
class HistoricalRoundCaptureConfig:
    timeout_seconds: float
    max_events: int


@dataclass(frozen=True)
class HistoricalRound:
    dg_id: str
    round_number: int
    course_num: int
    course_name: str
    course_par: int
    score: int
    score_relative_to_par: int
    sg_total: float | None


def normalize_rounds(
    payload: dict[str, Any], request: HistoricalRoundRequest, *, target_decision_at: str
) -> dict[str, Any]:
    if (
        str(payload["event_id"]) != str(request.event_id)
        or payload["year"] != request.year
        or payload["tour"] != request.tour
    ):
        raise ValueError("round payload event/year/tour differs from request")
    completed = date.fromisoformat(payload["event_completed"])
    if (
        completed.year != request.year
        or completed >= aware_timestamp(target_decision_at).astimezone(UTC).date()
    ):
        raise ValueError("target or later calendar event cannot enter prior-round evidence")
    rows = []
    ids = set()
    for player in payload["scores"]:
        dg_id = str(player["dg_id"])
        if not dg_id.isdigit() or dg_id in ids:
            raise ValueError("unique numeric DataGolf golfer IDs required")
        ids.add(dg_id)
        for key, value in player.items():
            if not key.startswith("round_") or value is None:
                continue
            if key not in {"round_1", "round_2", "round_3", "round_4"} or not isinstance(
                value, dict
            ):
                raise ValueError("unsupported historical round shape")
            score, par, course = value["score"], value["course_par"], value["course_num"]
            if (
                any(type(x) is not int or x <= 0 for x in (score, par, course))
                or not isinstance(value["course_name"], str)
                or not value["course_name"].strip()
            ):
                raise ValueError(
                    "explicit positive integer score, course par and course ID required"
                )
            sg = value.get("sg_total")
            if sg is not None and (
                isinstance(sg, bool) or not isinstance(sg, (float, int)) or not math.isfinite(sg)
            ):
                raise ValueError("historical strokes gained must be finite or explicitly absent")
            rows.append(
                HistoricalRound(
                    dg_id, int(key[-1]), course, value["course_name"], par, score, score - par, sg
                )
            )
    if not rows:
        raise ValueError("no observed rounds")
    profiles = []
    for course in sorted({r.course_num for r in rows}):
        course_rows = [r for r in rows if r.course_num == course]
        names = {r.course_name for r in course_rows}
        if len(names) != 1:
            raise ValueError("ambiguous course identity")
        for round_number in sorted({r.round_number for r in course_rows}):
            group = [r for r in course_rows if r.round_number == round_number]
            profiles.append(
                {
                    "course_num": course,
                    "course_name": next(iter(names)),
                    "round_number": round_number,
                    "count": len(group),
                    "mean_observed_score_relative_to_par": fmean(
                        r.score_relative_to_par for r in group
                    ),
                }
            )
    return seal_artifact(
        {
            "artifact_type": "splash_historical_round_observations",
            "version": VERSION,
            "request": asdict(request),
            "event_completed_date": completed.isoformat(),
            "target_decision_at": target_decision_at,
            "evidence_kind": "retrospective_observations",
            "golfer_count": len(ids),
            "round_count": len(rows),
            "rounds": [asdict(r) for r in sorted(rows, key=lambda r: (r.dg_id, r.round_number))],
            "descriptive_course_profiles": profiles,
            "joint_course_inputs_admitted": False,
            "historical_profitability_evidence": False,
            "limitations": [
                "calendar completion date is not an exact completion or original availability timestamp",
                "observed raw field means are not field-strength-adjusted course intercepts for DataGolf anchors",
                "completed-round selection and survivor bias; no inferred cut rules or withdrawal labels",
                "retrieved snapshots may include later revisions; no as-traded claim",
            ],
        }
    )


def capture_rounds(
    requests: tuple[HistoricalRoundRequest, ...],
    *,
    output_dir: Path,
    target_decision_at: str,
    config: HistoricalRoundCaptureConfig,
    client: httpx.Client,
    api_key: str,
    public_sample: bool = False,
) -> dict[str, Any]:
    """One call per event, no credential-bearing errors/bodies or automatic retries."""
    aware_timestamp(target_decision_at)
    if (
        not requests
        or type(config.max_events) is not int
        or not 0 < len(requests) <= config.max_events
        or len(set(requests)) != len(requests)
        or not math.isfinite(config.timeout_seconds)
        or config.timeout_seconds <= 0
        or any(
            type(r.event_id) is not int
            or r.event_id <= 0
            or type(r.year) is not int
            or r.year <= 0
            or r.tour != "pga"
            for r in requests
        )
        or (public_sample and requests != (HistoricalRoundRequest(536, 2021),))
        or (not public_sample and not api_key)
    ):
        raise ValueError("invalid bounded historical capture request")
    output_dir.mkdir(parents=True, exist_ok=False)
    captures = []
    started = datetime.now(UTC).isoformat()
    for request in requests:
        endpoint = "/historical-raw-data/sample" if public_sample else "/historical-raw-data/rounds"
        params = (
            {"file_format": "json"}
            if public_sample
            else {**asdict(request), "file_format": "json", "key": api_key}
        )
        record = {
            "request": asdict(request),
            "endpoint": endpoint,
            "source_kind": "provider_public_sample" if public_sample else "authenticated_archive",
        }
        try:
            response = client.get(
                BASE_URL + endpoint,
                params=params,
                timeout=config.timeout_seconds,
                follow_redirects=False,
            )
            record["http_status"] = response.status_code
            if response.status_code != 200:
                record["status"] = (
                    "access_denied" if response.status_code in {401, 403} else "http_failure"
                )
            else:
                # Validate before persisting any response bytes. Server error
                # bodies and request/exception strings can contain credentials.
                payload = response.json()
                normalized = normalize_rounds(
                    payload, request, target_decision_at=target_decision_at
                )
                # Serialize and scan both complete files before opening either;
                # invalid unused values must not leave partial response files.
                raw_text = (
                    json.dumps(
                        payload, indent=2, sort_keys=True, allow_nan=False, ensure_ascii=False
                    )
                    + "\n"
                )
                normalized_text = (
                    json.dumps(
                        normalized, indent=2, sort_keys=True, allow_nan=False, ensure_ascii=False
                    )
                    + "\n"
                )
                if api_key and (api_key in raw_text or api_key in normalized_text):
                    raise ValueError("credential-like content")
                stem = f"{request.tour}-{request.event_id}-{request.year}"
                files = []
                for name, serialized in (
                    (stem + ".json", raw_text),
                    (stem + "-normalized.json", normalized_text),
                ):
                    path = output_dir / name
                    with path.open("x") as stream:
                        stream.write(serialized)
                    files.append(
                        {
                            "path": str(path.resolve()),
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        }
                    )
                record.update(
                    status="captured",
                    normalized_hash=normalized["artifact_hash"],
                    round_count=normalized["round_count"],
                    files=files,
                )
        except httpx.RequestError:
            record["status"] = "transport_failure"
        except (KeyError, TypeError, ValueError, OverflowError):
            record["status"] = "payload_rejected"
        record["captured_at"] = datetime.now(UTC).isoformat()
        captures.append(record)
    report = seal_artifact(
        {
            "artifact_type": "splash_historical_round_capture",
            "version": VERSION,
            "evidence_kind": "retrospective_capture",
            "capture_started_at": started,
            "captured_at": datetime.now(UTC).isoformat(),
            "target_decision_at": target_decision_at,
            "config": asdict(config),
            "captures": captures,
            "status": "captured" if all(r["status"] == "captured" for r in captures) else "blocked",
            "historical_profitability_evidence": False,
        }
    )
    with (output_dir / "manifest.json").open("x") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    return report
