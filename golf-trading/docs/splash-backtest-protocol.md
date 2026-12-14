# Splash strategy backtest protocol

Status: strategy research accepted; correctness, evidence audit, and the first
published historical settlement reconciliation implemented. Leakage-checked
strategy evaluation still needs admitted decision inputs and a frozen campaign.
No capital or
production selection settings change. Read this with
[the strategy design](splash-strategy-research.md).

## What is runnable now

From `golf-trading/`:

```sh
PYTHONPATH=. .venv/bin/python scripts/backtest_splash.py \
  --output artifacts/splash-backtest/archive-audit.json \
  audit --archive-root artifacts/splash-week

PYTHONPATH=. .venv/bin/python scripts/backtest_splash.py \
  --output artifacts/splash-backtest/synthetic-replay.json \
  replay --fixture tests/fixtures/splash/strategy-scenario-replay.json

PYTHONPATH=. .venv/bin/python -m pytest tests/unit/test_splash_backtest.py -q
```

The audit reads exactly four known top-level JSON files per week directory;
its artifact lists that scope and hashes each file. It does not certify the
entire archive or export operator notes. The 2026-12-13 local inventory found
five week directories/contest IDs, two logged entries, zero settled ledger
results, and two manifests generated after their contest start times. A
post-lock manifest is insufficient timing evidence, not proof that every
underlying input was obtained late. Nested captures still need source review.

A read-only probe of one archived finalized contest on 2026-12-13 returned
HTTP 200 for contest detail and for two entries from the public entries
endpoint. The sampled entry rows contained entry/user metadata, not picks or
final standings. This does not establish that those records are unavailable
elsewhere; historical data discovery or completed-contest exports remain the
next prerequisite. No account, entry submission, or authenticated picks path
was used, and no personal entry data was written to the audit artifact.

`replay` accepts only `synthetic` and `conditional_simulation` evidence. It
rejects `historical` strategy labels. The separate `capture-final`/`reconcile`
path validates observed settlement, not strategy profitability. A conditional run is a scenario experiment,
not an observed return. Forecast availability and policy-freeze timestamps
must precede the decision; the decision cannot follow contest lock. Timestamps
must include time zones. These declared timestamps are consistency checks,
not independent attestation of the source files.

The checked-in fixture is an intentionally constructed perfect-offset example
and a same-outcome false hedge. Its artificial payoffs establish correctness,
not attainable returns or recommended allocations.

## Fixed-policy replay contract

The fixture supplies contest size, integer tier requirements, already-scored
golfer outcomes, payout ranks, candidate entries, an ordered public field,
fixed attack/stabilizer policies, a baseline policy, timing metadata, and an
explicit evaluation configuration. No model fitting or lineup selection runs
against the evaluation outcomes. The fixture's experimental target, fee
budget, tail probability, attack-loss threshold, and MC confidence level are
frozen inputs, not new production defaults.

All policy comparisons share the same golfer outcomes and public-field
prefix. If a policy enters m lineups into a field of N, its entries replace the
last m public entries. Unselected candidates never compete. This is an
explicit counterfactual field convention, not an assertion that historical
entries would have been displaced. A future historical adapter must specify
whether our simulated entries replace observed entries or expand the field,
and whether expansion changes payouts.

Each policy can retain unspent cash under the same maximum fee budget.
Metrics include actual net-profit samples, joint profit variance, first-place
and tied-first probabilities, major-payout probability, probability of losing
all fees, conditional stabilizer recovery, and worst-tail mean loss. The tail
calculation includes fractional mass at the boundary; tied prizes are shared
across all occupied ranks, including unpaid ranks.

Comparisons report paired profit differences versus the declared baseline.
MC intervals and standard errors are conditional on independent scenarios and
fixed model parameters. They do not quantify model uncertainty, compensate
for optimizer selection bias, or create new independent tournament evidence.
Even zero observed major payouts produces a nonzero upper Wilson bound.

Current scope is one contest, equal-weight precomputed scenarios, lower scores
better, one common entry fee, and one policy at a time within a common field.
Scores must already contain the contest's missed-round/withdrawal penalties.
Cross-contest hedging, posterior fitting, unequal importance weights,
historical strategy evaluation, season compounding, and automatic
walk-forward orchestration remain subsequent slices. The existing live
optimizer and its variance report are not used to justify a new hedge.

## First historical settlement reconstruction (2026-12-13)

The public standings page uses a separate leaderboard service. Its
`picksSlateId` query exposes the published golfer selections, without using
the protected picks-submission path. The first source-backed case is
[TOUR Championship — 55 entries](https://app.splashsports.com/contest/be8ab52a-9f7f-4042-9bd4-e05f3b60a8dd/standings/overall).

```sh
PYTHONPATH=. .venv/bin/python scripts/backtest_splash.py \
  --output artifacts/splash-backtest/tourchamp-55/reconciliation.json \
  capture-final --contest be8ab52a-9f7f-4042-9bd4-e05f3b60a8dd \
  --capture-output artifacts/splash-backtest/tourchamp-55/final-capture.json

# Offline contract: no network or credentials required.
PYTHONPATH=. .venv/bin/python scripts/backtest_splash.py \
  --output artifacts/splash-backtest/tourchamp-55/fixture-reconciliation.json \
  reconcile --capture tests/fixtures/splash/tourchamp-55-final.normalized.json
```

Verified results:

- All 30 golfer scores reconcile from round scores plus the explicit penalty
  for incomplete/missed rounds. The withdrawal case played five holes at +4;
  four incomplete/missed rounds add 32 points, reproducing the official 36.
- All 54 submitted six-golfer entries reconstruct exactly. The remaining entry
  submitted no picks and has an official score of 192. Its score is retained
  only as an explicit source-score exception; no golfers or missing-pick rule
  are invented.
- All 55 competition ranks, tie flags, payouts and all golfer pick counts
  reconcile with zero differences. The published pool is 96,250 cents; five
  entries tie for first and each receives an allocation of 19,250 cents. There
  are 52 distinct submitted lineups and a maximum exact duplication count of 2.
- Status is `reconciled_with_score_exceptions`, not a claim of complete
  independent reconstruction. Published allocations are not verified cash
  disbursements, and the operator's entry/result ledger is not changed.

The capture requires an explicitly public finalized single-slate contest,
complete stable pagination, unique row IDs, matching contest/slate identities,
canonical total-strokes rules, and exact money units. It fails on incomplete
pages or inconsistent totals. Reconciliation rejects unsupported schemas and
reports score/ownership/rank/tie/payout differences; a mismatch exits nonzero.
It uses the observed final payout ladder for RESIZABLE contests, not the
proportional approximation.

Entrant profiles are removed and entry IDs are replaced with contest-scoped
SHA-256 IDs before persistence. Raw response hashes record source identity;
raw profile-bearing responses are not retained. Offline reconciliation verifies
the normalized bundle's content hashes, not the unavailable raw response bytes.
The checked-in fixture is a minimized observed capture, not synthetic data.

Capture settings live in `config/settings.yaml` under `splash`:
`leaderboards_api_base_url`, `history_page_size`, `history_max_pages`, and
`history_timeout_seconds`. The resolved settings are recorded in each capture.
Only fixed public GET views were added; authenticated and submission paths
remain blocked. Initial entry-history/slate-entry probes returned 401 and were
not retried with credentials.

This event has been inspected during engineering and must not later be
presented as an untouched final holdout. Its local DataGolf snapshots identify
the correct event and carry August 25 publication timestamps, before the
August 27 lock; the local enrichment and week manifests were generated on
September 3. Those later manifests do not establish a contemporaneous plan.
Verify the vendor snapshot provenance and fit/data cutoffs before using the
event in a retrospective strategy experiment.

## Evidence ladder

| Stage | Question | Required evidence |
|---|---|---|
| Correctness | Do scoring, ties, entry costs and joint risk work? | Hand-calculated and randomized synthetic contracts |
| Conditional stress | Does a policy survive alternative assumptions? | Frozen simulated fields, model versions, and scenario provenance |
| Historical replay | What would fixed policies have paid in observed contests? | Pre-decision inputs and actual field/rules/picks/scores/payouts |
| Walk-forward validation | Do research choices generalize to later weeks? | Frozen chronological train/validation/test manifests and complete coverage accounting |
| Prospective shadow | Can we reproduce decisions before outcomes exist? | Timestamped plans and subsequent reconciled settlements |

Do not combine stages in one profitability number. Missing opponent picks
mean a modeled-field experiment even if golfer outcomes are historical.

## Historical data admission

For every candidate event, inventory and hash:

1. The contest's lock time and pre-decision rules, roster tiers, entry limits,
   fee and resizing terms.
2. DataGolf model/version/publication and forecast snapshot availability,
   including the score inputs actually available then. Current player skill
   decompositions cannot be relabeled as historical pre-event forecasts.
3. The frozen strategy policy, candidate-generation method, model fit cutoff,
   hyperparameters, random seeds, and any ownership information used.
4. Actual final entrants, payout ladder, golfer outcomes and penalties,
   observed public lineup picks, and a payout/settlement reconciliation.

Label missing fields, source revisions, postponed locks, withdrawn golfers,
unsupported formats, and incomplete outcomes. Keep a record of excluded and
skipped weeks with reasons; do not filter the universe using realized returns.
Review eligibility before examining strategy performance.

For a retrospective backtest, freeze the research policy before evaluating its
test outcomes and record the real freeze time. Its training data and features
must respect each historical decision cutoff; the research code need not have
existed before that event. Actual pre-lock plan snapshots are required for
as-traded/prospective claims. Never backdate a new research policy to satisfy
the v1 scenario fixture's declared timing fields.

## Chronological campaign design

Before tuning, save a campaign manifest with the data-universe hash, policy
code versions, primary objective and payout target, allowed parameter grid,
training/validation lengths, embargo policy, test blocks, final holdout,
simulation budgets, stopping rules, and reporting metrics. Every experiment
gets a ledger entry, including failures. Freeze these choices before test
results are inspected.

- Group all entries, contests and variants from one tournament week into the
  same split. A second contest on the same golfers is not independent evidence.
- Use earlier weeks for training, subsequent weeks for validation, then later
  weeks for untouched tests. Choose the embargo from data-publication delays.
  Freeze each fold's policy before its test block. Keep a final untouched
  holdout for the ultimate comparison; repeatedly checking it makes it tuning
  data.
- Fit golfer calibration, ownership parameters, and attack/stabilizer splits
  using training data only. Validation chooses among the declared candidates.
  Test outcomes measure performance, not another parameter search.
- Compare cash, strong mean-projection baseline, existing optimizer,
  attack-only, diversified attack, and attack/stabilizer policies under the
  same opportunity set and maximum spend. Include unspent cash in wealth.
- Use common scenarios to compare choices during search, then independent
  scenarios and seeds for evaluation. Escalate the simulation budget when
  rare-event estimates cannot separate contenders; never select a favorable
  seed or increase variance until estimated EV becomes positive.
- Perturb ownership, final fill/payout schedules, score tails, cut behavior,
  withdrawals and relevant dependence. Report where the decision reverses.
- Separate posterior parameter uncertainty, numerical Monte Carlo uncertainty,
  and variation across observed weeks. Use week-level resampling for observed
  policy differences, and disclose the number of weeks and jackpot outcomes.
  Thousands of entries or simulations cannot repair a tiny sample of events.

Primary reports must include net profit and budget return, a drawdown path,
first/major-payout frequencies, full-fee-loss frequency, tail losses,
conditional hedge recovery and its cost, score/cut calibration, ownership and
duplication error, coverage/exclusions, and paired baseline differences. Show
confidence limits and sensitivity, not only a headline ROI. Bootstrap intervals
cannot reveal a jackpot tail absent from all observed weeks; disclose that
limitation and retain model sensitivity bounds.

## Next implementation slices

1. Done for the first 55-entry case: capture public field/picks/golfer results,
   verify normalized hashes, and reconcile published settlement with explicit
   score exceptions. Extend capture to other archived events and review the
   underlying decision snapshots.
2. Implemented: admit historical decision inputs with full-file SHA-256 checks,
   event/player identity, explicit probability units, publication/capture/lock
   ordering and freshness. Local timestamps remain archive claims.
3. Implemented: a frozen zero-fit baseline campaign and chronological runner.
   Add covariance-aware cross-contest evaluation using shared
   golfer outcomes before testing hedges across contests.
4. Fit and compare the Bayesian extensions from the strategy proposal only
   after this evidence path works. Use adaptive simulation and independent
   evaluation to control rare-event optimizer noise.
5. Accumulate out-of-sample and shadow evidence before proposing capital
   changes. Existing risk and phase gates remain in force.

## Frozen baseline campaign

Run from `golf-trading/`; the global output argument precedes the command:

```sh
PYTHONPATH=. .venv/bin/python scripts/backtest_splash.py --output artifacts/splash-backtest/decision-universe.json admit-decisions --archive-roots artifacts/splash-week artifacts/splash-capture
PYTHONPATH=. .venv/bin/python scripts/backtest_splash.py --output artifacts/splash-backtest/campaign-001/frozen.json freeze-campaign --decisions artifacts/splash-backtest/decision-universe.json --outcome-root artifacts/splash-backtest/campaign-001/outcomes
PYTHONPATH=. .venv/bin/python scripts/backtest_splash.py --output artifacts/splash-backtest/campaign-001/capture-report.json capture-campaign --campaign artifacts/splash-backtest/campaign-001/frozen.json
PYTHONPATH=. .venv/bin/python scripts/backtest_splash.py --output artifacts/splash-backtest/campaign-001/baseline-report.json run-campaign --campaign artifacts/splash-backtest/campaign-001/frozen.json
```

Freeze before retrieving evaluation outcomes. Campaign records refuse overwrite;
preserve aborted experiments rather than refreezing inspected results as untouched.
The manifest binds the entire admitted/excluded universe, source bytes, code,
settings, policy bank, chronological folds and outcome paths. Replay verifies
source/code hashes and regenerates policies and splits. The capture configuration
is frozen too; final captures must follow the freeze timestamp. These checks are
local audit controls, not proof that nobody previously inspected public outcomes.

The controls are cash and the first one/two unique lineups ranked by a fixed
DataGolf expected-score surrogate, using explicit missed-round penalties. For
drop contests, dropping projected means is only a baseline surrogate. It does
not estimate expected payout or train a Bayesian policy. Experimental values
are under `splash.research_backtest` in `config/settings.yaml`.

Each replay replaces the same number of observed entries, retaining the final
field size and published payout ladder. Replacement slots are ordered by a
frozen hash of contest ID, entry ID and seed, independent of scores and ranks.
All policies share the seed bank. Reports retain each seed's result and removed
slots; seeds measure counterfactual sensitivity and are not additional weeks.
Unspent entry budget stays cash. Reports group contests by tournament week;
missing cases block the aggregate test summary. Week-close drawdown is reported,
without a bankroll survival claim.

The current archive contains only two admitted weeks (Open and Wyndham).
Post-lock manifests, unsupported scoring and the previously inspected TOUR
Championship development week are excluded. Zero training weeks are legitimate
only for these zero-fit controls. One validation week and one holdout week
exercise the pipeline; they cannot establish strategy profitability, support
parameter tuning, or validate a Bayesian hedge.

### Campaign 001 outcome and handoff (2026-12-13)

The commands above were executed. Freeze hash:
`719aad04ed0dc2ae514235ba8c88be8dcaa3da8948af3d7cd25f7b4132343b43`.
The Open is the validation week; Wyndham is the final holdout. Both captures
blocked, so `baseline-report.json` is **incomplete**, contains no test summary,
and makes no performance claim. Preserve this failed campaign as evidence.

- Open: 1,112 entries, 156 golfers, 1,106 independently scored entries and six
  explicit no-pick score exceptions. Golfer scores, submitted-entry scores,
  ownership, ranks and tie flags all match. Fourteen tied allocations differ
  from fractional-cent equal shares (seven by 4/7 cent, seven by 1/7 cent).
  Published allocations total 10,007,995 cents, five cents below the ladder.
  See `campaign-001/open-diagnostic-reconciliation.json` and the redacted
  normalized capture alongside it. A documented integer-cent settlement rule
  and remainder accounting need a separate versioned contract; do not merely
  increase reconciliation tolerance or silently change shared live math.
- Wyndham: all 146 golfer records were inspected over two pages. Three have
  no `playerActivities.rounds`; each has zero observed picks. Field names and
  golfer IDs are recorded in `campaign-001/wyndham-schema-diagnostic.json`.
  Determine withdrawal/not-started semantics and whether a frozen baseline
  selected any such golfer. Missing rounds must not become fabricated scores.
- Admission exclusions also include two rank-file byte-hash mismatches in
  the August 13 capture archive. Do not repair the archived manifests to
  manufacture eligibility.

At that stage, both source exceptions required explicit fixture-backed contracts.
Open and Wyndham outcomes are now development-inspected; repaired replays of
them must be labeled engineering/development evaluations, even when retaining
the original frozen policies. Accumulate fresh untouched weeks before fitting
or validating Bayesian challengers. The original freeze/code hashes remain
immutable and will intentionally reject later evaluator changes.

Verification: **670 tests passed**, including 18 new admission/campaign cases;
focused Ruff and formatting checks passed. Full pytest took 156.73 seconds
with 491 existing SQLAlchemy deprecation warnings while offloaded dependency
reads recovered. A bounded import probe reproduced a 15-second timeout in
`importlib` file reads; 2,822 dependency files were initially `SF_DATALESS`.
Reading local dependency contents restored execution without changing tests.

### Repaired development replay (2026-12-14)

**Superseded input contract:** the run below used v1 admissions, which divided
already-fractional DataGolf probabilities by 100. Current code rejects that
decision version, including development replay. Preserve these artifacts as
engineering history; see the [probability-unit correction](splash-probability-units.md)
for corrected admissions and the explicitly after-inspection reassessment.

Implemented capture schema `splash-final-capture-v2` and reconciliation contract
`splash-published-settlement-v2`. Existing v1 captures still verify and replay.
The research allocation rule `equal-tie-share-floor-cents-v1` pools prizes for
each occupied tie group, uses exact integer division for each share, and reports
all unallocated cents. Allocated cents plus the remainder must equal the ladder,
and the ladder must equal the published pool. A one-cent allocation error still
fails. This rule matches the inspected allocations; it is an empirical adapter
contract, not independent confirmation of Splash's internal payment policy.
Live simulation EV and settlement defaults retain their fractional-share math.

A missing provider `rounds` field becomes explicit JSON `null`, never fabricated
rounds or a reconstructed score. Only v2 records with zero published ownership
and no observed lineup reference can pass as unreconstructed golfer exceptions.
Empty or partial round arrays still fail. Counterfactual lineups selecting any
such golfer fail, even when the source supplies a total score. The three Wyndham
records (Berger, Higgo, Moore) satisfy this narrow exception; their withdrawal or
not-started semantics remain unverified. Neither frozen baseline selected them.
The small observed-subset fixtures `published-tie-rounding.json` and
`unpicked-missing-rounds.json` preserve these contracts with source capture hashes;
they are not complete independent contest fixtures.

The original campaign and failed report remain intact. Repaired code intentionally
fails its strict code-hash check. Use the explicit development command, which
retains source verification, artifact hashes, original policies/splits/settings,
and capture timing, while recording the current evaluator code hashes:

```sh
PYTHONPATH=. .venv/bin/python scripts/backtest_splash.py --output artifacts/splash-backtest/campaign-001/development/baseline-report.json run-development --campaign artifacts/splash-backtest/campaign-001/frozen.json --outcome-root artifacts/splash-backtest/campaign-001/development/outcomes
```

The saved report is `completed_development_replay`, with evidence kind
`development_observed_field_counterfactual`. The Open reuses the saved redacted
capture; Wyndham has a new v2 redacted capture in the development outcome root.
Open now reconciles 1,112 entries with six source-only incomplete-entry exceptions
and a five-cent remainder. Wyndham reconciles 334 entries, 331 independently
scored entries, 143 independently reconstructed golfers, three unpicked golfer
exceptions and a twelve-cent remainder. All ranks, ties, ownership and published
integer allocations match.

| Case | One-entry baseline net | Two-entry baseline net | Cash net |
| --- | ---: | ---: | ---: |
| Open (original validation week) | -$100 | -$200 | $0 |
| Wyndham (original test week) | -$5 | -$10 | $0 |

These results are identical across the eight frozen replacement seeds. Only
Wyndham enters the report's original test-week summary; Open is not folded into
that summary. Both weeks are now inspected development evidence, with no fitted
Bayesian policy and no profitability conclusion. Do not select a new policy
because it would have won these contests.

Verification: **681 tests passed in 5.29 seconds**, with the same 491 existing
SQLAlchemy warnings. The 67 focused history/campaign cases, focused Ruff,
formatting checks and `git diff --check` passed. No new configuration knobs or
production selection changes were needed.

Next: expand the pre-lock decision archive or begin prospective shadow captures
to obtain untouched evaluation weeks. Implement the fixed Bayesian joint-outcome
challenger and attack/hedge comparison against cash as a development experiment;
freeze its assumptions before new evaluation outcomes. Calibration, common golfer
outcomes across contests, opponent/duplication sensitivity and adequate week-level
coverage remain required before making a capital decision.

## Verification of this foundation (2026-12-13)

- Full Python suite: 614 passed in 3.14 seconds, with 491 existing SQLAlchemy
  `datetime.utcnow()` deprecation warnings.
- Focused Ruff checks passed for the new replay module, CLI and tests, plus
  the modified simulator and domain models. Repository-wide lint triage
  remains a separate STAB-1 task.
- `git diff --check` passed. The archive audit and synthetic replay commands
  above both completed and wrote their ignored artifacts.
- A one-off comparison against the previous committed simulator produced
  identical aggregate results and `inputs_hash` values for 100 seeded,
  randomized fields. The scenario API shares settlement math with that path;
  live portfolio selection and sizing have not changed.
- The new tests cover hedge offsets versus correlated failures, portfolio
  cash, paired differences, partial-atom tail loss, zero-hit uncertainty,
  timing/evidence rejection, payout conservation, field-order invariance,
  unselected-candidate invariance, and source provenance.

## Historical adapter verification (2026-12-13)

- Full suite after the historical adapter: **652 passed in 3.15 seconds**,
  with the same 491 existing SQLAlchemy deprecation warnings. The new history
  contracts add 38 cases, including the observed full-field fixture,
  withdrawal scoring, explicit missing-pick exception, currency/rank units,
  redaction, content tampering, semantic mismatches, incomplete pagination,
  and rejection of private/unfinished captures and protected/write routes.
- Focused Ruff checks and `git diff --check` pass. The modified configuration
  loader introduces no lint diagnostics. Repository-wide Ruff triage remains
  outside this lane.
- Both the live `capture-final` command and offline `reconcile` command above
  produce `reconciled_with_score_exceptions`, with zero score differences for
  complete entries and zero rank, tie, ownership or published-payout differences.
- The normalized capture records source-response digests and verified replay
  hashes. Neither a strategy profit claim nor an operator ledger settlement
  is inferred from these results.
