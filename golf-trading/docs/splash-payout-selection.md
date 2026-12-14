# Payout-aware selection and independent evaluation

Implemented on 2026-12-14 in `research_selector.py` and
`scripts/select_splash_research.py`. This offline experiment connects the nested
DataGolf-anchored joint model to contest payouts and portfolio choice. It does
not change production lineups, risk settings, placement or capital allocations.

## Selection contract

The caller supplies a finite candidate pool, a fixed assumed public field,
tier/scoring rules and the actual declared payout ladder. The selector searches
every distinct subset up to the entry cap, including cash. Candidate and
portfolio limits fail before search; it never silently truncates the pool.
The optimum is exact only within this supplied pool and assumed field.
Repeated identical own entries are outside this search contract.

Every subset is settled jointly on the same golfer outcomes. Our entries replace
hash-selected public slots at fixed field size; replacement is independent of
scores and ranks. Unselected candidates never compete. Our entries compete with
one another and split occupied prize slots using the research whole-cent rule;
remainders are recorded. Entry fees are subtracted and unused budget stays cash.

The primary objective is probability of reaching a declared **net-profit**
target. Ties are broken by higher expected profit, lower fees, then lineup IDs.
Noncash optimized choices must meet the declared minimum expected profit and
tail-loss ceiling. The mean-score lineup is a separate, ungated control.
Five policies are frozen:

- Cash, with the entire common entry budget retained.
- One mean-score lineup from the selection draws.
- One attack entry plus cash, or all cash if no entry qualifies.
- The jointly optimized subset, which may use fewer than the allowed entries.
- The attack plus a paid hedge that earns its role, or attack plus cash.

A paid hedge must strictly reduce empirical tail loss and improve conditional
net recovery when the standalone attack loses at least the configured threshold.
That paired comparison includes hedge fees, changes to attack payouts and the
replacement field. Expected-profit and target-probability costs must stay within
predeclared limits. A negative incremental-EV hedge can qualify only within its
declared cost allowance. Diversification or overlap reduction alone does not
qualify it. These gates describe this conditional model, not proven protection.

## Independent evaluation

The CLI generates selection draws, freezes the policy bank and evaluation seed,
and writes the selection plus source/code receipt **before** generating evaluation
draws. The evaluator requires the bound independent seed and identical event,
source, model assumptions and nested dimensions. It scores the frozen choices
without reselecting. A selected hedge can fail its gate on evaluation; that failure
is reported instead of switching the policy after observing evaluation outcomes.

Reports retain nested profit samples, solo/tied first frequencies, net-target
probabilities, full-fee-loss frequencies, tail losses and paired differences
against attack plus cash. Per-outer-world means, within-world variance and
between-world estimated-mean variance remain separate. The latter still includes
finite inner-draw Monte Carlo noise. Monte Carlo standard errors use outer worlds
as independent clusters, including paired target/profit differences. They are
conditional simulation errors, not historical confidence limits; zero hits or
zero estimated error cannot establish that jackpot probability is zero.

Run from `golf-trading/` with a new output directory:

```sh
PYTHONPATH=. .venv/bin/python scripts/select_splash_research.py --fixture tests/fixtures/splash/research-selection-synthetic.json --output-root artifacts/splash-backtest/selector-smoke-002
```

Controls are under `splash.research_selection` in `config/settings.yaml`; joint
model controls remain under `splash.research_joint`. The synthetic fixture fixes
four candidate lineups and six public entries, making eleven subsets including
cash. Saved records are immutable: `selection-draws.json`, `frozen-selection.json`,
`run-freeze.json`, `evaluation-draws.json`, and `evaluation.json`. The receipt binds
the fixture, plan, Python version and implementation hashes. It is a local audit
record, not independent timestamp attestation or an as-traded lineup plan.

## Coverage findings and next gates

[Frozen opponent-field stress](splash-opponent-stress.md) now evaluates these
same policies across declared ownership/duplication assumptions without
reselection. [Observed cut diagnostics](splash-cut-calibration.md) describe the
DataGolf anchor on inspected events; the joint model is not yet calibrated.

The inspected pre-lock archives contain more DataGolf rows than priced candidates:

| Development event | Vendor forecast/decomposition rows | Admitted priced candidates | Published final golfer records |
| --- | ---: | ---: | ---: |
| Open | 156 / 156 | 122 | 156 |
| Wyndham | 147 / 147 | 124 | 146 |

Those vendor rows can support future model-input work. Row counts alone do not
establish the correct field at lock. Wyndham's difference needs timestamped field
and withdrawal reconciliation; never edit the pre-lock field using final results.
Historical joint replay still needs explicit course-to-par inputs, supported cut
rules and verified complete-field identity. Neither inspected week is untouched.

The full Python suite passed **717 tests**, with the existing 491 SQLAlchemy
deprecation warnings. Focused Ruff, formatting and diff checks passed. The
synthetic smoke evaluated eleven subsets; it retained cash rather than adding
a paid hedge. Its small target-probability differences are conditional simulation
outputs, not evidence that one policy wins more often in real contests.

The 20 focused cases cover complementary/correlated hedges, cost allowances,
cash fallback, exact search bounds, net-target versus score/EV objectives,
self-competition/ties, nested variance, paired errors, draw separation,
tampering, response-order invariance and failure on independent evaluation.
These are mathematical/engineering contracts, not predictive calibration.

Next: obtain auditable full-field/scoring snapshots for earlier calibration and
fresh evaluation weeks; model opponent ownership/duplication uncertainty rather
than a single assumed field; stress-test the candidate pool and parameter worlds.
Only then compare frozen attack/hedge challengers over enough independent weeks
to assess downside and rare payouts. The pipeline's synthetic result is not an
edge estimate and must not be used to tune on Open/Wyndham returns.
