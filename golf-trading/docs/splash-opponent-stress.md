# Frozen opponent-field sensitivity

`opponent_stress.py` reuses the existing rank-weighted opponent generator to
freeze explicit diffuse, chalk and noisy-weight public fields. Priors must cover
the complete declared eligible tier pool; missing/nonpositive ranks fail. Caller
provenance must establish that the declared pool is actually complete. Scenario count
and field size have declared bounds. There is no ownership data fitted and no
claim that these fields are a calibrated posterior.

The research CLI freezes these fields before generating evaluation outcomes.
Every field keeps the same slot IDs, entry fee, field size, scoring and prizes.
All five original policies are evaluated on the same independent golfer draws,
with explicit original/evaluated field hashes. No portfolio is reselected for
a scenario after seeing results. Duplication counts and ranges of net-target
probability, expected profit and worst tail loss are reported. A hedge can fail
across fields, and cash remains an explicit zero-profit reference.

```sh
PYTHONPATH=. .venv/bin/python scripts/select_splash_research.py --fixture tests/fixtures/splash/research-selection-synthetic.json --output-root artifacts/splash-backtest/opponent-stress-002
```

`splash.research_opponents` declares three model settings with two field seeds
each. Different noise models can consume RNG differently; the shared golf
outcomes and fixed replacement slots provide the paired policy comparison.
`opponent-stress-freeze.json` is bound by the run receipt before evaluation;
`opponent-stress-evaluation.json` contains the six scenarios and finite-scenario
ranges. Those ranges are sensitivity bounds, not confidence or credible intervals.
Cross-tier entrant styles, multi-entry account behavior, field growth and a
learned ownership likelihood remain outside this contract.

The tests include a dominant attack that wins against a weak field but reaches
zero target probability when chalk duplication splits the prize, with frozen
policies unchanged. This is why a single assumed field is insufficient. Actual
ownership calibration, joint score/cut calibration with complete pre-lock field
and course inputs, and new untouched weeks remain the next data gates.
