# Broader Splash search: development evidence

2026-12-31. This study finds a promising conditional attack candidate, not a
demonstrated real-world profitable strategy or an effective paid hedge.
Original studies, production defaults and the frozen opening paper protocol
remain unchanged. No new API access, subscription or entry purchase was needed.

## What changed

The original Wyndham study had **five unique candidates and 16 portfolios**;
six was its candidate cap, not its realized count. All 15 paid portfolios fail
the expected-profit floor in the original selection draws. Single-entry EV
ranges from -$1.72 to -$0.46; tail limits are not the reason for cash selection.
All 20 directional pair/attack hedge checks encounter the full-fee tail
obstruction described below.

The new candidate bank preserves every original lineup. It adds one-player
tier alternatives minimizing SG sacrificed per log ownership reduction, then
their combined lineup, with further combinations only if budget remains. This
is a proposal heuristic using DataGolf SG and frozen earlier-event ownership
probabilities; it changes neither golfer forecasts nor opponent probabilities.
The realized bank has 12 distinct lineups and 79 portfolios of up to two entries,
using the existing `research_selection.max_candidates/max_portfolios` limits.
No new tunables or edits to frozen `settings.yaml` were needed.

`diagnose_splash_search.py` freezes candidates, bounds, source/code hashes,
runtime versions, stress cases and independent simulation seeds before drawing
new selection outcomes. The experiment ID and source hash determine the seeds.
The original universe is inspected development material, not a historical
holdout. Separate Monte Carlo draws test a frozen decision within the same
assumed model. Six contexts are declared using the existing
`research_opponents.max_scenarios` limit: baseline golf across the four prior
field assumptions, then half-skill golf across the two independent fitted fields.
Other prior golf stresses are not tested for this new policy in this slice.

The rejection audit exposes EV, target/first-place probability, tail loss, full
fee-loss frequency, MC error and rejection reasons for every portfolio. Each
pair is checked against both constituent attacks, with individual hedge-gate
failures, attack/pair eligibility and overall paid-hedge qualification.
Forced nonempty singleton/pair controls are frozen separately for diagnosis;
they are not eligibility overrides or live proposals.

## Independent conditional evaluation

The selected attack is `search-011`, combining the ownership-efficient tier
alternatives. The joint attack is `search-010` plus `search-011`. Every case uses
32 outer × 128 inner draws. Net below includes entry fees and integer tied-prize
allocation, before subscription expense. MC SE is clustered by outer draw.

| Golf / opponent field | $5 attack net | Attack MC SE | $10 joint attack net |
| --- | ---: | ---: | ---: |
| Baseline / fitted independent | +$1.11 | $0.49 | +$0.26 |
| Baseline / fitted independent repeat | +$1.47 | $0.57 | +$1.30 |
| Baseline / assumed rank styles | +$1.65 | $0.55 | +$1.31 |
| Baseline / fixed SG rank-1 | +$0.95 | $0.52 | -$0.22 |
| Half skill / fitted independent | +$1.79 | $0.55 | -$0.54 |
| Half skill / fitted independent repeat | +$2.08 | $0.65 | +$0.12 |

Baseline/fitted-independent attack: $270 target probability 10/4096 (0.244%),
any-first probability 15/4096 (0.366%), full $5 fee loss 90.33%, worst-10% mean
loss $5. The joint attack increases target hits to 14/4096 (0.342%), but loses
both fees 81.49% of the time and has worst-10% mean loss $10. Its baseline
expected net is lower than the single entry. More winning opportunities do not
automatically mean better EV or downside protection.

Half-skill golf changes the true simulated outcomes while opponents retain
their frozen full-signal beliefs. It is not a forecast of how real entrants
would adapt. The shared-style field is already known to overproduce observed
duplication and remains a stress control, not a calibrated case. All fields
within a golf case share draws; these are not six independent event samples.

## Why the paid hedge still fails

In the selection bank, all **132 directional pair checks** fail to qualify, and all encounter the
sample tail obstruction. With nonnegative payouts, a $5 attack can lose at most
$5. A two-entry portfolio can lose $10. If zero combined payout occurs in at
least the entire worst-10% probability mass, its tail loss is $10 and cannot
strictly improve the attack's at-most-$5 tail loss. This is a mathematical
conditional statement; the frequency estimate here comes from simulation,
not an established population probability.

The paid-hedge policy therefore retains the attack plus unspent cash. The
two-entry policy is an additional attack, not a hedge. A paid hedge must earn
its role through joint after-fee recovery and strict tail reduction; the study
does not relax that definition or recommend increasing entry volume.

## Replay and verification

From `golf-trading/`:

```sh
PYTHONPATH=. .venv/bin/python scripts/diagnose_splash_search.py \
  --source-run artifacts/splash-backtest/ownership-payout-002 \
  --ownership-fit artifacts/splash-backtest/ownership-fit-002/fit.json \
  --experiment-id broader-search-20261231-v1 \
  --output-root artifacts/splash-backtest/broader-search-002
```

Choose a new output directory to replay; never overwrite a run. Keep the same
ID for exact reproduction, not a new untouched-evaluation claim. Run `001`
was stopped during slow reference execution without completing the study;
`002` is the completed run. Do not retune on its evaluation draws.

The separate `exact_search.py` NumPy evaluator preserves the v1 selection rules
without modifying the frozen selector. It computes exact competition ranks,
integer tie shares and every leftover cent. The complete original 4,096-draw
frozen selection artifact reproduces identically in about seven seconds;
`compatibility-proof.json` binds the equal hashes. Tests also compare every
metric, profit sample, remainder and entire plan against the reference across
random tied score tables, multiple payouts, full-copy fields and multirank prizes.
NumPy is now a declared Python dependency; this run used version 2.6.0.

Artifacts under `broader-search-002/`: pre-draw `freeze.json`, compatibility
proof, original/broader rejection audits, frozen qualified/forced policies,
selection and evaluation draws, six sealed case reports and `summary.json`.
The source receipts and existing opening-protocol code/config hashes verify.
Full `make test`: 924 passed, 491 existing SQLAlchemy deprecation warnings;
focused Ruff/format and diff checks pass.

## What this supports next

Promote this candidate to a separately declared prospective research comparison,
not the existing frozen four-week trial or live staking. Keep the original
baseline and no-entry choices visible. Seek independent event weeks, realistic
joint ownership and source-backed course/cut/field evidence. One contest archetype,
assumed golf worlds, fixed fields and a larger bounded search cannot establish
real profitability, calibrated uncertainty, subscription value or bankroll safety.
