# Archived cut-calibration diagnostics

This 2026-12-14 research slice adds observed calibration for the DataGolf anchor.
It fits no parameters and does not change live selections, bankroll gates or
manual placement.

## Archived cut calibration

`calibration.py` matches admitted pre-lock DataGolf baseline forecasts to a
reconciled final Splash capture. It verifies source bytes, decision version,
event identity and chronology. DataGolf's explicit `Last, First` ordering is
reversed before the existing orthographic normalization; both sides must have
one unique matching name. There is no fuzzy or nickname inference.

Final capture schema v3 preserves public `competing_status`. V1/v2 captures still
verify for reconciliation, and v2 missing-round exceptions remain supported.
The cut label is false only for explicit `CUT`, true only for normal-status
golfers completing every event round, and unavailable for WD, DQ, unknown status
or incomplete ambiguous records. An explicit CUT with every round completed is
rejected as contradictory. Absent rounds are never invented to create labels.

The diagnostic reports Brier score, predeclared reliability bins, label/identity
exclusions and classified coverage. Below the declared coverage threshold the
aggregate metrics are withheld. Scores are conditional on classified golfers;
WD/DQ and name exclusions are not random missingness. The reference is a fixed
50% probability, not an in-sample fitted climatology. There is no fitted
calibration adjustment or profit claim, and golfers are not independent weeks.

Run from `golf-trading/`, using new output paths:

```sh
PYTHONPATH=. .venv/bin/python scripts/backtest_splash.py --output artifacts/splash-backtest/decision-universe-v2.json admit-decisions --archive-roots artifacts/splash-week artifacts/splash-capture
PYTHONPATH=. .venv/bin/python scripts/calibrate_splash.py --decisions artifacts/splash-backtest/decision-universe-v2.json --captures artifacts/splash-backtest/calibration-001/open-capture.json artifacts/splash-backtest/calibration-001/wyndham-capture.json --output artifacts/splash-backtest/calibration-001/report-final.json
```

The new final captures were obtained through the existing read-only `capture-final`
command into separate paths; original campaign captures remain intact. These
development weeks are already inspected and cannot validate a new strategy.
Config: `splash.research_calibration` declares bins, minimum classified coverage
and the fixed reference probability. The CLI refuses overwrites and duplicate
slates, records source/code hashes and keeps each event's metrics separate.

| Development case | Classified / forecasts | Made cuts | Brier | 50% reference |
| --- | ---: | ---: | ---: | ---: |
| Open | 143 / 156 | 73 | 0.214009 | 0.25 |
| Wyndham | 134 / 147 | 75 | 0.230052 | 0.25 |

Open excludes twelve unmatched/ambiguous identities and one withdrawal/DQ among
matched forecasts. Wyndham excludes nine identities and four withdrawal/DQ
records. Reports also list unmatched final golfers. These are descriptive
anchor scores on classified subsets, not calibration of our joint model.

The first run uncovered and led to correction of an admission-unit bug. See
the [probability contract correction](splash-probability-units.md) before using
any pre-v2 decision or old campaign result.

