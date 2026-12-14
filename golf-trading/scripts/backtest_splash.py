"""Audit local Splash evidence or replay a fixed-policy scenario fixture."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from src.fantasy.splash.backtest import aware_timestamp, run_splash_scenario_replay
from src.storage.hashing import stable_hash

AUDIT_FILES = (
    "contest-detail.json",
    "week-manifest.json",
    "pre-tournament.json",
    "splash-results-ledger.json",
)


def audit_archive(root: Path) -> dict[str, Any]:
    """Inventory evidence without interpreting absent files as settled outcomes.

    A post-lock manifest flags insufficient timing evidence, not proof that
    every underlying snapshot leaked. This is a narrow four-file-per-week
    inventory, not an attestation of historical replay readiness.
    """
    if not root.is_dir():
        raise ValueError("archive root must be an existing directory")
    weeks = []
    sources = []
    for directory in sorted(path for path in root.iterdir() if path.is_dir()):
        data = {}
        for name in AUDIT_FILES:
            path = directory / name
            if path.exists():
                raw = path.read_bytes()
                data[name] = json.loads(raw)
                sources.append(
                    {"path": f"{directory.name}/{name}", "sha256": hashlib.sha256(raw).hexdigest()}
                )
        if not data:
            continue
        detail = data.get("contest-detail.json", {})
        contest = detail.get("response_body", detail)
        manifest = data.get("week-manifest.json", {})
        ledger = data.get("splash-results-ledger.json", {})
        forecast = data.get("pre-tournament.json", {})
        forecast = forecast.get("response_body", forecast)
        lock = contest.get("start_date")
        generated = manifest.get("generated_at")
        prelock = None
        if lock and generated:
            try:
                prelock = aware_timestamp(generated) <= aware_timestamp(lock)
            except (ValueError, TypeError):
                pass
        weeks.append(
            {
                "directory": directory.name,
                "contest_id": contest.get("id"),
                "contest_status": contest.get("status"),
                "lock_at": lock,
                "manifest_generated_at": generated,
                "manifest_prelock": prelock,
                "datagolf_last_updated": forecast.get("last_updated"),
                "logged_entries": len(ledger.get("lineup_entries", [])),
                "settled_results": len(ledger.get("results", [])),
                "missing_inventory_files": [name for name in AUDIT_FILES if name not in data],
            }
        )
    summary = {
        "week_directories": len(weeks),
        "unique_contest_ids": len({row["contest_id"] for row in weeks if row["contest_id"]}),
        "logged_entries": sum(row["logged_entries"] for row in weeks),
        "settled_results": sum(row["settled_results"] for row in weeks),
        "postlock_manifests": sum(row["manifest_prelock"] is False for row in weeks),
    }
    artifact = {
        "artifact_type": "splash_backtest_archive_audit",
        "version": "splash-archive-audit-v1",
        "scope": list(AUDIT_FILES),
        "summary": summary,
        "weeks": weeks,
        "source_files": sources,
        "inputs_hash": stable_hash(sources),
        "readiness": "requires_evidence_review",
        "required_for_historical_replay": [
            "verifiable pre-decision forecasts, rules, tier pools and policy freeze",
            "actual final field and payout ladder with provenance",
            "observed opponent picks and contest-scored golfer outcomes",
            "observed settlement to reconcile reconstructed payouts",
        ],
    }
    return {**artifact, "artifact_hash": stable_hash(artifact)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit")
    audit.add_argument("--archive-root", type=Path, required=True)
    replay = commands.add_parser("replay")
    replay.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        artifact = (
            audit_archive(args.archive_root)
            if args.command == "audit"
            else run_splash_scenario_replay(json.loads(args.fixture.read_text()))
        )
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(f"Artifact: {args.output}")


if __name__ == "__main__":
    main()
