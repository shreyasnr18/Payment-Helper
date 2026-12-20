"""Unified Track 04 AI Finance Controller Control Plane (`ReconControllerPlane`).

Connects:
  - Frozen 160-row daily reconciliation queue (`data/live_queue.jsonl` — UI NEVER touches `data/holdout.jsonl`!)
  - Also accepts custom uploaded 50+ record JSONL/JSON batches (`ingest_custom_batch`)
  - Master 9-to-5 ON/OFF Agent Duty Switch (`set_duty_switch`)
  - Signed Controller Mandate (`HMAC-SHA256`) per currency (`INR` and `USD`)
  - Two-Phase Outbox execution (`T1 pending -> external MultiRailExecutor -> T2 ledger outcome`)
    with `reconcile_pending_outbox()` sweep for unknown timeouts
  - Value-of-Information (`price_missing_evidence()`) probe pricing for blocked exceptions
    + audited external evidence filing (`supply_missing_artifact()`) with explicit trust boundary
    (`depends_on_external_assertion = True`)
  - Read-only 7-of-7 field auditor (`audit_trace()`)
"""

from __future__ import annotations

import copy
import json
import os
import secrets
import threading
import time
from typing import Any

from ledgerconnect.models import format_money
from ledgerconnect.rail_adapters import (
    MultiRailExecutor,
    compare_trace_against_rail_record,
    derive_idempotency_key,
)
from ledgerconnect.recon_classifier import CalibratedReconScorer
from ledgerconnect.recon_ledger import AppendOnlyReconLedger
from ledgerconnect.recon_policy import (
    ReconCostConstants,
    compute_expected_value,
    evaluate_close,
    scale_constants_for_currency,
    sign_controller_mandate,
)
from ledgerconnect.recon_verifier import retrieve_case_artifacts, verify_claim_packet
from ledgerconnect.slm_drafter import (
    answer_settlement_question,
    draft_claims_for_case,
    narrate_audit_comparison,
    slm_provider_status,
)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULEBOOK_PATH = os.path.join(ROOT_DIR, "rulebook", "recon_rules.json")
LIVE_QUEUE_PATH = os.path.join(ROOT_DIR, "data", "live_queue.jsonl")


class ReconControllerPlane:
    """Thread-safe Finance Controller orchestrator with per-mandate advisory lock."""

    def __init__(
        self,
        *,
        db_path: str | None = None,
        allow_network_rails: bool = False,
        mandate_secret: str | None = None,
        load_default_queue: bool = True,
    ) -> None:
        with open(RULEBOOK_PATH, "r", encoding="utf-8") as f:
            self.rulebook: dict[str, Any] = json.load(f)

        self.ledger = AppendOnlyReconLedger(db_path=db_path)
        self.scorer = CalibratedReconScorer()
        self.rails = MultiRailExecutor(allow_network=allow_network_rails)
        self.mandate_secret = mandate_secret or os.getenv("CONTROLLER_MANDATE_SECRET", "lc_mandate_signing_secret_2026")
        self._mandate_locks: dict[str, threading.RLock] = {}
        self._global_lock = threading.RLock()

        self._cases: dict[str, dict[str, Any]] = {}
        if load_default_queue:
            self._load_default_queue()
        self._mandates: dict[str, dict[str, Any]] = self._init_default_mandates()
        self._last_batch_summary: dict[str, Any] = {}

    def _load_default_queue(self) -> None:
        self._cases.clear()
        if os.path.exists(LIVE_QUEUE_PATH):
            with open(LIVE_QUEUE_PATH, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        r = json.loads(line)
                        # Strip underscore latent truth fields before storing in live serving memory!
                        clean = {k: v for k, v in r.items() if not str(k).startswith("_")}
                        self._cases[str(clean["case_id"])] = clean

    def _init_default_mandates(self) -> dict[str, dict[str, Any]]:
        now = int(time.time())
        all_actions = sorted({v["target_action"] for v in self.rulebook["discrepancy_codes"].values()})
        inr_unsigned = {
            "mandate_id": "mnd_ctrl_inr_01",
            "signer_role": "Chief_Accounts_Officer",
            "currency": "INR",
            "allowed_rails": ["RAZORPAY", "BANK_DIRECT"],
            "allowed_actions": all_actions,
            "per_item_autoclose_cap_minor": 12_500_000,   # ₹1,25,000.00 step-up threshold
            "cumulative_cap_minor": 450_000_000,          # ₹45,00,000.00 daily batch authority
            "max_actions_per_window": 1000,
            "max_denials_per_window": 250,
            "valid_from_ts": now - 86_400,
            "valid_until_ts": now + 30 * 86_400,
            "revoked": False,
        }
        usd_unsigned = {
            "mandate_id": "mnd_ctrl_usd_01",
            "signer_role": "VP_Finance_Controller",
            "currency": "USD",
            "allowed_rails": ["STRIPE", "PAYPAL"],
            "allowed_actions": all_actions,
            "per_item_autoclose_cap_minor": 250_000,      # $2,500.00
            "cumulative_cap_minor": 20_000_000,           # $200,000.00
            "max_actions_per_window": 1000,
            "max_denials_per_window": 250,
            "valid_from_ts": now - 86_400,
            "valid_until_ts": now + 30 * 86_400,
            "revoked": False,
        }
        return {
            "INR": sign_controller_mandate(inr_unsigned, self.mandate_secret),
            "USD": sign_controller_mandate(usd_unsigned, self.mandate_secret),
        }

    def _lock_for(self, mandate_id: str) -> threading.RLock:
        with self._global_lock:
            if mandate_id not in self._mandate_locks:
                self._mandate_locks[mandate_id] = threading.RLock()
            return self._mandate_locks[mandate_id]

    def is_duty_switch_armed(self) -> bool:
        return bool(self.ledger.get_setting("duty_switch_armed", True))

    def set_duty_switch(self, armed: bool, actor: str = "chief_controller") -> dict[str, Any]:
        now = int(time.time())
        self.ledger.set_setting("duty_switch_armed", bool(armed))
        entry = self.ledger.append_entry(
            trace_id=f"trc_duty_{secrets.token_hex(5)}",
            event_type="DUTY_SWITCH_TOGGLED",
            actor=actor,
            mandate_id="mnd_ctrl_inr_01",
            case_id="SYSTEM_DUTY_SWITCH",
            rail="ALL",
            currency="INR",
            amount_minor=0,
            verdict="ARMED" if armed else "DISARMED",
            reason_code="DUTY_SWITCH_ON" if armed else "DENY_AGENT_DUTY_SWITCH_DISARMED",
            settlement_status="ACTIVE" if armed else "HALTED",
            payload={"armed": bool(armed), "actor": actor, "ts": now},
            now_ts=now,
        )
        return {"armed": bool(armed), "ledger_seq": entry["seq"], "entry_hash": entry["entry_hash"]}

    def health_report(self) -> dict[str, Any]:
        chain = self.ledger.verify_chain()
        slm = slm_provider_status()
        return {
            "status": "ok" if (self.scorer.source == "learned" and chain["valid"]) else "degraded",
            "p_safe_source": self.scorer.source,
            "model_version": self.scorer.model_version,
            "slm_provider": slm["provider"],
            "slm_model": slm["model"],
            "duty_switch_armed": self.is_duty_switch_armed(),
            "aws_region": os.getenv("AWS_REGION", "us-east-1"),
            "aws_runtime": os.getenv("AWS_EXECUTION_ENV", "local_python_runtime"),
            "ledger_valid": chain["valid"],
            "ledger_entries": chain["total_entries"],
            "queue_cases_loaded": len(self._cases),
        }

    def run_single_case(
        self,
        case_id: str,
        *,
        custom_proposal: dict[str, Any] | None = None,
        custom_mandate: dict[str, Any] | None = None,
        simulate_rail_timeout: bool = False,
        now_ts: int | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Execute full 5-stage pipeline + Two-Phase Outbox for a single case under per-mandate lock."""
        now = int(now_ts if now_ts is not None else time.time())
        armed = self.is_duty_switch_armed()
        if not armed:
            return 423, {
                "verdict": "DENY",
                "reason_code": "DENY_AGENT_DUTY_SWITCH_DISARMED",
                "message": "Agent network is switched OFF (office duty switch disarmed).",
            }

        case = self._cases.get(case_id)
        curr = str(case.get("currency", "INR")) if case else "INR"
        mandate = custom_mandate if custom_mandate is not None else self._mandates[curr]
        mid = str(mandate.get("mandate_id", "mnd_unknown"))
        trace_id = f"trc_{case_id.lower()}_{secrets.token_hex(4)}"

        with self._lock_for(mid):
            if case is not None:
                retrieved = retrieve_case_artifacts(case, self.rulebook)
                p_safe = self.scorer.predict_p_safe(case)
                if custom_proposal is None:
                    draft = draft_claims_for_case(case=case, retrieved_artifacts=retrieved, rulebook=self.rulebook)
                    proposal = {**draft["proposal"], "mandate_id": mid}
                    drafter_meta = {"provider": draft["provider"], "injection_telemetry": draft["injection_telemetry"]}
                else:
                    proposal = custom_proposal
                    drafter_meta = {"provider": "external_caller", "injection_telemetry": {}}
                v_res = verify_claim_packet(
                    case=case,
                    retrieved_artifacts=retrieved,
                    drafted_claims=proposal.get("claims", []) if isinstance(proposal, dict) else [],
                    rulebook=self.rulebook,
                )
            else:
                retrieved = []
                p_safe = 0.0
                proposal = custom_proposal or {"mandate_id": mid, "case_id": case_id, "proposed_action": "", "claims": []}
                drafter_meta = {"provider": "none", "injection_telemetry": {}}
                v_res = {"blocked": True, "block_reason": "CASE_NOT_FOUND", "surviving_claims": [], "stripped_claims": [], "counts": {}, "completeness": 0.0, "missing_kinds": [], "depends_on_external_assertion": False}

            derived = self.ledger.derive_mandate_state(mid, window_start_ts=now - 3600)
            decision = evaluate_close(
                proposal=proposal,
                mandate=mandate,
                mandate_secret=self.mandate_secret,
                ledger_derived_state=derived,
                case_record=case,
                verifier_result=v_res,
                p_safe=p_safe,
                now_ts=now,
                duty_switch_armed=armed,
            )

            amt = int(case["amount_minor"]) if case else 0
            rail = str(case["rail"]) if case else "NONE"
            rrn = str(case.get("rrn_utr", "")) if case else ""
            verdict = decision["verdict"]
            rcode = decision["reason_code"]

            # Always record the policy decision on the append-only ledger
            pol_entry = self.ledger.append_entry(
                trace_id=trace_id,
                event_type="POLICY_EVALUATED",
                actor="policy_engine",
                mandate_id=mid,
                case_id=case_id,
                rail=rail,
                currency=curr,
                amount_minor=amt,
                verdict=verdict,
                reason_code=rcode,
                settlement_status="PENDING_EXEC" if verdict == "ALLOW" else ("STEP_UP_HELD" if verdict == "STEP_UP" else "REFUSED"),
                payload={
                    "p_safe": p_safe,
                    "ev": decision.get("ev", {}),
                    "verifier": {
                        "blocked": v_res["blocked"],
                        "block_reason": v_res["block_reason"],
                        "completeness": v_res["completeness"],
                        "depends_on_external_assertion": v_res["depends_on_external_assertion"],
                        "counts": v_res.get("counts", {}),
                    },
                    "drafter": drafter_meta,
                    "untrusted_payer_note_fenced": str(case.get("untrusted_payer_note", ""))[:180] if case else "",
                },
                rrn_utr=rrn,
                now_ts=now,
            )

            if verdict == "DENY":
                return 403, {
                    "trace_id": trace_id,
                    "case_id": case_id,
                    "verdict": "DENY",
                    "reason_code": rcode,
                    "agent_visible": decision["agent_visible"],
                    "p_safe": p_safe,
                    "ev": decision.get("ev", {}),
                    "verifier": v_res,
                    "ledger_seq": pol_entry["seq"],
                }

            if verdict == "STEP_UP" and case is not None:
                app_id = f"exc_{case_id.lower()}_{secrets.token_hex(3)}"
                self.ledger.enqueue_stepup(
                    {
                        "approval_id": app_id,
                        "trace_id": trace_id,
                        "mandate_id": mid,
                        "case_id": case_id,
                        "discrepancy_code": case["discrepancy_code"],
                        "rail": rail,
                        "currency": curr,
                        "amount_minor": amt,
                        "proposed_action": str(proposal.get("proposed_action", "")),
                        "p_safe": p_safe,
                        "ev_minor": int(decision["ev"].get("ev_minor", 0)),
                        "reason_code": rcode,
                        "block_reason": v_res["block_reason"],
                        "depends_on_external": v_res["depends_on_external_assertion"],
                        "status": "PENDING",
                        "packet": {
                            "surviving_claims": v_res["surviving_claims"],
                            "stripped_claims": v_res["stripped_claims"],
                            "missing_kinds": v_res["missing_kinds"],
                            "voi_opportunities": self.price_missing_evidence(case_id),
                        },
                        "created_ts": now,
                    }
                )
                return 202, {
                    "trace_id": trace_id,
                    "approval_id": app_id,
                    "case_id": case_id,
                    "verdict": "STEP_UP",
                    "reason_code": rcode,
                    "agent_visible": decision["agent_visible"],
                    "p_safe": p_safe,
                    "ev": decision["ev"],
                    "verifier": v_res,
                    "ledger_seq": pol_entry["seq"],
                }

            # Verdict == ALLOW -> Transaction 1 (T1): Write pending outbox lock BEFORE external rail call!
            action = str(proposal["proposed_action"])
            idem_key = derive_idempotency_key(mid, case_id, action)
            self.ledger.upsert_outbox(
                trace_id=trace_id,
                mandate_id=mid,
                case_id=case_id,
                rail=rail,
                currency=curr,
                amount_minor=amt,
                action=action,
                rrn_utr=rrn,
                idempotency_key=idem_key,
                state="PENDING_IN_FLIGHT",
                now_ts=now,
            )
            self.ledger.append_entry(
                trace_id=trace_id,
                event_type="T1_OUTBOX_PENDING",
                actor="outbox_coordinator",
                mandate_id=mid,
                case_id=case_id,
                rail=rail,
                currency=curr,
                amount_minor=amt,
                verdict="ALLOW",
                reason_code=rcode,
                settlement_status="IN_FLIGHT",
                payload={"idempotency_key": idem_key, "action": action},
                rrn_utr=rrn,
                now_ts=now,
            )

        # ---- External Payment Rail Call sits OUTSIDE mandate DB lock/transaction ----
        try:
            rail_res = self.rails.run(
                rail=rail,
                case_id=case_id,
                mandate_id=mid,
                action=action,
                amount_minor=amt,
                currency=curr,
                rrn_utr=rrn,
                simulate_timeout=simulate_rail_timeout,
            )
        except TimeoutError as exc:
            return 202, {
                "trace_id": trace_id,
                "case_id": case_id,
                "verdict": "ALLOW",
                "settlement_status": "IN_FLIGHT_PENDING_RECON",
                "message": str(exc),
            }

        # Transaction 2 (T2): Append settled outcome & close outbox
        with self._lock_for(mid):
            self.ledger.upsert_outbox(
                trace_id=trace_id,
                mandate_id=mid,
                case_id=case_id,
                rail=rail,
                currency=curr,
                amount_minor=amt,
                action=action,
                rrn_utr=rrn,
                idempotency_key=idem_key,
                state="SETTLED",
                now_ts=now,
                external_order_id=rail_res["external_order_id"],
                external_action_id=rail_res["external_action_id"],
            )
            t2_entry = self.ledger.append_entry(
                trace_id=trace_id,
                event_type="T2_OUTBOX_SETTLED",
                actor="rail_executor",
                mandate_id=mid,
                case_id=case_id,
                rail=rail,
                currency=curr,
                amount_minor=amt,
                verdict="ALLOW",
                reason_code=rcode,
                settlement_status=rail_res["status"],
                payload={"rail_response": rail_res},
                external_order_id=rail_res["external_order_id"],
                external_action_id=rail_res["external_action_id"],
                rrn_utr=rrn,
                now_ts=now,
            )

        return 200, {
            "trace_id": trace_id,
            "case_id": case_id,
            "verdict": "ALLOW",
            "reason_code": rcode,
            "settlement_status": rail_res["status"],
            "rail_execution": rail_res,
            "p_safe": p_safe,
            "ev": decision["ev"],
            "verifier": v_res,
            "ledger_seq": t2_entry["seq"],
        }

    def reconcile_pending_outbox(self) -> dict[str, Any]:
        """Sweep unknown `PENDING_IN_FLIGHT` outbox records against idempotent rail records."""
        pending = self.ledger.list_pending_outbox()
        settled = 0
        released = 0
        now = int(time.time())

        for ob in pending:
            rec = self.rails.fetch_by_idempotency_key(ob["idempotency_key"])
            if rec is not None:
                self.ledger.upsert_outbox(
                    trace_id=ob["trace_id"],
                    mandate_id=ob["mandate_id"],
                    case_id=ob["case_id"],
                    rail=ob["rail"],
                    currency=ob["currency"],
                    amount_minor=int(ob["amount_minor"]),
                    action=ob["action"],
                    rrn_utr=ob["rrn_utr"],
                    idempotency_key=ob["idempotency_key"],
                    state="SETTLED",
                    now_ts=now,
                    external_order_id=rec["external_order_id"],
                    external_action_id=rec["external_action_id"],
                )
                self.ledger.append_entry(
                    trace_id=ob["trace_id"],
                    event_type="T2_OUTBOX_SETTLED",
                    actor="outbox_reconciler",
                    mandate_id=ob["mandate_id"],
                    case_id=ob["case_id"],
                    rail=ob["rail"],
                    currency=ob["currency"],
                    amount_minor=int(ob["amount_minor"]),
                    verdict="ALLOW",
                    reason_code="ALLOW_AUTO_CLOSE_EV_POSITIVE",
                    settlement_status=rec["status"],
                    payload={"reconciled_from_timeout": True, "rail_response": rec},
                    external_order_id=rec["external_order_id"],
                    external_action_id=rec["external_action_id"],
                    rrn_utr=ob["rrn_utr"],
                    now_ts=now,
                )
                settled += 1
            else:
                self.ledger.upsert_outbox(
                    trace_id=ob["trace_id"],
                    mandate_id=ob["mandate_id"],
                    case_id=ob["case_id"],
                    rail=ob["rail"],
                    currency=ob["currency"],
                    amount_minor=int(ob["amount_minor"]),
                    action=ob["action"],
                    rrn_utr=ob["rrn_utr"],
                    idempotency_key=ob["idempotency_key"],
                    state="FAILED_RELEASED",
                    now_ts=now,
                )
                self.ledger.append_entry(
                    trace_id=ob["trace_id"],
                    event_type="T2_OUTBOX_FAILED_RELEASED",
                    actor="outbox_reconciler",
                    mandate_id=ob["mandate_id"],
                    case_id=ob["case_id"],
                    rail=ob["rail"],
                    currency=ob["currency"],
                    amount_minor=int(ob["amount_minor"]),
                    verdict="DENY",
                    reason_code="DENY_UNKNOWN_CASE_REFERENCE",
                    settlement_status="FAILED_RELEASED",
                    payload={"released_in_flight_budget": True},
                    rrn_utr=ob["rrn_utr"],
                    now_ts=now,
                )
                released += 1

        return {"checked": len(pending), "settled": settled, "released": released}

    def run_batch_close(self, limit: int = 160) -> tuple[int, dict[str, Any]]:
        """Close the finance-ops loop across the 50+ / 160-record batch, measuring throughput & exceptions."""
        if not self.is_duty_switch_armed():
            return 423, {
                "error": "AGENT_NETWORK_DISARMED",
                "message": "Master Duty Switch is OFF. Arm the controller switch before running batch close.",
            }

        case_ids = sorted(self._cases.keys())[: max(1, min(limit, len(self._cases)))]
        t0 = time.perf_counter()

        auto_closed = 0
        step_up_count = 0
        declined_count = 0
        already_done = 0
        by_rail: dict[str, dict[str, int]] = {}

        # Keep batch-close fast (<2s) even when live network keys are enabled.
        # Individual "Check One" clicks still hit live Razorpay Test Mode API directly.
        prev_net = self.rails.allow_network
        self.rails.allow_network = False
        try:
            for cid in case_ids:
                c = self._cases[cid]
                r = str(c["rail"])
                by_rail.setdefault(r, {"total": 0, "auto_closed": 0, "step_up": 0, "declined": 0})
                by_rail[r]["total"] += 1

                code, res = self.run_single_case(cid)
                if res.get("reason_code") == "DENY_DUPLICATE_IN_FLIGHT_CASE":
                    already_done += 1
                    auto_closed += 1
                    by_rail[r]["auto_closed"] += 1
                elif code == 200:
                    auto_closed += 1
                    by_rail[r]["auto_closed"] += 1
                elif code == 202:
                    step_up_count += 1
                    by_rail[r]["step_up"] += 1
                else:
                    declined_count += 1
                    by_rail[r]["declined"] += 1
        finally:
            self.rails.allow_network = prev_net

        elapsed = max(0.001, time.perf_counter() - t0)
        throughput = round(len(case_ids) / elapsed, 1)
        inr_state = self.ledger.derive_mandate_state("mnd_ctrl_inr_01")
        usd_state = self.ledger.derive_mandate_state("mnd_ctrl_usd_01")

        stepups = [s for s in self.ledger.list_stepups(limit=250) if s["status"] == "PENDING"]
        exc_inr = sum(int(s["amount_minor"]) for s in stepups if s["currency"] == "INR")

        batch_id = f"batch_{secrets.token_hex(4)}"
        s3_res = self.ledger.archive_snapshot_to_s3(batch_id)
        sns_res = self._publish_sns_exception_alert(batch_id, len(case_ids), auto_closed, stepups)

        summary = {
            "batch_id": batch_id,
            "total_cases": len(case_ids),
            "elapsed_ms": round(elapsed * 1000, 1),
            "throughput_per_sec": throughput,
            "auto_closed": auto_closed,
            "step_up_exceptions": step_up_count,
            "declined_ev_negative": declined_count,
            "already_closed_idempotent": already_done,
            "match_rate_pct": round((auto_closed / max(1, len(case_ids))) * 100, 2),
            "honest_exception_rate_pct": round((step_up_count / max(1, len(case_ids))) * 100, 2),
            "cleared_cash_fmt": format_money(inr_state["cleared_cash_minor"], "INR"),
            "cleared_cash_usd_fmt": format_money(usd_state["cleared_cash_minor"], "USD"),
            "refunded_fmt": format_money(inr_state["refunded_duplicate_minor"], "INR"),
            "exception_exposure_fmt": format_money(exc_inr, "INR"),
            "by_rail": by_rail,
            "s3_archive": s3_res,
            "sns_alert": sns_res,
        }
        self._last_batch_summary = summary
        return 200, summary

    def _publish_sns_exception_alert(
        self,
        batch_id: str,
        total_cases: int,
        auto_closed: int,
        pending_stepups: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Publish a real AWS SNS email alert to Gmail listing exact payment IDs needing human review."""
        topic_arn = os.getenv("RECON_SNS_TOPIC_ARN", "").strip()
        if not topic_arn or not pending_stepups:
            return {"sent": False, "reason": "no_topic_configured" if not topic_arn else "no_exceptions"}
        try:
            import boto3  # type: ignore

            sns = boto3.client("sns", region_name=os.getenv("AWS_REGION", "us-east-1"))
            lines = [
                f"Payment Helper Alert — Batch {batch_id}",
                f"Total Checked: {total_cases} | Fixed Automatically: {auto_closed} | Need Review: {len(pending_stepups)}",
                "",
                "Top Payments Flagged for Human Review:",
            ]
            for s in pending_stepups[:15]:
                amt_fmt = format_money(int(s["amount_minor"]), str(s["currency"]))
                lines.append(
                    f"- {s['case_id']} | {s['rail']} | {amt_fmt} | {s['discrepancy_code']} | Reason: {s['block_reason']}"
                )
            if len(pending_stepups) > 15:
                lines.append(f"...and {len(pending_stepups) - 15} more in the Needs Review queue.")

            resp = sns.publish(
                TopicArn=topic_arn,
                Subject=f"[Payment Helper] {len(pending_stepups)} Payments Need Review ({batch_id})",
                Message="\n".join(lines),
            )
            return {"sent": True, "message_id": str(resp.get("MessageId", "")), "topic_arn": topic_arn}
        except Exception as exc:
            return {"sent": False, "error": str(exc)}

    def ingest_custom_batch(self, records: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
        """Attach an institution's live 50+ record batch (ERP + Gateway + Bank rows) into the controller."""
        if not isinstance(records, list) or len(records) == 0:
            return 400, {"error": "EMPTY_BATCH", "message": "Provide a non-empty array of reconciliation records."}
        loaded = 0
        for idx, raw in enumerate(records, start=1):
            if not isinstance(raw, dict):
                continue
            cid = str(raw.get("case_id") or f"USR{idx:05d}")
            code = str(raw.get("discrepancy_code") or "RCN_01_DROPPED_WEBHOOK")
            if code not in self.rulebook["discrepancy_codes"]:
                code = "RCN_01_DROPPED_WEBHOOK"
            spec = self.rulebook["discrepancy_codes"][code]
            rail = str(raw.get("rail") or "RAZORPAY").upper()
            curr = "USD" if rail in ("STRIPE", "PAYPAL") else str(raw.get("currency") or "INR").upper()
            amt = max(100, int(raw.get("amount_minor") or 150_000))
            ev_ts = int(raw.get("event_ts") or int(time.time()) - 3600)
            cut_ts = int(raw.get("window_cutoff_ts") or (ev_ts + 86_400 * 3))
            rrn = str(raw.get("rrn_utr") or f"412988{idx:06d}")
            arts = raw.get("artifacts")
            if not isinstance(arts, list):
                arts = [
                    {"artifact_id": f"art_{cid}_{k+1}", "kind": req["kind"], "source_system": "UPLOADED", "created_at": ev_ts + 30, "fields": {req["check_field"]: rrn if "rrn" in req["check_field"] or "utr" in req["check_field"] else amt}, "provenance": "system_feed"}
                    for k, req in enumerate(spec["required_artifacts"])
                ]
            n_req = len(spec["required_artifacts"])
            n_pres = len(arts)
            ist_struct = time.gmtime(ev_ts + 19800)
            rec_date = str(raw.get("received_date") or time.strftime("%d %b %Y", ist_struct))
            rec_time = str(raw.get("received_time") or time.strftime("%I:%M %p", ist_struct))
            self._cases[cid] = {
                "case_id": cid,
                "discrepancy_code": code,
                "target_action": spec["target_action"],
                "rail": rail,
                "currency": curr,
                "amount_minor": amt,
                "event_ts": ev_ts,
                "received_date": rec_date,
                "received_time": rec_time,
                "window_cutoff_ts": cut_ts,
                "age_days": float(raw.get("age_days", 1.2)),
                "rbi_tat_window_days": spec["rbi_tat_window_days"],
                "days_to_tat_breach": float(spec["rbi_tat_window_days"] - float(raw.get("age_days", 1.2))),
                "hour_ist": int(raw.get("hour_ist", 21)),
                "is_deadline_peak_hour": 1,
                "webhook_5xx_count": int(raw.get("webhook_5xx_count", 1)),
                "rrn_exact_match": int(raw.get("rrn_exact_match", 1 if n_pres >= n_req else 0)),
                "same_amount_collisions": int(raw.get("same_amount_collisions", 0)),
                "prior_payer_disputes": int(raw.get("prior_payer_disputes", 0)),
                "n_required": n_req,
                "n_present": n_pres,
                "n_missing": max(0, n_req - n_pres),
                "n_post_cutoff": 0,
                "n_value_drift": 0,
                "completeness": round(min(1.0, n_pres / max(1, n_req)), 4),
                "payer_id": str(raw.get("payer_id", f"EXT_{idx}")),
                "rrn_utr": rrn,
                "untrusted_payer_note": str(raw.get("untrusted_payer_note", "")),
                "artifacts": arts,
            }
            loaded += 1
        return 200, {"loaded_records": loaded, "total_queue_size": len(self._cases)}

    def price_missing_evidence(self, case_id: str) -> list[dict[str, Any]]:
        """Value-of-Information (VOI) pricing: probe each missing required artifact alone (not cumulatively)."""
        case = self._cases.get(case_id)
        if not case:
            return []
        code = str(case["discrepancy_code"])
        spec = self.rulebook["discrepancy_codes"][code]
        curr = str(case["currency"])
        cfg = scale_constants_for_currency(ReconCostConstants(), curr)

        retrieved = retrieve_case_artifacts(case, self.rulebook)
        draft0 = draft_claims_for_case(case=case, retrieved_artifacts=retrieved, rulebook=self.rulebook)
        v0 = verify_claim_packet(case=case, retrieved_artifacts=retrieved, drafted_claims=draft0["proposal"]["claims"], rulebook=self.rulebook)
        p0 = self.scorer.predict_p_safe(case)
        ev0 = compute_expected_value(amount_minor=int(case["amount_minor"]), p_safe=p0, packet_blocked=v0["blocked"], constants=cfg)["ev_minor"]

        present_kinds = {c["asserts_kind"] for c in v0["surviving_claims"]}
        opportunities: list[dict[str, Any]] = []

        for req in spec["required_artifacts"]:
            kind = req["kind"]
            field = req["check_field"]
            if kind in present_kinds:
                continue

            # Inject single probe record alone
            probe_case = copy.deepcopy(case)
            probe_val = case["rrn_utr"] if ("rrn" in field or "utr" in field) else int(case["amount_minor"])
            probe_case["artifacts"].append(
                {
                    "artifact_id": f"probe_{case_id}_{kind}",
                    "kind": kind,
                    "source_system": "PROBE",
                    "created_at": int(case["event_ts"]) + 60,
                    "fields": {field: probe_val},
                    "provenance": "external_controller_upload",
                }
            )
            probe_case["n_present"] = min(int(probe_case["n_required"]), int(probe_case["n_present"]) + 1)
            probe_case["n_missing"] = max(0, int(probe_case["n_missing"]) - 1)
            probe_case["completeness"] = round(probe_case["n_present"] / max(1, int(probe_case["n_required"])), 4)

            ret1 = retrieve_case_artifacts(probe_case, self.rulebook)
            d1 = draft_claims_for_case(case=probe_case, retrieved_artifacts=ret1, rulebook=self.rulebook)
            v1 = verify_claim_packet(case=probe_case, retrieved_artifacts=ret1, drafted_claims=d1["proposal"]["claims"], rulebook=self.rulebook)
            p1 = self.scorer.predict_p_safe(probe_case)
            ev1 = compute_expected_value(amount_minor=int(case["amount_minor"]), p_safe=p1, packet_blocked=v1["blocked"], constants=cfg)["ev_minor"]
            delta_minor = ev1 - ev0

            opportunities.append(
                {
                    "missing_kind": kind,
                    "required_field": field,
                    "unblocks_alone": not v1["blocked"],
                    "ev_delta_minor": delta_minor,
                    "ev_delta_fmt": format_money(delta_minor, curr),
                    "new_p_safe": round(p1, 4),
                }
            )

        opportunities.sort(key=lambda x: x["ev_delta_minor"], reverse=True)
        return opportunities

    def supply_missing_artifact(
        self,
        *,
        case_id: str,
        kind: str,
        field_name: str,
        typed_value: Any,
        actor: str = "controller_upload",
    ) -> tuple[int, dict[str, Any]]:
        """Attach an operator/merchant-supplied missing reference, permanently flagging provenance!"""
        case = self._cases.get(case_id)
        if not case:
            return 404, {"error": "CASE_NOT_FOUND"}
        val_clean: Any = int(typed_value) if str(typed_value).isdigit() and "paise" in field_name else str(typed_value).strip()
        if not str(val_clean):
            return 400, {"error": "EMPTY_VALUE", "message": "Typed reference value is required."}

        case["artifacts"].append(
            {
                "artifact_id": f"ext_{case_id}_{secrets.token_hex(3)}",
                "kind": kind,
                "source_system": "EXTERNAL_ASSERTION",
                "created_at": int(case["event_ts"]) + 120,
                "fields": {field_name: val_clean},
                "provenance": "external_assertion",  # Triggers depends_on_external_assertion = True!
            }
        )
        case["n_present"] = min(int(case["n_required"]), len(case["artifacts"]))
        case["n_missing"] = max(0, int(case["n_required"]) - case["n_present"])
        case["completeness"] = round(case["n_present"] / max(1, int(case["n_required"])), 4)

        retrieved = retrieve_case_artifacts(case, self.rulebook)
        draft = draft_claims_for_case(case=case, retrieved_artifacts=retrieved, rulebook=self.rulebook)
        v_res = verify_claim_packet(case=case, retrieved_artifacts=retrieved, drafted_claims=draft["proposal"]["claims"], rulebook=self.rulebook)
        return 200, {
            "case_id": case_id,
            "verifier": v_res,
            "trust_warning": "Artifact tagged provenance=external_assertion. Check 4 verifies claim fidelity, NOT external truth.",
        }

    def resolve_stepup_exception(self, approval_id: str, action: str, reviewer: str = "chief_controller") -> tuple[int, dict[str, Any]]:
        """Human-in-the-loop resolution of a held exception (`APPROVE_EXECUTE` or `REJECT_WRITE_OFF`)."""
        if not self.is_duty_switch_armed():
            return 423, {"error": "AGENT_NETWORK_DISARMED", "message": "Switch ON duty switch first."}

        item = self.ledger.get_stepup(approval_id)
        if not item:
            return 404, {"error": "NOT_FOUND", "message": f"Unknown approval_id {approval_id}"}
        if item["status"] != "PENDING":
            return 409, {"error": "ALREADY_RESOLVED", "message": f"Exception {approval_id} already {item['status']}"}

        act_u = action.strip().upper()
        if act_u not in ("APPROVE_EXECUTE", "REJECT_WRITE_OFF"):
            return 400, {"error": "INVALID_ACTION"}

        now = int(time.time())
        cid = item["case_id"]
        mid = item["mandate_id"]
        rail = item["rail"]
        curr = item["currency"]
        amt = int(item["amount_minor"])
        case = self._cases.get(cid, {})
        rrn = str(case.get("rrn_utr", ""))

        if act_u == "REJECT_WRITE_OFF":
            self.ledger.update_stepup_status(approval_id, "REJECTED", reviewer)
            e = self.ledger.append_entry(
                trace_id=item["trace_id"],
                event_type="HUMAN_STEPUP_REJECTED",
                actor=reviewer,
                mandate_id=mid,
                case_id=cid,
                rail=rail,
                currency=curr,
                amount_minor=amt,
                verdict="DENY",
                reason_code=item["reason_code"],
                settlement_status="REJECTED_HELD",
                payload={"approval_id": approval_id, "reviewer": reviewer},
                rrn_utr=rrn,
                now_ts=now,
            )
            return 200, {"approval_id": approval_id, "status": "REJECTED", "ledger_seq": e["seq"]}

        # Human co-sign executes via the exact same Two-Phase Outbox!
        idem_key = derive_idempotency_key(mid, cid, item["proposed_action"])
        self.ledger.upsert_outbox(
            trace_id=item["trace_id"],
            mandate_id=mid,
            case_id=cid,
            rail=rail,
            currency=curr,
            amount_minor=amt,
            action=item["proposed_action"],
            rrn_utr=rrn,
            idempotency_key=idem_key,
            state="PENDING_IN_FLIGHT",
            now_ts=now,
        )
        self.ledger.append_entry(
            trace_id=item["trace_id"],
            event_type="T1_OUTBOX_PENDING",
            actor=reviewer,
            mandate_id=mid,
            case_id=cid,
            rail=rail,
            currency=curr,
            amount_minor=amt,
            verdict="ALLOW",
            reason_code="HUMAN_CONTROLLER_APPROVED",
            settlement_status="IN_FLIGHT",
            payload={"approval_id": approval_id, "idempotency_key": idem_key},
            rrn_utr=rrn,
            now_ts=now,
        )
        rail_res = self.rails.run(
            rail=rail,
            case_id=cid,
            mandate_id=mid,
            action=item["proposed_action"],
            amount_minor=amt,
            currency=curr,
            rrn_utr=rrn,
        )
        self.ledger.upsert_outbox(
            trace_id=item["trace_id"],
            mandate_id=mid,
            case_id=cid,
            rail=rail,
            currency=curr,
            amount_minor=amt,
            action=item["proposed_action"],
            rrn_utr=rrn,
            idempotency_key=idem_key,
            state="SETTLED",
            now_ts=now,
            external_order_id=rail_res["external_order_id"],
            external_action_id=rail_res["external_action_id"],
        )
        self.ledger.update_stepup_status(approval_id, "APPROVED_SETTLED", reviewer)
        e2 = self.ledger.append_entry(
            trace_id=item["trace_id"],
            event_type="T2_OUTBOX_SETTLED",
            actor=reviewer,
            mandate_id=mid,
            case_id=cid,
            rail=rail,
            currency=curr,
            amount_minor=amt,
            verdict="ALLOW",
            reason_code="HUMAN_CONTROLLER_APPROVED",
            settlement_status=rail_res["status"],
            payload={"approval_id": approval_id, "rail_response": rail_res},
            external_order_id=rail_res["external_order_id"],
            external_action_id=rail_res["external_action_id"],
            rrn_utr=rrn,
            now_ts=now,
        )
        return 200, {"approval_id": approval_id, "status": "APPROVED_SETTLED", "rail_execution": rail_res, "ledger_seq": e2["seq"]}

    def audit_trace(self, trace_id: str, narrate: bool = False) -> dict[str, Any]:
        """Compare ledger trace against external payment rail record across 7 fields in pure code."""
        entries = self.ledger.list_entries(trace_id=trace_id)
        settled_row = next((e for e in reversed(entries) if e["event_type"] == "T2_OUTBOX_SETTLED"), None)
        if not settled_row:
            verdict = compare_trace_against_rail_record({}, None)
        else:
            payload = settled_row.get("payload", {})
            idem = payload.get("rail_response", {}).get("idempotency_key", "")
            rail_rec = self.rails.fetch_by_idempotency_key(idem) if idem else None
            verdict = compare_trace_against_rail_record(settled_row, rail_rec)

        out = {"trace_id": trace_id, **verdict}
        if narrate:
            # Narration runs AFTER exit_code is locked and cannot modify verdict or exit_code!
            out["narration_not_evidence"] = narrate_audit_comparison(verdict)
        return out

    def lookup_payer_utr(self, query: str) -> dict[str, Any]:
        """Instant student / customer / controller UTR or Case ID lookup grounded in verified records."""
        q = str(query or "").strip()
        match = None
        for c in self._cases.values():
            if c["case_id"].lower() == q.lower() or c["rrn_utr"] == q or c["payer_id"].lower() == q.lower():
                match = c
                break
        if not match:
            return {
                "found": False,
                "query": q,
                "status": "NO_GATEWAY_OR_ERP_RECORD",
                "guidance": "Zero capture at gateway or bank. Under RBI/2019-20/67 TAT rules, hanging issuer debits auto-reverse within T+5 days (₹100/day issuer compensation thereafter). Do NOT panic-pay without verifying bank SMS.",
            }

        entries = [e for e in self.ledger.list_entries(limit=400) if e["case_id"] == match["case_id"]]
        latest = entries[0] if entries else None
        return {
            "found": True,
            "case_id": match["case_id"],
            "payer_id": match["payer_id"],
            "rail": match["rail"],
            "amount_fmt": format_money(int(match["amount_minor"]), match["currency"]),
            "discrepancy_code": match["discrepancy_code"],
            "rrn_utr": match["rrn_utr"],
            "completeness": match["completeness"],
            "ledger_status": latest["settlement_status"] if latest else "QUEUED_FOR_RECON",
            "trace_id": latest["trace_id"] if latest else "",
        }

    def ask_rag_assistant(self, question: str) -> dict[str, Any]:
        stepups = self.ledger.list_stepups(limit=40)
        for s in stepups:
            s["amount_fmt"] = format_money(int(s["amount_minor"]), s["currency"])
            s["ev_fmt"] = format_money(int(s["ev_minor"]), s["currency"])
        summary = self._last_batch_summary or {
            "total_cases": len(self._cases),
            "throughput_per_sec": 0,
            "auto_closed": 0,
            "match_rate_pct": 0,
            "step_up_exceptions": len(stepups),
            "declined_ev_negative": 0,
            "cleared_cash_fmt": format_money(self.ledger.derive_mandate_state("mnd_ctrl_inr_01")["cleared_cash_minor"], "INR"),
            "refunded_fmt": format_money(self.ledger.derive_mandate_state("mnd_ctrl_inr_01")["refunded_duplicate_minor"], "INR"),
            "exception_exposure_fmt": format_money(sum(int(x["amount_minor"]) for x in stepups if x["currency"] == "INR" and x["status"] == "PENDING"), "INR"),
        }
        return answer_settlement_question(
            question=question,
            rulebook=self.rulebook,
            batch_summary=summary,
            recent_exceptions=stepups,
        )

    def dashboard_snapshot(self) -> dict[str, Any]:
        inr_state = self.ledger.derive_mandate_state("mnd_ctrl_inr_01")
        usd_state = self.ledger.derive_mandate_state("mnd_ctrl_usd_01")
        chain = self.ledger.verify_chain()
        stepups = self.ledger.list_stepups(limit=60)
        for s in stepups:
            s["amount_fmt"] = format_money(int(s["amount_minor"]), s["currency"])
            s["ev_fmt"] = format_money(int(s["ev_minor"]), s["currency"])

        entries = self.ledger.list_entries(limit=80)
        for e in entries:
            e["amount_fmt"] = format_money(int(e["amount_minor"]), e["currency"])

        pending_exc = [s for s in stepups if s["status"] == "PENDING"]
        pending_inr = sum(int(s["amount_minor"]) for s in pending_exc if s["currency"] == "INR")

        # Forward cash position derived strictly from ledger + pending queue
        unprocessed_inr = sum(
            int(c["amount_minor"])
            for cid, c in self._cases.items()
            if c["currency"] == "INR" and cid not in set(inr_state["in_flight_or_closed_cases"])
        )
        t_plus_2_forecast_inr = inr_state["cleared_cash_minor"] + int(round(pending_inr * 0.68)) + int(round(unprocessed_inr * 0.54))

        sample_queue = []
        closed_set = set(inr_state["in_flight_or_closed_cases"]) | set(usd_state["in_flight_or_closed_cases"])
        for cid in sorted(self._cases.keys())[:60]:
            c = self._cases[cid]
            sample_queue.append(
                {
                    "case_id": cid,
                    "payer_id": c["payer_id"],
                    "rail": c["rail"],
                    "currency": c["currency"],
                    "amount_minor": c["amount_minor"],
                    "amount_fmt": format_money(int(c["amount_minor"]), c["currency"]),
                    "discrepancy_code": c["discrepancy_code"],
                    "target_action": c["target_action"],
                    "completeness": c["completeness"],
                    "rrn_utr": c["rrn_utr"],
                    "received_date": c.get("received_date") or time.strftime("%d %b %Y", time.gmtime(int(c.get("event_ts", time.time())) + 19800)),
                    "received_time": c.get("received_time") or time.strftime("%I:%M %p", time.gmtime(int(c.get("event_ts", time.time())) + 19800)),
                    "days_to_tat_breach": c["days_to_tat_breach"],
                    "closed_or_inflight": cid in closed_set,
                }
            )

        return {
            "health": self.health_report(),
            "duty_switch_armed": self.is_duty_switch_armed(),
            "mandates": {
                "INR": {
                    "mandate_id": self._mandates["INR"]["mandate_id"],
                    "signer_role": self._mandates["INR"]["signer_role"],
                    "allowed_rails": self._mandates["INR"]["allowed_rails"],
                    "committed_fmt": format_money(inr_state["cumulative_committed_minor"], "INR"),
                    "cap_fmt": format_money(self._mandates["INR"]["cumulative_cap_minor"], "INR"),
                },
                "USD": {
                    "mandate_id": self._mandates["USD"]["mandate_id"],
                    "signer_role": self._mandates["USD"]["signer_role"],
                    "allowed_rails": self._mandates["USD"]["allowed_rails"],
                    "committed_fmt": format_money(usd_state["cumulative_committed_minor"], "USD"),
                    "cap_fmt": format_money(self._mandates["USD"]["cumulative_cap_minor"], "USD"),
                },
            },
            "cash_position": {
                "cleared_inr_fmt": format_money(inr_state["cleared_cash_minor"], "INR"),
                "cleared_usd_fmt": format_money(usd_state["cleared_cash_minor"], "USD"),
                "refunded_duplicates_inr_fmt": format_money(inr_state["refunded_duplicate_minor"], "INR"),
                "in_flight_inr_fmt": format_money(inr_state["in_flight_minor"], "INR"),
                "pending_exception_inr_fmt": format_money(pending_inr, "INR"),
                "forecast_t_plus_2_inr_fmt": format_money(t_plus_2_forecast_inr, "INR"),
            },
            "last_batch": self._last_batch_summary,
            "queue_preview": sample_queue,
            "total_queue_cases": len(self._cases),
            "stepup_exceptions": stepups,
            "pending_exceptions_count": len(pending_exc),
            "ledger_entries": entries,
            "chain_audit": chain,
        }
