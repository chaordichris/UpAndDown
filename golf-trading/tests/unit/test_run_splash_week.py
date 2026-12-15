"""SP-2 weekly-runner tests.

Two layers:
  * Engine tests drive the orchestrator with fake stage handlers (same stage
    names/outputs as production) so the resume / force / gate / seed machinery
    is verified without the heavier transform dependencies.
  * One integration test runs the REAL preflight stage against the checked-in
    rungood fixtures to prove the gate fails closed end to end. It skips when
    the transform modules can't import (they require Python 3.11+).
"""

from __future__ import annotations

import pytest

from scripts import run_splash_week as rw

CONFIG = rw.SplashRunConfig(simulations=10, sensitivity_simulations=5)


# ---------------------------------------------------------------------------
# Fake stage handlers
# ---------------------------------------------------------------------------

def _writer(name: str, side_inputs: tuple[str, ...] = ()):
    def handler(ctx: rw.StageContext) -> rw.StageResult:
        # A production stage that reads a side input writes different output
        # when that side input changes -- capture applying rank overrides is
        # exactly this. Mirroring it lets the tests observe invalidation
        # propagating downstream instead of stopping at the edited stage.
        side = {
            filename: (ctx.week_dir / filename).read_text()
            for filename in side_inputs
            if (ctx.week_dir / filename).exists()
        }
        for label, path in ctx.output_paths.items():
            rw._write_json(path, {"stage": name, "label": label, "side_inputs": side})
        return rw.StageResult()

    return handler


def _fake_preflight(block: bool):
    def handler(ctx: rw.StageContext) -> rw.StageResult:
        rw._write_json(ctx.output_paths["preflight_report"], {"passed": not block})
        return rw.StageResult(blocked=block, detail="preflight blocked: test" if block else "")

    return handler


def _fake_stages(*, block_preflight: bool = False) -> tuple[rw.Stage, ...]:
    stages = []
    for stage in rw.STAGES:
        if stage.name == "preflight":
            handler = _fake_preflight(block_preflight)
        else:
            handler = _writer(stage.name, stage.side_inputs)
        # side_inputs must be mirrored from the real stage: it feeds the
        # inputs_hash, so dropping it here would quietly stop exercising
        # side-input cache invalidation.
        stages.append(rw.Stage(stage.name, stage.outputs, handler, side_inputs=stage.side_inputs))
    return tuple(stages)


def _run(tmp_path, **kwargs):
    params = dict(contest_ref="contest-1", week_dir=tmp_path, config=CONFIG, stages=_fake_stages())
    params.update(kwargs)
    return rw.run_splash_week(**params)


# ---------------------------------------------------------------------------
# Engine behaviour
# ---------------------------------------------------------------------------

def test_full_run_completes_and_writes_terminal_artifacts(tmp_path) -> None:
    manifest = _run(tmp_path)

    assert manifest["status"] == "completed"
    assert manifest["blocked_stage"] is None
    assert [s["name"] for s in manifest["stages"]] == list(rw.STAGE_NAMES)
    assert all(s["status"] == "completed" for s in manifest["stages"])
    # Terminal artifacts land at the production filenames.
    assert (tmp_path / "lineup-card.json").exists()
    assert (tmp_path / "splash-dfs.status.json").exists()
    assert (tmp_path / rw.MANIFEST_FILENAME).exists()


def test_rerun_replays_deterministically(tmp_path) -> None:
    first = _run(tmp_path)
    second = _run(tmp_path)

    assert all(s["status"] == "skipped" for s in second["stages"])
    # Same inputs_hash and output hashes stage-for-stage.
    assert [s["inputs_hash"] for s in first["stages"]] == [
        s["inputs_hash"] for s in second["stages"]
    ]
    assert [s["outputs"] for s in first["stages"]] == [s["outputs"] for s in second["stages"]]


def test_config_change_invalidates_cache(tmp_path) -> None:
    _run(tmp_path)
    changed = rw.run_splash_week(
        contest_ref="contest-1",
        week_dir=tmp_path,
        config=rw.replace(CONFIG, simulations=999),
        stages=_fake_stages(),
    )
    # Config feeds every inputs_hash, so nothing may skip on a config change.
    assert all(s["status"] == "completed" for s in changed["stages"])


def test_editing_a_side_input_invalidates_the_capture_cache(tmp_path) -> None:
    """A rank-override edit must not be masked by a warm cache.

    This is the whole point of declaring side_inputs: the overrides file is read
    by capture but not produced by it, so without it in the inputs_hash a
    re-run would skip capture and silently ignore the repair.
    """
    overrides = tmp_path / rw.RANK_OVERRIDES_FILENAME
    overrides.write_text("[]\n")
    _run(tmp_path)
    assert all(s["status"] == "skipped" for s in _run(tmp_path)["stages"])

    overrides.write_text('[{"splash_player_name": "Kris Ventura"}]\n')
    rerun = {s["name"]: s["status"] for s in _run(tmp_path)["stages"]}

    assert rerun["capture"] == "completed"
    # And the invalidation has to propagate, or anchors would still be built
    # from the pre-override ranks.
    assert rerun["anchors"] == "completed"
    assert rerun["preflight"] == "completed"


def test_creating_a_side_input_invalidates_the_capture_cache(tmp_path) -> None:
    """Going from no overrides file to one is the common repair path."""
    _run(tmp_path)
    (tmp_path / rw.RANK_OVERRIDES_FILENAME).write_text('[{"splash_player_name": "X"}]\n')

    assert {s["name"]: s["status"] for s in _run(tmp_path)["stages"]}["capture"] == "completed"


def test_side_inputs_do_not_perturb_hashes_of_other_stages(tmp_path) -> None:
    """Stages that declare no side inputs must hash exactly as before.

    Guards the conditional in _stage_inputs_hash: adding the key unconditionally
    would invalidate every previously recorded manifest in the repo.
    """
    manifest = _run(tmp_path)
    by_name = {s["name"]: s for s in manifest["stages"]}
    no_side_input = rw.Stage("anchors", rw.STAGES[2].outputs, _writer("anchors"))

    assert no_side_input.side_inputs == ()
    assert by_name["anchors"]["inputs_hash"] == rw._stage_inputs_hash(
        no_side_input,
        CONFIG,
        "contest-1",
        {
            name: {label: str(tmp_path / fn) for label, fn in stage.outputs.items()}
            for name, stage in ((s.name, s) for s in rw.STAGES[:2])
        },
        tmp_path,
    )


def test_force_from_reruns_from_stage_onward(tmp_path) -> None:
    _run(tmp_path)
    forced = _run(tmp_path, force_from="portfolios")

    by_name = {s["name"]: s for s in forced["stages"]}
    assert by_name["capture"]["status"] == "skipped"
    assert by_name["anchors"]["status"] == "skipped"
    assert by_name["preflight"]["status"] == "skipped"
    assert by_name["portfolios"]["status"] == "completed"
    assert by_name["sensitivity"]["status"] == "completed"
    assert by_name["status"]["status"] == "completed"


def test_preflight_block_halts_pipeline(tmp_path) -> None:
    manifest = rw.run_splash_week(
        contest_ref="contest-1",
        week_dir=tmp_path,
        config=CONFIG,
        stages=_fake_stages(block_preflight=True),
    )

    assert manifest["status"] == "blocked"
    assert manifest["blocked_stage"] == "preflight"
    ran = [s["name"] for s in manifest["stages"]]
    assert ran[-1] == "preflight"
    assert "portfolios" not in ran
    # The pipeline never pushed through the gate.
    assert not (tmp_path / "rungood-splash-portfolios.json").exists()
    assert not (tmp_path / "lineup-card.json").exists()


def _seed_prep_outputs(week_dir) -> None:
    prep = ("capture", "enrich", "anchors")
    for stage in rw.STAGES:
        if stage.name not in prep:
            continue
        for filename in stage.outputs.values():
            rw._write_json(week_dir / filename, {"seeded": filename})


def test_start_stage_seeds_earlier_stages_from_disk(tmp_path) -> None:
    _seed_prep_outputs(tmp_path)
    manifest = _run(tmp_path, start_stage="preflight")

    by_name = {s["name"]: s for s in manifest["stages"]}
    assert {n: by_name[n]["status"] for n in ("capture", "enrich", "anchors")} == {
        "capture": "seeded",
        "enrich": "seeded",
        "anchors": "seeded",
    }
    assert by_name["preflight"]["status"] == "completed"
    assert manifest["status"] == "completed"


def test_start_stage_missing_seed_raises(tmp_path) -> None:
    with pytest.raises(FileNotFoundError, match="seeded outputs"):
        _run(tmp_path, start_stage="preflight")


def test_unknown_stage_arg_rejected(tmp_path) -> None:
    with pytest.raises(ValueError, match="force_from"):
        _run(tmp_path, force_from="nope")


# ---------------------------------------------------------------------------
# Real preflight against checked-in fixtures (fail-closed contract)
# ---------------------------------------------------------------------------

def _transform_importable() -> bool:
    try:
        import src.fantasy.splash.parser  # noqa: F401

        return True
    except Exception:
        return False


@pytest.mark.skipif(
    not _transform_importable(),
    reason="transform chain modules require Python 3.11+",
)
def test_real_preflight_blocks_on_checked_in_fixtures(tmp_path) -> None:
    root = rw.PROJECT_ROOT
    seeds = {
        "contest-detail.json": root / "docs/fixtures/splash/contest-detail.redacted.json",
        "player-pools-by-tier.json": root / "tests/fixtures/splash/rungood-player-pools-by-tier.json",
        "datagolf-player-ranks.json": root / "tests/fixtures/splash/rungood-datagolf-player-ranks.json",
        "score-anchors-enriched.json": root / "tests/fixtures/splash/rungood-datagolf-score-anchors.json",
    }
    for filename, source in seeds.items():
        (tmp_path / filename).write_bytes(source.read_bytes())
    # Enrich outputs aren't read by preflight but must exist to seed the stage.
    rw._write_json(tmp_path / "pre-tournament.json", {})
    rw._write_json(tmp_path / "player-decompositions.json", {})
    rw._write_json(tmp_path / "datagolf-enrichment/field-updates.json", {})
    rw._write_json(tmp_path / "datagolf-enrichment/manifest.json", {})
    rw._write_json(tmp_path / "score-anchors-review.json", {})

    manifest = rw.run_splash_week(
        contest_ref=None,
        week_dir=tmp_path,
        config=CONFIG,
        start_stage="preflight",
        stages=rw.STAGES,  # real handlers
    )

    # The minimal fixture set (2 anchors across 6 tiers) must fail closed.
    assert manifest["status"] == "blocked"
    assert manifest["blocked_stage"] == "preflight"
    assert (tmp_path / "preflight-report.json").exists()
    assert not (tmp_path / "rungood-splash-portfolios.json").exists()


def test_week_manifest_binds_complete_field_and_enrichment_receipt(tmp_path):
    import hashlib

    manifest = _run(tmp_path)
    enrich = next(row for row in manifest["stages"] if row["name"] == "enrich")
    for label in ("field_updates", "enrichment_manifest"):
        record = enrich["outputs"][label]
        assert record["hash"] == hashlib.sha256(rw.Path(record["path"]).read_bytes()).hexdigest()
