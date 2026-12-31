"""Frozen ownership fields with an explicitly assumed cross-tier rank copula."""

from __future__ import annotations

import math
import random
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any

from src.fantasy.splash.campaign import verify_source_files
from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact
from src.fantasy.splash.ownership_forecast import VERSION, ownership_probabilities


@dataclass(frozen=True)
class OwnershipFieldConfig:
    entries: int
    seed: int
    shared_quantile_share: float


def duplication_counts(lineups: list[list[str]]) -> dict[str, int]:
    if not lineups or any(not row or len(row) != len(set(row)) for row in lineups):
        raise ValueError("nonempty unique-player rosters required")
    counts = Counter(tuple(sorted(row)) for row in lineups)
    return {
        "max_group": max(counts.values()),
        "duplicate_pairs": sum(n * (n - 1) // 2 for n in counts.values()),
        "unique_lineups": len(counts),
    }


def generate_ownership_field(
    fit: dict[str, Any], config: OwnershipFieldConfig, *, fixed_sg_rank: bool = False
) -> dict[str, Any]:
    """One state per field; a fraction of entrants share a quantile across tiers.

    Inverse-CDF sampling preserves each state's tier marginals. Sharing the
    uniform draw creates chalk/contrarian styles without fitting target labels.
    The dependence share is a sensitivity assumption, not an estimated parameter.
    """
    verify_artifact(fit)
    target = fit["target"]
    verify_artifact(target)
    verify_source_files(target["sources"])
    if (
        fit["version"] != VERSION
        or fit["target_identity_hash"] != target["artifact_hash"]
        or type(config.entries) is not int
        or config.entries <= 0
        or type(config.seed) is not int
        or not math.isfinite(config.shared_quantile_share)
        or not 0 <= config.shared_quantile_share <= 1
    ):
        raise ValueError("invalid ownership field contract")
    states = fit["states"]
    if (
        not states
        or any(not math.isfinite(s["weight"]) or s["weight"] < 0 for s in states)
        or not math.isclose(sum(s["weight"] for s in states), 1)
    ):
        raise ValueError("normalized ownership state weights required")
    rng = random.Random(config.seed)
    state = (
        {"family": "sg_rank", "alpha": 1.0}
        if fixed_sg_rank
        else rng.choices(states, weights=[s["weight"] for s in states], k=1)[0]
    )
    players = target["players"]
    q = ownership_probabilities(players, state["family"], state["alpha"])
    groups = {}
    for row in players:
        groups.setdefault(row["tier_id"], []).append(row)
    for group in groups.values():
        group.sort(
            key=lambda r: (
                -r["sg_per_round"]
                if state["family"] == "sg_rank"
                else r["splash_datagolf_rank"]
                if r["splash_datagolf_rank"] is not None
                else math.inf,
                r["datagolf_id"],
            )
        )
    lineups = []
    for _ in range(config.entries):
        shared = rng.random() < config.shared_quantile_share
        quantile = rng.random()
        roster = []
        for tier in sorted(groups):
            u = quantile if shared else rng.random()
            cumulative = 0.0
            group = groups[tier]
            chosen = group[-1]["datagolf_id"]
            for row in group:
                cumulative += q[row["datagolf_id"]]
                if u < cumulative:
                    chosen = row["datagolf_id"]
                    break
            roster.append(chosen)
        lineups.append(roster)
    return seal_artifact(
        {
            "artifact_type": "splash_ownership_field",
            "fit_hash": fit["artifact_hash"],
            "config": asdict(config),
            "fixed_sg_rank": fixed_sg_rank,
            "sampled_state": state,
            "conditional_tier_probabilities": q,
            "lineups": lineups,
            "duplication": duplication_counts(lineups),
            "dependence_calibrated": False,
            "historical_profitability_evidence": False,
        }
    )
