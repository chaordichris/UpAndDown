# Splash strategy: payout-focused Bayesian portfolios

Status: research direction accepted, 2026-12-13. The first evidence-audit and
fixed-policy joint-scenario replay slice is implemented, and public results for
one 55-entry contest now reconcile with explicit score exceptions; see the
[backtest protocol](splash-backtest-protocol.md). Historical strategy validation
still requires admitted decision inputs and a frozen campaign. No optimizer, stake limits, production
defaults, or phase gates change with this document. Starting scope: the weekly
PGA tier contests represented in this repository, including six picks with the
worst score dropped. Other formats require their own verified scoring rules.

## Strategic thesis

Use DataGolf to anchor golfer performance, then seek an advantage in translating
those distributions into contest-specific, opponent-aware portfolio payouts.
Favor lineups with valuable winning outcomes, even when their typical finishing
position is worse. Select additional entries for the outcomes they add to the
whole portfolio. Measure protection against the attack portfolio's actual
failure states, after all entry costs and tie splits.

This is a hypothesis to validate, not evidence that we have a unique edge.
DataGolf forecasts are available to other entrants. Bayesian inference can
express uncertainty; it cannot turn an unfavorable contest into a favorable
one without an exploitable discrepancy.

Aggressive selection need not mean biased forecasts. Keep distributions
calibrated while selecting deliberately for contest payoff. Increasing a
variance parameter until a lineup looks attractive is not an edge.

## 1. Define winning in dollars and probability

For a portfolio P and a joint scenario s, define:

    net_profit(P, s) = sum(actual contest payouts to P in s) - total entry fees(P)

Each scenario includes the tournament outcome, public field, final contest
size, scoring, and payout rules. Payouts include ties and competition between
our own entries. Evaluate every entered contest on the same golf outcome.

Report four distinct targets:

- Expected net profit, integrating forecast and opponent uncertainty.
- Probability of at least one first-place finish, with solo and tied wins
  distinguished.
- Probability that total net profit exceeds a predeclared major-payout target T.
- Probability and severity of losing money, including losing all entry fees.

A cashing entry is not necessarily a profitable portfolio. A tied first can be
worth less than a solo lower finish in another contest. Maximizing first-place
probability alone can select an unprofitable strategy.

Recommended initial comparison: construct a frontier between expected profit,
major-payout probability, and downside at a fixed maximum spend. For an
explicit big-win mandate, optimize Pr(net_profit >= T), subject to an expected
profit floor, a weekly fee cap, and a downside constraint. Compare this with
expected-profit maximization under the same constraints. Choose the mandate
before inspecting the evaluation results; do not silently replace either
objective with average finishing position or total score variance.

The payout target, loss tolerance, model-confidence requirement, and any
capital split remain operator decisions. No numerical allocation is inferred
from a preference for high variance.

## 2. Where an edge could come from

| Hypothesis | Mechanism | Evidence needed |
|---|---|---|
| Tier mispricing | Contest tiers fail to reflect event-specific DataGolf strength and score distributions | Frozen tier pools and pre-lock forecasts; compare within tiers |
| Scoring optionality | Dropping the worst golfer changes the value of a volatile selection | Exact sample-by-sample scoring; comparison to no-drop and mean-only baselines |
| Ownership mistakes | A competitive lineup is selected less often than its payout prospects justify | Actual Splash selection frequencies and lineup duplication, by contest type |
| Contest economics | Guaranteed payouts, field size, fees, and entry limits change payout-adjusted value | Actual locked field and payout table, not lobby labels alone |
| Portfolio coverage | Different entries win or recover losses in different joint outcomes | Joint net-payout samples for the entire selected portfolio |

An underowned golfer is not automatically valuable; the loss in performance
must be compensated by improved payout share or portfolio coverage. Likewise,
high ownership is not a reason to exclude a strong player automatically.

The checked-in contest fixture explicitly uses DataGolf rank to form tiers.
That makes simply rediscovering DataGolf's overall ranking an especially weak
edge thesis. Event-specific differences and the contest transformation need
to earn their place empirically.

## 3. Bayesian forecasting that supports this decision

Keep DataGolf as the performance anchor. First determine which vendor outputs
we can actually capture as of lineup lock: pre-tournament probabilities, player
decompositions, historical forecast snapshots and rounds, and available event
metadata. Current public API documentation describes these feeds; it does not
establish that our subscription supplies a complete joint simulation archive.
[DataGolf API documentation](https://datagolf.com/api-access),
[event/tee-time/weather endpoints](https://datagolf.com/api-access/v2).

Use a nested predictive experiment:

1. Outer draws describe uncertainty about score-distribution parameters,
   dependence, final field size, and opponent selection behavior.
2. For each outer draw, simulate multiple coherent tournament outcomes and
   public fields. Reuse each outcome for every candidate portfolio.
3. Score actual lineups, apply drops/penalties, rank entries, split ties, and
   produce net payouts.
4. Preserve the distribution of conditional expected profit across outer draws,
   separately from realized tournament variance and Monte Carlo error.

For a proposed round-level extension, draw latent event performance once per
golfer per tournament, round noise separately, and any calibrated shared
course/wave factors at their appropriate scope. Derive the cut from the field
and event's cut rules, rather than combining independent cut flags with
unrelated round scores. Calibrate or stress-test departures from DataGolf's
make-cut and finish probabilities. Common factors that affect every lineup
equally can cancel in relative rankings; adding correlation mechanically does
not establish a useful effect.

DataGolf's published methodology explicitly distinguishes skill distributions,
score simulation, and changing conditions. It is background for this design,
not a claim that we have replicated its current proprietary model.
[DataGolf methodology](https://datagolf.com/predictive-model-methodology).

Do not fit a second golfer model to the same information and call it an
independent Bayesian signal. Estimate residual calibration adjustments with
shrinkage toward no adjustment using strictly earlier data. Never interpret
DataGolf's historical round sample size as a posterior effective sample size
without justification. Marginal finish probabilities do not uniquely identify
joint score tails; keep plausible alternative constructions in sensitivity
analysis until data can discriminate among them.

For ownership, start with the existing transparent assumptions and record
actual selections. With sufficient data, test partially pooled per-tier
selection probabilities and dependence from opponent lineup styles/multi-entry
behavior. DraftKings ownership can be a noisy covariate, not observed Splash
ownership. Upgrade opponent models only after the SP-3 data loop exposes a
specific deficiency, preserving the existing plan's sequencing.

## 4. Construct attack entries around useful tournament outcomes

Generate candidates from several sources: strong projected scores, optimal
lineups in sampled outcomes, and ownership-sensitive alternatives. Apply the
drop rule within each simulated outcome. Dropping the largest expected golfer
score is not equivalent to averaging the dropped-score lineup outcome.

The dropped golfer acts as limited in-lineup protection: one poor result can
be discarded. This can increase the usefulness of a volatile pick, but only
when its good outcomes help the counting lineup and the rest of the lineup
supports the downside. It does not imply selecting several weak long shots.

Score candidates against the same public-field scenarios and joint golfer
outcomes. For a proposed addition, recompute the full portfolio payoff and the
incremental objective. An entry that wins in already-covered outcomes may be
less valuable than one that covers a different plausible route to a major
payout. Overlap limits remain useful guardrails, but shared golfer count is
not a substitute for simulated payout dependence.

Research on DFS explicitly models opponents and top-heavy payouts; it
supports studying payoff-aware selection rather than forecasting mean scores
alone. Its results in other sports do not demonstrate an edge in Splash golf.
[Haugh and Singal, How to Play Fantasy Sports Strategically (and Win)](https://spiral.imperial.ac.uk/server/api/core/bitstreams/a1aef748-a483-485e-b81c-59f06cdfc50c/content).

## 5. Earn the hedge label

Test three alternatives under the same initial bankroll and maximum fee budget:

- Attack portfolio plus unspent cash.
- Fewer attack entries plus a candidate stabilizing portfolio.
- Diversified attack entries without a separate stabilizing sleeve.

Include at least a small sweep over attack/stabilizer allocations, including
zero stabilizer, fixed before holdout evaluation. A stabilizer may come from
the same contest or an available flatter-payout contest, but no such contest
is assumed to be available or favorable. Simulate shared golfers and event
conditions across contests.

Measure the probability the stabilizer makes a net profit conditional on a
large attack loss; total portfolio losses in those states; probability of
losing the full deployed fees; and average loss in the worst tail (CVaR).
Also measure the expected-profit and major-payout probability sacrificed for
the protection. Loss-tail calculations must handle point masses, especially
the common outcome where all entries lose their fees.

A lineup can have high cash probability and still be a poor hedge because its
payout is too small or it fails alongside the attack portfolio. Low
unconditional correlation alone is insufficient. Do not describe an arbitrary
conservative/convex split as protection without these results.

Cash is the certain loss limiter; keeping more of it can be preferable to
paying for an expensive hedge. For paid contest entries, the worst possible
net outcome remains losing every entry fee unless a payout floor is actually
established. A hedge cannot be assumed to fund the attack consistently.

## 6. Validate contest mechanics before calculating an edge

Capture a rules contract per contest: tiers, picks, dropped scores, actual
integer scoring, missed-cut/withdrawal/incomplete-round penalties, entry caps,
tie rules, fees, lock time, and payouts by final field size. Preserve source
and snapshot timestamps. Distinguish pool prizes from advertised gross money
so fees are not subtracted twice.

Splash's help guidance describes per-missed-round penalties in most
strokes-based contests. Its resizing guidance allows payout-format changes;
multiplier contests adjust winner counts instead of reducing the prize per
winner. Verify the actual contest details for each case. Generic proportional
scaling is a sensitivity assumption, not a sufficient rules engine.
[Missed-round guidance](https://intercom.help/splashsports-helpcenter/en/articles/14604007-splash-managed-how-are-missed-cut-golfers-scored-in-strokes-based-contests),
[resizing guidance](https://intercom.help/splashsports-helpcenter/en/articles/11394309-how-contest-resizing-works-on-splash-sports).

Continuous score samples need a validated mapping to the actual score lattice;
otherwise distinct lineups' score ties can be understated. Identical-lineup
duplication is only one source of ties.

## 7. Gaps in the current implementation

These are source-review findings and proposed investigation targets, not new
failing-test claims:

| Surface | Current behavior | Required research capability |
|---|---|---|
| `scoring_model.py` | Independent player cut/normal-score mixtures; Beta cut probability redrawn before one Bernoulli | Separate parameter uncertainty from outcome noise; coherent field outcomes |
| `build_splash_enriched_score_anchors.py` | SG-to-score moment approximation with configurable extra SDs | Calibrate conditional score tails and compare against vendor probabilities |
| `portfolio_optimizer.py` candidate generation | Enumeration prefix or projection shortlist that drops worst player means | Preserve outcome-optimal and payout-relevant candidates |
| `evaluate_lineup_candidates` | Candidate batches compete with each other and reserve public-field slots | Batch/order-invariant comparison; selected entries compete only in final portfolio evaluation |
| `optimize_lineup_portfolio` | Greedy static individual EV minus variance penalty, with overlap caps | Recompute actual incremental joint payout utility |
| `report.py` | Sum of individual variances; normal-return, single-portfolio loss approximation | Empirical joint payout distribution and actual downside metrics |
| `series.py` | Separately configured conservative and convex portfolios | Measured combined protection and opportunity cost |
| `contest_evaluator.py` | Heuristic contest score can produce entry recommendations | Separate discovery screening from estimated edge and capital decisions |
| `contest_sizing.py` | Proportional payout approximation for resizing | Verified contest-specific payout schedules |

For the current Beta step, q ~ Beta(k*p, k*(1-p)) followed by one
Y ~ Bernoulli(q) gives Pr(Y=1)=p. Changing k alone does not change that marginal
cut probability. Without retained outer draws and repeated conditional
outcomes it does not quantify uncertainty in estimated lineup value.

The existing `half_kelly_fraction` multiplies a variance penalty in a
second-order expression. This is not an implementation of exact fractional
Kelly sizing for discrete, skewed multi-entry contest payouts. Do not use the
label as evidence of a validated capital allocation rule.

## 8. First experiments and acceptance gates

1. **Rules and evidence audit.** Use one archived completed contest with
   as-of-lock forecasts, tiers, the actual field, payout ladder, and results.
   Attempt to reconstruct scoring and settlement exactly. Produce a coverage
   report for missing picks/ownership/withdrawals. The redacted July fixture is
   useful for a contract test, not evidence of realized performance. If the
   necessary data is missing, establish prospective captures and shadow
   entries; do not invent historical opponent lineups as observations.
2. **Joint payout evaluator.** Retain scenario-level payoffs; verify payout
   conservation, ties, score drops, entry fees, and own-entry competition.
   Unselected candidates and evaluation batch sizes must not change a
   lineup's comparison against a fixed benchmark field. Include synthetic
   cases with equal overlap but different payoff dependence.
3. **Frozen strategy comparison.** Compare mean-projection baseline, current
   optimizer, attack-only portfolio, joint portfolio, and attack/stabilizer
   alternatives with cash included. Use the same scenarios for comparisons,
   then independent scenarios to evaluate shortlisted portfolios.
4. **Uncertainty and tail checks.** Repeat seeds and assess Monte Carlo
   confidence intervals separately from posterior uncertainty. For independent
   trials with true p=0.001, 10,000 simulations yield only about ten successes
   and roughly 32% relative standard error. Rare winning probabilities need
   adaptive simulation budgets, not a fixed low default. Use larger runs or
   correctly weighted rare-event methods before ranking close alternatives.
5. **Out-of-sample evidence.** Split by tournament week, not by lineups from
   the same event. Freeze policies on training weeks and evaluate subsequent
   weeks without future forecasts or results. Bootstrap uncertainty by week.
   Without actual opponent selections, label payout results conditional on a
   hypothetical field; they cannot establish realized Splash profitability.

Judge calibration of cut/score/finish distributions and observed ownership,
duplication and payout distributions alongside profit. One tournament can
validate plumbing, not profitability. The existing SP-5 proof gate remains a
proposal; revisit its statistical power before adopting it as evidence for
scaling a rare-payout strategy. No gate is relaxed by a backtest win.

## 9. Decision artifact

Produce a `splash_strategy_review` artifact with: rules contract and hashes;
DataGolf snapshot timestamps; observed versus assumed inputs; posterior model
and policy versions; reproducible seeds; selected attack/stabilizer entries;
joint expected profit and major-payout probabilities; conditional hedge
recovery; worst-tail losses; Monte Carlo error; sensitivity to ownership,
field size and score tails; and explicit no-entry reasons.

Recommended first build is the rules/evidence audit plus a correct joint
payout evaluator. Keep the existing DataGolf anchor and capture paths. Use
SP-3 settlement data to decide which forecast or opponent-model extension is
worth building. Production deployment and any real entry submission remain
manual and subject to existing risk gates.
