"""Audit local Splash evidence or replay a fixed-policy scenario fixture."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from src.config import get_settings
from src.fantasy.splash.backtest import aware_timestamp, run_splash_scenario_replay
from src.fantasy.splash.campaign import (
    SplashCampaignConfig,
    freeze_campaign,
    run_development_campaign,
    run_frozen_campaign,
    verify_campaign,
)
from src.fantasy.splash.client import contest_id_from_ref
from src.fantasy.splash.decision_evidence import (
    admit_decision_directory,
    seal_artifact,
    verify_artifact,
)
from src.fantasy.splash.history import (
    SplashHistoryCaptureConfig,
    capture_final_contest,
    reconcile_final_capture,
)
from src.storage.hashing import stable_hash

AUDIT_FILES = (
    "contest-detail.json",
    "week-manifest.json",
    "pre-tournament.json",
    "splash-results-ledger.json",
)

CAMPAIGN_CODE_FILES = (
    "scripts/backtest_splash.py",
    "src/config.py",
    "src/storage/hashing.py",
    "src/ingestion/datagolf.py",
    "src/fantasy/splash/backtest.py",
    "src/fantasy/splash/client.py",
    "src/fantasy/splash/decision_evidence.py",
    "src/fantasy/splash/campaign.py",
    "src/fantasy/splash/history.py",
    "src/fantasy/splash/lineup_simulator.py",
    "src/fantasy/splash/parser.py",
    "src/fantasy/splash/models.py",
    "src/fantasy/splash/mapping.py",
)


def capture_campaign_outcomes(campaign: dict[str, Any]) -> dict[str, Any]:
    """Capture only after the freeze, preserve existing observations, expose no P&L."""
    verify_campaign(campaign)
    config = SplashHistoryCaptureConfig(**campaign["history_capture_config"])
    records = []
    for case in campaign["cases"]:
        identity = case["decision"]["identity"]
        path = Path(case["outcome_path"])
        try:
            cached = path.exists()
            capture = (
                json.loads(path.read_text())
                if cached
                else capture_final_contest(identity["contest_id"], config=config)
            )
            if (
                aware_timestamp(capture["capture_started_at"])
                < aware_timestamp(campaign["frozen_at"])
                or capture["capture_config"] != campaign["history_capture_config"]
                or capture["contest"]["id"] != identity["contest_id"]
            ):
                raise ValueError("outcome capture does not belong to this frozen campaign")
            if reconcile_final_capture(capture)["status"] == "mismatch":
                raise ValueError("published settlement does not reconcile")
            if not cached:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("x") as output:
                    json.dump(capture, output, indent=2, sort_keys=True, allow_nan=False)
                    output.write("\n")
            records.append(
                {
                    "contest_id": identity["contest_id"],
                    "status": "cached" if cached else "captured",
                    "capture_hash": capture["artifact_hash"],
                }
            )
        except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError) as error:
            records.append(
                {"contest_id": identity["contest_id"], "status": "blocked", "reason": str(error)}
            )
        print(f"{identity['contest_id']}: {records[-1]['status']}", flush=True)
    return seal_artifact(
        {
            "artifact_type": "splash_campaign_capture_report",
            "campaign_hash": campaign["artifact_hash"],
            "captures": records,
            "status": "incomplete"
            if any(row["status"] == "blocked" for row in records)
            else "captured",
        }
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
    capture = commands.add_parser("capture-final")
    capture.add_argument("--contest", required=True)
    capture.add_argument("--capture-output", type=Path, required=True)
    reconcile = commands.add_parser("reconcile")
    reconcile.add_argument("--capture", type=Path, required=True)
    admit = commands.add_parser("admit-decisions")
    admit.add_argument("--archive-roots", type=Path, nargs="+", required=True)
    freeze = commands.add_parser("freeze-campaign")
    freeze.add_argument("--decisions", type=Path, required=True)
    freeze.add_argument("--outcome-root", type=Path, required=True)
    for command in ("capture-campaign", "run-campaign"):
        sub = commands.add_parser(command)
        sub.add_argument("--campaign", type=Path, required=True)
    development = commands.add_parser("run-development")
    development.add_argument("--campaign", type=Path, required=True)
    development.add_argument("--outcome-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    exclusive = args.command in {
        "admit-decisions",
        "freeze-campaign",
        "capture-campaign",
        "run-campaign",
        "run-development",
    }
    try:
        if exclusive and args.output.exists():
            raise ValueError("campaign records are immutable; choose a new output path")
        if args.command == "audit":
            artifact = audit_archive(args.archive_root)
        elif args.command == "replay":
            artifact = run_splash_scenario_replay(json.loads(args.fixture.read_text()))
        elif args.command == "reconcile":
            artifact = reconcile_final_capture(json.loads(args.capture.read_text()))
        elif args.command == "admit-decisions":
            settings = get_settings().splash
            if any(not root.is_dir() for root in args.archive_roots):
                raise ValueError("every archive root must exist")
            directories = sorted(
                {
                    path.parent.resolve()
                    for root in args.archive_roots
                    for path in root.rglob("week-manifest.json")
                }
            )
            decisions = [
                admit_decision_directory(
                    path, max_forecast_age_hours=settings.max_fixture_age_hours
                )
                for path in directories
            ]
            artifact = seal_artifact(
                {"artifact_type": "splash_decision_universe", "decisions": decisions}
            )
        elif args.command == "freeze-campaign":
            universe = json.loads(args.decisions.read_text())
            verify_artifact(universe)
            settings = get_settings().splash
            capture_config = SplashHistoryCaptureConfig(
                settings.api_base_url,
                settings.leaderboards_api_base_url,
                settings.history_page_size,
                settings.history_max_pages,
                settings.history_timeout_seconds,
            )
            root = Path(__file__).resolve().parents[1]
            artifact = freeze_campaign(
                universe["decisions"],
                config=SplashCampaignConfig(**settings.research_backtest),
                outcome_root=args.outcome_root,
                code_paths=tuple(root / name for name in CAMPAIGN_CODE_FILES),
                frozen_at=datetime.now(UTC).isoformat(),
                history_capture_config=asdict(capture_config),
            )
        elif args.command == "capture-campaign":
            artifact = capture_campaign_outcomes(json.loads(args.campaign.read_text()))
        elif args.command == "run-campaign":
            artifact = run_frozen_campaign(json.loads(args.campaign.read_text()))
        elif args.command == "run-development":
            artifact = run_development_campaign(
                json.loads(args.campaign.read_text()), outcome_root=args.outcome_root
            )
        else:
            if args.capture_output.resolve() == args.output.resolve():
                raise ValueError("capture and reconciliation outputs must be different paths")
            settings = get_settings().splash
            captured = capture_final_contest(
                contest_id_from_ref(args.contest),
                config=SplashHistoryCaptureConfig(
                    api_base_url=settings.api_base_url,
                    leaderboards_api_base_url=settings.leaderboards_api_base_url,
                    page_size=settings.history_page_size,
                    max_pages=settings.history_max_pages,
                    timeout_seconds=settings.history_timeout_seconds,
                ),
            )
            artifact = reconcile_final_capture(captured)
            args.capture_output.parent.mkdir(parents=True, exist_ok=True)
            args.capture_output.write_text(
                json.dumps(captured, indent=2, sort_keys=True, allow_nan=False) + "\n"
            )
    except (OSError, KeyError, TypeError, ValueError, httpx.HTTPError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x" if exclusive else "w") as output:
        json.dump(artifact, output, indent=2, sort_keys=True, allow_nan=False)
        output.write("\n")
    if args.command == "audit":
        print(json.dumps(artifact["summary"], sort_keys=True))
    elif args.command == "replay":
        print(
            f"{artifact['evidence_kind']}: {len(artifact['portfolios'])} policies; historical evidence: false"
        )
    elif args.command == "admit-decisions":
        print(
            f"{sum(row['status'] == 'admitted' for row in artifact['decisions'])}/{len(artifact['decisions'])} decision directories admitted"
        )
    elif args.command == "freeze-campaign":
        print(f"Frozen: {len(artifact['cases'])} cases, {len(artifact['folds'])} folds")
    elif args.command in {"capture-campaign", "run-campaign", "run-development"}:
        print(artifact["status"])
    else:
        print(
            f"{artifact['status']}: {artifact['entry_count']} entries; "
            f"{artifact['independently_reconstructed_entry_count']} independently scored; "
            f"published payouts {artifact['published_payout_total_cents']} cents"
        )
    print(f"Artifact: {args.output}")
    if artifact.get("status") in {"mismatch", "incomplete"}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
