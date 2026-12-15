import hashlib
import json
from pathlib import Path

import pytest

from src.fantasy.splash.decision_evidence import DECISION_VERSION, seal_artifact
from src.fantasy.splash.joint_readiness import audit_joint_readiness


def case(
    root, *, bound=False, ids=(1, 2), published="2026-07-15 12:00:00 UTC", course="Test Course"
):
    def write(name, data):
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data))
        return {"path": str(p.resolve()), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}

    field = write(
        "datagolf-enrichment/field-updates.json",
        {
            "field": [{"dg_id": i} for i in ids],
            "event_id": 100,
            "event_name": "Test Open",
            "course_name": course,
            "last_updated": published,
            "date_start": "2026-07-16",
        },
    )
    forecast = write(
        "pre-tournament.json", {"event_name": "Test Open", "baseline": [{"dg_id": 1}, {"dg_id": 2}]}
    )
    decomp = write(
        "player-decompositions.json",
        {"course_name": "Test Course", "players": [{"dg_id": 1}, {"dg_id": 2}]},
    )
    outputs = {"field_updates": {"path": field["path"], "hash": field["sha256"]}} if bound else {}
    week = write("week-manifest.json", {"stages": [{"name": "enrich", "outputs": outputs}]})
    decision = seal_artifact(
        {
            "version": DECISION_VERSION,
            "status": "admitted",
            "identity": {
                "directory": str(root),
                "event_id": "slate",
                "contest_id": "contest",
                "rounds": 4,
                "decision_at": "2026-07-15T22:00:00Z",
                "lock_at": "2026-07-16T05:00:00Z",
            },
            "sources": [week, forecast, decomp],
            "features": [{}, {}],
        }
    )
    return decision, Path(field["path"])


def test_legacy_summary_and_complete_future_field_hash_are_distinguished(tmp_path):
    decision, _ = case(tmp_path)
    report = audit_joint_readiness(decision)
    assert report["gates"]["field_membership_matches_forecasts"]
    assert report["gates"]["field_context_and_timing_match"]
    assert not report["gates"]["field_payload_prelock_byte_bound"]
    decision, _ = case(tmp_path, bound=True)
    report = audit_joint_readiness(decision)
    assert report["gates"]["field_payload_prelock_byte_bound"]
    assert not report["gates"]["course_and_cut_evidence_verified"]
    assert not report["ready_for_joint_replay"]
    assert report["historical_profitability_evidence"] is False


@pytest.mark.parametrize("ids", [(1, 3), (1, 1), (1,)])
def test_equal_counts_do_not_prove_membership(tmp_path, ids):
    decision, _ = case(tmp_path, bound=True, ids=ids)
    assert not audit_joint_readiness(decision)["gates"]["field_membership_matches_forecasts"]


@pytest.mark.parametrize(
    "kwargs", [{"course": "Other Course"}, {"published": "2026-07-16 00:00:00 UTC"}]
)
def test_field_context_and_predecision_time_checked(tmp_path, kwargs):
    decision, _ = case(tmp_path, bound=True, **kwargs)
    assert not audit_joint_readiness(decision)["gates"]["field_context_and_timing_match"]


def test_changed_field_bytes_break_binding_and_missing_field_stays_blocked(tmp_path):
    decision, path = case(tmp_path, bound=True)
    path.write_text(path.read_text() + "\n")
    assert not audit_joint_readiness(decision)["gates"]["field_payload_prelock_byte_bound"]
    path.unlink()
    assert not audit_joint_readiness(decision)["gates"]["field_membership_matches_forecasts"]


def test_changed_admitted_source_is_rejected(tmp_path):
    decision, _ = case(tmp_path)
    Path(decision["sources"][1]["path"]).write_text("{}")
    with pytest.raises(ValueError):
        audit_joint_readiness(decision)
