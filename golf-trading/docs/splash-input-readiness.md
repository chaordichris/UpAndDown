# Splash field and course input readiness

`audit_splash_joint_inputs.py` audits current admitted decision evidence, checks
its source hashes, and writes a sealed report. Exit 1 means at least one case
is blocked; exit 2 means invalid inputs. It does not authorize production use.

```sh
PYTHONPATH=. .venv/bin/python scripts/audit_splash_joint_inputs.py \
  --decisions artifacts/splash-backtest/decision-universe-v2.json \
  --output artifacts/splash-backtest/readiness-001/report.json
```

Observed on 2026-12-14: Open and Wyndham have 156 and 147 unique DataGolf field
IDs, respectively, exactly matching their full forecast and decomposition sets.
Field event names, course names, start dates and publication times are consistent
with those inputs and decisions. The priced Splash mappings cover only 122 and
124 players; this audit does not repair missing identity/ownership coverage.

Both cases remain blocked. Their old weekly manifests bind forecasts and
decompositions, but not complete field files. The enrichment summaries bind
counts and selected headers, which cannot establish membership. A SHA computed
today identifies today's archived bytes; it cannot retroactively establish
pre-lock evidence. Original archive files/manifests remain untouched.

Future enrichment captures add `captures[].file_sha256` for each complete saved
response. The weekly enrich stage also declares `field_updates` and
`enrichment_manifest` outputs so that the weekly manifest binds their full bytes.
`--start-stage` now requires those two nested files when seeding past enrich.
Old directories are not silently backfilled or re-captured. Local manifests
remain local timestamp claims, not independent timestamp attestations, and a
snapshot does not prove there were no later field changes.

The `course_and_cut_evidence_verified` gate deliberately remains false in this
version: no course estimator or supported cut-rule evidence has been admitted.
The audit neither supplies zero course-to-par means nor assumes a cut size.
Even a newly byte-bound field file cannot make a case joint-replay ready alone.
The synthetic joint simulator remains a separate research contract.

A bounded authenticated request to DataGolf's documented historical raw event
catalog returned HTTP 403 with the configured credential. No round data were
admitted. Resolve access with the provider or supply documented, permitted
source data before building an estimator from prior-event rounds. The status
alone does not identify the cause. See the [official API](https://datagolf.com/api-access).
Do not print keys, authenticated URLs or response bodies to troubleshoot access.

Next: prospective field captures; a source-backed course/cut input builder that
excludes target outcomes; explicit availability/capture times and source hashes;
full Splash identity reconciliation. Add positive readiness only when that
builder has meaningful replay tests. Two inspected development events do not
provide untouched strategy validation.

Access retry on 2026-12-14 restored catalog/prediction HTTP 200, while historical
round requests still returned HTTP 403. The provider documents annual-plan raw
archive access. A bounded historical capturer and typed normalizer now pass a
real free-Masters sample replay (88 golfers / 284 rounds). See
[historical round capture](splash-historical-round-capture.md). This does not
admit course intercepts, cut rules, or old unbound fields; both original cases
remain blocked.
