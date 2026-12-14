# DataGolf research probability contract correction

On 2026-12-14, the first observed cut-calibration run exposed a 100-fold scaling
error introduced in `splash-decision-evidence-v1`. The research adapter divided
DataGolf `odds_format=percent` values by 100. The archived payload already uses
numeric probabilities on [0,1]. This bug was in the new research admission path;
the weekly enriched-score-anchor script already preserves probabilities in that
range and is unchanged.

The provider's [API documentation](https://datagolf.com/api-access) calls the
format selector `percent`. That selector name must not be interpreted as the
numeric unit `percentage points`. The local byte-bound Open payload demonstrates
the contract: Scottie Scheffler's make-cut value is `0.884416666666667`, the full
156-player win probabilities sum to approximately 1, and top-20 probabilities
sum to 20. Wyndham's 147-player snapshot has the same aggregate checks. A small
observed-subset fixture pins the row and the full source-file SHA-256.

`splash-decision-evidence-v2` now records two separate fields:

- `provider_odds_format: percent`
- `probability_unit: fraction`

The adapter preserves values such as 0.8844 and 0.005 exactly and rejects numeric
values outside [0,1], including 80. It does not guess units from magnitude. Other
provider odds formats are rejected by this probability-only research adapter.
Old v1 decisions cannot be frozen or replayed through the current campaign
runner, including development mode. Re-admit the original files into a new
artifact; never edit archived captures or reseal old plans as valid.

## Affected artifacts and reassessment

The original `decision-universe.json`, campaign 001 and its repaired development
replay preserve the defective input contract. Their mean-score strategy results
must not be treated as valid research evidence. Their settlement reconciliation
and explicit source exceptions remain useful engineering cases. Synthetic joint
models and payout-selector fixtures already use [0,1] probabilities and are not
affected by this admission scaling bug.

Corrected admissions were written to
`artifacts/splash-backtest/decision-universe-v2.json`; two of ten directories
still pass source/timing gates. All inspected slates remain development-only.
No new untouched campaign was created.

`calibration-001/corrected-unit-baselines.json` regenerates the mean-score
lineups from corrected inputs using the original campaign's settings. This is
explicitly an **after-inspection development reassessment**, with new source
and code hashes, not a repair of the old freeze. Open's selected lineups remain
the same; Wyndham's change. Both one- and two-entry controls still lose their
fees in these cases. That unchanged outcome does not make the original inputs
or original reports valid, and two events cannot establish an edge.

Initial calibration reports with zero name matches or mis-scaled probabilities
are also preserved. The valid unit-v2 calibration report supersedes those diagnostics.

The [cut-calibration guide](splash-cut-calibration.md) describes the scored subsets
and explicit exclusions.
