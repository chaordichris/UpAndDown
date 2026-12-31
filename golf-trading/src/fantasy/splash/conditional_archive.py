"""Build an explicitly conditional research fixture from admitted DataGolf rows."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.fantasy.splash.campaign import verify_source_files
from src.fantasy.splash.decision_evidence import DECISION_VERSION, verify_artifact
from src.fantasy.splash.ownership_identity import IDENTITY_VERSION
from src.fantasy.splash.parser import parse_contest_detail


@dataclass(frozen=True)
class ConditionalArchiveConfig:
    cut_top_n: int
    cut_rounds: int
    round_mean_relative_to_par: tuple[float, ...]
    candidate_sd_weight: float
    swap_tiers: tuple[int, ...]
    max_candidates: int
    max_field_size: int


def conditional_archive_fixture(
    decision: dict[str, Any],
    config: ConditionalArchiveConfig,
    *,
    research_identities: dict[str, Any] | None = None,
) -> dict[str, Any]:
    verify_artifact(decision)
    if decision["version"] != DECISION_VERSION or decision["status"] != "admitted":
        raise ValueError("current admitted decision required")
    verify_source_files(decision["sources"])
    files = {Path(r["path"]).name: Path(r["path"]) for r in decision["sources"]}
    forecast = json.loads(files["pre-tournament.json"].read_text())["baseline"]
    decompositions = json.loads(files["player-decompositions.json"].read_text())["players"]
    contest = parse_contest_detail(json.loads(files["contest-detail.json"].read_text()))
    identity = decision["identity"]
    means = config.round_mean_relative_to_par
    if (
        type(config.cut_rounds) is not int
        or not 0 < config.cut_rounds < identity["rounds"]
        or not math.isfinite(config.candidate_sd_weight)
        or config.candidate_sd_weight < 0
        or len(means) != identity["rounds"]
        or any(not math.isfinite(x) for x in means)
        or type(config.cut_top_n) is not int
        or not 0 < config.cut_top_n <= len(forecast)
        or type(config.max_candidates) is not int
        or config.max_candidates <= 0
        or type(config.max_field_size) is not int
        or not 0 < contest.max_entries <= config.max_field_size
        or contest.splash_id != identity["contest_id"]
        or contest.entry_fee_cents != identity["entry_fee_cents"]
    ):
        raise ValueError("invalid bounded conditional fixture configuration")
    f = {str(row["dg_id"]): row for row in forecast}
    d = {str(row["dg_id"]): row for row in decompositions}
    if len(f) != len(forecast) or len(d) != len(decompositions) or set(f) != set(d):
        raise ValueError("full forecast and decomposition ID sets must agree")
    anchors = [
        {
            "player_id": key,
            "sg_per_round": float(d[key]["final_pred"]),
            "sd_per_round": float(d[key]["std_deviation"]),
            "make_cut_probability": float(f[key]["make_cut"]),
        }
        for key in sorted(f)
    ]
    if any(
        not all(
            math.isfinite(x)
            for x in (a["sg_per_round"], a["sd_per_round"], a["make_cut_probability"])
        )
        or a["sd_per_round"] <= 0
        or not 0 <= a["make_cut_probability"] <= 1
        for a in anchors
    ):
        raise ValueError("invalid DataGolf moments or probability fractions")
    anchor = {a["player_id"]: a for a in anchors}
    pool = {str(row["datagolf_id"]): row["tier_id"] for row in decision["features"]}
    if len(pool) != len(decision["features"]) or not set(pool) <= set(f):
        raise ValueError("mapped pool must contain unique forecast IDs")
    if research_identities is not None:
        verify_artifact(research_identities)
        verify_source_files(research_identities["sources"])
        rows = research_identities["players"]
        repaired = {row["datagolf_id"]: row["tier_id"] for row in rows}
        if (
            research_identities["version"] != IDENTITY_VERSION
            or research_identities["decision_hash"] != decision["artifact_hash"]
            or research_identities["identity"] != identity
            or research_identities["sources"] != decision["sources"]
            or len(repaired) != len(rows)
            or not set(pool) <= set(repaired) <= set(f)
            or any(repaired[key] != tier for key, tier in pool.items())
            or any(
                row["sg_per_round"] != anchor[row["datagolf_id"]]["sg_per_round"] for row in rows
            )
        ):
            raise ValueError("research pool differs from bound decision/model sources")
        pool = repaired
    requirements = {tier.tier_id: tier.number_per_tier for tier in contest.tiers}
    if any(count != 1 for count in requirements.values()) or set(pool.values()) != set(
        requirements
    ):
        raise ValueError("conditional candidate contract requires one golfer per declared tier")
    if len(set(config.swap_tiers)) != len(config.swap_tiers) or not set(config.swap_tiers) <= set(
        requirements
    ):
        raise ValueError("invalid candidate swap tiers")
    by_tier = {
        tier: sorted(
            (key for key in pool if pool[key] == tier),
            key=lambda key: (-anchor[key]["sg_per_round"], key),
        )
        for tier in sorted(requirements)
    }
    base = tuple(rows[0] for rows in by_tier.values())
    candidates = [base]
    for metric in ("make_cut_probability", "volatile"):
        candidates.append(
            tuple(
                max(
                    rows,
                    key=lambda key: (
                        (
                            anchor[key]["sg_per_round"]
                            + config.candidate_sd_weight * anchor[key]["sd_per_round"]
                        )
                        if metric == "volatile"
                        else anchor[key][metric],
                        key,
                    ),
                )
                for rows in by_tier.values()
            )
        )
    for tier in config.swap_tiers:
        if len(by_tier[tier]) > 1:
            candidates.append(tuple(by_tier[t][1 if t == tier else 0] for t in by_tier))
    unique = list(dict.fromkeys(candidates))
    if len(unique) > config.max_candidates:
        raise ValueError("candidate construction exceeds declared limit")
    lineups = [
        {"lineup_id": f"candidate-{i}", "player_ids": list(ids)} for i, ids in enumerate(unique)
    ]
    return {
        "evidence_kind": "conditional_simulation",
        "event_id": identity["event_id"],
        "decision_hash": decision["artifact_hash"],
        "research_identity_hash": research_identities["artifact_hash"]
        if research_identities
        else None,
        "forecast_available_at": identity["forecast_published_at"],
        "decision_at": identity["decision_at"],
        "lock_at": identity["lock_at"],
        "expected_field_ids": sorted(f),
        "anchors": anchors,
        "opponent_rank_priors": {
            key: rank for rows in by_tier.values() for rank, key in enumerate(rows, 1)
        },
        "scoring_rules": {
            "tournament_rounds": identity["rounds"],
            "cut_rounds": config.cut_rounds,
            "cut_top_n": config.cut_top_n,
            "missed_round_penalty": identity["missed_round_penalty"],
            "round_mean_relative_to_par": means,
        },
        "contest": {
            "contest_id": contest.splash_id,
            "event_id": identity["event_id"],
            "entry_fee_cents": contest.entry_fee_cents,
            "max_entries_per_user": contest.max_entries_per_user,
            "field_size": contest.max_entries,
            "player_tiers": pool,
            "tier_requirements": requirements,
            "drop_worst_count": identity["drop_worst_count"],
            "payout_ladder": [
                {"start_rank": p.start_rank, "end_rank": p.end_rank, "amount_cents": p.amount_cents}
                for p in contest.payout_ladder
            ],
        },
        "candidates": lineups,
        "limitations": [
            "forecast ID universe assumed to be the tournament field; historical field-byte gate remains blocked",
            "opponents and candidates restricted to the mapped Splash pool; omitted identities may strengthen the true field",
            "published capacity and pre-decision payout ladder assumed; no field-growth or resizing forecast",
            "cut and course scoring are declared assumptions, not verified historical rules or calibrated intercepts",
            "bounded deterministic candidates, not an exhaustive lineup search; no outcomes/ownership used",
        ],
    }
