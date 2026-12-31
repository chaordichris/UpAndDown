"""Freeze the paper trial, audit captures, register proposals and write scorecards."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from src.config import get_settings
from src.fantasy.splash.calibration import CutCalibrationConfig
from src.fantasy.splash.campaign import SplashCampaignConfig
from src.fantasy.splash.season_trial import (
    OpeningTrialConfig,
    audit_capture,
    freeze_protocol,
    freeze_week,
    render_scorecard,
    summarize_scorecards,
    weekly_scorecard,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("protocol", "audit-capture", "freeze-week", "scorecard", "summary"):
        sub = commands.add_parser(name)
        sub.add_argument("--output", type=Path, required=True)
        if name == "audit-capture":
            sub.add_argument("--week-dir", type=Path, required=True)
        elif name == "freeze-week":
            for key in ("protocol", "capture-audit", "plan", "fit"):
                sub.add_argument(f"--{key}", type=Path, required=True)
        elif name == "scorecard":
            for key in ("packet", "capture"):
                sub.add_argument(f"--{key}", type=Path, required=True)
        elif name == "summary":
            sub.add_argument("--scorecards", type=Path, nargs="+", required=True)
    args = parser.parse_args()

    def read(path):
        return json.loads(path.read_text())

    try:
        markdown = (
            args.output.with_suffix(".md") if args.command in {"scorecard", "summary"} else None
        )
        if args.output.exists() or (markdown is not None and markdown.exists()):
            raise ValueError("immutable artifacts: choose a new output path")
        settings = get_settings().splash
        now = datetime.now(UTC).isoformat()
        if args.command == "protocol":
            root = Path(__file__).resolve().parents[1]
            files = (
                Path(__file__),
                root / "config/settings.yaml",
                root / "src/config.py",
                root / "src/storage/hashing.py",
                root / "scripts/fit_splash_ownership.py",
                root / "scripts/analyze_splash_subscription.py",
                *sorted((root / "src/fantasy/splash").glob("*.py")),
            )
            result = freeze_protocol(
                OpeningTrialConfig(**settings.research_trial), frozen_at=now, code_paths=files
            )
        elif args.command == "audit-capture":
            result = audit_capture(
                args.week_dir,
                max_forecast_age_hours=settings.research_trial["max_forecast_age_hours"],
            )
        elif args.command == "freeze-week":
            result = freeze_week(
                read(args.protocol),
                read(args.capture_audit),
                read(args.plan),
                read(args.fit),
                frozen_at=now,
            )
        elif args.command == "scorecard":
            # Replay/diagnostic settings were byte-bound in the pre-season protocol.
            packet = read(args.packet)
            spec = settings.research_backtest
            result = weekly_scorecard(
                packet,
                read(args.capture),
                replay_config=SplashCampaignConfig(**spec),
                calibration_config=CutCalibrationConfig(**settings.research_calibration),
                predictive_fields=settings.research_ownership["predictive_fields"],
                seed=settings.research_ownership["seed"],
            )
        else:
            result = summarize_scorecards([read(p) for p in args.scorecards])
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x") as stream:
            json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
        if markdown is not None:
            with markdown.open("x") as stream:
                stream.write(render_scorecard(result))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(f"{args.command}: {result.get('status', 'written')} — {args.output}")
    if result.get("status") == "blocked":
        for reason in result["reasons"]:
            print(reason)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
