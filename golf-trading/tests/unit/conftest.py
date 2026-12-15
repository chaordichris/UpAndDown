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
