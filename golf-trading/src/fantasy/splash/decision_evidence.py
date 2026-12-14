"""Admit locally archived pre-decision Splash/DataGolf inputs by full-file hashes."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.mapping import name_key
from src.fantasy.splash.parser import parse_contest_detail, parse_contest_player_pool
from src.ingestion.datagolf import extract_dg_model_version
from src.storage.hashing import stable_hash

DECISION_VERSION = "splash-decision-evidence-v2"
BOUND_FILES = {
    "capture": {
        "contest": "contest-detail.json",
        "player_pools": "player-pools-by-tier.json",
        "datagolf_ranks": "datagolf-player-ranks.json",
    },
    "enrich": {
        "pre_tournament": "pre-tournament.json",
        "player_decompositions": "player-decompositions.json",
    },
}


def datagolf_timestamp(value: str) -> datetime:
    """Accept explicit provider UTC text or an offset-aware ISO timestamp."""
    normalized = " ".join(value.split())
    if normalized.endswith(" UTC"):
        return datetime.strptime(normalized, "%Y-%m-%d %H:%M:%S UTC").replace(tzinfo=UTC)
    return aware_timestamp(value)


def seal_artifact(base: dict[str, Any]) -> dict[str, Any]:
    artifact = {**base, "inputs_hash": stable_hash(base)}
    return {**artifact, "artifact_hash": stable_hash(artifact)}


def verify_artifact(artifact: dict[str, Any]) -> None:
    base = {
        key: value for key, value in artifact.items() if key not in {"inputs_hash", "artifact_hash"}
    }
    if stable_hash(base) != artifact.get("inputs_hash") or stable_hash(
        {**base, "inputs_hash": artifact["inputs_hash"]}
    ) != artifact.get("artifact_hash"):
        raise ValueError("artifact content hashes do not verify")


def _probability(value: Any, unit: str) -> float:
    if unit != "fraction":
        raise ValueError("DataGolf percent-format probability payloads use numeric fractions")
    result = float(value)
    if not math.isfinite(result) or not 0 <= result <= 1:
        raise ValueError("forecast probability is outside its declared unit range")
    return result


def admit_decision_directory(directory: Path, *, max_forecast_age_hours: float) -> dict[str, Any]:
    """Audit one archived week without reading any realized outcomes.

    V1 requires a pre-lock week manifest with matching full-file SHA-256
    records. The local timestamp is an archive claim, not third-party
    attestation. Post-lock manifests are not admitted on stale publication
    dates alone. Enrichment summary hashes do not substitute for body hashes.
    """
    sources = []
    if not math.isfinite(max_forecast_age_hours) or max_forecast_age_hours <= 0:
        raise ValueError("forecast age limit must be positive")
    reasons = []
    features = []
    exclusions = []
    identity: dict[str, Any] = {"directory": str(directory.resolve())}

    def load(relative: str) -> Any:
        path = directory / relative
        raw = path.read_bytes()
        sources.append({"path": str(path.resolve()), "sha256": hashlib.sha256(raw).hexdigest()})
        return json.loads(raw)

    try:
        manifest = load("week-manifest.json")
        # Legacy runner deliberately excludes generated_at from its digest.
        manifest_base = {
            key: value
            for key, value in manifest.items()
            if key not in {"artifact_hash", "generated_at"}
        }
        if stable_hash(manifest_base) != manifest["artifact_hash"]:
            raise ValueError("legacy week manifest hash does not verify")
        stages = {row["name"]: row for row in manifest["stages"]}
        data = {}
        for stage, files in BOUND_FILES.items():
            for label, filename in files.items():
                data[label] = load(filename)
                record = stages[stage]["outputs"][label]
                if Path(record["path"]).name != filename or record["hash"] != sources[-1]["sha256"]:
                    raise ValueError(f"full-file hash mismatch: {filename}")
        contest = parse_contest_detail(data["contest"])
        raw_contest = data["contest"].get("response_body", data["contest"])
        if len(contest.slates) != 1:
            raise ValueError("admission supports a single tournament slate")
        lock = aware_timestamp(raw_contest["start_date"])
        week = lock.astimezone(UTC).date() - timedelta(days=lock.astimezone(UTC).weekday())
        identity.update(
            {
                "contest_id": contest.splash_id,
                "event_id": contest.slates[0].splash_id,
                "week_start": week.isoformat(),
                "lock_at": lock.isoformat(),
                "entry_fee_cents": contest.entry_fee_cents,
                "max_entries_per_user": contest.max_entries_per_user,
                "drop_worst_count": contest.roster_rule.drop_worst_count,
                "tiers": list(range(1, contest.roster_rule.number_of_tiers + 1)),
                "original_week_status": manifest.get("status"),
            }
        )
        if (
            contest.roster_rule.score_type != "golf_score"
            or contest.roster_rule.number_per_tier != 1
        ):
            raise ValueError(
                "baseline campaign supports total-strokes, one-player-per-tier contests"
            )
        decision = aware_timestamp(manifest["generated_at"])
        identity["decision_at"] = decision.isoformat()
        if decision > lock:
            raise ValueError(
                "week manifest was generated after lock; earlier tier-pool availability is unproven"
            )
        enrichment = load("datagolf-enrichment/manifest.json")
        if (
            stable_hash({key: value for key, value in enrichment.items() if key != "artifact_hash"})
            != enrichment["artifact_hash"]
        ):
            raise ValueError("enrichment manifest hash does not verify")
        dg_captured = aware_timestamp(enrichment["captured_at"])
        if dg_captured > decision:
            raise ValueError("DataGolf capture was unavailable at the decision cutoff")
        forecast = data["pre_tournament"]
        decompositions = data["player_decompositions"]
        event = name_key(contest.slates[0].name)
        for payload in (forecast, decompositions):
            if name_key(payload["event_name"]) != event:
                raise ValueError("DataGolf event identity does not match the contest slate")
            published = datagolf_timestamp(payload["last_updated"])
            if published > dg_captured:
                raise ValueError("provider publication is after the decision cutoff")
            if (decision - published).total_seconds() > max_forecast_age_hours * 3600:
                raise ValueError("provider forecast is stale at the decision cutoff")
        capture_rows = [row for row in enrichment["captures"] if row["label"] == "pre_tournament"]
        if len(capture_rows) != 1:
            raise ValueError("forecast units require one matching capture record")
        provider_format = capture_rows[0]["params"]["odds_format"]
        if provider_format != "percent":
            raise ValueError("DataGolf probability admission requires odds_format=percent")
        unit = "fraction"
        if capture_rows[0]["endpoint"] != "/preds/pre-tournament":
            raise ValueError("unexpected forecast source endpoint")
        identity.update(
            {
                "probability_unit": unit,
                "provider_odds_format": provider_format,
                "snapshot_identity": stable_hash(
                    {key: data[key] for key in ("pre_tournament", "player_decompositions")}
                ),
                "vendor_model_version": extract_dg_model_version(forecast),
                "forecast_published_at": datagolf_timestamp(forecast["last_updated"]).isoformat(),
                "decompositions_published_at": datagolf_timestamp(
                    decompositions["last_updated"]
                ).isoformat(),
            }
        )
        pool = parse_contest_player_pool(contest, data["player_pools"], data["datagolf_ranks"])
        rank_sources = {row["splash_player_id"]: row for row in data["datagolf_ranks"]}
        predictions = {str(row["dg_id"]): row for row in forecast["baseline"]}
        moments = {str(row["dg_id"]): row for row in decompositions["players"]}
        if len(predictions) != len(forecast["baseline"]) or len(moments) != len(
            decompositions["players"]
        ):
            raise ValueError("duplicate DataGolf IDs in a model snapshot")
        players = {row.splash_player_id: row for tier in pool.tiers for row in tier.players}
        for review in pool.review_items:
            exclusions.append({"player_id": review.splash_player_id, "reason": review.reason})
        for mapping in pool.player_mappings:
            key = mapping.datagolf_player_id
            if key not in predictions or key not in moments:
                exclusions.append(
                    {"player_id": mapping.splash_player_id, "reason": "missing_model_row"}
                )
                continue
            player = players[mapping.splash_player_id]
            row, moment = predictions[key], moments[key]
            if name_key(row["player_name"]) != name_key(moment["player_name"]):
                raise ValueError("DataGolf ID has inconsistent player identities")
            rank_name = rank_sources[player.splash_player_id].get(
                "raw_datagolf_player_name", mapping.datagolf_player_name
            )
            if name_key(rank_name) != name_key(row["player_name"]):
                raise ValueError("rank mapping ID does not match the provider player identity")
            if not player.is_selectable:
                exclusions.append(
                    {"player_id": player.splash_player_id, "reason": "not_selectable_prelock"}
                )
                continue
            sg, sd = float(moment["final_pred"]), float(moment["std_deviation"])
            if not math.isfinite(sg) or not math.isfinite(sd) or sd <= 0:
                raise ValueError("invalid DataGolf score moments")
            features.append(
                {
                    "player_id": player.splash_player_id,
                    "datagolf_id": key,
                    "tier_id": player.tier_id,
                    "sg_per_round": sg,
                    "sd_per_round": sd,
                    "make_cut_probability": _probability(row["make_cut"], unit),
                }
            )
        if {row["tier_id"] for row in features} != set(identity["tiers"]):
            raise ValueError("no priced eligible golfer in at least one tier")
        rounds = {
            row["number"]
            for slate in raw_contest["slates"]
            for game in slate.get("games", [])
            for row in (game.get("state") or {}).get("rounds", [])
        }
        if not rounds or rounds != set(range(1, len(rounds) + 1)):
            raise ValueError("prelock event round count is not explicit and contiguous")
        penalties = [
            row.points
            for row in contest.scoring_rules
            if "missed or incomplete rounds" in row.description.lower()
        ]
        if len(penalties) != 1 or penalties[0] is None:
            raise ValueError("prelock missed-round penalty is not explicit")
        identity.update({"rounds": len(rounds), "missed_round_penalty": penalties[0]})
    except (OSError, KeyError, ValueError, TypeError) as error:
        reasons.append(str(error))
    return seal_artifact(
        {
            "artifact_type": "splash_decision_admission",
            "version": DECISION_VERSION,
            "evidence_kind": "local_archive",
            "status": "blocked" if reasons else "admitted",
            "identity": identity,
            "reasons": reasons,
            "features": [] if reasons else sorted(features, key=lambda row: row["player_id"]),
            "coverage_exclusions": exclusions,
            "sources": sources,
            "scope": "locally timestamped full-file-hash archive, not independent timestamp attestation",
            "criteria": {"max_forecast_age_hours": max_forecast_age_hours},
            "limitations": [
                "legacy manifest digest excludes generated_at; its current bytes are bound here",
                "snapshot identity is not a fabricated vendor software release number",
                "priced/selectable DataGolf-covered pool only; live preflight gates are unchanged",
            ],
        }
    )
