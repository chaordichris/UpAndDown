import copy
import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from src.fantasy.splash.conditional_archive import (
    ConditionalArchiveConfig,
    conditional_archive_fixture,
)
from src.fantasy.splash.decision_evidence import seal_artifact


def cfg(**changes):
    return replace(
        ConditionalArchiveConfig(5, 2, (-2, -2, -2, -2), 0.5, (1, 3, 5), 6, 100), **changes
    )


def rehash(data):
    return seal_artifact(
        {k: v for k, v in data.items() if k not in {"inputs_hash", "artifact_hash"}}
    )


def test_fixture_preserves_full_forecasts_but_labels_restricted_pool(splash_conditional_decision):
    d = splash_conditional_decision
    f = conditional_archive_fixture(d, cfg())
    assert len(f["anchors"]) == 13 and len(f["contest"]["player_tiers"]) == 12
    assert f["contest"]["field_size"] == 12
    assert len(f["candidates"]) <= 6
    assert f["anchors"][0]["make_cut_probability"] == 0.5
    assert f["scoring_rules"]["cut_rounds"] == 2
    assert "restricted" in f["limitations"][1]
    shuffled = copy.deepcopy(d)
    shuffled["features"].reverse()
    assert conditional_archive_fixture(rehash(shuffled), cfg())["candidates"] == f["candidates"]


@pytest.mark.parametrize(
    "problem", ["bytes", "ids", "duplicate", "probability", "swap", "bounds", "cut_rounds"]
)
def test_fixture_rejects_changed_sources_or_ambiguous_inputs(splash_conditional_decision, problem):
    d = splash_conditional_decision
    config = cfg()
    if problem == "bytes":
        Path(d["sources"][0]["path"]).write_text("{}")
    elif problem in {"ids", "probability"}:
        p = Path(d["sources"][1]["path"])
        data = json.loads(p.read_text())
        data["baseline"][0]["dg_id" if problem == "ids" else "make_cut"] = (
            999 if problem == "ids" else 80
        )
        p.write_text(json.dumps(data))
        d["sources"][1]["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
        d = rehash(d)
    elif problem == "duplicate":
        d["features"].append(d["features"][0])
        d = rehash(d)
    elif problem == "swap":
        config = cfg(swap_tiers=(99,))
    elif problem == "bounds":
        config = cfg(max_candidates=1)
    else:
        config = cfg(cut_rounds=4)
    with pytest.raises(ValueError):
        conditional_archive_fixture(d, config)


def test_research_pool_expands_candidates_without_changing_original_admission(
    splash_conditional_decision,
):
    from src.fantasy.splash.ownership_identity import IDENTITY_VERSION

    d = splash_conditional_decision
    ids = seal_artifact(
        {
            "version": IDENTITY_VERSION,
            "decision_hash": d["artifact_hash"],
            "identity": d["identity"],
            "sources": d["sources"],
            "players": [
                dict(
                    datagolf_id=str(i),
                    tier_id=(i + 1) // 2 if i <= 12 else 6,
                    sg_per_round=2 - i / 10,
                )
                for i in range(1, 14)
            ],
        }
    )
    result = conditional_archive_fixture(d, cfg(), research_identities=ids)
    assert len(result["contest"]["player_tiers"]) == 13
    assert len(d["features"]) == 12
    assert result["research_identity_hash"] == ids["artifact_hash"]
    ids["decision_hash"] = "different"
    with pytest.raises(ValueError, match="bound decision"):
        conditional_archive_fixture(d, cfg(), research_identities=rehash(ids))
