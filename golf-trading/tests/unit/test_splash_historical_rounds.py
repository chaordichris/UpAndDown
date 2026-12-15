import copy
import json
from pathlib import Path

import httpx
import pytest

from src.fantasy.splash.campaign import verify_source_files
from src.fantasy.splash.decision_evidence import verify_artifact
from src.fantasy.splash.historical_rounds import (
    HistoricalRoundCaptureConfig,
    HistoricalRoundRequest,
    capture_rounds,
    normalize_rounds,
)

REQUEST = HistoricalRoundRequest(13, 2025)
CUTOFF = "2026-08-05T15:54:17Z"
CONFIG = HistoricalRoundCaptureConfig(1, 3)


def payload():
    def round_(score, par=70):
        return {
            "score": score,
            "course_par": par,
            "course_num": 10,
            "course_name": "Test Course",
            "sg_total": 0.5,
        }

    return {
        "event_id": 13,
        "year": 2025,
        "tour": "pga",
        "event_completed": "2025-08-03",
        "scores": [
            {"dg_id": 1, "round_1": round_(68), "round_2": round_(72), "round_3": None},
            {"dg_id": 2, "round_1": round_(72), "round_2": round_(70)},
        ],
    }


def capture(root, handler, *, requests=(REQUEST,), **overrides):
    kwargs = dict(
        output_dir=root, target_decision_at=CUTOFF, config=CONFIG, api_key="private-test-key"
    )
    kwargs.update(overrides)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return capture_rounds(requests, client=client, **kwargs)


def test_normalization_uses_explicit_par_and_keeps_round_identity():
    result = normalize_rounds(payload(), REQUEST, target_decision_at=CUTOFF)
    verify_artifact(result)
    assert result["round_count"] == 4
    assert result["golfer_count"] == 2
    assert [r["score_relative_to_par"] for r in result["rounds"]] == [-2, 2, 2, 0]
    assert [
        p["mean_observed_score_relative_to_par"] for p in result["descriptive_course_profiles"]
    ] == [0, 1]
    assert result["joint_course_inputs_admitted"] is False
    assert result["historical_profitability_evidence"] is False
    changed = payload()
    changed["scores"][0]["round_1"]["course_par"] = 72
    assert (
        normalize_rounds(changed, REQUEST, target_decision_at=CUTOFF)["rounds"][0][
            "score_relative_to_par"
        ]
        == -4
    )


@pytest.mark.parametrize(
    "problem",
    [
        "event",
        "year",
        "tour",
        "same_day",
        "later",
        "missing_par",
        "nan_sg",
        "bool_sg",
        "bool_score",
        "duplicate_golfer",
        "extra_round",
        "no_rounds",
        "ambiguous_course",
    ],
)
def test_invalid_or_target_event_payloads_are_rejected(problem):
    data = payload()
    request = REQUEST
    if problem == "event":
        data["event_id"] = 14
    elif problem == "year":
        data["year"] = 2026
    elif problem == "tour":
        data["tour"] = "euro"
    elif problem in {"same_day", "later"}:
        request = HistoricalRoundRequest(13, 2026)
        data["year"] = 2026
        data["event_completed"] = "2026-08-05" if problem == "same_day" else "2026-08-06"
    elif problem == "missing_par":
        del data["scores"][0]["round_1"]["course_par"]
    elif problem == "nan_sg":
        data["scores"][0]["round_1"]["sg_total"] = float("nan")
    elif problem == "bool_sg":
        data["scores"][0]["round_1"]["sg_total"] = True
    elif problem == "bool_score":
        data["scores"][0]["round_1"]["score"] = True
    elif problem == "duplicate_golfer":
        data["scores"].append(copy.deepcopy(data["scores"][0]))
    elif problem == "extra_round":
        data["scores"][0]["round_5"] = data["scores"][0]["round_1"]
    elif problem == "no_rounds":
        data["scores"] = []
    else:
        data["scores"][1]["round_1"]["course_name"] = "Other Course"
    with pytest.raises((ValueError, KeyError)):
        normalize_rounds(data, request, target_decision_at=CUTOFF)


def test_capture_saves_hashes_and_refuses_overwrite(tmp_path):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=payload())

    root = tmp_path / "capture"
    result = capture(root, handler)
    assert len(seen) == 1
    assert seen[0].url.params["key"] == "private-test-key"
    assert result["status"] == "captured"
    verify_artifact(result)
    record = result["captures"][0]
    verify_source_files(record["files"])
    verify_artifact(json.loads((root / "pga-13-2025-normalized.json").read_text()))
    assert "private-test-key" not in (root / "manifest.json").read_text()
    assert record["captured_at"] > CUTOFF
    with pytest.raises(FileExistsError):
        capture(root, handler)
    assert len(seen) == 1
    Path(record["files"][0]["path"]).write_text("{}")
    with pytest.raises(ValueError):
        verify_source_files(record["files"])


@pytest.mark.parametrize(
    "failure", ["403", "429", "500", "transport", "malformed", "echo_key", "unused_nan"]
)
def test_errors_are_persisted_without_credentials_or_error_bodies(tmp_path, capsys, failure):
    seen = []

    def handler(request):
        seen.append(request)
        if failure == "transport":
            raise httpx.ConnectError("private-test-key in authenticated URL", request=request)
        if failure == "malformed":
            return httpx.Response(200, text="private-test-key")
        if failure == "unused_nan":
            data = payload()
            data["unused"] = float("nan")
            return httpx.Response(200, text=json.dumps(data))
        if failure == "echo_key":
            data = payload()
            data["debug_key"] = "private-test-key"
            return httpx.Response(200, json=data)
        return httpx.Response(int(failure), text="private-test-key private error body")

    root = tmp_path / failure
    result = capture(root, handler)
    assert result["status"] == "blocked"
    assert len(seen) == 1  # No automatic retries on denial/rate limits.
    assert sorted(p.name for p in root.iterdir()) == ["manifest.json"]
    assert "private-test-key" not in (root / "manifest.json").read_text()
    assert "private-test-key" not in str(capsys.readouterr())
    verify_artifact(result)


@pytest.mark.parametrize(
    "requests",
    [
        (),
        (REQUEST, REQUEST),
        (HistoricalRoundRequest(-1, 2025),),
        (HistoricalRoundRequest(13, 2025, "other"),),
        tuple(HistoricalRoundRequest(i, 2025) for i in range(1, 5)),
    ],
)
def test_invalid_batches_fail_before_network_or_directory_creation(tmp_path, requests):
    root = tmp_path / "capture"

    def handler(request):
        raise AssertionError("must not call provider")

    with pytest.raises(ValueError):
        capture(root, handler, requests=requests)
    assert not root.exists()


def test_public_sample_never_sends_key_or_impersonates_paid_target_data(tmp_path):
    sample = payload()
    sample.update(event_id=536, year=2021, event_completed="2021-04-11")

    def handler(request):
        assert request.url.path == "/historical-raw-data/sample"
        assert "key" not in request.url.params
        return httpx.Response(200, json=sample)

    result = capture(
        tmp_path / "sample",
        handler,
        requests=(HistoricalRoundRequest(536, 2021),),
        public_sample=True,
        api_key="",
    )
    assert result["captures"][0]["source_kind"] == "provider_public_sample"
    with pytest.raises(ValueError):
        capture(tmp_path / "wrong", handler, public_sample=True)


@pytest.mark.parametrize("http_status", [200, 403])
def test_cli_exit_and_persisted_manifest(tmp_path, monkeypatch, capsys, http_status):
    import sys
    from types import SimpleNamespace

    from scripts import capture_splash_historical_rounds as cli

    real_client = httpx.Client

    def handler(request):
        return httpx.Response(http_status, json=payload())

    monkeypatch.setattr(
        cli.httpx, "Client", lambda: real_client(transport=httpx.MockTransport(handler))
    )
    monkeypatch.setattr(
        cli,
        "get_settings",
        lambda: SimpleNamespace(
            splash=SimpleNamespace(research_history={"timeout_seconds": 1, "max_events": 3}),
            secrets=SimpleNamespace(datagolf_api_key="private-test-key"),
        ),
    )
    root = tmp_path / "cli"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "capture",
            "--events",
            "13:2025",
            "--target-decision-at",
            CUTOFF,
            "--output-root",
            str(root),
        ],
    )
    if http_status == 403:
        with pytest.raises(SystemExit) as error:
            cli.main()
        assert error.value.code == 1
    else:
        cli.main()
    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["status"] == ("captured" if http_status == 200 else "blocked")
    assert "private-test-key" not in str(capsys.readouterr())
