#!/usr/bin/env bash
#
# Weekly operator runbook — betting picks + Splash DFS, one tournament week.
#
# Run from anywhere; the script cds to golf-trading/ itself. Every subcommand is
# explicit: nothing writes to the paper DB or spends simulation time without you
# naming it. The dry/persist split mirrors
# docs/paper-trading-phase3-proof-runbook.md; the Splash path is SP-2's runner
# (docs/splash-bulletproof-plan.md).

set -euo pipefail

# ---- Week config ------------------------------------------------------------
# Default is the week you're about to play. Override per-invocation without
# editing the file, which matters when a previous event is still settling:
#   WEEK_SLUG=2026-07-rocket scripts/run-week.sh picks-dry
WEEK_SLUG="${WEEK_SLUG:-2026-08-tourchamp}"   # TOUR Championship, East Lake Golf Club, Aug 27-30 2026

# Sizing notional for every ticket. Lives here, not in your shell history,
# because the Phase 3 gate reads the sizing record across the whole 60-bet
# sample: change this mid-sample and you can no longer tell a sizing decision
# from a bankroll change. The 2026-08 Rocket Classic bets were sized at 25000
# (a $10,000 active-core sleeve at active_core_fraction 0.40).
TOTAL_BANKROLL="${TOTAL_BANKROLL:-25000}"
# ----------------------------------------------------------------------------

cd "$(dirname "${BASH_SOURCE[0]}")/.."

# No eval anywhere in this script: the repo path contains spaces
# ("Documents - Chris's MacBook Air"), so every command is invoked through an
# array and every path stays a single argv element.
PY=(env PYTHONPATH=. .venv/bin/python)

# Canonical paper DB. Deliberately NOT /private/tmp (the old runbook path):
# the Phase 3 gate needs 60 settled bets across 4+ tournaments accumulated in
# ONE database, and a tmp path gets wiped on reboot along with the evidence.
#
# This path is not arbitrary — it is the location hardcoded in
# scripts/export_control_plane_status.py. That script has no CLI override and
# returns empty positions when the file is missing, so any other path here makes
# the control plane render a confident, wrong "$0 at risk".
PAPER_DB="${PAPER_DB:-sqlite:///$(pwd)/data/db/phase3-paper.db}"

WEEK_DIR="artifacts/splash-week/${WEEK_SLUG}"
PICKS_DIR="artifacts/${WEEK_SLUG}"
TODAY="$(date -u +%Y-%m-%d)"

# All six markets. tournament_matchups is the only two-sided one (so the only
# one that gets vig removal); the other five are forecast-backed one-sided
# markets and require edge.fdr_enabled: false in config/settings.yaml, which is
# its current value. Flip FDR on and those five hard-exit by design.
MARKETS=(tournament_matchups top_5 top_10 top_20 make_cut outright_win)
BOOKS=(draftkings fanduel)

banner() { printf '\n\033[1m=== %s ===\033[0m\n' "$1"; }

require_venv() {
  if [[ ! -x .venv/bin/python ]]; then
    echo "ERROR: .venv/bin/python not found. Run 'make install' first." >&2
    exit 1
  fi
}

usage() {
  cat <<'EOF'
scripts/run-week.sh <subcommand>

  picks-dry             Fetch + price all 6 markets. No DB writes.
  picks-persist         Same, persisting candidates to $PAPER_DB.
  splash-discover       List this week's public Splash contests.
  splash-run <uuid>     capture -> enrich -> anchors -> preflight
                        -> portfolios -> sensitivity -> lineup card.
  tickets               List open candidates, show the sizing command.
  ticket-ids <id>...    Ticket exactly these candidate IDs at $TOTAL_BANKROLL.
                        Use this rather than ticket-candidates whenever stale
                        candidates from a finished event are still unticketed:
                        ticket-candidates sweeps the entire open pool.
  console               Operator console on 127.0.0.1:8765.

Order for a normal week:
  picks-dry -> review artifacts -> picks-persist -> tickets -> console
  splash-discover -> splash-run <uuid>
EOF
}

run_picks() {
  local mode="$1" # dry | persist
  require_venv
  mkdir -p "$PICKS_DIR"
  [[ "$mode" == "persist" ]] && mkdir -p data/db

  local market out
  for market in "${MARKETS[@]}"; do
    banner "picks[${mode}]: ${market}"
    out="${PICKS_DIR}/daily-analysis-${market}-${TODAY}"
    if [[ "$mode" == "dry" ]]; then
      "${PY[@]}" scripts/run_pipeline.py \
        --tour pga \
        --books "${BOOKS[@]}" \
        --market "$market" \
        --dry-run \
        --analysis-output "${out}-dry-run.json"
    else
      "${PY[@]}" scripts/run_pipeline.py \
        --database-url "$PAPER_DB" \
        --tour pga \
        --books "${BOOKS[@]}" \
        --market "$market" \
        --analysis-output "${out}.json"
    fi
  done

  banner "picks[${mode}]: done"
  echo "Artifacts: ${PICKS_DIR}/"
  echo
  echo "Before trusting any of these, confirm event_name is the Rocket Classic:"
  echo "  grep -h '\"event_name\"' ${PICKS_DIR}/*.json | sort -u"
  echo "DataGolf's live endpoints return whichever event is currently open, so a"
  echo "schedule quirk can silently price the wrong tournament."
  if [[ "$mode" == "dry" ]]; then
    echo
    echo "Next: review qualified_edges, then  scripts/run-week.sh picks-persist"
  else
    echo
    echo "Next: scripts/run-week.sh tickets"
  fi
}

case "${1:-}" in

  picks-dry)     run_picks dry ;;
  picks-persist) run_picks persist ;;

  splash-discover)
    require_venv
    if [[ -z "${SPLASH_LOBBY_URL:-}" ]]; then
      cat >&2 <<'EOF'
ERROR: SPLASH_LOBBY_URL is not set.

Open the Splash golf lobby in a browser, copy the /contest-lobby URL carrying
the league= UUID, then:

  export SPLASH_LOBBY_URL='https://splashsports.com/...contest-lobby?league=<uuid>'
  scripts/run-week.sh splash-discover
EOF
      exit 1
    fi
    mkdir -p "$WEEK_DIR"
    banner "splash: discovering contests"
    "${PY[@]}" scripts/discover_splash_contests.py \
      --lobby-url "$SPLASH_LOBBY_URL" \
      --output "${WEEK_DIR}/contest-discovery.json"
    echo
    echo "Pick the contest you're entering, then:"
    echo "  scripts/run-week.sh splash-run <contest-uuid>"
    ;;

  splash-run)
    require_venv
    CONTEST="${2:-}"
    if [[ -z "$CONTEST" ]]; then
      echo "ERROR: usage: scripts/run-week.sh splash-run <contest-uuid>" >&2
      exit 1
    fi
    mkdir -p "$WEEK_DIR"
    banner "splash: full week pipeline -> ${WEEK_DIR}"
    # Bankroll, simulations, seed, tiers and the preflight thresholds all come
    # from the splash: block in config/settings.yaml. Passing no CLI overrides
    # keeps week-manifest.json's overrides map empty, which is what you want for
    # a clean replayable provenance record.
    #
    # Preflight is a hard gate. If it blocks, the pipeline stops and the report
    # names both the deficient fixture and the script that repairs it. Fix, then
    # re-run the same command: completed stages are cached by inputs_hash and skip.
    rc=0
    "${PY[@]}" scripts/run_splash_week.py \
      --contest "$CONTEST" \
      --week-dir "$WEEK_DIR" || rc=$?

    if [[ $rc -ne 0 ]]; then
      banner "splash: BLOCKED"
      echo "Blocking failures and their remediation:"
      echo "  jq '.checks[] | select(.severity==\"BLOCK\")' ${WEEK_DIR}/preflight-report.json"
      echo
      echo "After repairing the upstream fixture, re-run the same command, or"
      echo "force a stage:  --force-from anchors"
      exit $rc
    fi

    banner "splash: lineup card"
    cat "${WEEK_DIR}/lineup-card.txt"
    echo
    echo "A no-play card is a valid weekly output. Don't hand-edit lineups to"
    echo "force an entry — that breaks the provenance chain the manifest records."
    ;;

  tickets)
    require_venv
    banner "open candidates"
    "${PY[@]}" scripts/paper_trade.py list-candidates \
      --database-url "$PAPER_DB" --open-only
    cat <<EOF

Ticket specific candidates (safe when stale rows from a finished event remain):
  scripts/run-week.sh ticket-ids <id> <id> ...

Or sweep the ENTIRE open pool at \$${TOTAL_BANKROLL} -- only when you have
checked every row above belongs to the current event:
  env PYTHONPATH=. .venv/bin/python scripts/paper_trade.py ticket-candidates \\
    --database-url '${PAPER_DB}' --total-bankroll ${TOTAL_BANKROLL}

Then: scripts/run-week.sh console   (place / settle / record CLV)
EOF
    ;;

  ticket-ids)
    require_venv
    shift
    if [[ $# -eq 0 ]]; then
      echo "ERROR: usage: scripts/run-week.sh ticket-ids <candidate-id>..." >&2
      echo "Find IDs with: scripts/run-week.sh tickets" >&2
      exit 1
    fi
    for id in "$@"; do
      if [[ ! "$id" =~ ^[0-9]+$ ]]; then
        echo "ERROR: candidate id must be numeric, got: $id" >&2
        exit 1
      fi
    done
    for id in "$@"; do
      banner "ticket candidate ${id} @ \$${TOTAL_BANKROLL}"
      "${PY[@]}" scripts/paper_trade.py ticket-candidate "$id" \
        --database-url "$PAPER_DB" --total-bankroll "$TOTAL_BANKROLL"
    done
    echo
    echo "Review then place:  scripts/run-week.sh console"
    ;;

  console)
    require_venv
    banner "operator console -> http://127.0.0.1:8765"
    "${PY[@]}" scripts/operator_console.py \
      --database-url "$PAPER_DB" --host 127.0.0.1 --port 8765
    ;;

  ""|-h|--help|help) usage ;;
  *)
    echo "ERROR: unknown subcommand: $1" >&2
    echo >&2
    usage >&2
    exit 1
    ;;
esac
