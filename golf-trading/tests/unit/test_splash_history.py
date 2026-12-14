from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from src.fantasy.splash.client import SplashPublicFetchResult, SplashReadOnlyClient
from src.fantasy.splash.history import (
    SplashHistoryCaptureConfig,
    _complete_pages,
    capture_final_contest,
    normalize_final_capture,
    reconcile_final_capture,
    settle_published_scoreboard,
)
from src.fantasy.splash.models import SplashPayout
from src.storage.hashing import stable_hash

FIXTURE = Path(__file__).parents[1] / "fixtures/splash/tourchamp-55-final.normalized.json"


@pytest.fixture
def capture():
    return json.loads(FIXTURE.read_text())


def rehash(capture):
    base = {
        key: value for key, value in capture.items() if key not in {"inputs_hash", "artifact_hash"}
    }
    capture["inputs_hash"] = stable_hash(base)
    capture["artifact_hash"] = stable_hash({**base, "inputs_hash": capture["inputs_hash"]})
    return capture


@pytest.mark.parametrize("count,pool", [(1, 10), (2, 101), (3, 2), (7, 400320), (7, 310248)])
def test_published_integer_shares_and_remainder_conserve_prizes(count, pool):
    scores = {str(n): 0 for n in range(count)}
    ladder = (SplashPayout("first", 1, 1, pool, 0, "test"),)
    result = settle_published_scoreboard(scores=scores, payout_ladder=ladder)
    assert {row.payout_cents for row in result.entries} == {pool // count}
    assert result.unallocated_cents == pool % count
    assert sum(row.payout_cents for row in result.entries) + result.unallocated_cents == pool
    assert result == settle_published_scoreboard(
        scores=dict(reversed(list(scores.items()))), payout_ladder=ladder
    )


def test_observed_open_tie_groups_reproduce_whole_cent_allocations():
    fixture = json.loads((FIXTURE.parent / "published-tie-rounding.json").read_text())
    for group in fixture["groups"]:
        result = settle_published_scoreboard(
            scores={str(n): 0 for n in range(group["tie_count"])},
            payout_ladder=(
                SplashPayout(
                    "pooled occupied ranks", 1, 1, group["occupied_prizes_cents"], 0, "test"
                ),
            ),
        )
        assert all(row.payout_cents == group["published_share_cents"] for row in result.entries)
        assert result.unallocated_cents == group["unallocated_cents"]


def test_missing_rounds_are_explicit_unpicked_exceptions_not_invented_scores(capture):
    contest, board, players = raw_sources(capture)
    players["data"].append(
        {
            "playerId": "unpicked-unknown",
            "name": "Unknown golfer",
            "tierId": 1,
            "score": 0,
            "picksCount": 0,
            "playerActivities": {"competing_status": "unknown", "score": 0},
        }
    )
    players["total"] += 1
    normalized = normalize_final_capture(
        contest=contest,
        leaderboard=board,
        players=players,
        captured_at=capture["captured_at"],
        capture_started_at=capture["capture_started_at"],
        sources=capture["sources"],
        capture_config=capture["capture_config"],
        evidence_kind="synthetic_contract",
    )
    assert normalized["players"][-1]["rounds"] is None
    report = reconcile_final_capture(normalized)
    assert report["status"] == "reconciled_with_score_exceptions"
    assert report["independently_reconstructed_golfer_count"] == 30
    assert report["unreconstructed_golfer_exceptions"] == [
        {
            "player_id": "unpicked-unknown",
            "reason": "unpicked_golfer_missing_rounds_not_reconstructible",
        }
    ]
    normalized["players"][-1]["pick_count"] = 1
    with pytest.raises(ValueError, match="missing-round"):
        reconcile_final_capture(rehash(normalized))
    normalized["players"][-1]["pick_count"] = 0
    normalized["entries"][0]["player_ids"][0] = "unpicked-unknown"
    with pytest.raises(ValueError, match="missing-round"):
        reconcile_final_capture(rehash(normalized))


def test_empty_or_partial_rounds_are_not_treated_as_absent(capture):
    capture["players"][0]["rounds"] = []
    capture["version"] = "splash-final-capture-v2"
    with pytest.raises(ValueError, match="coverage"):
        reconcile_final_capture(rehash(capture))


def test_observed_missing_round_subset_is_quarantined_without_scoring(capture):
    subset = json.loads((FIXTURE.parent / "unpicked-missing-rounds.json").read_text())
    capture["version"] = "splash-final-capture-v2"
    capture["players"].extend(subset["players"])
    capture["player_total"] += 3
    report = reconcile_final_capture(rehash(capture))
    assert report["status"] == "reconciled_with_score_exceptions"
    assert report["independently_reconstructed_golfer_count"] == 30
    assert len(report["unreconstructed_golfer_exceptions"]) == 3


def test_observed_55_entry_contest_reproduces_published_settlement(capture):
    assert (
        capture["artifact_hash"]
        == "7d58a66ee05b4423e374cc2691236aebca80e1e59dd946f7cd6c46452bb83b3f"
    )
    result = reconcile_final_capture(capture)
    assert result == reconcile_final_capture(capture)
    assert result["status"] == "reconciled_with_score_exceptions"
    assert result["source_evidence_kind"] == "observed_public_snapshot"
    assert result["entry_count"] == 55
    assert result["golfer_count"] == 30
    assert result["independently_reconstructed_entry_count"] == 54
    assert len(result["source_score_exceptions"]) == 1
    assert result["source_score_exceptions"][0]["pick_count"] == 0
    assert result["source_score_exceptions"][0]["observed_score"] == 192
    assert result["published_payout_total_cents"] == 96_250
    assert result["first_place_tie_count"] == 5
    assert result["unique_submitted_lineups"] == 52
    assert result["max_exact_lineup_duplicates"] == 2
    assert result["checks"]["published_pool_matches"] is True
    assert all(
        not value for key, value in result["checks"].items() if key != "published_pool_matches"
    )
    assert result["historical_strategy_profitability_evidence"] is False
    assert result["prelock_policy_evidence_attached"] is False
    assert result["cash_disbursement_verified"] is False
    # The withdrawn golfer played five holes at +4: four incomplete/missed
    # rounds add 32 points, independently reproducing the official 36.
    withdrawn = next(row for row in capture["players"] if row["name"] == "J.J. Spaun")
    assert withdrawn["rounds"][0] == {"round": 1, "score": 4, "thru": 5}
    assert withdrawn["score"] == 36
    assert sum(row["observed_payout_cents"] == 19_250 for row in capture["entries"]) == 5


def test_modified_capture_fails_hash_verification(capture):
    capture["entries"][0]["observed_payout_cents"] += 1
    with pytest.raises(ValueError, match="hashes"):
        reconcile_final_capture(capture)


@pytest.mark.parametrize(
    "mutation",
    [
        "payout",
        "score",
        "rank",
        "tie",
        "ownership",
        "round_score",
        "pool",
    ],
)
def test_reconciliation_reports_semantic_mismatches_even_when_content_hashes_verify(
    capture, mutation
):
    if mutation == "payout":
        capture["entries"][0]["observed_payout_cents"] += 1
    elif mutation == "score":
        capture["entries"][0]["observed_score"] += 1
    elif mutation == "rank":
        capture["entries"][0]["observed_rank"] += 1
    elif mutation == "tie":
        capture["entries"][0]["observed_tie"] = False
    elif mutation == "ownership":
        capture["players"][0]["pick_count"] += 1
    elif mutation == "round_score":
        capture["players"][0]["rounds"][0]["score"] += 1
    else:
        capture["contest"]["prize_pool"] += 1
    result = reconcile_final_capture(rehash(capture))
    assert result["status"] == "mismatch"


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_entry",
        "missing_player",
        "duplicate_entry",
        "duplicate_player",
        "unknown_golfer",
        "duplicate_pick",
        "wrong_tier",
        "missing_round",
        "duplicate_round",
        "missing_full_round_score",
        "not_final",
        "private",
        "capture_before_lock",
        "naive_timestamp",
        "source_missing",
        "score_type",
        "unsupported_score_rules",
        "bad_hash_digest",
    ],
)
def test_incomplete_or_unsupported_history_is_rejected(capture, mutation):
    if mutation == "missing_entry":
        capture["entries"].pop()
    elif mutation == "missing_player":
        capture["players"].pop()
    elif mutation == "duplicate_entry":
        capture["entries"][1]["entry_id"] = capture["entries"][0]["entry_id"]
    elif mutation == "duplicate_player":
        capture["players"][1]["player_id"] = capture["players"][0]["player_id"]
    elif mutation == "unknown_golfer":
        capture["entries"][0]["player_ids"][0] = "unknown"
    elif mutation == "duplicate_pick":
        capture["entries"][0]["player_ids"][0] = capture["entries"][0]["player_ids"][1]
    elif mutation == "wrong_tier":
        capture["players"][0]["tier_id"] = 2
    elif mutation == "missing_round":
        capture["players"][0]["rounds"].pop()
    elif mutation == "duplicate_round":
        capture["players"][0]["rounds"][1]["round"] = 1
    elif mutation == "missing_full_round_score":
        capture["players"][0]["rounds"][0]["score"] = None
    elif mutation == "not_final":
        capture["contest"]["status"] = "SCHEDULED"
    elif mutation == "private":
        capture["contest"]["is_private"] = True
    elif mutation == "capture_before_lock":
        capture["capture_started_at"] = "2026-08-01T00:00:00Z"
    elif mutation == "naive_timestamp":
        capture["captured_at"] = "2026-12-13T12:00:00"
    elif mutation == "source_missing":
        capture["sources"] = []
    elif mutation == "score_type":
        capture["contest"]["settings"]["scoreType"] = "dollar_winnings"
    elif mutation == "unsupported_score_rules":
        capture["contest"]["rules"] = capture["contest"]["rules"].replace(
            "-1 fantasy", "-2 fantasy"
        )
    else:
        capture["sources"][0]["response_body_hash"] = "not-a-hash"
    with pytest.raises(ValueError):
        reconcile_final_capture(rehash(capture))


def raw_sources(capture):
    contest = copy.deepcopy(capture["contest"])
    for slate in contest["slates"]:
        rounds = slate.pop("round_numbers")
        slate["games"] = [{"state": {"rounds": [{"number": number} for number in rounds]}}]
    entries = [
        {
            "entryId": f"raw-entry-{index}",
            "contestId": contest["id"],
            "slateId": capture["slate_id"],
            "leaderboardType": "CUMULATIVE",
            "score": row["observed_score"],
            "rank": row["observed_rank"] - 1,
            "isTie": row["observed_tie"],
            "payout": row["observed_payout_cents"],
            "payoutInDollars": row["observed_payout_cents"] / 100,
            "username": "Private profile",
            "email": "private@example.test",
            "userId": "private-user",
            "picks": {
                "playerPicks": [
                    {"playerId": key, "isAlternate": False} for key in row["player_ids"]
                ]
            },
        }
        for index, row in enumerate(capture["entries"])
    ]
    players = [
        {
            "playerId": row["player_id"],
            "name": row["name"],
            "tierId": row["tier_id"],
            "score": row["score"],
            "picksCount": row["pick_count"],
            "playerActivities": {"rounds": row["rounds"]},
        }
        for row in capture["players"]
    ]
    return (
        contest,
        {"data": entries, "total": len(entries)},
        {"data": players, "total": len(players)},
    )


def test_normalizer_removes_profiles_and_preserves_rank_and_money_units(capture):
    contest, board, players = raw_sources(capture)
    normalized = normalize_final_capture(
        contest=contest,
        leaderboard=board,
        players=players,
        captured_at=capture["captured_at"],
        capture_started_at=capture["capture_started_at"],
        sources=capture["sources"],
        capture_config=capture["capture_config"],
        evidence_kind="synthetic_contract",
    )
    encoded = json.dumps(normalized)
    assert "private@example.test" not in encoded
    assert "Private profile" not in encoded
    assert "raw-entry-0" not in encoded
    assert normalized["entries"][0]["observed_rank"] == 1
    assert normalized["entries"][0]["observed_payout_cents"] == 19_250
    assert reconcile_final_capture(normalized)["status"] == "reconciled_with_score_exceptions"
    assert normalized["version"] == "splash-final-capture-v3"
    board["data"][0]["payoutInDollars"] = 19_250
    with pytest.raises(ValueError, match="units disagree"):
        normalize_final_capture(
            contest=contest,
            leaderboard=board,
            players=players,
            captured_at=capture["captured_at"],
            capture_started_at=capture["capture_started_at"],
            sources=capture["sources"],
            capture_config=capture["capture_config"],
            evidence_kind="synthetic_contract",
        )


def test_v3_capture_preserves_public_competing_status(capture):
    contest, board, players = raw_sources(capture)
    players["data"][0]["playerActivities"]["competing_status"] = "WD"
    normalized = normalize_final_capture(
        contest=contest,
        leaderboard=board,
        players=players,
        captured_at=capture["captured_at"],
        capture_started_at=capture["capture_started_at"],
        sources=capture["sources"],
        capture_config=capture["capture_config"],
        evidence_kind="synthetic_contract",
    )
    assert normalized["players"][0]["competing_status"] == "WD"


def response(body):
    return SplashPublicFetchResult(
        url="https://public.example.test/contests/c/slates/s",
        params={},
        response_status=200,
        response_body=body,
        response_headers={},
    )


@pytest.mark.parametrize(
    "failure", [None, "total_changed", "duplicate", "empty", "offset", "max_pages"]
)
def test_history_pagination_requires_complete_stable_unique_rows(failure):
    pages = [
        {"data": [{"id": "a"}, {"id": "b"}], "total": 3, "offset": 0},
        {"data": [{"id": "c"}], "total": 3, "offset": 2},
    ]
    if failure == "total_changed":
        pages[1]["total"] = 4
    elif failure == "duplicate":
        pages[1]["data"][0]["id"] = "a"
    elif failure == "empty":
        pages[1]["data"] = []
    elif failure == "offset":
        pages[1]["offset"] = 0
    config = SplashHistoryCaptureConfig(
        "https://public.example.test",
        "https://public.example.test",
        2,
        1 if failure == "max_pages" else 2,
        5,
    )
    calls = []

    def fetch(**kwargs):
        calls.append(kwargs)
        return response(pages[len(calls) - 1])

    if failure:
        with pytest.raises(ValueError):
            _complete_pages(fetch, config=config, label="test", identity_key="id")
    else:
        body, sources = _complete_pages(fetch, config=config, label="test", identity_key="id")
        assert [row["id"] for row in body["data"]] == ["a", "b", "c"]
        assert len(sources) == 2
        assert calls == [{"limit": 2, "offset": 0}, {"limit": 2, "offset": 2}]


def test_historical_public_routes_use_get_without_auth_and_submission_stays_blocked(monkeypatch):
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))

        class Response:
            status_code = 200
            headers = {}

            def raise_for_status(self):
                pass

            def json(self):
                return {"data": [], "total": 0}

        return Response()

    monkeypatch.setattr("httpx.get", get)
    client = SplashReadOnlyClient(
        base_url="https://public.example.test/contests-api",
        leaderboards_base_url="https://public.example.test/leaderboards-api",
    )
    client.fetch_final_players_page(contest_id="c", slate_id="s", limit=100, offset=0)
    client.fetch_final_leaderboard_page(contest_id="c", slate_id="s", limit=100, offset=0)
    assert calls[0][0] == "https://public.example.test/contests-api/contests/c/slates/s/players"
    assert calls[1][0] == "https://public.example.test/leaderboards-api/contests/c/slates/s"
    assert calls[1][1]["params"]["picksSlateId"] == "s"
    for _, kwargs in calls:
        assert "Authorization" not in kwargs["headers"]
        assert "location-token-v2" not in kwargs["headers"]
    for path in ("/contests/c/slates/s", "/contests/c/slates/s/players", "/picks"):
        with pytest.raises(ValueError, match="not allowlisted|Unsafe"):
            client._post_json(path, json_body={})
    with pytest.raises(ValueError, match="Unsafe"):
        client._get_json("/contests/c/slates/s/entries/e/picks", params={})
    assert len(calls) == 2


@pytest.mark.parametrize(
    "changes", [{"is_private": True}, {"is_private": None}, {"status": "SCHEDULED"}]
)
def test_capture_stops_before_reading_entries_for_nonpublic_or_unfinished_contests(
    monkeypatch, changes
):
    class Client:
        def fetch_contest_detail(self, contest_id):
            return response(
                {"id": contest_id, "status": "FINALIZED", "is_private": False, **changes}
            )

        def fetch_final_leaderboard_page(self, **kwargs):
            pytest.fail("nonpublic or unfinished entries must not be requested")

    monkeypatch.setattr(
        "src.fantasy.splash.history.SplashReadOnlyClient", lambda **kwargs: Client()
    )
    config = SplashHistoryCaptureConfig(
        "https://public.example.test", "https://public.example.test", 100, 2, 5
    )
    with pytest.raises(ValueError, match="public|finalized"):
        capture_final_contest("c", config=config)
