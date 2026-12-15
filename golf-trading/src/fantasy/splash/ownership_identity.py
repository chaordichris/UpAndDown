"""Research-only identity reconstruction and observed ownership accounting."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from src.fantasy.splash.campaign import verify_source_files
from src.fantasy.splash.decision_evidence import DECISION_VERSION, seal_artifact, verify_artifact
from src.fantasy.splash.history import reconcile_final_capture
from src.fantasy.splash.mapping import name_key

IDENTITY_VERSION = "splash-research-identities-v1"
OBSERVATION_VERSION = "splash-ownership-observations-v1"


@dataclass(frozen=True)
class ResearchIdentityAlias:
    splash_name: str
    datagolf_id: str
    datagolf_name: str
    splash_country: str
    datagolf_country: str
    evidence_note: str


def provider_name(value: str) -> str:
    parts = value.split(",")
    if len(parts) == 2:
        value = f"{parts[1].strip()} {parts[0].strip()}"
    elif len(parts) != 1:
        raise ValueError("unsupported provider name order")
    return name_key(value)


def reconcile_research_identities(
    decision: dict[str, Any], aliases: tuple[ResearchIdentityAlias, ...]
) -> dict[str, Any]:
    verify_artifact(decision)
    if decision["version"] != DECISION_VERSION or decision["status"] != "admitted":
        raise ValueError("current admitted decision required")
    verify_source_files(decision["sources"])
    by_alias = {name_key(a.splash_name): a for a in aliases}
    if (
        len(by_alias) != len(aliases)
        or len({a.datagolf_id for a in aliases}) != len(aliases)
        or any(not a.evidence_note for a in aliases)
    ):
        raise ValueError("unique explicit research aliases and evidence notes required")
    paths = {Path(r["path"]).name: Path(r["path"]) for r in decision["sources"]}
    forecasts = json.loads(paths["pre-tournament.json"].read_text())["baseline"]
    moments = json.loads(paths["player-decompositions.json"].read_text())["players"]
    f = {str(r["dg_id"]): r for r in forecasts}
    m = {str(r["dg_id"]): r for r in moments}
    if len(f) != len(forecasts) or len(m) != len(moments) or set(f) != set(m):
        raise ValueError("unique full forecast/decomposition IDs required")
    names = defaultdict(list)
    for key, row in f.items():
        if provider_name(row["player_name"]) != provider_name(m[key]["player_name"]):
            raise ValueError("provider identity mismatch across snapshots")
        names[provider_name(row["player_name"])].append(key)
    original = {r["player_id"]: str(r["datagolf_id"]) for r in decision["features"]}
    pools = json.loads(paths["player-pools-by-tier.json"].read_text())
    players = []
    unresolved = []
    seen = set()
    used = set()
    for tier, body in sorted(pools.items(), key=lambda item: int(item[0])):
        for row in body.get("response_body", body)["data"]:
            pid = row["playerId"]
            key = None
            method = None
            if pid in seen:
                raise ValueError("duplicate Splash identity across tiers")
            seen.add(pid)
            if row["isPlayerSelectable"] is not True:
                unresolved.append(
                    {
                        "player_id": pid,
                        "name": row["name"],
                        "reason": "not_selectable_prelock",
                        "tier_id": int(tier),
                    }
                )
                continue
            canonical = name_key(row["name"])
            if pid in original:
                key = original[pid]
                method = "original_admitted_mapping"
            elif len(names[canonical]) == 1:
                key = names[canonical][0]
                method = "unique_canonical_name"
            elif canonical in by_alias:
                alias = by_alias[canonical]
                key = alias.datagolf_id
                method = "declared_research_alias"
                if (
                    key not in f
                    or provider_name(f[key]["player_name"]) != provider_name(alias.datagolf_name)
                    or row["attributes"].get("country") != alias.splash_country
                    or f[key]["country"] != alias.datagolf_country
                ):
                    raise ValueError("declared alias identity/country evidence differs from source")
            if key is None:
                unresolved.append(
                    {
                        "player_id": pid,
                        "name": row["name"],
                        "reason": "unresolved_provider_identity",
                        "tier_id": int(tier),
                    }
                )
                continue
            if key not in f or key in used:
                raise ValueError("research identities must map one-to-one onto model rows")
            used.add(key)
            sg = float(m[key]["final_pred"])
            p = float(f[key]["make_cut"])
            rank = row["attributes"].get("datagolf_rank")
            if (
                not math.isfinite(sg)
                or not math.isfinite(p)
                or not 0 <= p <= 1
                or (rank is not None and (type(rank) is not int or rank <= 0))
            ):
                raise ValueError("invalid predecision ownership features")
            players.append(
                {
                    "player_id": pid,
                    "datagolf_id": key,
                    "name": row["name"],
                    "provider_name": f[key]["player_name"],
                    "tier_id": int(tier),
                    "sg_per_round": sg,
                    "splash_datagolf_rank": rank,
                    "mapping_method": method,
                }
            )
    return seal_artifact(
        {
            "artifact_type": "splash_research_identity_reconciliation",
            "version": IDENTITY_VERSION,
            "evidence_kind": "synthetic_contract"
            if decision.get("evidence_kind") == "synthetic_contract"
            else "retrospective_identity_reconstruction",
            "decision_hash": decision["artifact_hash"],
            "identity": decision["identity"],
            "players": sorted(players, key=lambda r: r["player_id"]),
            "unresolved": unresolved,
            "aliases": [asdict(a) for a in aliases],
            "sources": decision["sources"],
            "historical_admission_changed": False,
            "limitations": [
                "unique names can be reconciled without a world rank for research; production mapping rules are unchanged",
                "declared aliases are explicit research assumptions with country/source guards, not production-approved overrides",
                "reconstructed today; does not establish original identity availability or complete lock-time field",
            ],
        }
    )


@dataclass(frozen=True)
class SubmittedOwnership:
    pick_counts: Counter[str]
    lineups: tuple[tuple[str, ...], ...]
    empty_count: int


def submitted_ownership(capture: dict[str, Any], tiers: set[int]) -> SubmittedOwnership:
    """Count complete rosters separately from empty entries; caller verifies capture."""
    by_player = {r["player_id"]: r for r in capture["players"]}
    counts = Counter()
    complete = []
    empty = 0
    for entry in capture["entries"]:
        ids = entry["player_ids"]
        if not ids:
            empty += 1
            continue
        if (
            len(set(ids)) != len(ids)
            or any(k not in by_player for k in ids)
            or Counter(by_player[k]["tier_id"] for k in ids) != Counter({t: 1 for t in tiers})
        ):
            raise ValueError("ownership requires complete one-per-tier submitted rosters")
        counts.update(ids)
        complete.append(tuple(sorted(ids)))
    if not complete:
        raise ValueError("no submitted lineups")
    if any(
        type(p["pick_count"]) is not int or counts[p["player_id"]] != p["pick_count"]
        for p in capture["players"]
    ):
        raise ValueError("published pick counts disagree with submitted entries")
    return SubmittedOwnership(counts, tuple(complete), empty)


def observe_ownership(
    identities: dict[str, Any], capture: dict[str, Any], *, minimum_coverage: float
) -> dict[str, Any]:
    verify_artifact(identities)
    if identities["version"] != IDENTITY_VERSION or not 0 < minimum_coverage <= 1:
        raise ValueError("invalid ownership identity evidence or coverage gate")
    verify_source_files(identities["sources"])
    if reconcile_final_capture(capture)["status"] == "mismatch":
        raise ValueError("final capture must reconcile")
    if (
        capture["slate_id"] != identities["identity"]["event_id"]
        or capture["contest"]["id"] != identities["identity"]["contest_id"]
    ):
        raise ValueError("ownership capture event differs from predecision identities")
    tiers = set(identities["identity"]["tiers"])
    accounting = submitted_ownership(capture, tiers)
    counts, complete, empty = accounting.pick_counts, accounting.lineups, accounting.empty_count
    by_player = {r["player_id"]: r for r in capture["players"]}
    if any(
        r["player_id"] in by_player and by_player[r["player_id"]]["tier_id"] != r["tier_id"]
        for r in identities["players"]
    ):
        raise ValueError("predecision and final tier identities disagree")
    mapped = {r["player_id"]: r for r in identities["players"]}
    coverage = {
        str(t): sum(counts[k] for k, r in mapped.items() if r["tier_id"] == t) / len(complete)
        for t in sorted(tiers)
    }
    missing = [
        {"player_id": k, "count": v, "tier_id": by_player[k]["tier_id"]}
        for k, v in sorted(counts.items())
        if k not in mapped
    ]
    return seal_artifact(
        {
            "artifact_type": "splash_ownership_observations",
            "version": OBSERVATION_VERSION,
            "evidence_kind": "synthetic_contract"
            if capture.get("evidence_kind") == "synthetic_contract"
            else "inspected_retrospective_development",
            "identity_artifact": identities,
            "identity_hash": identities["artifact_hash"],
            "capture_hash": capture["artifact_hash"],
            "event_id": capture["slate_id"],
            "week_start": identities["identity"]["week_start"],
            "event_end_at": capture["contest"]["end_date"],
            "captured_at": capture["captured_at"],
            "filled_entries": len(capture["entries"]),
            "submitted_entries": len(complete),
            "empty_entries": empty,
            "max_submitted_lineup_duplicates": max(Counter(complete).values()),
            "ownership_mass_coverage_by_tier": coverage,
            "minimum_coverage": minimum_coverage,
            "status": "eligible"
            if min(coverage.values()) >= minimum_coverage
            else "blocked_incomplete_identity_coverage",
            "players": [{**r, "pick_count": counts[r["player_id"]]} for r in identities["players"]],
            "unmapped_picks": missing,
            "parameters_fitted": False,
            "historical_profitability_evidence": False,
        }
    )
