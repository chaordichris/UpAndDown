import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.fantasy.splash.decision_evidence import seal_artifact
from src.fantasy.splash.ownership_identity import (
    ResearchIdentityAlias,
    observe_ownership,
    reconcile_research_identities,
    submitted_ownership,
)


def rehash(d):
    return seal_artifact({k: v for k, v in d.items() if k not in {"inputs_hash", "artifact_hash"}})


def replace_source(d, name, change):
    source = next(r for r in d["sources"] if Path(r["path"]).name == name)
    path = Path(source["path"])
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))
    source["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return rehash(d)


def test_unique_canonical_names_do_not_require_a_world_rank(ownership_case_factory):
    d, path = ownership_case_factory()
    before = json.dumps(d, sort_keys=True)
    identity = reconcile_research_identities(d, ())
    capture = json.loads(path.read_text())
    obs = observe_ownership(identity, capture, minimum_coverage=1)
    assert len(identity["players"]) == len(capture["players"])
    assert all(p["splash_datagolf_rank"] is None for p in identity["players"])
    assert obs["status"] == "eligible"
    assert all(x == 1 for x in obs["ownership_mass_coverage_by_tier"].values())
    assert obs["evidence_kind"] == "synthetic_contract"
    assert identity["historical_admission_changed"] is False
    assert json.dumps(d, sort_keys=True) == before


def test_explicit_research_alias_requires_country_and_provider_evidence(ownership_case_factory):
    d, path = ownership_case_factory()
    p = Path(next(r["path"] for r in d["sources"] if Path(r["path"]).name == "pre-tournament.json"))

    # Find the actual corresponding pool row; tier dictionary order is independent.
    def rename(data):
        allrows = [r for body in data.values() for r in body["response_body"]["data"]]
        allrows[0]["name"] = "Research Alias"

    # Match the selected first pool row to its actual forecast by original name.
    pools = json.loads(
        Path(
            next(
                r["path"]
                for r in d["sources"]
                if Path(r["path"]).name == "player-pools-by-tier.json"
            )
        ).read_text()
    )
    old = next(iter(pools.values()))["response_body"]["data"][0]["name"]
    from src.fantasy.splash.ownership_identity import provider_name

    rows = json.loads(p.read_text())["baseline"]
    provider = next(r for r in rows if provider_name(r["player_name"]) == provider_name(old))
    d = replace_source(d, "player-pools-by-tier.json", rename)
    without = reconcile_research_identities(d, ())
    assert any(r["name"] == "Research Alias" for r in without["unresolved"])
    alias = ResearchIdentityAlias(
        "Research Alias",
        str(provider["dg_id"]),
        provider["player_name"],
        "SYNTHETIC",
        "ZZZ",
        "synthetic explicit alias",
    )
    mapped = reconcile_research_identities(d, (alias,))
    assert any(r["mapping_method"] == "declared_research_alias" for r in mapped["players"])
    with pytest.raises(ValueError):
        reconcile_research_identities(d, (replace(alias, splash_country="OTHER"),))
    with pytest.raises(ValueError):
        reconcile_research_identities(d, (replace(alias, datagolf_name="Wrong, Person"),))
    with pytest.raises(ValueError):
        reconcile_research_identities(d, (alias, alias))


def test_source_tampering_and_provider_id_disagreement_rejected(ownership_case_factory):
    d, _ = ownership_case_factory()
    Path(d["sources"][0]["path"]).write_text("{}")
    with pytest.raises(ValueError):
        reconcile_research_identities(d, ())


def test_unresolved_picked_identity_blocks_scoring_without_renormalizing_it_away(
    ownership_case_factory,
):
    d, path = ownership_case_factory()
    capture = json.loads(path.read_text())
    picked = next(p for p in capture["players"] if p["pick_count"] > 0)["player_id"]

    def mutate(data):
        for body in data.values():
            for r in body["response_body"]["data"]:
                if r["playerId"] == picked:
                    r["name"] = "Unresolved Person"

    d = replace_source(d, "player-pools-by-tier.json", mutate)
    obs = observe_ownership(reconcile_research_identities(d, ()), capture, minimum_coverage=1)
    assert obs["status"] == "blocked_incomplete_identity_coverage"
    assert obs["unmapped_picks"]
    assert min(obs["ownership_mass_coverage_by_tier"].values()) < 1


def test_empty_entries_are_not_identical_submitted_lineups():
    capture = {
        "players": [
            {"player_id": "a", "tier_id": 1, "pick_count": 2},
            {"player_id": "b", "tier_id": 2, "pick_count": 2},
        ],
        "entries": [{"player_ids": ["a", "b"]}] * 2 + [{"player_ids": []}] * 8,
    }
    result = submitted_ownership(capture, {1, 2})
    assert result.empty_count == 8
    assert len(result.lineups) == 2
    from collections import Counter

    assert max(Counter(result.lineups).values()) == 2
    capture["entries"].append({"player_ids": ["a"]})
    with pytest.raises(ValueError):
        submitted_ownership(capture, {1, 2})


def test_published_pick_totals_must_match_entries():
    capture = {
        "players": [{"player_id": "a", "tier_id": 1, "pick_count": 99}],
        "entries": [{"player_ids": ["a"]}],
    }
    with pytest.raises(ValueError, match="pick counts"):
        submitted_ownership(capture, {1})


def test_provider_set_mismatch_and_ambiguous_canonical_name_fail_closed(ownership_case_factory):
    d, _ = ownership_case_factory("ids")

    def change_ids(data):
        data["players"][0]["dg_id"] = 999

    broken = replace_source(d, "player-decompositions.json", change_ids)
    with pytest.raises(ValueError):
        reconcile_research_identities(broken, ())
    d, _ = ownership_case_factory("names")

    def duplicate_forecast(data):
        row = {**data["baseline"][0], "dg_id": 999}
        data["baseline"].append(row)

    def duplicate_moments(data):
        row = {**data["players"][0], "dg_id": 999}
        data["players"].append(row)

    d = replace_source(d, "pre-tournament.json", duplicate_forecast)
    d = replace_source(d, "player-decompositions.json", duplicate_moments)
    result = reconcile_research_identities(d, ())
    assert len(result["unresolved"]) == 1
