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

Next handoff: build a conditional archive adapter and runner that freeze a
bounded DataGolf candidate pool, all opponent/model assumptions, and source/code
receipts before independent evaluation. Field/course/identity admission and
untouched historical evaluation remain separate gates. Live strategy, capital
allocation and manual placement behavior are unchanged.
