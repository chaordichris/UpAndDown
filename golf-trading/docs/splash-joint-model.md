# Joint-outcome research contract

Implemented on 2026-12-14 in `src/fantasy/splash/joint_model.py`. This is an
offline prior-predictive foundation for the Bayesian challenger, not a fitted
posterior, a validated edge, or a production lineup model.

Each outer world draws a golfer's latent skill around the supplied DataGolf
SG mean. Each inner tournament draws persistent golfer form plus independent
round noise. `form_variance_fraction` partitions the supplied marginal round
variance between those components; `prior_skill_sd` adds explicitly assumed
parameter uncertainty. Neither value is estimated from historical sample sizes.
All assumptions and both sample axes are retained in the hashed artifact.

Round scores use explicit course means relative to par minus golfer SG, then
round to integer strokes. Course means matter: a golfer who misses the cut
plays fewer rounds, so a common course offset does not cancel against the
missed-round penalty. The fixture must supply each round's course mean, cut
timing/size and missed-round penalty. These inputs need historical provenance
and calibration before real evaluation.

The same tournament outcomes serve every future candidate lineup. Top N and
ties survive the cut based on their shared early-round scores. DataGolf make-cut
probabilities are retained as calibration diagnostics; they do not create
separate flags inconsistent with the scores. Only the full declared event field
is accepted. A tier-priced or mapped candidate subset must not be substituted
for the tournament field. The caller must establish actual completeness from
its source; matching a declared ID set alone is not external attestation.

Run the synthetic four-golfer smoke from `golf-trading/`:

```sh
PYTHONPATH=. .venv/bin/python scripts/simulate_splash_joint.py --fixture tests/fixtures/splash/joint-prior-synthetic.json --output artifacts/splash-backtest/joint-prior-smoke-002.json
```

Choose a new output path if that record already exists. Experiment controls are
under `splash.research_joint` in `config/settings.yaml`; event/scoring inputs are
in the fixture. The smoke has 8 parameter worlds and 64 tournaments per world,
with explicit `prior_predictive_no_calibration_data_fitted` labeling. No API key,
network access, new dependency, live selection change or capital allocation is
needed. Forecast availability and decisions must precede lock.

The 16 focused tests cover coherent cuts/ties, draw-axis alignment, deterministic
anchor ordering, invariance of existing worlds when inner counts change,
variance-component boundary behavior, course-offset scoring, full-field coverage,
timing rejection and invalid assumptions. This validates the contract, not the
predictive distribution. Normal rounded scores omit withdrawals, wave/course
assignment effects and special cut rules.

The [payout-aware research selector](splash-payout-selection.md) now connects
these draws to a bounded candidate pool and fixed assumed opponent field,
freezes attack/hedge/cash policies, and scores them on independent draws.

Next, obtain full-field pre-lock snapshots and untouched evaluation weeks.
Calibrate the cut/score distributions and stress-test skill/form assumptions
against strictly earlier outcomes. Broaden opponent-field uncertainty and
measure incremental recovery versus cash and
robustness across parameter worlds before proposing a portfolio policy. The
old Open/Wyndham results remain development-only and cannot validate it.
