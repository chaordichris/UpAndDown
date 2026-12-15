"""Audit joint-model field/course evidence without inventing missing inputs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.campaign import verify_source_files
from src.fantasy.splash.decision_evidence import (
    DECISION_VERSION,
    datagolf_timestamp,
    seal_artifact,
    verify_artifact,
)
from src.fantasy.splash.mapping import name_key


def audit_joint_readiness(decision: dict[str, Any]) -> dict[str, Any]:
    verify_artifact(decision)
    if decision["version"] != DECISION_VERSION or decision["status"] != "admitted":
        raise ValueError("joint readiness requires current admitted decision inputs")
    verify_source_files(decision["sources"])
    root = Path(decision["identity"]["directory"])
    files = {Path(row["path"]).name: Path(row["path"]) for row in decision["sources"]}
    sources = list(decision["sources"])

    def supplemental(path: Path) -> Any:
        raw = path.read_bytes()
        sources.append({"path": str(path.resolve()), "sha256": hashlib.sha256(raw).hexdigest()})
        return json.loads(raw)

    week = json.loads(files["week-manifest.json"].read_text())
    outputs = next(row["outputs"] for row in week["stages"] if row["name"] == "enrich")
    forecast = json.loads(files["pre-tournament.json"].read_text())
    decompositions = json.loads(files["player-decompositions.json"].read_text())
    prediction_ids = [str(row["dg_id"]) for row in forecast["baseline"]]
    decomposition_ids = [str(row["dg_id"]) for row in decompositions["players"]]
    gates = {
        "forecast_decomposition_identity_sets_match": len(prediction_ids)
        == len(set(prediction_ids))
        and len(decomposition_ids) == len(set(decomposition_ids))
        and set(prediction_ids) == set(decomposition_ids),
        "field_membership_matches_forecasts": False,
        "field_context_and_timing_match": False,
        "field_payload_prelock_byte_bound": False,
        "course_and_cut_evidence_verified": False,
    }
    notes = []
    field_count = None
    field_claim = None
    path = root / "datagolf-enrichment/field-updates.json"
    if path.exists():
        field = supplemental(path)
        ids = [str(row["dg_id"]) for row in field["field"]]
        field_count = len(ids)
        gates["field_membership_matches_forecasts"] = len(ids) == len(set(ids)) and set(ids) == set(
            prediction_ids
        )
        decision_at = aware_timestamp(decision["identity"]["decision_at"])
        try:
            gates["field_context_and_timing_match"] = (
                name_key(field["event_name"]) == name_key(forecast["event_name"])
                and name_key(field["course_name"]) == name_key(decompositions["course_name"])
                and datagolf_timestamp(field["last_updated"]) <= decision_at
                and str(field["date_start"])
                == aware_timestamp(decision["identity"]["lock_at"]).date().isoformat()
            )
        except (ValueError, KeyError, TypeError):
            notes.append("field_context_or_timestamp_unusable")
        record = outputs.get("field_updates")
        gates["field_payload_prelock_byte_bound"] = bool(
            record
            and Path(record["path"]).resolve() == path.resolve()
            and record["hash"] == sources[-1]["sha256"]
        )
        field_claim = {
            "datagolf_event_id": str(field["event_id"]),
            "course_name": field["course_name"],
            "published_at": field["last_updated"],
        }
        if not gates["field_payload_prelock_byte_bound"]:
            notes.append(
                "legacy field summary/counts do not bind the complete membership payload; current SHA is not prelock attestation"
            )
    else:
        notes.append("field_payload_missing")
    # No course estimator or supported cut-rule evidence is admitted yet. A
    # positive field gate cannot silently authorize guessed course/cut inputs.
    notes.append("course estimator and supported cut-rule evidence not yet admitted")
    return seal_artifact(
        {
            "artifact_type": "splash_joint_input_readiness",
            "version": "splash-joint-readiness-v1",
            "evidence_kind": "local_archive_audit",
            "decision_hash": decision["artifact_hash"],
            "identity": decision["identity"],
            "gates": gates,
            "ready_for_joint_replay": all(gates.values()),
            "forecast_count": len(prediction_ids),
            "decomposition_count": len(decomposition_ids),
            "field_count": field_count,
            "priced_mapping_count": len(decision["features"]),
            "field_claim": field_claim,
            "notes": notes,
            "sources": sources,
            "historical_profitability_evidence": False,
            "limitations": [
                "local timestamp/hash claims, not independent timestamp attestation",
                "membership at the archived snapshot is not proof of no later field changes",
                "full Splash identity/ownership coverage remains a separate gate",
            ],
        }
    )
