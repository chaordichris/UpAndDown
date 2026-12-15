# UpAndDown

A systematic golf betting framework for PGA Tour pre-tournament markets.

Research admission uses probability contract v2: DataGolf `percent`-format
payloads already contain [0,1] probabilities. Do not reuse v1 campaign inputs;
see the [unit correction](docs/splash-probability-units.md).

**Status:** Phase 2 baseline complete; Phase 3 evidence collection underway
**Philosophy:** Survival first. DataGolf as pricing anchor. Manual execution with auditable provenance.

## Quick start

```bash
# 1. Use Python 3.11+ and install
python3 -m pip install -e ".[dev]"

# 2. Configure secrets
cp config/.env.example .env
# Edit .env: add your DATAGOLF_API_KEY

# 3. Initialize the database
make init-db

# 4. Run tests
make test
```

If pytest appears to stall during imports in a macOS Documents checkout, check
for offloaded virtual-environment files before changing tests. See
[pytest troubleshooting](docs/pytest-troubleshooting.md) for the diagnosis and
local-file recovery commands.

Splash strategy research has a separate
[backtest protocol](docs/splash-backtest-protocol.md), including a local archive
audit and reproducible joint-payout scenario replay. The current harness
distinguishes synthetic/assumed-field experiments from historical evidence;
public final-result capture now reconciles a 55-entry contest, with an explicit
exception for one unsubmitted entry. Decision admission and frozen chronological
baseline campaigns now bind pre-lock inputs, policy code, splits and capture
settings before outcome retrieval. A separately labeled development replay now
reconciles Open and Wyndham using explicit cent-rounding and missing-round
contracts. Both fixed baselines lost their fees; two inspected weeks provide
no strategy validation. Broader untouched coverage and Bayesian attack/hedge
challengers are the next research stage.

The first [joint-outcome research prototype](docs/splash-joint-model.md) now
separates parameter worlds from tournament randomness and applies a coherent
field-wide cut. It is an offline prior-predictive contract; calibration and
historical validation remain ahead. The [payout-aware research workflow](docs/splash-payout-selection.md)
now freezes attack/hedge/cash policies before independent model evaluation.

Research now includes [observed cut-calibration diagnostics](docs/splash-cut-calibration.md)
and [frozen opponent-field stress](docs/splash-opponent-stress.md). Calibration
is descriptive development evidence; the joint model remains uncalibrated.

## Project structure

```
golf-trading/
├── AGENTS.md         # Codex-local repo instructions
├── CLAUDE.md         # Claude-local repo instructions
├── agent.md          # Shared project charter
├── config/           # settings.yaml, books.yaml, .env.example
├── docs/
│   ├── adr/          # Architecture decision records
│   ├── agent-execution-plan.md
│   └── backtest-artifact-runbook.md
├── src/
│   ├── config.py     # Config loading
│   ├── storage/      # Database models and connection
│   ├── ingestion/    # DataGolf + sportsbook data fetching
│   ├── normalization/ # Odds conversion, vig removal
│   ├── pricing/      # Fair odds engine
│   ├── risk/         # Bankroll, sizing, exposure
│   ├── execution/    # Paper-trade tickets, placement, settlement
│   ├── backtest/     # Leakage-checked replay and summaries
│   └── monitoring/   # CLV, attribution, reports
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
└── scripts/          # Weekly workflow, paper trading, replay, review, and reporting CLIs
```

## Weekly operation

`scripts/run-week.sh` is the canonical tournament-week entry point. The normal
sequence is:

```bash
scripts/run-week.sh picks-dry      # Fetch and price all supported markets
# Review the generated artifacts before writing candidates
scripts/run-week.sh picks-persist
scripts/run-week.sh tickets
scripts/run-week.sh console        # Manual placement, settlement, CLV, attribution
```

Splash contest discovery and lineup generation are exposed through the same
script. Parameterized weekly runs stay in the CLI; the control plane is a
read-only artifact dashboard with a small fixed-argument action whitelist.

## Build phases

| Phase | Status | Description |
|-------|--------|-------------|
| 0 | ✅ Complete | Foundation: repo, config, storage, tests |
| 1 | ✅ Complete | Ingestion + normalization |
| 2 | ✅ Complete | Pricing + baseline risk engine |
| 3 | In progress | Real operator-entered paper-trading evidence and phase-gate review |
| 4 | Guardrails built; gated | Minimum-stake shadow-live workflow; not a Phase 3 substitute |
| 5 | ⏳ | Capital deployment |
| 6 | ⏳ | Iteration + expansion |

## Documentation

- [Build plan](../upanddown-build-plan.md) — Full architecture and roadmap
- [Build plan addendum](../upanddown-build-plan-v0.2-addendum.md) — Quant-risk review and v0.2 upgrades
- [agent.md](agent.md) — Shared project charter
- [AGENTS.md](AGENTS.md) — Codex-local repo instructions
- [Agent execution plan](docs/agent-execution-plan.md) — Current workstream backlog and handoff rules
- [Backtest artifact runbook](docs/backtest-artifact-runbook.md) — Manual WS-7 replay, review, and phase-gate artifact chain
- [Phase 3 proof runbook](docs/paper-trading-phase3-proof-runbook.md) — Operator workflow and evidence requirements
- [Shadow-live runbook](docs/shadow-live-runbook.md) — Minimum-stake workflow and guardrails
- [Earlier-event Splash calibration](docs/splash-earlier-cut-fit.md) — Frozen research fits and data-vintage guards
- [Ownership research](docs/splash-ownership.md) — Reconciled identities, submitted-roster accounting and earlier-event forecasts
- [Subscription sensitivity](docs/splash-subscription-sensitivity.md) — Frozen DataGolf portfolios, model stress and cost recovery
- [Historical round capture](docs/splash-historical-round-capture.md) — Bounded DataGolf capture and explicit access failures
- [Splash input readiness](docs/splash-input-readiness.md) — Field hashes and blocked course/cut evidence
- [Splash bulletproof plan](docs/splash-bulletproof-plan.md) — DFS pod hardening sequence
- [ADRs](docs/adr/) — Architecture decisions
- [Shared skills](../skills/README.md) — Tool-agnostic skill source
