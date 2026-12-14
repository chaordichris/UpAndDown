# UpAndDown Workspace Instructions

## Repository Boundaries

- There is no root build tool. `golf-trading/` is the Python strategy system; `control-plane/` is a separate zero-dependency Node dashboard.
- Read `golf-trading/AGENTS.md` before changing Python product code. Read `control-plane/README.md` and `control-plane/CONTRACT.md` before changing the dashboard or status contract.
- For golf architecture and backlog decisions, `golf-trading/agent.md` and `golf-trading/docs/agent-execution-plan.md` are authoritative; use the root build plans for broader context.
- The canonical shared skill sources are under `skills/`; `.codex/skills/` contains mirrors for Codex-specific discovery.

## Commands

- Python setup: from `golf-trading/`, run `python3 -m pip install -e ".[dev]"`, copy `config/.env.example` to `.env`, then `make init-db`.
- Python verification: from `golf-trading/`, `make check` runs `ruff check src/ tests/` before pytest; use `make test`, `make lint`, or focused `PYTHONPATH=. .venv/bin/python -m pytest path/to/test.py -q` as needed.
- Operational Python scripts use `PYTHONPATH=. .venv/bin/python`, not bare `python3`; run them from `golf-trading/` unless a script explicitly says otherwise.
- The canonical tournament-week workflow is `golf-trading/scripts/run-week.sh`: review `picks-dry` artifacts before `picks-persist`, then ticket and manually operate through `tickets`/`console`. Do not sweep stale candidates without checking the event.
- Control-plane verification is `cd control-plane && npm test`; `npm start` serves only on `127.0.0.1:4600` and requires Node 18+ but no `npm install`.

## Standing GitHub Authorization

- The repository owner authorizes agents to create task branches, make scoped commits, push those branches, create/update pull requests, review diffs and checks, and merge ready PRs for work within the user's agreed scope. This includes the Splash research/backtesting work. No additional per-PR permission question is required.
- Use the GitHub PR workflow to keep completed work in the remote repository. Keep commits focused by behavior, run the relevant checks, review the complete diff, address blocking findings, and check the current PR head before merging.
- Prefer squash merges for feature PRs. Honor repository protections and required checks; never bypass them or force-push `main`. Do not merge known failing changes. Identify self-review as self-review, not independent approval.
- This authorization does not change GitHub account permissions, sandbox/tool approval policy, or authorize publishing secrets, changing repository security settings, or unrelated work. If a tool blocks an authorized action, report the concrete blocker and continue unaffected work.

## Control-Plane Boundary

- The dashboard reads only atomic JSON status files under `golf-trading/artifacts/control-plane/`; it does not import strategy code or access the strategy database. Preserve `CONTRACT.md` and its `inputs_hash`/staleness semantics.
- `control-plane/config/control-plane.json` is a fixed-argv, `shell:false` action whitelist with no user-supplied arguments. Treat additions or parameterization as a security-boundary change; parameterized weekly runs belong to the CLI.

## Golf Constraints

- Keep DataGolf as the pricing/model anchor, preserve manual bet placement, and prefer provenance, replayability, and auditability over convenience automation. Detailed conventions and phase rules are in the nested golf instructions.
- Keep secrets in `golf-trading/.env`; raw data, databases, reports, and Python build/test artifacts are ignored by `.gitignore`.
- When a golf phase or workstream boundary changes, update the relevant project docs in the same change.
