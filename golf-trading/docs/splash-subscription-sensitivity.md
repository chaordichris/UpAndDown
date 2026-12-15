# Conditional subscription-recovery research

The research selector can now evaluate frozen policies under an explicit
`JointModelStress`: shrink DataGolf SG means, scale round noise, change declared
course-to-par means, or change top-N cut size. Default evaluation still requires
an identical model context. Stressed evaluation derives its expected context
from the original frozen anchors; event/source/times, golfer IDs, marginal
DataGolf cut anchors, draw dimensions and independent evaluation seed remain
bound. It records the stress and original plan hash without reselection.
These are misspecification experiments, not fitted forecasting overlays.

`project_subscription_season` consumes the jointly settled portfolio's nested
net-profit samples. For weeks W, identical contest copies per week M and data
cost C, expected annual net is `W * M * E[weekly portfolio profit] - C`.
Entry turnover uses fees actually paid by the policy, including paid hedges;
unused cash is not a fee or investment return. Cash with a purchased
subscription has net -C; cash without purchasing data remains the outside
zero-profit benchmark. Required net contest ROI is C divided by entry turnover.

Each annual trial draws one outer parameter world and holds it fixed all year.
Week results are sampled independently from that world's inner tournaments.
Copies within a week share the exact same portfolio payoff, preserving perfect
cross-contest dependence instead of creating an independence benefit. Copies
refer to separate hypothetical contests, not extra submissions in one prize pool.
Within-contest competition, ties and self-competition are settled before this
annual resampling. All copies have the same field, ladder and fees.

This is one repeated contest archetype, not a real schedule or bankroll policy.
No adaptive stopping or capital constraint is imposed. Finite inner samples
contribute noise to apparent between-world differences, especially for jackpots.
Reported annual resampling error is conditional on the simulated bank; it does
not measure accuracy of skill, ownership, course assumptions or actual ROI.
The outer distribution is an assumed DataGolf-centered prior, not a posterior
fitted to historical Splash results. No probabilities are assigned to the
misspecification scenarios, so their range is not a credible interval.

Tests cover closed-form fixed returns, cash costs, maximum fee-loss bounds,
persistent annual parameter risk and perfectly coupled weekly copies. Model
stress tests reject undeclared context drift and preserve frozen portfolios.

```sh
PYTHONPATH=. .venv/bin/python -m pytest tests/unit/test_splash_subscription_economics.py tests/unit/test_splash_research_selector.py tests/unit/test_splash_joint_model.py -q
```

The [conditional archive adapter](splash-conditional-archive.md) and runner below
freeze a bounded DataGolf candidate pool, all opponent/model assumptions, and
source/code receipts before independent evaluation. Field/course/identity admission and
untouched historical evaluation remain separate gates. Live strategy, capital
allocation and manual placement behavior are unchanged.

## Archived DataGolf experiment

`analyze_splash_subscription.py` builds a conditional fixture from current
admitted decision sources without reading final golfer scores or ownership.
For the Wyndham development case it uses 147 full DataGolf forecast/decomposition
rows, but only 124 mapped Splash players for candidates and opponents. The
forecast ID set is an assumed tournament field, not a repair of the historical
field-byte gate. Missing identities may strengthen the actual public field.
The full 334-entry published capacity and pre-decision $5 payout ladder are
assumed; the pre-decision capture had 262 entries. This full-capacity case
returns 90% of entry fees as prizes and does not exploit that interim overlay.

Six deterministic candidates span SG mean, make-cut probability, an SG/SD
combination and declared single-tier substitutions. Twenty-two subsets of up to
two entries are searched. This is not an exhaustive lineup search. Public ranks
are within-tier ranks of DataGolf SG forecasts, not provider world rankings.
The grid includes uniform selection, inverse-rank weighting, noisy rank weights,
and the more concentrated inverse-rank-cubed configuration named `sharp`.
That name indicates a concentration parameter, not demonstrated opponent skill.
Additional controls copy 25% or 100% of the frozen attack into public slots
before evaluation; they are explicit stress cases, not estimated ownership.

Golf worlds retain DataGolf means, halve them, set mean skills to zero, increase
round noise with a different course mean, or alter the assumed cut from 65 to
70 plus ties. Zero-mean skill still retains heterogeneous known variances and
latent parameter variation; it is not a pure exchangeability null. Full attack
copying supplies an exact average-share/null check for that policy.

Controls live under `splash.research_economics`. The first cash-target run used
$10 net profit. Review identified that this mostly rewards minimum cashes, so a
separate $270 subscription-target run was declared with fresh selection and
evaluation seeds. It tests a high-payout attack capable of covering the data
fee in one contest, after entry fees. Both goals/results are retained; the
second goal was declared after inspecting early control results, and neither
is an untouched historical test. Original control source bytes were archived
before adding the second objective and an equivalent tie-settlement speedup.
The speedup calculates the identical common payout once per tied group.

```sh
PYTHONPATH=. .venv/bin/python scripts/analyze_splash_subscription.py \
  --decisions artifacts/splash-backtest/decision-universe-v2.json \
  --contest-id 098f6ec3-38af-4332-a6f6-989b3e4b0c1a \
  --objective cash_target \
  --output-root artifacts/splash-backtest/conditional-economics-001

PYTHONPATH=. .venv/bin/python scripts/analyze_splash_subscription.py \
  --decisions artifacts/splash-backtest/decision-universe-v2.json \
  --contest-id 098f6ec3-38af-4332-a6f6-989b3e4b0c1a \
  --objective subscription_target \
  --output-root artifacts/splash-backtest/conditional-economics-jackpot-001
```

Use fresh directories; inspected records are immutable. The experiment receipt
freezes source/code/config hashes and the entire grid before selection. Policies
and all opponent fields are saved before evaluation draws. Each golf world uses
32 outer by 128 inner draws; each annual case resamples 10,000 years. Policies
stay fixed across all scenarios. Same-week separate contest copies share golf
and payouts; this is not ten assumed-independent bets on the same tournament.

At 40 modeled weeks, the one-entry $5 attack pays $200/year for one contest/week
or $1,000/year for five copies/week. Two entries pay $400/$2,000, respectively.
Fee turnover is not an initial bankroll requirement. The model imposes no
bankroll-based stopping, and annual probabilities mean ending the year above
the data expense, not merely crossing that milestone once and losing it later.

The $270 fee is a declared full-cost hurdle based on DataGolf's
[listed annual price](https://datagolf.com/subscribe), checked 2026-12-15.
This experiment uses forecasts already available in the monthly plan. It does
not estimate the incremental improvement caused by buying archives. That
purchase comparison needs the future monthly-spend alternative and the value
of learning from historical tests, including avoiding an unattractive strategy.
These simulations do not independently establish either value.

## Observed study — 2026-12-15

Both objectives completed all 30 scenario evaluations (60 total); golf draws
are shared across opponent cases, not 60 independent historical events. The
subscription target retained the same one-entry attack as the cash control,
but chose a different two-entry joint attack. No paid hedge qualified in either
selection; the hedge policy retained attack plus cash. Neither objective
optimizes season-wide recovery directly or searches the full lineup universe.

For 40 weeks and five perfectly coupled separate contests per week, one-entry
turnover is $1,000 and two-entry turnover is $2,000. The following conditional
point estimates include the full $270 data expense:

| Model/opponents | One-entry annual net | Two-entry annual net | Two-entry year ends above data cost |
| --- | ---: | ---: | ---: |
| Ordinary rank weights | -$82 | -$63 | 38% |
| Noisy rank weights | $148 | $225 | 46% |
| Half SG signal, ordinary weights | -$458 | -$839 | 18% |
| Different course/noise, ordinary weights | -$282 | -$512 | 26% |
| Concentrated chalk (poor observed match) | $1,481 | $1,937 | 82% |

The ordinary case is near break-even at this simulation precision: its
annual-mean cluster Monte Carlo SE is about $203, before model uncertainty.
Its two-entry 10th-percentile annual net is about -$1,698 versus -$1,082 for
one entry. These are conditional simulations, not a forecast or bankroll limit.
The copying controls correctly give the one-entry attack -10% contest ROI at
100% copying; other lineups can exploit that artificial monoculture, so it is
not a lower bound for the joint policy.

A separate post-hoc ownership check on existing published captures found max
submitted-roster duplicate counts of 4/1,106 for Open and 2/331 for Wyndham.
The previous six/three counts grouped empty rosters; see the corrected
[ownership accounting](splash-ownership.md). The concentrated
`sharp` model generates 108/334 identical lineups; its large profits are a poor
purchase justification. Ordinary rank weights generate at most two duplicates,
but their mean tier-marginal total-variation distance from observed Wyndham
ownership is still about 0.318 on the mapped pool. Mapped Tier 6 players cover
only 72.8% of observed pick mass (other tiers: 90.6%–100%). These diagnostics
neither fit ownership nor assign scenario probabilities, and did not change
frozen portfolios. Both events were already inspected development data.

The strongest remaining opportunity is to reconcile identities and learn/test
ownership using the captures already available. No robust cost-recovery case
has been established; uniform/overconcentrated public fields manufacture large
upside under assumptions that need evidence. More historical course data would
support research, but this study does not quantify its incremental value.

Local artifacts: `artifacts/splash-backtest/conditional-economics-001/` and
`conditional-economics-jackpot-001/`; the readable interactive view, ownership
diagnostic and audit are under `artifacts/splash-backtest/subscription-study-report/`.
All artifacts, case links, source snapshots, unchanged policies and exact
copying-control arithmetic were checked. The original v1 annual records remain
bound to full weekly matrices by their enclosing cases. Future standalone v2
season records additionally bind the matrix digest; arithmetic is unchanged.
The archived evaluator snapshots reproduce each study's original versions.

Required `make test`: 854 passed (491 existing SQLAlchemy deprecation warnings).
Focused new/changed-file lint and new-file formatting checks pass. The two older
shared config/simulation files retain existing formatting debt. Live defaults,
capital gates, manual placement and historical admission remain unchanged.

Subscription-target summary hash: `607318aecd54386ef3537308753297a6f5e349e631a905793a0afece7a584d40`.
