import hashlib
import json
from pathlib import Path

import pytest

from src.fantasy.splash.decision_evidence import DECISION_VERSION, seal_artifact


@pytest.fixture
def splash_conditional_decision(tmp_path):
    root = tmp_path
    contest = json.loads(
        (
            Path(__file__).parents[2] / "docs/fixtures/splash/contest-detail.redacted.json"
        ).read_text()
    )["response_body"]
    contest.update(
        id="synthetic",
        entry_fee=500,
        entry_fee_in_dollars=5,
        prize_pool=6000,
        prize_pool_in_dollars=60,
        payout_schedule=[{"label": "1st", "order": 0, "value": "$60.00"}],
        entries={"filled": 12, "max": 12, "max_per_user": 2},
        resizing_mode="GUARANTEED",
    )
    sources = []
    forecasts = [{"dg_id": i, "make_cut": 0.5} for i in range(1, 14)]
    decomps = [{"dg_id": i, "final_pred": 2 - i / 10, "std_deviation": 3} for i in range(1, 14)]
    for name, data in [
        ("contest-detail.json", contest),
        ("pre-tournament.json", {"baseline": forecasts}),
        ("player-decompositions.json", {"players": decomps}),
    ]:
        p = root / name
        p.write_text(json.dumps(data))
        sources.append({"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
    return seal_artifact(
        {
            "version": DECISION_VERSION,
            "status": "admitted",
            "sources": sources,
            "identity": {
                "contest_id": "synthetic",
                "event_id": "event",
                "rounds": 4,
                "entry_fee_cents": 500,
                "forecast_published_at": "2026-01-01T00:00:00Z",
                "decision_at": "2026-01-01T01:00:00Z",
                "lock_at": "2026-01-02T01:00:00Z",
                "missed_round_penalty": 8,
                "drop_worst_count": 0,
            },
            "features": [{"datagolf_id": str(i), "tier_id": (i + 1) // 2} for i in range(1, 13)],
        }
    )


@pytest.fixture
def ownership_case_factory(tmp_path):
    from datetime import timedelta

    from src.fantasy.splash.backtest import aware_timestamp

    def make(
        name="case", week="2026-08-03", start="2026-08-06T05:00:00Z", end="2026-08-09T20:00:00Z"
    ):
        root = tmp_path / name
        root.mkdir()
        capture = json.loads(
            (
                Path(__file__).parents[1] / "fixtures/splash/tourchamp-55-final.normalized.json"
            ).read_text()
        )
        capture["evidence_kind"] = "synthetic_contract"
        capture["contest"].update(id=name, start_date=start, end_date=end)
        capture["contest"]["slates"][0].update(id=name, start_date=start, end_date=end)
        capture["slate_id"] = name
        forecasts = []
        moments = []
        pools = {}
        for i, player in enumerate(capture["players"], 1):
            first, last = player["name"].rsplit(" ", 1)
            provider = f"{last}, {first}"
            forecasts.append(
                {"dg_id": i, "player_name": provider, "country": "ZZZ", "make_cut": 0.5}
            )
            moments.append({"dg_id": i, "player_name": provider, "final_pred": 2 - i / 10})
            pools.setdefault(str(player["tier_id"]), {"response_body": {"data": []}})[
                "response_body"
            ]["data"].append(
                {
                    "playerId": player["player_id"],
                    "name": player["name"],
                    "isPlayerSelectable": True,
                    "attributes": {"country": "SYNTHETIC", "datagolf_rank": None},
                }
            )
        sources = []
        for filename, data in [
            ("pre-tournament.json", {"baseline": forecasts}),
            ("player-decompositions.json", {"players": moments}),
            ("player-pools-by-tier.json", pools),
        ]:
            path = root / filename
            path.write_text(json.dumps(data))
            sources.append(
                {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            )
        lock = aware_timestamp(start)
        decision = seal_artifact(
            {
                "version": DECISION_VERSION,
                "status": "admitted",
                "evidence_kind": "synthetic_contract",
                "sources": sources,
                "features": [],
                "identity": {
                    "contest_id": name,
                    "event_id": name,
                    "week_start": week,
                    "decision_at": (lock - timedelta(hours=1)).isoformat(),
                    "tiers": sorted({p["tier_id"] for p in capture["players"]}),
                },
            }
        )
        capture = seal_artifact(
            {k: v for k, v in capture.items() if k not in {"inputs_hash", "artifact_hash"}}
        )
        path = root / "capture.json"
        path.write_text(json.dumps(capture))
        return decision, path

    return make
