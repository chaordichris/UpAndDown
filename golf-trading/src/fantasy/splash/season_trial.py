"""Paper-only opening trial: capture checks, pre-lock packets and scorecards."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from src.fantasy.splash.backtest import aware_timestamp
from src.fantasy.splash.calibration import CutCalibrationConfig, audit_cut_calibration
from src.fantasy.splash.campaign import (
    SplashCampaignConfig,
    replay_observed_case,
    verify_source_files,
)
from src.fantasy.splash.decision_evidence import (
    admit_decision_directory,
    seal_artifact,
    verify_artifact,
)
from src.fantasy.splash.mapping import name_key
from src.fantasy.splash.ownership_fields import duplication_counts
from src.fantasy.splash.ownership_forecast import evaluate_ownership
from src.fantasy.splash.ownership_identity import observe_ownership, submitted_ownership
from src.fantasy.splash.research_selector import SELECTOR_VERSION


@dataclass(frozen=True)
class OpeningTrialConfig:
    diagnostic_weeks: int
    max_entries: int
    max_forecast_age_hours: float
    primary_policy: str
    target_profit_cents: int
    required_policies: tuple[str, ...]


def file_record(path: Path) -> dict[str, str]:
    return {"path": str(path.resolve()), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def freeze_protocol(
    config: OpeningTrialConfig, *, frozen_at: str, code_paths: tuple[Path, ...]
) -> dict[str, Any]:
    aware_timestamp(frozen_at)
    if (
        type(config.diagnostic_weeks) is not int
        or config.diagnostic_weeks <= 0
        or type(config.max_entries) is not int
        or config.max_entries <= 0
        or not 0 < config.max_forecast_age_hours < float("inf")
        or type(config.target_profit_cents) is not int
        or config.target_profit_cents <= 0
        or len(set(config.required_policies)) != len(config.required_policies)
        or config.primary_policy not in config.required_policies
        or "cash" not in config.required_policies
        or not code_paths
    ):
        raise ValueError("invalid opening trial protocol")
    return seal_artifact(
        {
            "artifact_type": "splash_opening_trial_protocol",
            "config": asdict(config),
            "frozen_at": frozen_at,
            "code": [file_record(p) for p in code_paths],
            "mode": "paper_only",
            "eligibility": "first supported future tournament weeks; record every skipped week and reason",
            "review_rule": "review capture completeness, ownership/calibration and joint realism after the diagnostic weeks; no profitability or capital gate opens",
            "change_rule": "preserve every packet; any policy/model change starts a separately versioned trial; never replace losing proposals",
            "local_timestamps_are_not_external_attestation": True,
        }
    )


def audit_capture(directory: Path, *, max_forecast_age_hours: float) -> dict[str, Any]:
    decision = admit_decision_directory(directory, max_forecast_age_hours=max_forecast_age_hours)
    reasons = list(decision["reasons"])
    files = []
    try:
        manifest = json.loads((directory / "week-manifest.json").read_text())
        stages = {r["name"]: r for r in manifest["stages"]}
        for label, relative in {
            "field_updates": "datagolf-enrichment/field-updates.json",
            "enrichment_manifest": "datagolf-enrichment/manifest.json",
        }.items():
            path = directory / relative
            record = file_record(path)
            if stages["enrich"]["outputs"][label]["hash"] != record["sha256"]:
                raise ValueError(f"unbound {label}")
            files.append(record)
        enrichment = json.loads((directory / "datagolf-enrichment/manifest.json").read_text())
        for label, relative in {
            "field_updates": "field-updates.json",
            "pre_tournament": "pre-tournament.json",
            "player_decompositions": "player-decompositions.json",
        }.items():
            rows = [r for r in enrichment["captures"] if r["label"] == label]
            record = file_record(directory / "datagolf-enrichment" / relative)
            if (
                len(rows) != 1
                or rows[0]["file_sha256"] != record["sha256"]
                or rows[0]["response_status"] != 200
            ):
                raise ValueError(f"missing full response bytes for {label}")
            if (
                label != "field_updates"
                and file_record(directory / relative)["sha256"] != record["sha256"]
            ):
                raise ValueError(f"weekly copy differs from captured response for {label}")
            files.append(record)
        field_payload = json.loads(
            (directory / "datagolf-enrichment/field-updates.json").read_text()
        )
        if name_key(field_payload["event_name"]) != name_key(
            json.loads((directory / "pre-tournament.json").read_text())["event_name"]
        ):
            raise ValueError("field event differs from captured forecast")
        field = field_payload["field"]
        forecast = json.loads((directory / "datagolf-enrichment/pre-tournament.json").read_text())[
            "baseline"
        ]
        moments = json.loads(
            (directory / "datagolf-enrichment/player-decompositions.json").read_text()
        )["players"]
        sets = [{str(r["dg_id"]) for r in rows} for rows in (field, forecast, moments)]
        if (
            not field
            or any(
                len(ids) != len(rows)
                for ids, rows in zip(sets, (field, forecast, moments), strict=True)
            )
            or not sets[0] == sets[1] == sets[2]
        ):
            raise ValueError("field/forecast/decomposition membership differs")
        pools = json.loads((directory / "player-pools-by-tier.json").read_text())
        seen = set()
        for tier in pools.values():
            body = tier.get("response_body", tier)
            rows = body["data"]
            ids = {r["playerId"] for r in rows}
            if (
                type(body["total"]) is not int
                or body["total"] != len(rows)
                or len(ids) != len(rows)
                or ids & seen
            ):
                raise ValueError("tier pool is truncated or contains duplicate players")
            seen.update(ids)
    except (OSError, KeyError, TypeError, ValueError) as error:
        reasons.append(f"capture_integrity: {error}")
    return seal_artifact(
        {
            "artifact_type": "splash_trial_capture_audit",
            "decision": decision,
            "files": files,
            "status": "ready" if not reasons else "blocked",
            "reasons": reasons,
            "course_and_cut_evidence_verified": False,
            "historical_profitability_evidence": False,
        }
    )


def freeze_week(
    protocol: dict[str, Any],
    capture_audit: dict[str, Any],
    plan: dict[str, Any],
    fit: dict[str, Any],
    *,
    frozen_at: str,
) -> dict[str, Any]:
    for artifact in (protocol, capture_audit, plan, fit):
        verify_artifact(artifact)
    verify_source_files(protocol["code"])
    verify_source_files(capture_audit["files"])
    decision = capture_audit["decision"]
    verify_artifact(decision)
    verify_source_files(decision["sources"])
    identity = decision["identity"]
    target = fit["target"]
    verify_artifact(target)
    verify_source_files(target["sources"])
    context = plan["model_context"]
    config = OpeningTrialConfig(**protocol["config"])
    if (
        capture_audit["status"] != "ready"
        or decision["status"] != "admitted"
        or plan["version"] != SELECTOR_VERSION
        or fit["target_identity_hash"] != target["artifact_hash"]
        or target["decision_hash"] != decision["artifact_hash"]
        or target["identity"] != identity
        or target["sources"] != decision["sources"]
        or fit["late_captured_training_events"]
        or any(r["reason"] != "not_selectable_prelock" for r in target.get("unresolved", []))
        or not aware_timestamp(protocol["frozen_at"])
        <= aware_timestamp(identity["decision_at"])
        <= aware_timestamp(frozen_at)
        < aware_timestamp(identity["lock_at"])
        or context["event_id"] != identity["event_id"]
        or context["decision_at"] != identity["decision_at"]
        or context["lock_at"] != identity["lock_at"]
        or plan["contest"]["contest_id"] != identity["contest_id"]
        or plan["config"]["target_profit_cents"] != config.target_profit_cents
        or set(plan["policies"]) != set(config.required_policies)
        or plan["policies"]["cash"]
        or any(len(rows) > config.max_entries for rows in plan["policies"].values())
    ):
        raise ValueError("opening trial requires a matched, pre-lock, as-of paper packet")
    mapping = {r["datagolf_id"]: r for r in target["players"]}
    paths = {Path(r["path"]).name: Path(r["path"]) for r in decision["sources"]}
    moments = {
        str(r["dg_id"]): r
        for r in json.loads(paths["player-decompositions.json"].read_text())["players"]
    }
    anchors = {r["player_id"]: r for r in context["anchors"]}
    if (
        set(anchors) != set(moments)
        or any(
            anchors[key]["sg_per_round"] != row["final_pred"]
            or anchors[key]["sd_per_round"] != row["std_deviation"]
            for key, row in moments.items()
        )
        or any(r["sg_per_round"] != moments[key]["final_pred"] for key, r in mapping.items())
    ):
        raise ValueError("trial model anchors differ from captured DataGolf moments")
    candidates = {r["lineup_id"]: r for r in plan["candidates"]}
    policies = {}
    required_tiers = Counter({t: 1 for t in identity["tiers"]})
    for name, ids in plan["policies"].items():
        policies[name] = []
        for key in ids:
            row = candidates[key]
            players = row["player_ids"]
            if (
                len(set(players)) != len(players)
                or Counter(mapping[p]["tier_id"] for p in players) != required_tiers
                or row["entry_fee_cents"] != identity["entry_fee_cents"]
            ):
                raise ValueError("trial proposal violates roster or fee rules")
            policies[name].append([mapping[p]["player_id"] for p in players])
    return seal_artifact(
        {
            "artifact_type": "splash_opening_trial_week",
            "protocol_hash": protocol["artifact_hash"],
            "protocol": protocol,
            "frozen_at": frozen_at,
            "capture_audit": capture_audit,
            "plan": plan,
            "fit": fit,
            "policies": policies,
            "mode": "paper_only",
            "historical_profitability_evidence": False,
        }
    )


def weekly_scorecard(
    packet: dict[str, Any],
    capture: dict[str, Any],
    *,
    replay_config: SplashCampaignConfig,
    calibration_config: CutCalibrationConfig,
    predictive_fields: int,
    seed: int,
) -> dict[str, Any]:
    verify_artifact(packet)
    checked = freeze_week(
        packet["protocol"],
        packet["capture_audit"],
        packet["plan"],
        packet["fit"],
        frozen_at=packet["frozen_at"],
    )
    if checked != packet:
        raise ValueError("paper packet differs from frozen inputs")
    audit = packet["capture_audit"]
    verify_artifact(audit)
    verify_source_files(audit["files"])
    decision, fit, plan = audit["decision"], packet["fit"], packet["plan"]
    for artifact in (decision, fit, plan):
        verify_artifact(artifact)
    verify_source_files(decision["sources"])
    if aware_timestamp(packet["frozen_at"]) >= aware_timestamp(capture["contest"]["start_date"]):
        raise ValueError("paper packet must precede actual lock")
    target = fit["target"]
    observed = observe_ownership(target, capture, minimum_coverage=1.0)
    ownership = evaluate_ownership(fit, observed, predictive_fields=predictive_fields, seed=seed)
    # A separate research decision supplies repaired Splash identities to the
    # existing counterfactual settlement; original admission remains untouched.
    replay_decision = {**decision, "features": target["players"]}
    replay = replay_observed_case(
        {"decision": replay_decision, "policies": packet["policies"]}, capture, config=replay_config
    )
    calibration = audit_cut_calibration(decision, capture, calibration_config)
    for name, row in replay["policies"].items():
        predicted = plan["selection_reports"][name]
        row["selection_expected_profit_cents"] = predicted["expected_profit_cents"]
        row["selection_target_probability"] = predicted["target_probability"]
        row["selection_probability_any_first"] = predicted["probability_any_first"]
    return seal_artifact(
        {
            "artifact_type": "splash_opening_trial_scorecard",
            "packet_hash": packet["artifact_hash"],
            "protocol_hash": packet["protocol_hash"],
            "trial_config": packet["protocol"]["config"],
            "week_start": decision["identity"]["week_start"],
            "event_id": decision["identity"]["event_id"],
            "capture_hash": capture["artifact_hash"],
            "capture_status": audit["status"],
            "ownership": ownership,
            "calibration": calibration,
            "observed_duplication": duplication_counts(
                [
                    list(row)
                    for row in submitted_ownership(
                        capture, set(decision["identity"]["tiers"])
                    ).lineups
                ]
            ),
            "payouts": replay,
            "return_kind": "paper_fixed_field_counterfactual_not_actual_cash",
            "predictions_kind": "selection_estimates_not_independent_evaluation",
            "historical_profitability_evidence": False,
            "capital_gate_open": False,
        }
    )


def summarize_scorecards(cards: list[dict[str, Any]]) -> dict[str, Any]:
    if not cards:
        raise ValueError("scorecards required")
    for card in cards:
        verify_artifact(card)
    if (
        len({c["protocol_hash"] for c in cards}) != 1
        or any(c["trial_config"] != cards[0]["trial_config"] for c in cards)
        or len({c["event_id"] for c in cards}) != len(cards)
        or len({c["week_start"] for c in cards}) != len(cards)
    ):
        raise ValueError("one protocol and one independent event per week required")
    ordered = sorted(cards, key=lambda c: c["week_start"])
    policies = set(ordered[0]["payouts"]["policies"])
    if any(set(c["payouts"]["policies"]) != policies for c in cards):
        raise ValueError("policy bank changed within the trial")
    totals = {}
    for name in sorted(policies):
        profit = peak = drawdown = fees = 0
        for card in ordered:
            row = card["payouts"]["policies"][name]
            profit += row["counterfactual_profit_cents"]
            fees += row["entry_fees_cents"]
            peak = max(peak, profit)
            drawdown = max(drawdown, peak - profit)
        totals[name] = {
            "entry_fees_cents": fees,
            "paper_profit_cents": profit,
            "paper_max_drawdown_cents": drawdown,
            "drawdown_basis": "cumulative mean over frozen replacement seeds; not a bankroll forecast",
        }
    return seal_artifact(
        {
            "artifact_type": "splash_opening_trial_summary",
            "protocol_hash": ordered[0]["protocol_hash"],
            "scorecard_hashes": [c["artifact_hash"] for c in ordered],
            "weeks": len(ordered),
            "diagnostic_review_due": len(ordered) >= ordered[0]["trial_config"]["diagnostic_weeks"],
            "policies": totals,
            "capital_gate_open": False,
            "return_kind": "paper_fixed_field_counterfactual_not_actual_cash",
        }
    )


def render_scorecard(report: dict[str, Any]) -> str:
    """Small operator-facing view of the sealed JSON; never a cash ledger."""
    verify_artifact(report)
    lines = ["# Splash paper trial", "", "Counterfactual paper results; no capital gate opens.", ""]
    if report["artifact_type"] == "splash_opening_trial_scorecard":
        lines += [
            f"Week: {report['week_start']}. Capture: {report['capture_status']}.",
            "",
            "| Policy | Fees | Expected net (selection) | Paper net | Target probability (selection) |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
        for name, row in sorted(report["payouts"]["policies"].items()):
            lines.append(
                f"| {name} | ${row['entry_fees_cents'] / 100:.2f} | ${row['selection_expected_profit_cents'] / 100:.2f} | ${row['counterfactual_profit_cents'] / 100:.2f} | {row['selection_target_probability']:.2%} |"
            )
        metrics = report["ownership"]["scores"]["posterior_predictive"]
        calibration = report["calibration"]
        lines += [
            "",
            f"Ownership log loss: {metrics['mean_log_loss']:.6f}; Brier: {metrics['mean_multiclass_brier']:.6f}.",
            f"Cut calibration: {calibration['status']}; classified fraction {calibration['classified_fraction']:.1%}.",
            f"Submitted-roster duplication: {report['observed_duplication']}.",
            "",
            "Selection estimates are optimistic training estimates, not independent evaluation. Paper payouts use fixed-field replacement and final published rules; they are not verified cash returns.",
        ]
    else:
        lines += [
            f"Independent weeks: {report['weeks']}. Diagnostic review due: {report['diagnostic_review_due']}.",
            "",
            "| Policy | Cumulative fees | Paper net | Paper maximum drawdown |",
            "| --- | ---: | ---: | ---: |",
        ]
        for name, row in sorted(report["policies"].items()):
            lines.append(
                f"| {name} | ${row['entry_fees_cents'] / 100:.2f} | ${row['paper_profit_cents'] / 100:.2f} | ${row['paper_max_drawdown_cents'] / 100:.2f} |"
            )
        lines += [
            "",
            "Drawdown follows cumulative mean payouts over frozen replacement seeds; it is not a bankroll forecast. A short trial cannot establish rare-payout profitability.",
        ]
    return "\n".join([*lines, "", f"Artifact: `{report['artifact_hash']}`", ""])
