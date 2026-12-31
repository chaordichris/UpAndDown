import json
import sys

import pytest

from scripts import fit_splash_ownership as cli
from src.fantasy.splash.campaign import verify_source_files
from src.fantasy.splash.decision_evidence import seal_artifact, verify_artifact


def setup_args(tmp_path, monkeypatch, make, *, valid_target=True):
    train, train_path = make(
        "earlier", "2026-07-13", "2026-07-16T05:00:00Z", "2026-07-19T20:00:00Z"
    )
    target, target_path = make("target")
    universe = tmp_path / "universe.json"
    universe.write_text(json.dumps(seal_artifact({"decisions": [train, target]})))
    if not valid_target:
        target_path.unlink()
    out = tmp_path / "run"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "fit",
            "--decisions",
            str(universe),
            "--training-capture",
            str(train_path),
            "--target-contest",
            "target",
            "--target-capture",
            str(target_path),
            "--output-root",
            str(out),
        ],
    )
    return out


def test_real_cli_freezes_before_target_ownership_and_refuses_overwrite(
    tmp_path, monkeypatch, ownership_case_factory
):
    out = setup_args(tmp_path, monkeypatch, ownership_case_factory)
    original = cli.observe_ownership
    seen = 0

    def checked(identity, capture, **kwargs):
        nonlocal seen
        seen += 1
        if seen == 2:
            assert (out / "fit.json").exists() and (out / "freeze.json").exists()
        return original(identity, capture, **kwargs)

    monkeypatch.setattr(cli, "observe_ownership", checked)
    cli.main()
    fit, receipt, evaluation = [
        json.loads((out / name).read_text())
        for name in ("fit.json", "freeze.json", "evaluation.json")
    ]
    for artifact in (fit, receipt, evaluation):
        verify_artifact(artifact)
    assert receipt["target_ownership_read"] is False
    assert receipt["fit_hash"] == fit["artifact_hash"] == evaluation["fit_hash"]
    assert evaluation["freeze_hash"] == receipt["artifact_hash"]
    assert evaluation["parameters_refitted"] is False
    verify_source_files(receipt["files"])
    with pytest.raises(SystemExit):
        cli.main()


def test_unavailable_target_preserves_preceding_fit(tmp_path, monkeypatch, ownership_case_factory):
    out = setup_args(tmp_path, monkeypatch, ownership_case_factory, valid_target=False)
    with pytest.raises(SystemExit):
        cli.main()
    assert (out / "fit.json").exists() and (out / "freeze.json").exists()
    assert not (out / "evaluation.json").exists()


def test_fit_only_does_not_require_or_open_target_labels(
    tmp_path, monkeypatch, ownership_case_factory
):
    out = setup_args(tmp_path, monkeypatch, ownership_case_factory, valid_target=False)
    argv = list(sys.argv)
    index = argv.index("--target-capture")
    del argv[index : index + 2]
    argv.append("--fit-only")
    monkeypatch.setattr(sys, "argv", argv)
    cli.main()
    assert (out / "fit.json").exists()
    assert not (out / "target-observations.json").exists()
    assert not (out / "evaluation.json").exists()
    assert json.loads((out / "freeze.json").read_text())["target_capture_path"] is None
