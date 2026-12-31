# Opening-season Splash preparation

Prepared 2026-12-31. All work here is research or paper tracking. Existing
production selection, manual placement, subscriptions and capital gates remain
unchanged. Monthly-access cached forecasts suffice for these experiments.

## Updated payout experiment

`analyze_splash_subscription.py --ownership-fit` now uses the frozen fit's
reconstructed target pool for both candidates and opponents. It checks the
identity/decision/source binding and preserves original admissions. Wyndham's
pool grows from 124 to 144 forecast-backed players; two unresolved unpicked
players remain excluded. The full assumed tournament field still has 147 IDs.

The separately declared `research_economics.ownership_study` uses fresh seeds,
the existing six-candidate bound, $270 net-profit objective, 32 outer × 128
inner draws, all five golf scenarios and four field assumptions. Two fields
draw from the earlier-event ownership posterior with independent tier choices;
one uses a 25% shared-quantile entrant-style assumption; one fixes SG rank-1.
Each field draws one posterior state and remains fixed across golf draws.
This is a sensitivity comparison, not an integrated joint posterior over fields
and golf or 20 independent historical events. Copying controls are generated
only when an attack is selected.

```sh
PYTHONPATH=. .venv/bin/python scripts/analyze_splash_subscription.py \
  --decisions artifacts/splash-backtest/decision-universe-v2.json \
  --contest-id 098f6ec3-38af-4332-a6f6-989b3e4b0c1a \
  --ownership-fit artifacts/splash-backtest/ownership-fit-002/fit.json \
  --objective subscription_target \
  --output-root artifacts/splash-backtest/ownership-payout-002
```

The selection chose cash for `attack_cash`, `joint` and
`attack_hedge_or_cash`: none of the bounded nonempty portfolios passed the
declared feasibility conditions. The forced mean-score single-entry control
remains visible. In baseline golf/fitted-independent evaluation it costs $5
and has modeled expected net -$1.64, any-first probability 2/4096, no $270
target hits, and $5 lower-tail loss. These are conditional Monte Carlo estimates,
not measured entry returns or proof all possible lineups are unprofitable.
No paid hedge was selected; cash selection provides no evidence of an effective
paid downside hedge. Pool reconstruction and opponent generation both changed,
so the difference from the previous study cannot be attributed to either alone.

Earlier 60 scenarios and original mappings remain intact. `ownership-payout-001`
is the exploratory run made while the preparation code was changing; `002`
binds the final executable sources. All studies retain assumed course means,
cut rules, full published capacity, payout ladder and restricted candidates.
They do not measure the incremental value of buying the annual archives.

## Joint opponent behavior

`ownership_fields.py` samples an entrant's tier choices either independently
or with a shared uniform quantile through rank-ordered inverse CDFs. Both paths
preserve conditional tier marginals exactly in distribution. Shared draws model
correlated chalk/contrarian choices without changing marginal ownership. The
mixing share is an explicit stress assumption, not fitted dependence, account
behavior or a calibrated posterior parameter.

`diagnose_splash_ownership.py` reports full duplicate-pair counts, maximum group
size and unique-lineup counts over 100 fields, conditional on the 331 submitted
Wyndham entries. Three empty entries are excluded. Observed: four duplicate
pairs, maximum group two, 327 unique rosters.

| Assumption | Duplicate pairs p10 / median / p90 | Max group p10 / median / p90 |
| --- | --- | --- |
| Fitted independent, first seed | 0 / 0 / 2 | 1 / 1 / 2 |
| Fitted independent, repeat seed | 0 / 0 / 1 | 1 / 1 / 2 |
| Assumed 25% shared rank style | 68 / 159 / 286 | 7 / 14 / 21 |
| Fixed SG rank-1 | 0 / 0 / 2 | 1 / 1 / 2 |

The independent model still underproduces pairs. The shared-style case greatly
overshoots; reject it as a calibrated description, retain it as a stress case.
Do not search for a share that fits this inspected target and call that a
holdout result. More independent weeks and earlier-week style estimation are
needed. Results/source receipts are in
`artifacts/splash-backtest/season-preparation-001/joint-diagnostic.json`.

## Frozen opening trial

`prepare_splash_season.py protocol` freezes `research_trial`, model/evaluation
configuration and executable source hashes. The existing protocol is
`artifacts/splash-backtest/season-preparation-001/protocol.json`.

- Paper only; first four future supported tournament weeks, one event per week.
- Supported scorer: four-round golf-score contests, one player per tier, complete
  identity/field captures, explicit missed-round and drop rules. Keep assumed
  course/cut inputs labeled; the verified joint-replay gate remains closed.
- Primary: `attack_cash` targeting $270 net. Retain `cash`, `mean_score_one`,
  `joint` and `attack_hedge_or_cash`, including no-entry proposals and losses.
- At most two entries per policy, also subject to the contest's own limits.
  These are hypothetical fee budgets, not live entry authorization.
- Fit ownership only from earlier events whose final captures were available
  before the target decision. `fit_splash_ownership.py --fit-only` writes the fit
  and receipt without requiring or opening target results.
- Record every skipped week and reason in the trial directory. Do not replace
  a losing week with a more favorable contest. A policy/config/code change
  requires a new protocol and separately reported trial; no midtrial tuning.
- After four weeks review capture reliability, calibration coverage/proper
  scores, ownership log loss/Brier and joint duplication. Four high-variance
  payouts cannot establish profitability. No capital or subscription decision
  is triggered automatically.

Local timestamps and hashes establish local claims, not independent timestamp
attestations. Preserve and publish the packet's hash before lock if external
timing evidence is needed.

## Weekly rehearsal and operation

From `golf-trading/`, capture into a new week directory with the existing
`run_splash_week.py --contest CONTEST --week-dir WEEK_DIR` workflow. A production
preflight block must remain a block. The research audit does not override it.
Review rules, resizing mode, entry limits and payout ladder; record the exact
contest rather than choosing after outcomes. The existing client paginates
tier pools; the new audit checks declared totals and rejects truncation.

```sh
PYTHONPATH=. .venv/bin/python scripts/prepare_splash_season.py audit-capture \
  --week-dir WEEK_DIR --output TRIAL_DIR/capture-audit.json
```

The audit requires admitted pre-lock sources, full byte-bound field/enrichment
responses, HTTP 200 records, identical field/forecast/decomposition membership,
matching field event, identical nested/weekly forecast copies, and complete
unique tier pools. Exit 1 writes a blocked diagnostic; exit 2 means invalid CLI
inputs. Course/cut evidence deliberately remains unverified. Refresh a changed
field into a new capture; never backfill old manifests as pre-lock evidence.

Create an admission universe including the new capture and earlier training
inputs with `backtest_splash.py admit-decisions`. Then:

```sh
PYTHONPATH=. .venv/bin/python scripts/fit_splash_ownership.py \
  --decisions DECISIONS --training-capture EARLIER_FINAL_CAPTURE \
  --target-contest CONTEST --fit-only --output-root TRIAL_DIR/ownership
```

Run the payout command above with the new universe/contest/fit and a new output
root. Review its stated course/cut/field-size assumptions before accepting a
paper proposal; unsupported scoring needs a separately specified protocol.
Then, **before lock**:

```sh
PYTHONPATH=. .venv/bin/python scripts/prepare_splash_season.py freeze-week \
  --protocol PROTOCOL --capture-audit TRIAL_DIR/capture-audit.json \
  --plan PAYOUT_RUN/frozen-policies.json --fit TRIAL_DIR/ownership/fit.json \
  --output TRIAL_DIR/packet.json
```

This rejects post-lock packets, late-captured training, unresolved selectable
identities, changed source/code bytes, mismatched anchors/events, altered
objective/policy bank, invalid rosters and fees. It saves all proposed policies,
including hypothetical entries never placed. Final outcomes are not an input.

After finalization, use `backtest_splash.py capture-final` to collect the public
final capture; preserve its reconciliation exceptions and final sizing/payouts.

```sh
PYTHONPATH=. .venv/bin/python scripts/prepare_splash_season.py scorecard \
  --packet TRIAL_DIR/packet.json --capture FINAL_CAPTURE \
  --output TRIAL_DIR/scorecard.json
PYTHONPATH=. .venv/bin/python scripts/prepare_splash_season.py summary \
  --scorecards WEEK_1/scorecard.json WEEK_2/scorecard.json \
  --output TRIAL_ROOT/summary.json
```

Both commands also write Markdown tables. Scorecards reuse reconciled published
settlement and the existing fixed-field replacement seeds, ownership evaluator
and cut calibration. They show all policy fees, paper net, selection-estimated
net/target probabilities, calibration/ownership scores and submitted duplication.
Selection estimates are training estimates, not independent forecasts of profit.
Summary rejects duplicate events/weeks, different protocols and changed policy
banks; it accumulates hypothetical fees/net and drawdown of the cumulative mean
replacement path. It is not actual cash accounting or a bankroll forecast.

Rehearsed offline with real capture/enrichment and runner contract tests plus a
complete synthetic capture→packet→scorecard→summary exercise under
`season-preparation-001/synthetic-rehearsal/`. The readable sample is
`scorecard.md`; it is explicitly synthetic, not a pre-season betting result.
The legacy Wyndham audit correctly exits 1 with missing `field_updates` binding.
No out-of-season live contest or authenticated subscription request was made.

Verification: focused source checks, immutable CLI/JSON round trips, source and
late-packet rejection, marginal-preserving field tests, pair-count arithmetic,
and fee/drawdown tables. Full `make test`: 903 passed, 491 existing SQLAlchemy
deprecation warnings. Focused Ruff passes; unrelated repo-wide lint debt remains.
