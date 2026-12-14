"""Generate entry-ready lineups for planned Splash priority/play-small contests."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.run_splash_week import (  # noqa: E402
    STAGE_NAMES,
    config_from_settings,
    render_week_summary,
    run_splash_week,
)
from src.storage.hashing import stable_hash  # noqa: E402

RECOMMENDED_LINEUPS_VERSION = "splash-recommended-lineups-v1"
DEFAULT_ACTIONS = ("priority-play", "play-small")


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        artifact = generate_recommended_lineups(
            workflow_json=args.workflow_json,
            artifact_dir=args.artifact_dir,
            actions=tuple(args.actions),
            bankroll_dollars=args.bankroll_dollars,
            portfolio_name=args.portfolio_name,
            simulations=args.simulations,
            sensitivity_simulations=args.sensitivity_simulations,
            max_candidates=args.max_candidates,
            sensitivity_seeds=(
                tuple(args.sensitivity_seeds) if args.sensitivity_seeds is not None else None
            ),
            sensitivity_candidate_caps=(
                tuple(args.sensitivity_candidate_caps)
                if args.sensitivity_candidate_caps is not None
                else None
            ),
            sensitivity_ownership_concentrations=(
                tuple(args.sensitivity_ownership_concentrations)
                if args.sensitivity_ownership_concentrations is not None
                else None
            ),
            start_stage=args.start_stage,
            force_from=args.force_from,
            output=args.output,
            text_output=args.text_output,
        )
    except ValueError as exc:
        parser.error(str(exc))

    print(render_recommended_lineups_summary(artifact), file=sys.stderr)
    print(json.dumps(artifact, indent=2, sort_keys=True))
    return 1 if artifact["blocked_contest_count"] else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run lineup generation for planned Splash priority/play-small contests "
            "and write an entry-ready lineup sheet."
        )
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--workflow-json", type=Path)
    source.add_argument("--artifact-dir", type=Path)
    parser.add_argument("--actions", nargs="+", default=list(DEFAULT_ACTIONS))
    parser.add_argument("--bankroll-dollars", type=float)
    parser.add_argument("--portfolio-name")
    parser.add_argument("--simulations", type=int)
    parser.add_argument("--sensitivity-simulations", type=int)
    parser.add_argument("--max-candidates", type=int)
    parser.add_argument("--sensitivity-seeds", nargs="+", type=int)
    parser.add_argument("--sensitivity-candidate-caps", nargs="+", type=int)
    parser.add_argument("--sensitivity-ownership-concentrations", nargs="+", type=float)
    parser.add_argument(
        "--start-stage",
        choices=STAGE_NAMES,
        help="Seed earlier run_splash_week.py stages from artifacts already on disk.",
    )
    parser.add_argument(
        "--force-from",
        choices=STAGE_NAMES,
        help="Pass through to run_splash_week.py for every selected contest.",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--text-output", type=Path)
    return parser


def generate_recommended_lineups(
    *,
    workflow_json: Path | None,
    artifact_dir: Path | None,
    actions: tuple[str, ...] = DEFAULT_ACTIONS,
    bankroll_dollars: float | None = None,
    portfolio_name: str | None = None,
    simulations: int | None = None,
    sensitivity_simulations: int | None = None,
    max_candidates: int | None = None,
    sensitivity_seeds: tuple[int, ...] | None = None,
    sensitivity_candidate_caps: tuple[int, ...] | None = None,
    sensitivity_ownership_concentrations: tuple[float, ...] | None = None,
    start_stage: str | None = None,
    force_from: str | None = None,
    output: Path | None = None,
    text_output: Path | None = None,
) -> dict[str, Any]:
    """Run weekly lineup generation for selected planned contests."""
    if not actions:
        raise ValueError("actions must be non-empty")
    workflow_path = _resolve_workflow_path(workflow_json, artifact_dir)
    workflow = _load_json(workflow_path)
    root_dir = Path(workflow["artifacts"]["artifact_dir"])
    root_dir = root_dir if root_dir.is_absolute() else PROJECT_ROOT / root_dir
    evaluation = _load_json(_artifact_path(workflow["artifacts"]["evaluation_json"]))
    config_overrides: dict[str, Any] = {}
    if bankroll_dollars is not None:
        config_overrides["bankroll_dollars"] = bankroll_dollars
    else:
        config_bankroll = (evaluation.get("config") or {}).get("bankroll_dollars")
        if config_bankroll is not None:
            config_overrides["bankroll_dollars"] = float(config_bankroll)
    if portfolio_name is not None:
        config_overrides["portfolio_name"] = portfolio_name
    if simulations is not None:
        config_overrides["simulations"] = simulations
    if sensitivity_simulations is not None:
        config_overrides["sensitivity_simulations"] = sensitivity_simulations
    if max_candidates is not None:
        config_overrides["max_candidates"] = max_candidates
    if sensitivity_seeds is not None:
        config_overrides["sensitivity_seeds"] = sensitivity_seeds
    if sensitivity_candidate_caps is not None:
        config_overrides["sensitivity_candidate_caps"] = sensitivity_candidate_caps
    if sensitivity_ownership_concentrations is not None:
        config_overrides["sensitivity_ownership_concentrations"] = (
            sensitivity_ownership_concentrations
        )
    config = config_from_settings(config_overrides)

    planned = [
        row
        for row in workflow["capital_plan"]["planned_contests"]
        if row.get("action") in set(actions)
    ]
    contest_results = []
    for row in planned:
        contest_id = str(row["contest_id"])
        contest_dir = root_dir / "contests" / contest_id
        try:
            week_manifest = run_splash_week(
                contest_ref=contest_id,
                week_dir=contest_dir,
                config=config,
                start_stage=start_stage,
                force_from=force_from,
                overrides=config_overrides,
            )
        except Exception as exc:
            contest_results.append(_blocked_contest_result(row, contest_dir, exc))
            continue
        contest_results.append(
            _contest_result(row, contest_dir=contest_dir, week_manifest=week_manifest)
        )

    artifact = {
        "artifact_type": "splash_recommended_lineups",
        "version": RECOMMENDED_LINEUPS_VERSION,
        "source": {
            "workflow_json": str(workflow_path),
            "workflow_artifact_hash": workflow.get("artifact_hash"),
            "evaluation_json": workflow["artifacts"]["evaluation_json"],
            "evaluation_artifact_hash": workflow["artifacts"].get("evaluation_artifact_hash"),
        },
        "config": {
            "actions": list(actions),
            "bankroll_dollars": config.bankroll_dollars,
            "portfolio_name": config.portfolio_name,
            "simulations": config.simulations,
            "sensitivity_simulations": config.sensitivity_simulations,
            "max_candidates": config.max_candidates,
            "sensitivity_seeds": list(config.sensitivity_seeds),
            "sensitivity_candidate_caps": list(config.sensitivity_candidate_caps),
            "sensitivity_ownership_concentrations": list(
                config.sensitivity_ownership_concentrations
            ),
            "start_stage": start_stage,
            "force_from": force_from,
        },
        "contest_count": len(contest_results),
        "blocked_contest_count": sum(1 for row in contest_results if row["status"] == "blocked"),
        "entry_count": sum(len(row["lineups_to_enter"]) for row in contest_results),
        "contests": contest_results,
    }
    artifact = {**artifact, "artifact_hash": stable_hash(artifact)}

    output_path = output or (root_dir / "recommended-lineups.json")
    text_output_path = text_output or (root_dir / "recommended-lineups.txt")
    _write_json(output_path, artifact)
    text_output_path.parent.mkdir(parents=True, exist_ok=True)
    text_output_path.write_text(render_recommended_lineups_text(artifact))
    return {
        **artifact,
        "outputs": {
            "recommended_lineups_json": str(output_path),
            "recommended_lineups_text": str(text_output_path),
        },
    }


def render_recommended_lineups_summary(artifact: dict[str, Any]) -> str:
    return (
        f"Recommended Splash lineups: {artifact['entry_count']} entries across "
        f"{artifact['contest_count']} contests "
        f"({artifact['blocked_contest_count']} blocked)."
    )


def render_recommended_lineups_text(artifact: dict[str, Any]) -> str:
    lines = [
        "Splash Recommended Lineups",
        f"Portfolio: {artifact['config']['portfolio_name']}",
        f"Entries: {artifact['entry_count']}",
        "",
    ]
    for contest in artifact["contests"]:
        lines.extend(
            [
                contest["contest_name"],
                f"Contest ID: {contest['contest_id']}",
                f"Action: {contest['action']} | Planned entries: {contest['planned_entries']} | Status: {contest['status']}",
            ]
        )
        if contest["status"] == "blocked":
            lines.append(f"Blocked: {contest['blocked_detail']}")
        for lineup in contest["lineups_to_enter"]:
            lines.append(
                f"{lineup['entry_number']}. {lineup['lineup_id']}: "
                + " / ".join(lineup["players"])
            )
        lines.extend(["", f"Lineup card: {contest['lineup_card_text']}", ""])
    lines.extend(
        [
            "Provenance",
            f"Workflow: {artifact['source']['workflow_json']}",
            f"Workflow hash: {artifact['source']['workflow_artifact_hash']}",
            f"Artifact hash: {artifact['artifact_hash']}",
            "",
        ]
    )
    return "\n".join(lines)


def _contest_result(
    row: dict[str, Any],
    *,
    contest_dir: Path,
    week_manifest: dict[str, Any],
) -> dict[str, Any]:
    card_json = contest_dir / "lineup-card.json"
    card_text = contest_dir / "lineup-card.txt"
    planned_entries = int(row["recommended_entries"])
    status = week_manifest["status"]
    blocked_detail = ""
    lineups_to_enter: list[dict[str, Any]] = []
    if status == "completed":
        card = _load_json(card_json)
        lineups_to_enter = [
            {
                "entry_number": lineup["entry_number"],
                "lineup_id": lineup["lineup_id"],
                "players": lineup["players"],
                "player_ids": lineup.get("player_ids", []),
                "expected_profit_cents": lineup.get("expected_profit_cents"),
                "marginal_ev_cents": lineup.get("marginal_ev_cents"),
                "source_lineup_card_hash": card.get("artifact_hash"),
            }
            for lineup in card.get("lineups", [])[:planned_entries]
        ]
    else:
        blocked_stage = week_manifest.get("blocked_stage")
        blocked_detail = f"{blocked_stage}: " + render_week_summary(week_manifest)

    return {
        "contest_id": row["contest_id"],
        "contest_name": row["name"],
        "action": row["action"],
        "planned_entries": planned_entries,
        "planned_spend_dollars": row["recommended_spend_dollars"],
        "opportunity_score": row["opportunity_score"],
        "status": status,
        "blocked_detail": blocked_detail,
        "week_dir": str(contest_dir),
        "week_manifest_json": str(contest_dir / "week-manifest.json"),
        "lineup_card_json": str(card_json),
        "lineup_card_text": str(card_text),
        "lineups_to_enter": lineups_to_enter,
        "inputs_hash": stable_hash({"plan": row, "week_manifest": week_manifest}),
    }


def _blocked_contest_result(
    row: dict[str, Any],
    contest_dir: Path,
    exc: Exception,
) -> dict[str, Any]:
    return {
        "contest_id": row["contest_id"],
        "contest_name": row["name"],
        "action": row["action"],
        "planned_entries": int(row["recommended_entries"]),
        "planned_spend_dollars": row["recommended_spend_dollars"],
        "opportunity_score": row["opportunity_score"],
        "status": "blocked",
        "blocked_detail": f"{type(exc).__name__}: {exc}",
        "week_dir": str(contest_dir),
        "week_manifest_json": str(contest_dir / "week-manifest.json"),
        "lineup_card_json": str(contest_dir / "lineup-card.json"),
        "lineup_card_text": str(contest_dir / "lineup-card.txt"),
        "lineups_to_enter": [],
        "inputs_hash": stable_hash({"plan": row, "exception": repr(exc)}),
    }


def _resolve_workflow_path(workflow_json: Path | None, artifact_dir: Path | None) -> Path:
    path = workflow_json or (artifact_dir / "weekly-workflow.json" if artifact_dir else None)
    if path is None:
        raise ValueError("workflow_json or artifact_dir is required")
    path = path if path.is_absolute() else PROJECT_ROOT / path
    if not path.exists():
        raise ValueError(f"workflow JSON does not exist: {path}")
    return path


def _artifact_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text())
    if not isinstance(payload, dict):
        raise TypeError(f"Expected JSON object: {path}")
    return payload


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
