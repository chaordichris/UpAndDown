# Conditional DataGolf archive adapter

`conditional_archive_fixture` converts current admitted decision evidence into
an explicitly assumed research contest. It verifies source bytes, exact full
forecast/decomposition ID sets and numeric probability fractions. It retains
all DataGolf golfers in the tournament model while labeling the smaller mapped
Splash candidate/opponent pool. No final golfer outcomes or ownership are read.

The caller declares course-to-par means, cut rounds/size, candidate limits and
field bounds. The fixture assumes published capacity and the pre-decision
payout ladder, with candidates chosen by SG, cut probability, an SG/SD score
and declared single-tier substitutions. Each tier must select one player.
Candidates are distinct and bounded; this is not an exhaustive lineup search.
Public rank priors are within-tier DataGolf SG ordinal ranks.

This adapter does not repair historical field provenance, identity coverage,
course/cut evidence or ownership calibration. Its output is conditional
simulation input, never an admitted historical-profitability fixture. Next:
consume it in a frozen scenario runner with source/code receipts and independent
evaluation, retaining all existing live/capital gates.

```sh
PYTHONPATH=. .venv/bin/python -m pytest tests/unit/test_splash_conditional_archive.py -q
```
