# UpAndDown Agent Execution Plan

**Purpose:** operate and prove the Phase 3 paper-trading system with quant-grade auditability, without blowing up the MVP with premature complexity.

## 1. Current repo reality

| Workstream | Status | Evidence | Notes |
|---|---|---|---|
| WS-1 Foundation | Complete | `src/config.py`, `src/storage/`, `tests/unit/test_config.py`, `tests/unit/test_storage.py` | Good baseline. Do not reopen unless fixing a real defect. |
| WS-2 Ingestion | Complete | `src/ingestion/datagolf.py`, `src/ingestion/sportsbooks.py` | Sportsbook input is currently DG betting-tools shaped, not direct book APIs. |
| WS-3 Normalization | Complete | `src/normalization/odds.py`, `src/normalization/vig.py`, `src/normalization/players.py` | Core math exists and is tested. |
| WS-4 Pricing + Edge | Complete | `src/pricing/`, `src/risk/edge.py`, `tests/unit/test_pricing.py`, `tests/unit/test_edge.py` | Matchup, top-N, and outright baseline pricing exists. |
| WS-5 Risk baseline | Complete | `src/risk/sizing.py`, `src/risk/exposure.py`, `src/risk/drawdown.py` | Good MVP baseline, but not yet v0.2 quant-grade. |
| WS-6 Execution + Logging | In progress | `src/execution/tickets.py`, `src/execution/persistence.py`, `scripts/paper_trade.py`, `tests/integration/test_execution_persistence.py` | Ticket generation, manual placement logging, settlement helpers, and operator CLI commands exist. Continue with replay contracts and execution diagnostics. |
| WS-7 Backtesting | In progress | `src/backtest/leakage_guard.py`, `src/backtest/replay.py`, `src/backtest/summary.py`, `tests/replay/test_backtest_forecast_candidate_replay.py` | Initial leakage-checked replay spine exists for DataGolf forecast rows → candidate/ticket generation → settlement/CLV/reporting → multi-tournament summary. Broader historical data coverage remains open. |
| WS-8 Monitoring + Reporting | In progress | `src/monitoring/clv.py`, `src/monitoring/attribution.py`, `src/monitoring/reports.py`, `scripts/phase_gate_check.py`, `tests/integration/test_stored_report.py`, `tests/replay/test_phase3_paper_trade_replay.py` | CLV capture, stored reporting, open-action views, attribution, promo separation, and deterministic phase-gate artifacts exist. The remaining blocker is sufficient clean operator-entered evidence. |
| WS-11 Splash DFS pod | In progress — SP-1 done, SP-2 generator/card/sensitivity consolidation done | `src/fantasy/splash/`, `scripts/*splash*.py`, `docs/splash-bulletproof-plan.md` | Separate pod, own bulletproofing plan (SP-1 through SP-5). SP-1 preflight gate and the SP-2 one-command runner skeleton are built; the generator/lineup-card/sensitivity script pairs are consolidated behind one canonical module each with the rungood-named scripts as thin shims, plus an operator `--acknowledge-exclusion` escape hatch. Config graduation to `settings.yaml` beyond the current SP-2 slice, the results/calibration loop (SP-3), and the pre-committed proof gate (SP-5) remain open — see `docs/splash-bulletproof-plan.md` for the full sequencing. |

## 2. Non-negotiable operating rules

1. Every new artifact must carry deterministic provenance via `inputs_hash`.
2. Every workstream handoff must include a smoke contract: fixture, command, and expected output shape.
3. Any change that alters bet selection or stake sizing must ship behind a config flag unless it is a bug fix.
4. Phase-exit gates are pre-committed. Do not loosen them mid-phase because results feel noisy.
5. Realized ROI is never a sufficient reason to retune the system on its own. Use CLV, calibration, and the explicit phase-gate metrics.

## 3. Priority execution order

### Batch 0 — End-to-end pipeline script

**Goal:** provide a single command that chains fetch → price → edge → persist so
the paper-trading loop can start.

**File targets**
- `scripts/run_pipeline.py`

**Definition of done**
- One command fetches live matchup odds from DataGolf, prices via DG baseline,
  computes two-way edges per requested book, and persists Tournament, Player,
  and BetCandidate rows to the target paper DB.
- `--dry-run` mode prints edges without writing to DB.
- Downstream `paper_trade.py ticket-candidates` picks up persisted candidates.

**Current implementation notes**
- `scripts/run_pipeline.py` is complete. It supports `--tour`, `--books`,
  `--market`, `--database-url`, `--dry-run`, and `--verbose`.
- Only 2-ball tournament matchups are processed in MVP; 3-balls are skipped.
- Tournament and Player rows are created on first encounter (get-or-create).
- Operator workflow: `run_pipeline.py` → `paper_trade.py ticket-candidates` →
  `operator_console.py` for placement/settlement/CLV.

### Batch A — Phase 3 paper-trading backbone

**Goal:** close the loop from `BetCandidate` to settled paper-trade record.

**Suggested file targets**
- `src/execution/tickets.py`
- `src/execution/placement.py`
- `src/execution/settlement.py`
- `src/monitoring/clv.py`
- `src/monitoring/reports.py`
- `scripts/paper_trade.py`

**Definition of done**
- System emits a paper-trade ticket from existing pricing and risk outputs.
- Manual placement logging records recommended line, obtained line, stake, timestamp, and rejection reason if unfilled.
- Settlement records outcomes in a schema that can support CLV and attribution later.
- One fixture-driven integration test covers candidate → ticket → placement log → settlement log.

**Current implementation notes**
- `scripts/paper_trade.py` supports smoke data creation, candidate ticketing, ticket detail display, ticket CSV export, placement, settlement, CLV capture, stored reporting, JSON report artifact output, readiness diagnostics, evidence provenance checks, and open-action review.
- `scripts/operator_console.py` provides a local no-dependency operator UI for tournament-week paper trading. It reads the same paper DB, shows candidates/tickets/placed bets/open actions, and posts manual placement, settlement, CLV, attribution, and ticket-candidate actions through the existing execution helpers.
- `docs/paper-trading-phase3-proof-runbook.md` defines the real operator-entered paper-trading proof workflow. Fixture and smoke rows are not Phase 3 gate evidence; the gate remains blocked until the real paper DB has at least 4 tournaments and 60 settled paper bets. Use `paper_trade.py readiness` to flag undersized samples and unresolved operator work before assembling gate artifacts, then use `paper_trade.py evidence-check` to flag smoke, fixture, or backtest contamination in the review DB.
- Operator smoke shape:
  - `PYTHONPATH=. .venv/bin/python scripts/paper_trade.py create-smoke-candidate --database-url sqlite:////private/tmp/upanddown-phase3-cli-smoke.db`
  - `PYTHONPATH=. .venv/bin/python scripts/paper_trade.py ticket-candidates --total-bankroll 25000 --database-url sqlite:////private/tmp/upanddown-phase3-cli-smoke.db`
  - `PYTHONPATH=. .venv/bin/python scripts/paper_trade.py show-ticket 1 --database-url sqlite:////private/tmp/upanddown-phase3-cli-smoke.db`
  - `PYTHONPATH=. .venv/bin/python scripts/paper_trade.py export-tickets --database-url sqlite:////private/tmp/upanddown-phase3-cli-smoke.db --unplaced --approved-only`
  - `PYTHONPATH=. .venv/bin/python scripts/paper_trade.py open-actions --database-url sqlite:////private/tmp/upanddown-phase3-cli-smoke.db`

### Batch B — Verifiability spine

**Goal:** make agent handoffs replayable instead of trust-based.

**Suggested file targets**
- `src/storage/hashing.py`
- `tests/replay/`
- `tests/fixtures/replay/`

**Definition of done**
- Canonical hashing exists for config slices, snapshot IDs, and interface payloads.
- `BetCandidate`, `BetTicket`, `PlacedBet`, and `BetOutcome` carry `inputs_hash`.
- Each completed workstream has at least one replay or smoke contract.
- Re-running the same fixture produces byte-stable output on repeated runs.

**Current implementation notes**
- `src/storage/hashing.py` provides deterministic canonical payload hashing.
- Execution and monitoring tables now include `inputs_hash` fields needed by the Phase 3 artifact chain.
- `tests/fixtures/replay/phase3_paper_trade.json` plus `tests/replay/test_phase3_paper_trade_replay.py` pins the Phase 3 candidate → ticket → placement → settlement → CLV manifest.
- `tests/fixtures/replay/datagolf_forecast_ingestion.json` plus `tests/replay/test_datagolf_forecast_ingestion_replay.py` pins DataGolf raw snapshot → persisted forecast rows → leakage-guard metadata with deterministic hashes.
- `tests/fixtures/replay/datagolf_pricing.json` plus `tests/replay/test_datagolf_pricing_replay.py` pins DataGolf forecast payload → fair-price batch for outrights, top-N, and make-cut without adding any custom model overlay.
- `tests/fixtures/replay/datagolf_matchup_normalization.json` plus `tests/replay/test_datagolf_matchup_normalization_replay.py` pins DataGolf betting-tools matchup payload → parsed book snapshot → normalized American/decimal/implied/no-vig odds using the multiplicative vig baseline.
- `tests/fixtures/replay/risk_edge_sizing.json` plus `tests/replay/test_risk_edge_sizing_replay.py` pins the first WS-5 risk contract from fair price → edge detection → baseline sizing, without changing current bet-selection or staking defaults.
- `tests/fixtures/replay/risk_candidate_generation_default.json` plus `tests/replay/test_risk_candidate_generation_default_replay.py` pins the default disabled-risk handoff from fair prices/book odds → edge detection → persisted candidates → ticketing. It proves candidate generation preserves threshold-only behavior when Batch C flags remain off.
- `tests/fixtures/replay/fdr_posterior_ticketing.json` plus `tests/replay/test_fdr_posterior_ticketing_replay.py` pins FDR annotation, persisted candidate risk metadata, and posterior-Kelly ticket sizing behind enabled risk flags.
- Additional replay fixtures for broader risk handoffs remain open.

### Batch C — Quant-risk floor from the v0.2 addendum

**Goal:** fix the three issues most likely to fail a buy-side risk review.

**Suggested file targets**
- `src/risk/posterior_kelly.py`
- `src/risk/ror.py`
- `src/risk/fdr.py`
- `scripts/phase_gate_check.py`
- ingestion and storage changes to propagate `dg_model_version`

**Definition of done**
- Edge objects carry both `edge_pct` and `edge_sd`.
- Fixed Kelly remains available, but posterior Kelly is the default test path behind config.
- RoR is reported at each phase review.
- Backtests can detect vendor-model leakage via `dg_model_version`.
- Phase 3, 4, and 5 exits are machine-checkable.

**Current implementation notes**
- `src/risk/posterior_kelly.py` provides the standalone posterior-Kelly math contract and `tests/unit/test_posterior_kelly.py` pins zero-uncertainty parity with current fractional Kelly, monotonic uncertainty shrinkage, and no-bet behavior when uncertainty overwhelms the fractional edge.
- `config/settings.yaml` exposes `sizing.posterior_kelly_enabled: false`; persisted candidate ticketing can now use posterior Kelly when enabled and `edge_sd` is present. Defaults preserve current fractional-Kelly ticket sizing.
- `src/risk/fdr.py` provides standalone one-sided edge p-values plus Benjamini-Hochberg FDR decisions and `tests/unit/test_fdr.py` pins p-value uncertainty behavior, monotonic pass sets as q increases, and single-candidate behavior.
- `config/settings.yaml` exposes `edge.fdr_enabled: false` with `edge.fdr_q_core` and `edge.fdr_q_convex`; `apply_fdr_control` can populate edge-level p-values and pass/fail decisions, and persisted candidate ticketing respects `passes_fdr` only when the flag is enabled. Defaults preserve current threshold-only bet selection.
- `src/risk/ror.py` provides a standalone bankroll-level Monte Carlo risk-of-ruin estimator and `tests/unit/test_ror.py` pins deterministic no-risk/no-ruin behavior, guaranteed-loss brake hits, seeded reproducibility, and higher-variance risk increases.
- `config/settings.yaml` exposes the default `ror` review shape: 100 future bets, 10,000 simulations, and a fixed seed for reproducible phase-gate artifacts.
- `scripts/phase_gate_check.py` evaluates the first quantitative Phase 3 -> 4 gate from persisted paper-trading metrics, explicit operator inputs for tournaments/crashes/data completeness, CLV bootstrap lower bound, and the RoR estimator. It supports stable JSON output with a deterministic `artifact_hash` for audit trails, can attach an optional WS-7 `--backtest-summary-json` artifact, and can persist the rendered review with `--output artifacts/phase-gate.json`. `tests/unit/test_phase_gate_check.py` pins pass/fail criteria, deterministic bootstrap behavior, phase-gate artifact hashing, backtest-summary attachment, and direct output writing.
- `src/backtest/leakage_guard.py` provides the first DataGolf model-version leakage check for backtests. It raises hard errors when forecasts are missing `dg_model_version`, captured after the simulated decision time, use unknown versions, or use versions before publication. `tests/unit/test_leakage_guard.py` pins those refusal paths.
- `src/ingestion/datagolf.py` now captures DataGolf model-version metadata on raw snapshots when present, and `src/ingestion/forecasts.py` persists pre-tournament forecast rows with `dg_model_version` and deterministic `inputs_hash`. `tests/unit/test_forecast_ingestion.py` verifies those rows feed the leakage guard directly.
- `EdgeResult` and `BetCandidate` now carry optional `edge_sd`, `p_value`, and `passes_fdr` metadata. Defaults preserve current threshold-only behavior; `tests/unit/test_edge.py` and `tests/unit/test_storage.py` pin the compatibility and storage contracts.
- `src/risk/candidate_generation.py` now converts real edge batches into persisted `BetCandidate` rows, applies FDR before persistence only when `edge.fdr_enabled` is true, and carries the annotated risk metadata plus deterministic candidate hashes into ticketing. `tests/unit/test_candidate_generation.py` pins disabled-default behavior, enabled FDR gating, and player-map refusal paths.

### WS-7 — Backtesting spine

**Goal:** replay historical decisions without vendor-model leakage or custom golf-model overlays.

**Current implementation notes**
- `src/backtest/replay.py` replays persisted DataGolf forecast rows against explicit historical book lines, runs `leakage_guard` before pricing, converts DataGolf probabilities directly into fair prices, and then uses the normal edge → candidate → ticket path.
- `settle_backtest_replay` places approved replay tickets with `placement_method="backtest"`, records historical outcomes, optional CLV, and returns the existing stored paper-trade report shape.
- `tests/fixtures/replay/backtest_forecast_candidate_replay.json` plus `tests/replay/test_backtest_forecast_candidate_replay.py` pins the first WS-7 replay contract from forecast rows/book lines → leakage guard → candidates → tickets → settlement → CLV/report.
- `tests/unit/test_backtest_replay.py` verifies replay success, leakage refusal, missing forecast refusal, replay-local ticketing, settlement/report creation, and missing settlement refusal.
- `scripts/backtest_replay.py` runs one fixture-backed, leakage-checked replay into a fresh event database and emits the stable replay manifest. It refuses non-empty event DBs to preserve deterministic IDs and artifact hashes. Use `--output artifacts/replay.json` to persist the manifest while still printing it for operator review.
- `tests/fixtures/replay/backtest_multi_market_core_replay.json` broadens WS-7 replay coverage to FanDuel top-10/top-20 core markets with mixed approved/rejected tickets, settlement, CLV, and stable manifest hashes.
- `src/backtest/summary.py` aggregates event-level stored reports into weighted multi-tournament totals, ROI, edge, CLV, and tournament-count diagnostics.
- `tests/fixtures/replay/backtest_multi_tournament_summary.json` plus `tests/replay/test_backtest_multi_tournament_summary_replay.py` pins the multi-tournament summary contract.
- `scripts/backtest_review.py` builds text or stable JSON review artifacts from repeated `--event label=database_url` inputs, with deterministic `summary_hash` and `manifest_hash`. It refuses empty event DBs so typo paths cannot become zeroed review evidence. Use `--output artifacts/backtest-review.json`; the JSON file is the intended input for `scripts/phase_gate_check.py --backtest-summary-json`.
- `scripts/artifact_bundle.py` builds the small review-bundle index over replay, backtest-review, paper-report, and phase-gate JSON artifacts. It records rendered-file SHA-256 values plus embedded artifact hashes and emits a deterministic `bundle_hash`.
- `tests/fixtures/replay/backtest_top5_outright_replay.json` adds DraftKings top-5 and outright-win coverage, including a convex-sleeve approved ticket, mixed approvals, settlement, and CLV.
- `tests/integration/test_backtest_artifact_workflow.py` proves the full manual artifact chain can produce replay, three-event backtest-review, paper-report, phase-gate, and review-bundle JSON files from fresh temp databases.
- `docs/backtest-artifact-runbook.md` gives the operator command sequence for replay manifest → multi-event review → phase-gate attachment → review bundle, including the expected failure shape for undersized smoke paper DBs.
- Broader historical data coverage remains open. Phase-gate review artifacts can now attach a leakage-checked multi-tournament backtest summary, but no backtest metrics are gate criteria yet.

### Batch D — Measurement honesty

**Goal:** separate model quality from execution noise and promo subsidies.

**Suggested file targets**
- `src/monitoring/attribution.py`
- execution schema additions for realized vs. raw P&L

**Definition of done**
- Execution shortfall is logged against the recommended ticket, not inferred later.
- Boosts and promos are tagged and excluded from raw CLV.
- Reports show model alpha, execution drift, sizing contribution, and residual variance separately.

**Current implementation notes**
- `src/monitoring/attribution.py` decomposes settled paper-trade P&L into model alpha, execution drift, sizing alpha, and variance.
- `bet_attribution` stores one append-only attribution row per settled bet with deterministic `inputs_hash`.
- `scripts/paper_trade.py record-attribution <bet_id>` records attribution manually after settlement; `persist-smoke` records it as part of the sample chain.
- Stored reports aggregate attribution totals when attribution rows exist.
- `placed_bets.bet_class` and `boost_terms_json` identify standard, boosted-odds, free-bet, and risk-free bets.
- `bet_outcomes` stores raw strategy P&L separately from realized promo-adjusted P&L.
- Stored reports show strategy P&L, promo P&L, realized P&L, strategy ROI, and realized ROI. CLV and attribution remain tied to raw strategy performance.

### Phase 4 initial — Shadow-live / minimum-stake workflow

**Goal:** support real-money learning at minimum stakes alongside the Phase 3
paper-trading record, without contaminating gate evidence or automating execution.

**Definition of done**
- A distinct `placement_method = "shadow_live"` value marks real-stake bets.
- Guardrails enforce `enabled` flag, per-bet cap, and per-tournament cap before
  any write.
- `build_stored_paper_trade_report` filters to paper-only bets; gate evidence
  counts stay clean.
- `build_shadow_live_summary` provides an informational P&L summary.
- Evidence check does not flag `shadow_live` as contamination (only `backtest`
  is treated as contamination).
- Operator console shows a Shadow-Live Status panel and a mode dropdown on the
  Place Ticket form.
- `docs/shadow-live-runbook.md` explains the workflow.
- Shadow-live is not a Phase 3 gate substitute; paper evidence remains the
  formal gate path.

**Files added/changed**
- `config/settings.yaml` — `shadow_live` block (enabled, bankroll, caps)
- `src/config.py` — `ShadowLiveConfig`
- `src/execution/shadow_live.py` — `SHADOW_LIVE_METHOD`, `ShadowLiveGuardrail`,
  `check_shadow_live_placement`, `get_tournament_shadow_live_staked`
- `src/monitoring/reports.py` — paper-only filtering, `ShadowLiveSummary`,
  `build_shadow_live_summary`, updated `_non_manual_placement_count` and
  `_settled_tournament_count`
- `scripts/operator_console.py` — shadow-live panel, mode dropdown, guardrail
  call in `_post_place_ticket`
- `tests/unit/test_shadow_live.py` — guardrail, reporting, evidence checks
- `docs/shadow-live-runbook.md` — operator runbook

### Batch E — Advanced portfolio controls

**Goal:** add portfolio realism without destabilizing the baseline.

**Suggested file targets**
- `src/risk/covariance.py`
- `src/risk/portfolio.py`
- `src/risk/account_health.py`
- `src/execution/capacity.py`

**Definition of done**
- All modules are disabled by default behind config flags.
- A fallback path preserves existing per-bet risk behavior when advanced controls fail.
- Parallel backtests show no regression before any flag flips to default-on.

### CP-1 — Control-plane action honesty (partially done 2026-07-29)

**Goal:** the front end should only offer buttons that actually work. Every
action it advertised was broken or misaimed, which is worse than offering none —
a dashboard that lies about what it can do gets trusted exactly once.

**The structural finding.** `control-plane/lib/actions.js` spawns a fixed-argv
whitelist with `shell: false` and no user-supplied arguments. That is a
deliberate security boundary, and it means an action can only be listed if it
needs *no* per-run parameters. The weekly workflow is parameterized by contest
UUID, market, week slug, and bankroll, so **the control plane structurally
cannot drive a tournament week** without replacing that boundary. It is a
dashboard, not a driver. The CLI (`scripts/run-week.sh`) is the driver.

**Defects found (all six actions, 2026-07-29)**

1. `run-edge-pipeline` (persist) omitted `--database-url`; `run_pipeline.py`
   hard-errors "required unless `--dry-run` is set". Could never succeed.
2. `run-edge-pipeline-dry` omitted `--market` (so matchups only, 1 of 6 live
   markets) and `--analysis-output` (so no durable artifact).
3. `mm-simulate` invoked `scripts/mm_simulate.py`, which does not exist.
4. `splash-preflight` pointed at the pre-SP-2 `artifacts/splash-capture/rungood-*`
   fixtures (dated 2026-07-01/02), not the SP-2 `artifacts/splash-week/<slug>/`
   layout. Would fail the 72h freshness veto — correctly, but uselessly.
5. All four Python actions ran as bare `python3` with no `PYTHONPATH=.`. None of
   `run_pipeline.py`, `splash_preflight.py`, `export_control_plane_status.py`, or
   `phase_gate_check.py` bootstraps `sys.path`, and `python3` is not the venv, so
   every one failed at import before doing any work.
6. No action existed for `run_splash_week.py` — the whole SP-2 weekly pipeline
   was unwired. Correctly so, per the structural finding above.

**Done this slice**
- `control-plane/config/control-plane.json` reduced to the two genuinely
  parameter-free actions (`export-status`, `phase-gate-check`), both now invoked
  as `env PYTHONPATH=. .venv/bin/python …`.
- A `_comment` block in that config records the fixed-argv constraint, so the
  next agent does not re-add a parameterized action. `loadConfig` ignores unknown
  keys; verified `node --test test/status.test.mjs` stays 5/5 green and `argv`
  still never reaches the client.

**Still open**
- The `mm-simulate` action was deleted rather than fixed. Either land
  `scripts/mm_simulate.py` or leave the pm-market-making pod dashboard-only;
  its status file is currently ~3 weeks stale against a 168h window.
- Both golf status files were 159h old at the time of writing, against 24h
  (`sportsbook-edges`) and 48h (`splash-dfs`) windows. `export-status` needs to
  run at the end of each weekly CLI run or the dashboard is permanently red.
  Candidate: call it as a final stage of `scripts/run-week.sh`.
- Deliberately deferred: making the control plane a real driver. That needs a
  validated-parameter allowlist (enum for `--market`, UUID regex for
  `--contest`, slug pattern for the week dir) replacing fixed argv, plus its own
  tests. Do not start this without deciding the trust model first — the current
  boundary is the only thing keeping arbitrary argv out of a spawn.
- The 15-minute `RUN_TIMEOUT_MS` in `actions.js` is likely too short for the
  Splash sensitivity sweep, if that ever becomes an action.

### STAB-1 — Repository and operational stabilization

**Goal:** make the existing system easy to verify and operate before adding
more strategy capability. This lane is deliberately optimized for inexpensive
models: use a low-cost coding model for bounded mechanical tasks, and escalate
only when the evidence shows cross-module reasoning is required.

**Execution policy**

| Order | Task | Default model tier | Required output | Escalate when |
|---|---|---|---|---|
| 1 | Split the current mixed worktree into reviewable commits by concern | Low-cost | Proposed file-to-commit map, then atomic conventional commits after operator review | A file contains inseparable changes for multiple behaviors or the intended ownership is unclear |
| 2 | Diagnose the pytest collection/run stall | Low-cost first pass | First hanging test or import, elapsed-time evidence, and a focused reproduction command | The stall is intermittent, concurrency-related, or spans process/network boundaries |
| 3 | Triage the repository-wide Ruff baseline | Low-cost | Errors grouped into safe autofix, behavior-sensitive modernization, and intentional ignore candidates | A proposed fix changes ORM mappings, timestamps, serialization, or public interfaces |
| 4 | Close Phase 3 operator actions | Operator, with low-cost assistant support | Readiness report showing zero open approved tickets, zero missing CLV, and zero missing attribution | Source data is absent, a ticket cannot be reconciled, or any record would require invention |
| 5 | Refresh control-plane artifacts after each weekly run | Low-cost | Fresh status JSON plus `npm test` output; preserve fixed-argv security boundary | Automating the export changes failure semantics or requires parameterized dashboard actions |
| 6 | Reconcile README, Makefile, and active plans after each completed lane | Low-cost | Documentation-only diff matching verified commands and artifacts | Documents disagree about architecture or phase-gate policy |

**Cheap-model task contract**

1. Give the model one bounded lane and the exact files in scope.
2. Require a read-only diagnosis before edits for tests, lint, and Git history.
3. Require focused verification; do not use a broad refactor to make a check green.
4. Stop and hand off instead of guessing when operator data or architecture
   decisions are missing.
5. Record files touched, commands run, outputs produced, and deliberately
   deferred risks using the handoff contract below.

**Historical evidence baseline (2026-11-22)**

- Phase 3 readiness: 1 settled tournament, 4 settled bets, 12 open approved
  tickets, 4 missing CLV records, and 4 missing attribution records.
- Control-plane tests pass 5/5.
- Repository-wide Ruff currently reports 70 errors.
- Full pytest and collection runs did not complete during the bounded project
  review; do not describe Python verification as green until the stall is
  isolated and the complete suite exits successfully.
- Control-plane status artifacts are stale and must be regenerated from current
  inputs before they are used operationally.

**Stabilization follow-up (2026-12-13)**

- Git task: `codex/project-stabilization` at `32a603c` already contained the
  behavior-based commits. Staged/unstaged diffs and untracked-file checks were
  empty before this follow-up; no further split or history rewrite was needed.
- Pytest collection delay: `.venv` contained macOS `SF_DATALESS` dependency
  files. First source reads took 0.45–0.96 seconds; repeated reads were under
  1 ms. Reading the needed dependency files brought them local. Collection then
  completed with 588 tests in 0.54 seconds.
- The warm suite exposed four replay hash failures from the existing
  `EdgeResult.vig_removed` schema addition in `5c647de`. A diagnostic process
  excluding only that field reproduced all four old hash baselines exactly.
  Refreshing the fixture hashes retains the provenance field and existing
  economic assertions. See [pytest troubleshooting](pytest-troubleshooting.md)
  for recovery and verification commands.
- Verification: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. .venv/bin/python -m
  pytest tests/ -p no:cacheprovider -q --tb=short` completed with **588 passed**
  in **3.12 seconds**, plus 491 existing SQLAlchemy `datetime.utcnow()`
  deprecation warnings. The four affected replay tests passed independently
  in 0.37 seconds. Task 2 is complete for this checkout.
- Ruff triage is the next lane. Operator reconciliation, dashboard artifact
  freshness, and the historical lint/dashboard counts have not been reverified
  by this pytest work. Offloaded dependency files can cause the delay to recur.

### Splash research — Payout-focused Bayesian portfolios

**Input-contract correction (2026-12-14):** observed cut calibration exposed a
100-fold scaling bug in research admission v1. DataGolf's `percent` format carries
[0,1] numbers. Admission v2 preserves those fractions, records provider format
separately and rejects old decisions on campaign replay. Do not reuse v1 campaign
results as valid evidence. Raw inputs/old artifacts remain intact; corrected
development reassessment still loses fees in Open/Wyndham. See the
[unit correction](splash-probability-units.md). Live weekly anchor ingestion was
already preserving [0,1] values and is unchanged.

**Accepted research direction (2026-12-13):** a DataGolf-anchored Bayesian strategy
focused on winning lineups and a tested downside hedge. See
[Splash strategy research](splash-strategy-research.md).
The first slice adds `scripts/backtest_splash.py` (`audit` and `replay`),
`src/fantasy/splash/backtest.py`, retained scenario payouts in the shared lineup
simulator, and `tests/unit/test_splash_backtest.py`. See the
[backtest protocol](splash-backtest-protocol.md) for commands and the experiment
contract. The local audit found five week directories, two logged entries,
zero settled ledger results, and two post-lock week manifests. Synthetic and
assumed-field replays are labeled; historical-profitability claims are rejected.

Next slice completed: `capture-final` and `reconcile` now use public standings
and golfer-result GET views, verify normalized capture hashes, and reconcile
the 55-entry TOUR Championship contest. All 30 golfer scores, 54 submitted
entry scores, 55 ranks/tie flags/payouts, and golfer ownership counts match;
the unsubmitted entry's official score of 192 is explicitly source-only.
Published payouts total 96,250 cents. The redacted observed fixture and
`tests/unit/test_splash_history.py` pin this contract. New capture configuration:
`splash.leaderboards_api_base_url`, `splash.history_page_size`,
`splash.history_max_pages`, and `splash.history_timeout_seconds`.

Decision admission and the frozen chronological baseline runner are implemented
in `decision_evidence.py` and `campaign.py`, with offline contract tests in
`test_splash_campaign.py`. The CLI adds `admit-decisions`, `freeze-campaign`,
`capture-campaign`, and `run-campaign`. All experimental knobs live under
`splash.research_backtest`; live selection and risk settings are unchanged.
The first universe admits Open and Wyndham inputs and excludes post-lock
manifests, unsupported scoring, and the inspected development slate. There
are only two usable weeks, allowing a zero-fit baseline smoke campaign with
one validation week and one final holdout, not a fitted Bayesian experiment.

Campaign 001 was frozen and attempted, but remains incomplete: Open exposes
fractional-cent tied-allocation/remainder differences; three zero-pick Wyndham
golfer records lack rounds. The protocol records exact artifacts and diagnostics.
No ROI summary was emitted. Full suite: 670 passed; focused Ruff passed.

Completed on 2026-12-14: v2 research reconciliation floors tied shares to whole
cents and accounts for the remainder; explicit unpicked missing-round exceptions
cannot be selected in counterfactual lineups. Live fractional-share math is
unchanged. The `run-development` CLI records changed evaluator hashes while
preserving the original freeze and verifying its decision inputs/policies.
Both cases reconcile and the repaired development replay completes. Both fixed
baselines lose their full fees in each case; cash stays flat. This is a two-week
engineering result, not strategy validation. Full suite: 681 passed in 5.29s;
67 focused cases, Ruff and formatting checks passed. See the protocol for artifacts.

Next foundation implemented on 2026-12-14: `joint_model.py` and
`scripts/simulate_splash_joint.py` provide nested prior-predictive draws around
DataGolf anchors, coherent top-N-and-ties cuts and explicit course-to-par means.
The synthetic smoke and 16 tests exercise parameter/tournament separation,
full-field admission and timing. Experiment controls are `splash.research_joint`.
See [joint model contract](splash-joint-model.md). No calibration data were fitted.

Next slice completed: `research_selector.py` searches a bounded lineup pool by
net-target probability, recomputes joint payouts and requires a paid hedge to
beat attack plus cash on conditional recovery and tail loss within declared
cost limits. `select_splash_research.py` freezes the choices before independent
evaluation draws and reports failures without reselection. The synthetic smoke
and 20 focused contracts cover this path; see [payout selection](splash-payout-selection.md).
Controls are under `splash.research_selection`; live selection remains unchanged.
Archive inspection found full DataGolf row sets (Open 156, Wyndham 147) beyond
the priced pools, but complete field/scoring inputs still need provenance review.

All inspected slates are now configured development-only; a fresh campaign
freeze correctly fails on the existing archive for insufficient untouched weeks.
Next: broaden independently timestamped full-field coverage or start prospective
shadow capture, calibrate this contract, and broaden opponent/candidate sensitivity
before historical testing of frozen Bayesian attack/hedge challengers
with calibration and week-level uncertainty. Reconciled allocations are
not verified cash disbursements or a strategy profitability claim. Retrospective
policy freezes precede test evaluation; as-traded claims additionally require
actual pre-lock plans. Coordinate with SP-3 results collection and
SP-4 risk hardening. Production optimizer defaults, STAB-1 ordering, and
capital gates remain unchanged.

**Observed diagnostics and field stress completed (2026-12-14):** final capture
v3 retains explicit competing statuses while v1/v2 settlement replay remains
supported. `calibrate_splash.py` scores uniquely matched, classified DataGolf
make-cut forecasts with coverage gates and no fitted adjustment. Open: 143/156,
Brier 0.214009; Wyndham: 134/147, Brier 0.230052. WD/DQ and identity exclusions
remain explicit. See [cut diagnostics](splash-cut-calibration.md).
`opponent_stress.py` freezes six rank/weight scenarios before evaluation and
stresses the original policies on shared golf draws with fixed field slots;
there is no reselection or ownership data fitted. See
[opponent stress](splash-opponent-stress.md). Full branch: 752 tests passed,
focused Ruff/format/diff checks passed. New knobs are `research_calibration` and
`research_opponents` under `splash`. Next: reconcile complete pre-lock field and
course/cut inputs, improve identity coverage, and fit/test ownership and joint
score calibration using strictly earlier events and untouched evaluation weeks.

**Field provenance audit (2026-12-14):** Open 156 and Wyndham 147 field IDs match
full forecast/decomposition sets, but both remain blocked: legacy manifests do
not byte-bind full fields, and course/cut evidence has not been admitted.
Future enrichment receipts hash complete files; weekly manifests now include
field and enrichment receipt outputs. See [input readiness](splash-input-readiness.md)
for the audit command, immutable report and seeded-run contract. The documented
historical raw catalog returned HTTP 403 with the configured credential; no
prior-round/course data were admitted. Do not retrofit old pre-lock manifests.
Next: resolve source access, capture prospective fields, reconcile identities,
and implement/test source-backed prior course/cut inputs before positive readiness.

**Earlier-event calibration smoke (2026-12-14):** `earlier_calibration.py` and
`fit_splash_cut_calibration.py` fit a week-balanced, shrinkage log-odds offset
using only strictly earlier events, with explicit as-of versus retrospective
capture-vintage modes. Fit/receipt files are persisted before target outcomes
are opened. The Open-to-Wyndham retrospective fit worsens Brier from 0.230052
to 0.230138; no tuning or deployment followed. Actual as-of mode fails because
the training final snapshot was captured after the target decision. See
[earlier cut fit](splash-earlier-cut-fit.md) for commands, equations and sealed
artifacts. New knobs: `splash.research_cut_fit`; one training week is an engineering
smoke only. Full suite: 792 passed; new calibration module, CLI and tests pass
focused Ruff and format checks. Existing config formatting debt is preserved. Live strategy and coherent joint cut draws are unchanged.
Next: prospective evidence and more earlier weeks, then frozen joint/ownership
comparisons on untouched weeks; do not claim two inspected events validate a hedge.

**Historical acquisition adapter (2026-12-14):** the access retry returns 200 for
catalog/predictions but 403 for raw prior-event rounds; the provider documents
annual-plan raw archive access. `historical_rounds.py` and
`capture_splash_historical_rounds.py` now capture bounded explicit PGA requests,
validate event/date/course/par identities, hash complete accepted files, and
preserve sanitized blocked receipts. The explicitly free Masters sample passes
with 88 golfers / 284 rounds; paid Wyndham capture remains blocked. Descriptive
course means are not admitted joint-model intercepts. New config:
`splash.research_history`. Full suite: 822 passed; focused Ruff/new-file formatting
passed. See [historical round capture](splash-historical-round-capture.md) for
commands, artifacts and schema limitations. Next: permitted course-specific
history plus field-strength adjustment and independently sourced cut rules;
retain field, identity and untouched-week gates before strategy validation.

**Subscription sensitivity core (2026-12-15):** the frozen selector now admits
explicit, recorded joint-model stress without relaxing event/source/seed binding
or reselecting policies. `subscription_economics.py` projects jointly settled
portfolio returns with persistent parameter worlds, fully coupled within-week
contest copies and explicit data expense. Cash with data retains the full cost;
required ROI uses actual paid fees. See [subscription sensitivity](splash-subscription-sensitivity.md).
Math/context contracts pass; full local worktree and `make test`: 851 passed.
Next handoff: conditional archive adapter, frozen assumption grid and actual
DataGolf-derived economic sensitivity run. All historical/live gates remain intact.

**Conditional archive adapter (2026-12-15):** `conditional_archive.py` now converts
current admitted DataGolf sources into explicitly assumed full-tournament and
restricted Splash-pool inputs, with typed scoring/candidate bounds and no final
outcome reads. Eight focused contracts verify IDs, source bytes, numeric units,
restricted coverage and deterministic candidate construction. See
[conditional adapter](splash-conditional-archive.md). Next handoff: the frozen
scenario runner and subscription recovery report; no historical/live gate opens.

**Conditional subscription study complete (2026-12-15):**
`analyze_splash_subscription.py` now freezes two objectives ($10 cash target and
$270 subscription target), candidates, model/opponent grids and source/code
receipts before independent evaluation. Both studies completed all 30 scenarios;
no paid hedge qualified. The subscription-target two-entry portfolio at $2,000
modeled annual fees projects -$63 after data cost (38% year-end recovery) in
the ordinary ranked field, +$225 (46%) with noisy rank weights, and -$839 (18%)
with half SG mean signal. Ordinary annual-mean MC SE is about $203 before model
uncertainty. Profitable concentrated chalk produces 108 identical lineups versus
two observed among submitted Wyndham rosters (corrected from three empty
rosters); it does not establish a purchase case. The mapped
Tier 6 pool covers only 72.8% of observed ownership. See
[subscription study](splash-subscription-sensitivity.md) for immutable artifacts,
audit, controls, chronology and caveats. Required `make test`: 854 passed;
focused lint/format/diff checks pass. New knobs: `splash.research_economics`.
Next: reconcile omitted identities and fit/test ownership using the existing
inspected Open/Wyndham captures; no need to wait for prospective data for that
engineering step. Archive access and untouched evaluation remain later gates.
No production policy, capital allocation or subscription/account setting changed.

**Ownership identity/accounting reconstruction (2026-12-15):** separate research
artifacts now reconcile Open 156 and Wyndham 144 golfers, covering 100% of
observed picks in all tiers. Missing world ranks no longer block unique research
identities; explicit guarded alias declarations remain separate from production
overrides. Two unpicked Wyndham players without forecast rows remain unresolved.
The duplication diagnostic is corrected: Open 1,106 submitted / 6 empty / max 4
identical rosters; Wyndham 331 submitted / 3 empty / max 2. Earlier six/three
maxima counted empty entries. Original admissions and all frozen simulations
remain intact. See [ownership accounting](splash-ownership.md). Next handoff:
earlier-event fit and frozen Wyndham development evaluation; no live gate opens.

**Earlier-event ownership development check (2026-12-15):** `ownership_forecast.py`
and `fit_splash_ownership.py` freeze a week-balanced generalized posterior over
SG/Splash rank families and concentration before target labels are opened.
Open→Wyndham log loss is 2.413050 versus 2.426117 for fixed SG rank-1; multiclass
Brier is 0.877605 versus 0.883935. The gain is small. A 100-field duplicate
check gives p10/p90 1–2 versus two observed submitted duplicates, but a further
post-hoc pair-count check gives 0–1 versus four observed pairs; joint entrant
styles remain unmodeled. This is one
training week with late final-data/identity vintages on inspected events, not
an untouched or as-of result. `ownership-fit-002` reproduces initial-run scores
without retuning and verifies all artifact/source hashes. See
[ownership research](splash-ownership.md). Required `make test`: 881 passed.
Next: a separately frozen payout study with the reconstructed pool and fitted
ownership, then more independent weeks/joint-style checks; preserve all earlier
study artifacts. No strategy, subscription or capital change is authorized by
these diagnostic scores.

**Opening-season preparation (2026-12-31):** the payout runner now accepts a
frozen ownership fit and its reconstructed research pool. A fresh $270-target
experiment uses four opponent fields across the five existing golf stresses;
the declared selector chooses cash for attack/joint/hedge policies. The forced
single-entry mean-score control has baseline fitted-field modeled net -$1.64
on a $5 fee; this is conditional simulation, not realized performance or an
exhaustive search. The 25% shared-rank style stress preserves tier marginals
but produces median 159 duplicate pairs versus four observed; retain as a
stress and do not promote it as calibrated dependence. Old studies are intact.

`prepare_splash_season.py` adds an immutable four-week paper protocol, complete
capture-byte/membership audit, pre-lock proposal packet and JSON/Markdown weekly
scorecards/summary. `fit_splash_ownership.py --fit-only` no longer needs target
outcomes. Late training captures, changed sources/code, late packets and
incomplete identities block prospective registration. The offline rehearsal
passes and legacy Wyndham correctly blocks on missing field-byte binding.
Full `make test`: 903 passed; focused Ruff passes. Knobs:
`splash.research_trial` and `splash.research_economics.ownership_study`.
See [season preparation](splash-season-preparation.md) for immutable artifact
locations, commands, results and limits. No subscription or capital change.

Next: capture/register the first supported future week before lock; record every
skipped week and reason. Use the frozen paper protocol, preserve no-entry choices,
and collect more independent weeks for joint ownership/style estimation. Do not
tune the shared-style share to the inspected Wyndham target. Course/cut evidence,
archive access and untouched strategy validation remain open research gates.

**Search rejection diagnosis and broader development bank (2026-12-31):**
`diagnose_splash_search.py` preserves the frozen opening trial and existing
selector/settings files. The original Wyndham bank actually has five unique
candidates (six was its cap), 16 portfolios, and all 15 paid choices fail the
selection EV floor. A separately frozen ownership-aware bank has 12 candidates,
79 portfolios and independent selection/evaluation draws. Its selected $5 attack
has baseline modeled net +$1.11 (outer-cluster MC SE $0.49), but loses its full
fee in 90.33% of draws. The $10 joint attack has baseline net +$0.26 and becomes
negative in some declared stresses; it is not a downside hedge. All 132
directional pair checks fail paid-hedge qualification and cover the full tail
mass with all-fee losses. These are conditional development simulations, not
demonstrated historical or prospective profitability.

`exact_search.py` adds a NumPy evaluator with full-artifact compatibility against
the frozen reference, including integer tied allocations and leftover cents.
New diagnostic artifacts carry source/runtime hashes; bounds reuse existing
research settings. NumPy is a declared dependency. Full `make test`: 924 passed;
focused Ruff/format/diff checks pass. See [search study](splash-search-diagnostics.md)
for the six-case results, replay, source/seed controls and limitations.

Next: independently capture event weeks and register this challenger under a
separate prospective protocol before lock; keep the original four-week trial
unchanged. No live deployment or capital gate opens. Paid protection is still
unproven; retain cash as the comparison rather than relabeling a second attack.

## 4. Handoff contract for future agents

Every meaningful handoff should include:

1. The exact files touched and any config keys added.
2. The fixture or command that proves the work (`pytest ...`, replay test, or smoke script).
3. The output artifact or table shape the next workstream can rely on.
4. The open risks that remain intentionally deferred.

## 5. Things to defer on purpose

- Do not build a custom golf model.
- Do not add live execution or book APIs yet.
- Do not make covariance-QP the default before the baseline paper-trading loop is stable.
- Do not optimize thresholds on realized ROI from a small sample.
