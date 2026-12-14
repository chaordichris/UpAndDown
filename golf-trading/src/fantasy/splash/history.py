"""Capture and reconcile published final Splash results, not strategy returns."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.client import SplashPublicFetchResult, SplashReadOnlyClient
from src.fantasy.splash.lineup_simulator import (
    lineup_from_players,
    score_lineup,
    settle_scoreboard,
)
from src.fantasy.splash.models import SplashPayout, SplashScoreSettlement
from src.fantasy.splash.parser import parse_contest_detail
from src.storage.hashing import stable_hash

CAPTURE_VERSION = "splash-final-capture-v3"
RECONCILIATION_VERSION = "splash-published-settlement-v2"
ALLOCATION_RULE = "equal-tie-share-floor-cents-v1"


@dataclass(frozen=True)
class SplashPublishedSettlement:
    entries: tuple[SplashScoreSettlement, ...]
    ladder_total_cents: int
    unallocated_cents: int


def settle_published_scoreboard(
    *, scores: dict[str, float], payout_ladder: tuple[SplashPayout, ...]
) -> SplashPublishedSettlement:
    """Research-only integer allocations; keep live fractional EV math unchanged.

    Each tie group shares the prizes for its occupied ranks. Integer division
    floors each nonnegative share; the leftover cents remain unallocated.
    No ordering or entrant identity determines who gets a remainder cent.
    """
    if any(type(row.amount_cents) is not int for row in payout_ladder):
        raise ValueError("published settlement requires integer-cent prizes")
    if any(row.end_rank > len(scores) for row in payout_ladder):
        raise ValueError("final payout ladder extends beyond the observed field")
    settled = settle_scoreboard(scores=scores, payout_ladder=payout_ladder)
    shares = {}
    for row in settled:
        if row.rank not in shares:
            last = row.rank + row.tie_count - 1
            pool = sum(
                max(0, min(last, prize.end_rank) - max(row.rank, prize.start_rank) + 1)
                * prize.amount_cents
                for prize in payout_ladder
            )
            shares[row.rank] = pool // row.tie_count
    entries = tuple(replace(row, payout_cents=shares[row.rank]) for row in settled)
    total = sum(row.amount_cents * (row.end_rank - row.start_rank + 1) for row in payout_ladder)
    return SplashPublishedSettlement(
        entries, total, total - sum(row.payout_cents for row in entries)
    )


@dataclass(frozen=True)
class SplashHistoryCaptureConfig:
    api_base_url: str
    leaderboards_api_base_url: str
    page_size: int
    max_pages: int
    timeout_seconds: float


def _source(result: SplashPublicFetchResult, label: str) -> dict[str, Any]:
    return {
        "label": label,
        "url": result.url,
        "params": result.params,
        "response_body_hash": stable_hash(result.response_body),
    }


def _complete_pages(
    fetch: Callable[..., SplashPublicFetchResult],
    *,
    config: SplashHistoryCaptureConfig,
    label: str,
    identity_key: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    sources = []
    total = None
    ids: set[str] = set()
    for _ in range(config.max_pages):
        offset = len(rows)
        result = fetch(limit=config.page_size, offset=offset)
        body = result.response_body
        page = body["data"]
        if type(body["total"]) is not int or body["total"] <= 0:
            raise ValueError(f"{label}: total must be a positive integer")
        if total is not None and total != body["total"]:
            raise ValueError(f"{label}: total changed during capture")
        total = body["total"]
        if body.get("offset") != offset or not isinstance(page, list) or not page:
            raise ValueError(f"{label}: incomplete or misaligned page")
        for row in page:
            identity = row[identity_key]
            if not isinstance(identity, str) or not identity or identity in ids:
                raise ValueError(f"{label}: missing or duplicate row identity")
            ids.add(identity)
        rows.extend(page)
        sources.append(_source(result, label))
        if len(rows) > total:
            raise ValueError(f"{label}: rows exceed declared total")
        if len(rows) == total:
            return {"data": rows, "total": total}, sources
    raise ValueError(f"{label}: page limit reached before a complete capture")


def capture_final_contest(
    contest_id: str,
    *,
    config: SplashHistoryCaptureConfig,
) -> dict[str, Any]:
    """Fetch only public GET views; drop all entrant profiles before persistence."""
    if (
        config.page_size <= 0
        or config.max_pages <= 0
        or config.timeout_seconds <= 0
        or not math.isfinite(config.timeout_seconds)
    ):
        raise ValueError("capture limits and timeout must be positive")
    started = datetime.now(UTC).isoformat()
    client = SplashReadOnlyClient(
        base_url=config.api_base_url,
        leaderboards_base_url=config.leaderboards_api_base_url,
        timeout=config.timeout_seconds,
    )
    detail = client.fetch_contest_detail(contest_id)
    body = detail.response_body
    if body["id"] != contest_id or body.get("status") != "FINALIZED":
        raise ValueError("historical capture requires the requested finalized contest")
    if body.get("is_private") is not False:
        raise ValueError("historical capture requires an explicitly public contest")
    if len(body.get("slates", [])) != 1:
        raise ValueError("v1 historical reconciliation supports a single slate")
    slate_id = body["slates"][0]["id"]
    leaderboard, board_sources = _complete_pages(
        lambda **kwargs: client.fetch_final_leaderboard_page(
            contest_id=contest_id,
            slate_id=slate_id,
            **kwargs,
        ),
        config=config,
        label="leaderboard",
        identity_key="entryId",
    )
    players, player_sources = _complete_pages(
        lambda **kwargs: client.fetch_final_players_page(
            contest_id=contest_id,
            slate_id=slate_id,
            **kwargs,
        ),
        config=config,
        label="players",
        identity_key="playerId",
    )
    return normalize_final_capture(
        contest=body,
        leaderboard=leaderboard,
        players=players,
        captured_at=datetime.now(UTC).isoformat(),
        capture_started_at=started,
        sources=[_source(detail, "contest"), *board_sources, *player_sources],
        capture_config=asdict(config),
        evidence_kind="observed_public_snapshot",
    )


def normalize_final_capture(
    *,
    contest: dict[str, Any],
    leaderboard: dict[str, Any],
    players: dict[str, Any],
    captured_at: str,
    capture_started_at: str,
    sources: list[dict[str, Any]],
    capture_config: dict[str, Any],
    evidence_kind: str,
) -> dict[str, Any]:
    """Normalize source schemas and pseudonymize entries; retain no user profiles.

    Raw response digests identify the live responses; the normalized bundle's
    separate hashes verify its replay content after profiles are removed.
    """
    if evidence_kind not in {"observed_public_snapshot", "synthetic_contract"}:
        raise ValueError("unsupported capture evidence kind")
    if contest.get("is_private") is not False or contest.get("status") != "FINALIZED":
        raise ValueError("normalization requires an explicitly public finalized contest")
    aware_timestamp(captured_at)
    aware_timestamp(capture_started_at)
    selected = {
        key: contest[key]
        for key in (
            "id",
            "name",
            "contest_type",
            "status",
            "is_private",
            "entry_fee",
            "entry_fee_in_dollars",
            "prize_pool",
            "prize_pool_in_dollars",
            "entries",
            "start_date",
            "end_date",
            "rules",
            "roster_requirements",
            "settings",
            "tier_rules_settings",
            "payout_schedule",
            "resizing_mode",
        )
    }
    selected["slates"] = [
        {
            **{key: slate.get(key) for key in ("id", "name", "status", "start_date", "end_date")},
            "round_numbers": sorted(
                {
                    row["number"]
                    for game in slate.get("games", [])
                    for row in (game.get("state") or {}).get("rounds", [])
                }
            ),
        }
        for slate in contest["slates"]
    ]
    slate_id = selected["slates"][0]["id"]
    entries = []
    for row in leaderboard["data"]:
        if (
            row["contestId"] != contest["id"]
            or row["slateId"] != slate_id
            or row["leaderboardType"] != "CUMULATIVE"
        ):
            raise ValueError("leaderboard row belongs to another contest, slate, or scoring scope")
        if Decimal(str(row["payoutInDollars"])) * 100 != row["payout"]:
            raise ValueError("leaderboard payout units disagree")
        picks = row["picks"]["playerPicks"]
        if any(pick.get("isAlternate") is True for pick in picks):
            raise ValueError("alternate-pick scoring is unsupported")
        entries.append(
            {
                "entry_id": stable_hash({"contest": contest["id"], "entry": row["entryId"]}),
                "player_ids": [pick["playerId"] for pick in picks],
                "observed_score": row["score"],
                "observed_rank": row["rank"] + 1,
                "observed_tie": row["isTie"],
                "observed_payout_cents": row["payout"],
            }
        )
    normalized_players = [
        {
            "player_id": row["playerId"],
            "name": row["name"],
            "tier_id": row["tierId"],
            "score": row["score"],
            "pick_count": row["picksCount"],
            "competing_status": row["playerActivities"].get("competing_status"),
            "rounds": [
                {key: item.get(key) for key in ("round", "score", "thru")}
                for item in row["playerActivities"]["rounds"]
            ]
            if "rounds" in row["playerActivities"]
            else None,
        }
        for row in players["data"]
    ]
    base = {
        "artifact_type": "splash_final_capture",
        "version": CAPTURE_VERSION,
        "evidence_kind": evidence_kind,
        "capture_started_at": capture_started_at,
        "captured_at": captured_at,
        "capture_config": capture_config,
        "sources": sources,
        "contest": selected,
        "slate_id": slate_id,
        "entries": entries,
        "entry_total": leaderboard["total"],
        "players": normalized_players,
        "player_total": players["total"],
        "redaction": "entrant profiles removed; entry IDs replaced by contest-scoped SHA-256",
    }
    artifact = {**base, "inputs_hash": stable_hash(base)}
    return {**artifact, "artifact_hash": stable_hash(artifact)}


def _verify_capture(capture: dict[str, Any]) -> None:
    base = {
        key: value for key, value in capture.items() if key not in {"artifact_hash", "inputs_hash"}
    }
    if (
        capture.get("version")
        not in {CAPTURE_VERSION, "splash-final-capture-v1", "splash-final-capture-v2"}
        or stable_hash(base) != capture.get("inputs_hash")
        or stable_hash({**base, "inputs_hash": capture["inputs_hash"]})
        != capture.get("artifact_hash")
    ):
        raise ValueError("capture version or content hashes do not verify")
    if capture["evidence_kind"] not in {"observed_public_snapshot", "synthetic_contract"}:
        raise ValueError("unsupported capture evidence kind")
    if {row["label"] for row in capture["sources"]} != {"contest", "leaderboard", "players"}:
        raise ValueError("capture must record contest, leaderboard, and player sources")
    for source in capture["sources"]:
        digest = source["response_body_hash"]
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise ValueError("source response hashes must be SHA-256 digests")


def reconcile_final_capture(capture: dict[str, Any]) -> dict[str, Any]:
    """Reconstruct entry scores, ownership, competition ranks and published payouts.

    Incomplete picks retain their source score only for ranking and settlement;
    every such exception is explicit. This does not establish a pre-lock policy
    or verify that funds were disbursed to entrants.
    """
    _verify_capture(capture)
    contest = parse_contest_detail(capture["contest"])
    rules = contest.roster_rule
    if (
        contest.status != "FINALIZED"
        or capture["contest"].get("is_private") is not False
        or contest.entry_fee_cents <= 0
        or contest.contest_type != "player_tier"
        or rules.score_type != "golf_score"
        or len(contest.slates) != 1
        or rules.expected_picks_count != rules.number_of_tiers * rules.number_per_tier
        or rules.number_per_tier <= 0
        or not 0 <= rules.drop_worst_count < rules.expected_picks_count
    ):
        raise ValueError("unsupported or non-final contest scoring contract")
    lock = aware_timestamp(capture["contest"]["start_date"])
    if (
        not lock
        <= aware_timestamp(capture["capture_started_at"])
        <= aware_timestamp(capture["captured_at"])
    ):
        raise ValueError("final outcome capture must follow lock with ordered timestamps")
    if capture["slate_id"] != contest.slates[0].splash_id:
        raise ValueError("capture slate identity mismatch")
    rounds = capture["contest"]["slates"][0]["round_numbers"]
    if not rounds or rounds != list(range(1, len(rounds) + 1)):
        raise ValueError("event round count must be observed and contiguous")
    penalties = [
        row.points
        for row in contest.scoring_rules
        if "missed or incomplete rounds" in row.description.lower()
    ]
    if len(penalties) != 1 or penalties[0] is None or penalties[0] < 0:
        raise ValueError("missed/incomplete-round penalty must be explicit")
    for phrase, points in (
        ("each stroke under par", -1),
        ("for a par", 0),
        ("each stroke over par", 1),
    ):
        matches = [row.points for row in contest.scoring_rules if phrase in row.description.lower()]
        if matches != [points]:
            raise ValueError("only canonical relative-to-par scoring is supported")
    entries = capture["entries"]
    players = capture["players"]
    if (
        len(entries) != capture["entry_total"]
        or len(entries) != contest.filled_entries
        or len(players) != capture["player_total"]
        or not entries
        or not players
    ):
        raise ValueError("captured rows do not cover the declared final field")
    if len({row["entry_id"] for row in entries}) != len(entries) or len(
        {row["player_id"] for row in players}
    ) != len(players):
        raise ValueError("duplicate captured entry or golfer IDs")
    if any(
        type(row["observed_payout_cents"]) is not int
        or row["observed_payout_cents"] < 0
        or not math.isfinite(row["observed_score"])
        or type(row["observed_rank"]) is not int
        or not 1 <= row["observed_rank"] <= len(entries)
        for row in entries
    ):
        raise ValueError("invalid observed money, rank, or entry score")
    by_player = {row["player_id"]: row for row in players}
    if {row["tier_id"] for row in players} != set(range(1, rules.number_of_tiers + 1)):
        raise ValueError("player results must cover every roster tier")
    player_differences = []
    round_exceptions = []
    picked_ids = {key for entry in entries for key in entry["player_ids"]}
    for player in players:
        if not math.isfinite(player["score"]):
            raise ValueError("golfer scores must be finite")
        if player["rounds"] is None:
            if (
                capture["version"] not in {CAPTURE_VERSION, "splash-final-capture-v2"}
                or player["pick_count"] != 0
                or player["player_id"] in picked_ids
            ):
                raise ValueError("missing-round golfer cannot be used by an observed entry")
            round_exceptions.append(
                {
                    "player_id": player["player_id"],
                    "reason": "unpicked_golfer_missing_rounds_not_reconstructible",
                }
            )
            continue
        raw = {row["round"]: row for row in player["rounds"]}
        if len(raw) != len(player["rounds"]) or set(raw) != set(rounds):
            raise ValueError("raw golfer round coverage is incomplete")
        value = 0.0
        for number in rounds:
            row = raw[number]
            thru = row["thru"]
            if thru is not None and (type(thru) is not int or not 0 <= thru <= 18):
                raise ValueError("unsupported holes-played encoding")
            score = row["score"]
            if score is not None and not math.isfinite(score):
                raise ValueError("raw round score must be finite")
            if thru == 18 and score is None:
                raise ValueError("completed round cannot have a missing score")
            value += (score if score is not None else 0) + (penalties[0] if thru != 18 else 0)
        if value != player["score"]:
            player_differences.append(
                {
                    "player_id": player["player_id"],
                    "reconstructed": value,
                    "observed": player["score"],
                }
            )
    observed_counts: Counter[str] = Counter()
    scores = {}
    entry_differences = []
    exceptions = []
    known_tiers = {key: row["tier_id"] for key, row in by_player.items()}
    samples = {key: (row["score"],) for key, row in by_player.items()}
    for entry in entries:
        ids = entry["player_ids"]
        if len(set(ids)) != len(ids) or not set(ids) <= by_player.keys():
            raise ValueError("entry has duplicate or uncovered golfers")
        if len(ids) > rules.expected_picks_count:
            raise ValueError("entry exceeds the observed roster size")
        observed_counts.update(ids)
        if len(ids) < rules.expected_picks_count:
            value = entry["observed_score"]
            exceptions.append(
                {
                    "entry_id": entry["entry_id"],
                    "pick_count": len(ids),
                    "observed_score": value,
                    "reason": "incomplete_picks_source_score_only",
                }
            )
        else:
            if Counter(known_tiers[key] for key in ids) != {
                tier: rules.number_per_tier for tier in range(1, rules.number_of_tiers + 1)
            }:
                raise ValueError("entry violates the observed roster tiers")
            value = score_lineup(
                lineup=lineup_from_players(
                    lineup_id=entry["entry_id"],
                    player_ids=tuple(ids),
                    entry_fee_cents=contest.entry_fee_cents,
                ),
                sampled_golfer_outcomes=samples,
                simulation_index=0,
                drop_worst_count=rules.drop_worst_count,
            )
            if value != entry["observed_score"]:
                entry_differences.append(
                    {
                        "entry_id": entry["entry_id"],
                        "reconstructed": value,
                        "observed": entry["observed_score"],
                    }
                )
        scores[entry["entry_id"]] = value
    ownership_differences = [
        {"player_id": key, "reconstructed": observed_counts[key], "observed": row["pick_count"]}
        for key, row in by_player.items()
        if observed_counts[key] != row["pick_count"]
    ]
    allocation = settle_published_scoreboard(scores=scores, payout_ladder=contest.payout_ladder)
    settled = {row.entry_id: row for row in allocation.entries}
    rank_differences = []
    payout_differences = []
    tie_differences = []
    for entry in entries:
        row = settled[entry["entry_id"]]
        if row.rank != entry["observed_rank"]:
            rank_differences.append(entry["entry_id"])
        if (row.tie_count > 1) != entry["observed_tie"]:
            tie_differences.append(entry["entry_id"])
        if row.payout_cents != entry["observed_payout_cents"]:
            payout_differences.append(
                {
                    "entry_id": entry["entry_id"],
                    "reconstructed": row.payout_cents,
                    "observed": entry["observed_payout_cents"],
                }
            )
    ladder_total = allocation.ladder_total_cents
    observed_total = sum(row["observed_payout_cents"] for row in entries)
    checks = {
        "golfer_score_differences": player_differences,
        "entry_score_differences": entry_differences,
        "ownership_differences": ownership_differences,
        "rank_differences": rank_differences,
        "tie_differences": tie_differences,
        "payout_differences": payout_differences,
        "published_pool_matches": (
            ladder_total == contest.prize_pool_cents
            and observed_total + allocation.unallocated_cents == ladder_total
        ),
    }
    matched = (
        all(not checks[key] for key in checks if key != "published_pool_matches")
        and checks["published_pool_matches"]
    )
    duplicates = Counter(tuple(sorted(row["player_ids"])) for row in entries if row["player_ids"])
    result = {
        "artifact_type": "splash_historical_settlement_reconciliation",
        "version": RECONCILIATION_VERSION,
        "source_evidence_kind": capture["evidence_kind"],
        "status": (
            "reconciled_with_score_exceptions" if exceptions or round_exceptions else "reconciled"
        )
        if matched
        else "mismatch",
        "contest_id": contest.splash_id,
        "slate_id": capture["slate_id"],
        "entry_count": len(entries),
        "golfer_count": len(players),
        "independently_reconstructed_entry_count": len(entries) - len(exceptions),
        "source_score_exceptions": exceptions,
        "unreconstructed_golfer_exceptions": round_exceptions,
        "independently_reconstructed_golfer_count": len(players) - len(round_exceptions),
        "allocation_rule": ALLOCATION_RULE,
        "unallocated_payout_cents": allocation.unallocated_cents,
        "checks": checks,
        "published_payout_total_cents": observed_total,
        "entry_fee_cents": contest.entry_fee_cents,
        "first_place_tie_count": sum(row.rank == 1 for row in settled.values()),
        "unique_submitted_lineups": len(duplicates),
        "max_exact_lineup_duplicates": max(duplicates.values(), default=0),
        "historical_strategy_profitability_evidence": False,
        "prelock_policy_evidence_attached": False,
        "cash_disbursement_verified": False,
        "limitations": [
            "post-lock final outcomes do not establish a frozen pre-lock strategy",
            "published payout allocations are not verified cash transfers",
            "incomplete-entry scores are source-only exceptions, never invented picks",
        ],
        "inputs_hash": stable_hash(
            {"capture_hash": capture["artifact_hash"], "version": RECONCILIATION_VERSION}
        ),
    }
    return {**result, "artifact_hash": stable_hash(result)}
