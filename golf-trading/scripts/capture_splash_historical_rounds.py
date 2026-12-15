"""Capture explicit prior DataGolf events, or the provider's free Masters sample."""

import argparse
from pathlib import Path

import httpx

from src.config import get_settings
from src.fantasy.splash.historical_rounds import (
    HistoricalRoundCaptureConfig,
    HistoricalRoundRequest,
    capture_rounds,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--events", nargs="+", help="Explicit PGA event_id:calendar_year pairs")
    source.add_argument("--public-sample", action="store_true")
    parser.add_argument("--target-decision-at", required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        requests = (
            (HistoricalRoundRequest(536, 2021),)
            if args.public_sample
            else tuple(HistoricalRoundRequest(*map(int, pair.split(":"))) for pair in args.events)
        )
        settings = get_settings()
        with httpx.Client() as client:
            report = capture_rounds(
                requests,
                output_dir=args.output_root,
                target_decision_at=args.target_decision_at,
                config=HistoricalRoundCaptureConfig(**settings.splash.research_history),
                client=client,
                api_key="" if args.public_sample else settings.secrets.datagolf_api_key,
                public_sample=args.public_sample,
            )
    except (OSError, ValueError, TypeError):
        parser.error(
            "historical capture failed; check arguments and use a new writable output directory"
        )
    for row in report["captures"]:
        print(row["request"], row["status"], row.get("http_status"), row.get("round_count"))
    print(f"Manifest: {args.output_root / 'manifest.json'}")
    if report["status"] != "captured":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
