# Earlier-event cut calibration research

`earlier_calibration.py` fits a bounded, shrinkage adjustment to DataGolf make-cut
probabilities. This is a marginal diagnostic experiment. It does not alter the
joint simulator, lineup selector, live defaults, capital gates or bet placement.

For grid offset `eta`, the adjusted probability is
`logistic(logit(p) + eta)`. The grid prior has mass proportional to
`exp(-0.5 * (eta / prior_sd)^2)`. Within each event, average Bernoulli log scores
across classified golfers; within each week, average those event scores. Add the
sum of week scores, multiplied by `week_likelihood_weight`, to log prior masses.
Normalize to obtain a discrete generalized posterior. Predictions average the
shifted probabilities over that posterior, rather than plugging in its mean.

This deliberately treats a week as the information unit; doubling golfer rows
or adding an identical event in the same week does not double confidence.
The declared likelihood power is a research assumption. These weights are not
validated credible intervals. WD/DQ and identity exclusions are non-random;
classification coverage gates still apply. Exact 0/1 anchors remain endpoints;
contradictory endpoint labels are rejected. If distinct earlier weeks fall below
`minimum_training_weeks`, the adjustment is disabled and predictions return the
original DataGolf fractions exactly. Settings live under `splash.research_cut_fit`;
one minimum week permits an engineering smoke, not strategy qualification.

Training rejects duplicate events, the target event, target-week/later events,
events ending at or after the target decision, and invalid observation records.
The verified evidence builder derives the week from the final capture's event
start and checks it against decision admission. A frozen fit binds the entire
target decision hash. Evaluation cannot substitute a different forecast.

`--mode as_of` also rejects training snapshots captured after the target decision.
`--mode retrospective_development` permits later retrieval of an earlier event's
final data but records those event IDs and marks the training vintage non-as-of.
Neither mode can manufacture untouched evaluation weeks: all inspected archive
slates remain development-only under the campaign rules.

The CLI writes immutable `fit.json` and `freeze.json` before opening the target
capture. The freeze binds scoring settings, training files, target decision,
code and configuration hashes. A failed evaluation preserves the freeze;
choose a new directory for any subsequent attempt. Successful evaluation writes
`evaluation.json`, linked to the freeze, comparing proper scores on the exact
same classified target rows, with no refitting or automatic reselection.

## Observed development smoke — 2026-12-14

```sh
PYTHONPATH=. .venv/bin/python scripts/fit_splash_cut_calibration.py \
  --decisions artifacts/splash-backtest/decision-universe-v2.json \
  --target-contest 098f6ec3-38af-4332-a6f6-989b3e4b0c1a \
  --training-captures artifacts/splash-backtest/calibration-001/open-capture.json \
  --evaluation-capture artifacts/splash-backtest/calibration-001/wyndham-capture.json \
  --mode retrospective_development \
  --output-root artifacts/splash-backtest/earlier-cut-retro-002
```

Open contributes one earlier week and 143 classified observations; Wyndham has
134 classified evaluation observations. With the committed grid, prior SD 0.5
and week power 1, posterior mean offset is 0.002063. Wyndham Brier worsens from
0.230052 to 0.230138 (delta +0.0000862374; lower is better). The grid and power
were fixed before this run and were not retuned after evaluation. This tiny
sample does not support an adjustment or profitability claim. Preserve the
negative result. The prior `retro-001` run is retained; `retro-002` records final
code hashes and produces the same scores.

Fit hash: `ae6687061e96373872fc676fbec40375b8cf779f326ecc06efcdf86ecbdf6bb7`.
Freeze hash: `5834ab37055b2a0647e547487fafc062dc8d2b651bc23fb5feee86124af8884e`.
Evaluation hash: `7bb05262e5abbebbb42f617d240140518243edcbe20580542c522c0ac9fae24b`.
All three artifact hashes and the freeze's source-file hashes verified locally.

The same command with `--mode as_of` and output root
`artifacts/splash-backtest/earlier-cut-asof-001` exited 2:
`as_of training capture is after the target decision`. It created no fit directory.
Open ended in July, but its final snapshot was retrieved in December, after the
August Wyndham decision. Earlier event dates alone do not establish data vintage.

Next: collect many more independently timestamped weeks and resolve the
[field/course evidence gates](splash-input-readiness.md). Predeclare future model
comparisons and test periods before inspection. Joint score/cut and ownership
calibration, followed by payout-aware attack/hedge evaluation with week-level
uncertainty, remains necessary before any deployment claim. This marginal offset
must not be wired into coherent joint cut draws as an independent cut flag.
