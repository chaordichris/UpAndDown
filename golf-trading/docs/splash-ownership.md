# Research identities and public ownership

`ownership_identity.py` reconstructs a separate research pool from byte-bound
admitted forecast, decomposition and Splash tier-pool sources. It preserves
original admitted IDs, then uses unique canonical names (including provider
comma order and existing orthographic normalization). A world rank is not
required to identify a golfer for this research layer.

Nickname/full-name differences require explicit `ResearchIdentityAlias` rows
under `splash.research_ownership.aliases`. These declare exact source names,
DataGolf IDs, both countries and an evidence note. Provider IDs/names must agree
across forecast/decomposition files, aliases have country guards, and mappings
must be one-to-one. Ambiguous names and missing model rows stay unresolved.
The table contains research assumptions, not production-approved rank overrides.
Production mapping rules, original admission artifacts and original simulations
are unchanged. Reconstruction today does not establish pre-lock availability.

Observed reconstruction on 2026-12-15:

| Event | Original mapped pool | Reconstructed pool | Observed pick mass covered |
| --- | ---: | ---: | ---: |
| Open | 122 | 156 | 100% in every tier |
| Wyndham | 124 | 144 | 100% in every tier |

Wyndham's Daniel Berger and Garrick Higgo have no matching rows in the captured
forecast and remain unresolved; neither has observed picks. Complete observed
pick-mass coverage is not proof of complete eligible or lock-time field coverage.
Missing world ranks remain missing; no production ranks or score anchors are
invented. Earlier exclusions remain auditable in the original universe.

Ownership counts are reconstructed from complete one-per-tier submitted entries
and checked against each published golfer pick count. Empty entries are counted
separately and excluded from choice denominators and submitted-lineup duplication.
Partial rosters fail closed. The final capture must reconcile before observation
construction; missing identities with positive ownership block the default
100% coverage gate rather than being normalized away.

The earlier duplication diagnostic incorrectly grouped empty rosters as identical
lineups. Correct counts are:

| Event | Filled entries | Submitted rosters | Empty entries | Largest submitted duplicate group |
| --- | ---: | ---: | ---: | ---: |
| Open | 1,112 | 1,106 | 6 | 4 |
| Wyndham | 334 | 331 | 3 | 2 |

The earlier reported maxima of six/three were empty-roster groups. This corrects
the diagnostic and documentation; frozen payout simulations were not reselected
or rewritten. The concentrated chalk scenario's 108 duplicates remains far from
the observed submitted fields.

```sh
PYTHONPATH=. .venv/bin/python -m pytest tests/unit/test_splash_ownership_identity.py -q
```

The earlier-event model below fits Open observations and freezes its protocol
before opening Wyndham labels. Both events were already inspected; this cannot
create an untouched test.

## Earlier-event ownership fit

`ownership_forecast.py` considers inverse-rank choice probabilities
`q_i = rank_i^(-alpha) / sum(rank^(-alpha))` within each tier. The two families
rank players by DataGolf SG or Splash-reported DataGolf world rank. Ties use
midranks; missing public ranks share the worst tied ordinal, without inventing
provider ranks. The discrete alpha grid has masses proportional to
`exp(-0.5 * ((alpha - prior_mean) / prior_sd)^2)` and equal family priors.

Training averages categorical log loss over tiers, then events within each
week. A generalized posterior multiplies those week scores by the declared
`week_likelihood_weight` (50). It does not treat every pick as an independent
week. This power and prior are assumptions, not calibrated uncertainty. Config
is under `splash.research_ownership`. The target is the posterior probability
mixture; evaluation reports proper log/Brier scores and descriptive variation.

The fit rejects duplicate, target, same-week or later training events and binds
the complete target identity artifact. Training and evaluation features must
match their source identities. The CLI saves the fit, protocol and source/code
receipt before opening target ownership. Evaluation never refits. Public field
checks draw one global posterior state per field and independent tier choices
conditional on it; account styles and cross-tier entrant preferences remain
unmodeled. Empty entries are not simulated as lineup choices.

```sh
PYTHONPATH=. .venv/bin/python scripts/fit_splash_ownership.py \
  --decisions artifacts/splash-backtest/decision-universe-v2.json \
  --training-capture artifacts/splash-backtest/calibration-001/open-capture.json \
  --target-contest 098f6ec3-38af-4332-a6f6-989b3e4b0c1a \
  --target-capture artifacts/splash-backtest/calibration-001/wyndham-capture.json \
  --output-root artifacts/splash-backtest/ownership-fit-002
```

Observed on 2026-12-15, Open training → Wyndham development check:

| Forecast | Mean log loss | Mean multiclass Brier | Mean tier total variation |
| --- | ---: | ---: | ---: |
| Fitted probability mixture | 2.413050 | 0.877605 | 0.281316 |
| Fixed SG rank exponent 1 | 2.426117 | 0.883935 | 0.283883 |
| Fixed Splash rank exponent 1 | 2.526109 | 0.911260 | 0.342958 |
| Uniform | 2.660240 | 0.913060 | 0.407730 |
| Fixed SG rank exponent 3 | 3.971668 | 1.287496 | 0.626762 |

Lower scores are better. The small gain over SG rank-only is not evidence of
profitable lineups. Under this declared likelihood, most mass is on the SG
family with exponent 0.75 or 1. In 100 predictive fields with 331 submitted
entries, the maximum duplicate group's 10th–90th percentile is 1–2; observed
maximum is two. A further post-hoc check on those same generated fields found
0–1 duplicate pairs in the central 80% versus four observed pairs. Matching
maximum group size alone did not establish joint calibration. Entrant styles
and cross-tier dependence remain material gaps. These are conditional checks,
not calibrated credible intervals.

Only one earlier event trained the model. Both events were previously inspected;
Open's final data were retrieved after Wyndham's decision, and identities were
reconstructed today. This is a chronological retrospective development check,
not an untouched or as-of test. The original `ownership-fit-001` is retained;
final-code `002` reproduces its scores/field diagnostics exactly without tuning.
All seven pipeline artifacts and receipt source hashes verified. Fit hash:
`096303831061ef509edd5f8554d6f26a95e457ea1de1e7c055e6348757ea99ed`.
Evaluation hash: `6fe56600b17382853a1feba8c59bb2192980b458cdc90842232dea4d0c07e20a`.

Required `make test`: 881 passed; focused Ruff/new-file formatting/diff checks
pass. Next: run a new conditional payout experiment using this research pool
and ownership forecast, preserve the old 60 scenarios, and assess joint lineup
realism on more events. Production strategies, subscriptions and capital gates
remain unchanged; no new ROI or subscription-recovery claim is made.
