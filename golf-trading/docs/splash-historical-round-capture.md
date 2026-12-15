# Historical round capture for Splash research

The access retry on 2026-12-14 returned HTTP 200 for the historical event catalog
and current pre-tournament predictions. Historical rounds returned HTTP 403 for
Wyndham 2025/2024 and Open 2017. DataGolf's [raw archive page](https://datagolf.com/raw-data-archive)
specifies Scratch PLUS annual access for raw downloads. Working prediction
access does not establish permission to retrieve raw historical rounds.
No subscription change or alternative private download route was attempted.

`capture_splash_historical_rounds.py` now provides a bounded capture/validation
path for explicit PGA event/year pairs. It issues one request per event, with
no retries or redirects. Controls are `splash.research_history.timeout_seconds`
and `max_events`; the current batch limit is three. Every run requires a new
output directory. Only validated responses are saved; denied/error responses
produce sanitized receipt statuses without response bodies or authenticated URLs.
Transport exception text is deliberately excluded. Exit 0 means captured,
exit 1 means a blocked receipt was written, and exit 2 means invalid arguments,
invalid configuration or a filesystem failure. An interrupted/disk-failed run
can leave a partial directory; inspect it and choose a new path for another run.

```sh
PYTHONPATH=. .venv/bin/python scripts/capture_splash_historical_rounds.py \
  --events 13:2025 \
  --target-decision-at 2026-08-05T15:54:17Z \
  --output-root artifacts/splash-backtest/historical-rounds-paid-001
```

The observed command exited 1 with `access_denied`, HTTP 403, and only a sealed
`manifest.json`. Its artifact hash is
`1d74af9c2f0f7fe0ded20ba8eb2b46788ef6d163069b3a834340efd09ce0b41f`.
The independent catalog inspection is retained at
`artifacts/splash-backtest/historical-rounds-001/event-list.json`.

The provider explicitly offers a [free 2021 Masters sample](https://feeds.datagolf.com/historical-raw-data/sample?file_format=json).
Use this separately from authenticated captures:

```sh
PYTHONPATH=. .venv/bin/python scripts/capture_splash_historical_rounds.py \
  --public-sample \
  --target-decision-at 2026-08-05T15:54:17Z \
  --output-root artifacts/splash-backtest/historical-rounds-sample-001
```

The observed command exited 0: 88 golfers, 284 rounds at Augusta. Its manifest
hash is `e48c67ec03c8fd529087f1f481506ddbce657096fb9eaa74d467dae3454fc146`;
normalized artifact hash is
`815db27d0e167898bad4f4cdddcdc5f9cd1fc80a69a638d20ad067843a9d38e2`.
Both artifact hashes and saved-file SHA-256 values verified. This sample proves
the adapter, not access to Sedgefield/Birkdale or strategy performance there.
The sample request sends no API key and cannot be relabeled as another event.

The typed normalizer verifies event/year/tour identity, unique golfer IDs,
explicit integer score/par/course ID, finite optional SG and supported rounds.
Completion dates must be earlier than the declared target decision's UTC date;
this calendar guard is not a precise completion-time or availability guarantee.
It preserves observed rounds only and never manufactures missed-round scores,
cut quotas, WD labels or pre-lock timestamps. All captures are retrospective;
retrieval timestamps and current bytes cannot establish original data vintage.

Normalized rows preserve DataGolf ID, round, course ID/name, score, par, relative
score and SG. Per-course/round summaries report observed counts and means only.
Raw field averages include field-strength and survivor-selection effects; using
them directly as the joint simulator's course intercept would mix baselines
with DataGolf's player strengths. `joint_course_inputs_admitted` stays false.

Next: obtain permitted target-course data; construct field-strength-adjusted
course inputs from strictly prior events, with uncertainty and independent
source-backed cut rules. Then test the builder against synthetic recovery and
real chronological replays before opening the joint-readiness gate. The
existing field-provenance and identity gates remain separate. Future campaign
comparisons still require untouched weeks; no current result validates a hedge.
