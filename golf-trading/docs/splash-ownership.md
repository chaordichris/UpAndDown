# Research identities and public ownership

`ownership_identity.py` reconstructs a separate research pool from byte-bound
admitted forecast, decomposition and Splash tier-pool sources. It preserves
original admitted IDs, then uses unique canonical names (including provider
comma order and existing orthographic normalization). A world rank is not
required to identify a golfer for this research layer.

Nickname/full-name differences require explicit `ResearchIdentityAlias` rows
under `splash.research_ownership.aliases`. These declare exact source names,
DataGolf IDs, both countries and an evidence note. Provider IDs/names must agree
across forecast/decomposition files, aliases have country guards, and mappings
must be one-to-one. Ambiguous names and missing model rows stay unresolved.
The table contains research assumptions, not production-approved rank overrides.
Production mapping rules, original admission artifacts and original simulations
are unchanged. Reconstruction today does not establish pre-lock availability.

Observed reconstruction on 2026-12-15:

| Event | Original mapped pool | Reconstructed pool | Observed pick mass covered |
| --- | ---: | ---: | ---: |
| Open | 122 | 156 | 100% in every tier |
| Wyndham | 124 | 144 | 100% in every tier |

Wyndham's Daniel Berger and Garrick Higgo have no matching rows in the captured
forecast and remain unresolved; neither has observed picks. Complete observed
pick-mass coverage is not proof of complete eligible or lock-time field coverage.
Missing world ranks remain missing; no production ranks or score anchors are
invented. Earlier exclusions remain auditable in the original universe.

Ownership counts are reconstructed from complete one-per-tier submitted entries
and checked against each published golfer pick count. Empty entries are counted
separately and excluded from choice denominators and submitted-lineup duplication.
Partial rosters fail closed. The final capture must reconcile before observation
construction; missing identities with positive ownership block the default
100% coverage gate rather than being normalized away.

The earlier duplication diagnostic incorrectly grouped empty rosters as identical
lineups. Correct counts are:

| Event | Filled entries | Submitted rosters | Empty entries | Largest submitted duplicate group |
| --- | ---: | ---: | ---: | ---: |
| Open | 1,112 | 1,106 | 6 | 4 |
| Wyndham | 334 | 331 | 3 | 2 |

The earlier reported maxima of six/three were empty-roster groups. This corrects
the diagnostic and documentation; frozen payout simulations were not reselected
or rewritten. The concentrated chalk scenario's 108 duplicates remains far from
the observed submitted fields.

```sh
PYTHONPATH=. .venv/bin/python -m pytest tests/unit/test_splash_ownership_identity.py -q
```

Next: fit a declared ownership likelihood on the earlier Open observations,
freeze it before opening Wyndham labels, and report a chronological development
check. Both events were already inspected; this cannot create an untouched test.
