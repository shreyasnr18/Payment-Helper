"""Live Payment Recovery Engine (Razorpay Test/Live API + 18-Hop UPI/Card Graph + Min-Heap).

Executes real, legal merchant-side money recovery actions against Razorpay REST v1:
  1. CAPTURE_ORPHANED_AUTHORIZED -> POST /v1/payments/{pay_id}/capture
     Recovers student debits stuck in `authorized` state before Razorpay's 5-day auto-void.
  2. REFUND_DUPLICATE_DEBIT      -> POST /v1/payments/{pay_id}/refund
     Automatically refunds duplicate panic fee debits back to the student's bank account.
  3. ISSUE_SMART_RETRY_LINK      -> POST /v1/payment_links
     Generates a live Razorpay Payment Link (`https://rzp.io/rzp/...`) when Hop 11 debit failed (402).
  4. ESCALATE_NPCI_UDIR_TRACE    -> GET /v1/settlements + AWS SNS NPCI UDIR / RBI T+5 trace packet.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import time
import urllib.error
import urllib.request
from typing import Any

from ledgerconnect import dynamo_store
from ledgerconnect.dsa_structures import PAYMENT_GRAPH, RECOVERY_HEAP
from ledgerconnect.resilience import CircuitBreaker, new_trace_id, retry_with_backoff
from ledgerconnect.security_gateway import IDEMPOTENCY_STORE, tokenize_payer_pii

_RAZORPAY_BREAKER = CircuitBreaker("razorpay_v1", failure_threshold=4, recovery_timeout_sec=15.0)
RAZORPAY_API_BASE = "https://api.razorpay.com/v1"


class UpstreamGatewayError(Exception):
    def __init__(self, http_status: int, error_code: str, message: str) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.error_code = error_code
        self.message = message


def _rzp_auth_header() -> str | None:
    kid = os.getenv("RAZORPAY_KEY_ID", "").strip()
    sec = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
    if not (kid and sec):
        return None
    b64 = base64.b64encode(f"{kid}:{sec}".encode("utf-8")).decode("ascii")
    return f"Basic {b64}"


def _normalize_pay_id(raw_id: str) -> str:
    clean = (raw_id or "").strip()
    if not clean:
        return ""
    if clean.startswith(("pay_", "plink_")):
        return clean
    return f"pay_{clean}"


def razorpay_request(method: str, path: str, payload: dict[str, Any] | None = None, timeout: float = 8.0) -> dict[str, Any]:
    auth = _rzp_auth_header()
    if not auth:
        raise UpstreamGatewayError(503, "RAZORPAY_CREDENTIALS_MISSING", "RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET not configured.")
    if not _RAZORPAY_BREAKER.can_execute():
        raise UpstreamGatewayError(503, "CIRCUIT_BREAKER_OPEN", "Razorpay upstream circuit breaker is temporarily OPEN.")

    url = f"{RAZORPAY_API_BASE}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Authorization": auth, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"

    def _call() -> dict[str, Any]:
        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}

    try:
        out = retry_with_backoff(_call, retries=1, base_delay_sec=0.1) if method.upper() == "GET" else _call()
        _RAZORPAY_BREAKER.record_success()
        return out
    except urllib.error.HTTPError as exc:
        raw_err = exc.read().decode("utf-8", errors="replace")
        try:
            parsed_err = json.loads(raw_err).get("error", {})
            desc = str(parsed_err.get("description") or raw_err[:240])
        except Exception:
            desc = raw_err[:240]
        if exc.code == 404:
            raise UpstreamGatewayError(404, "PAYMENT_NOT_FOUND_AT_GATEWAY", desc) from exc
        if exc.code in (400, 422):
            raise UpstreamGatewayError(422, "GATEWAY_INVALID_STATE_TRANSITION", desc) from exc
        _RAZORPAY_BREAKER.record_failure()
        raise UpstreamGatewayError(502, "RAZORPAY_UPSTREAM_HTTP_ERROR", f"Razorpay HTTP {exc.code}: {desc}") from exc
    except (TimeoutError, socket.timeout) as exc:
        _RAZORPAY_BREAKER.record_failure()
        raise UpstreamGatewayError(504, "RAZORPAY_GATEWAY_TIMEOUT", "Timed out waiting for Razorpay upstream.") from exc
    except urllib.error.URLError as exc:
        _RAZORPAY_BREAKER.record_failure()
        raise UpstreamGatewayError(502, "RAZORPAY_BAD_GATEWAY", str(exc.reason)) from exc


def _detect_duplicate_among_cases(case_id: str, payer_token: str, amount_minor: int, all_cases: list[dict[str, Any]]) -> bool:
    if not payer_token or payer_token == "tok_payer_anonymous" or amount_minor <= 0:
        return False
    same = [
        c for c in all_cases
        if str(c.get("payer_id") or "") == payer_token
        and int(c.get("amount_minor") or 0) == amount_minor
        and str(c.get("gateway_status") or "captured").lower() not in ("failed", "refunded", "expired")
    ]
    if len(same) <= 1:
        return False
    # Earliest payment is canonical; subsequent identical payments are panic duplicates!
    same_sorted = sorted(same, key=lambda x: (int(x.get("event_ts") or 0), str(x.get("case_id") or "")))
    canonical_id = str(same_sorted[0].get("case_id") or "")
    return str(case_id).replace("pay_", "") != canonical_id.replace("pay_", "")


def diagnose_case(case_id: str, all_cases: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Fetch live Razorpay + DynamoDB state, run 18-hop BFS diagnosis, and schedule on Min-Heap."""
    clean_id = (case_id or "").strip().replace("pay_", "").replace("plink_", "")
    if not clean_id:
        raise UpstreamGatewayError(400, "MISSING_PAYMENT_ID", "payment_id / case_id is required.")

    stored: dict[str, Any] = {}
    try:
        stored = dynamo_store.get_case(clean_id) or {}
    except Exception:
        stored = {}

    live_entity: dict[str, Any] = {}
    entity_kind = "payment"
    if _rzp_auth_header():
        try:
            live_entity = razorpay_request("GET", f"/payments/pay_{clean_id}")
        except UpstreamGatewayError as exc:
            if exc.http_status == 404:
                try:
                    live_entity = razorpay_request("GET", f"/payment_links/plink_{clean_id}")
                    entity_kind = "payment_link"
                except UpstreamGatewayError:
                    if not stored:
                        raise
            elif not stored:
                raise

    if not live_entity and not stored:
        raise UpstreamGatewayError(404, "CASE_NOT_FOUND", f"No payment found in Razorpay or DynamoDB for '{clean_id}'.")

    status = str(live_entity.get("status") or stored.get("gateway_status") or "captured").lower()
    captured = bool(live_entity.get("captured")) if "captured" in live_entity else (status in ("captured", "paid"))
    amount_minor = int(live_entity.get("amount") or stored.get("amount_minor") or 0)
    currency = str(live_entity.get("currency") or stored.get("currency") or "INR").upper()
    created_ts = int(live_entity.get("created_at") or stored.get("event_ts") or time.time())
    age_sec = max(0, int(time.time()) - created_ts)
    raw_payer = str(
        live_entity.get("email")
        or live_entity.get("contact")
        or (live_entity.get("customer") or {}).get("email")
        or stored.get("payer_id")
        or "anonymous"
    )
    payer_token, payer_masked = tokenize_payer_pii(raw_payer)
    if stored.get("payer_masked") and raw_payer.startswith("tok_payer_"):
        payer_masked = str(stored["payer_masked"])

    acquirer = live_entity.get("acquirer_data") or {}
    utr = str(acquirer.get("rrn") or acquirer.get("upi_transaction_id") or acquirer.get("auth_code") or stored.get("rrn_utr") or clean_id)
    settled_in_bank = bool(live_entity.get("settlement_id") or stored.get("settled_in_bank"))
    err_desc = str(live_entity.get("error_description") or stored.get("error_description") or "")

    pool = all_cases
    if pool is None:
        try:
            pool = dynamo_store.load_all_cases(limit=200)
        except Exception:
            pool = []
    is_dup = bool(stored.get("is_duplicate")) or _detect_duplicate_among_cases(clean_id, payer_token, amount_minor, pool or [])

    diag = PAYMENT_GRAPH.diagnose_payment(
        gateway_status=status,
        captured=captured,
        is_duplicate=is_dup,
        settled_in_bank=settled_in_bank,
        age_seconds=age_sec,
        error_reason=err_desc,
    )

    # Deadline calculation for Min-Heap (5-day auto-void or RBI T+5 SLA)
    deadline_ts = created_ts + (5 * 86400)
    if diag["recovery_action"] != "NONE":
        RECOVERY_HEAP.push_or_update(
            clean_id,
            urgency_tier=diag["urgency_tier"],
            deadline_ts=deadline_ts,
            amount_minor=amount_minor,
            metadata={
                "state_code": diag["state_code"],
                "recovery_action": diag["recovery_action"],
                "failed_hop": diag["failed_hop"],
                "payer_masked": payer_masked,
                "currency": currency,
            },
        )
    else:
        RECOVERY_HEAP.remove(clean_id)

    return {
        "ok": True,
        "case_id": clean_id,
        "entity_kind": entity_kind,
        "gateway_status": status,
        "captured": captured,
        "amount_minor": amount_minor,
        "amount_inr": round(amount_minor / 100.0, 2),
        "currency": currency,
        "rrn_utr": utr,
        "payer_token": payer_token,
        "payer_masked": payer_masked,
        "is_duplicate": is_dup,
        "settled_in_bank": settled_in_bank,
        "created_ts": created_ts,
        "age_seconds": age_sec,
        "deadline_ts": deadline_ts,
        "lock_version": int(stored.get("lock_version") or 1),
        "diagnosis": diag,
    }


def execute_recovery(
    *,
    case_id: str,
    requested_action: str = "AUTO",
    idempotency_key: str = "",
    actor: str = "recovery_engine",
    ledger: Any = None,
) -> tuple[int, dict[str, Any]]:
    """Execute real Razorpay Test Mode recovery with Idempotency (409) & DynamoDB Optimistic Locking (409)."""
    clean_id = (case_id or "").strip().replace("pay_", "").replace("plink_", "")
    if not clean_id:
        return 400, {"ok": False, "error": "MISSING_CASE_ID", "message": "case_id is required."}

    action_norm = (requested_action or "AUTO").strip().upper()
    valid_actions = {
        "AUTO",
        "CAPTURE_ORPHANED_AUTHORIZED",
        "REFUND_DUPLICATE_DEBIT",
        "ISSUE_SMART_RETRY_LINK",
        "ESCALATE_NPCI_UDIR_TRACE",
    }
    if action_norm not in valid_actions:
        return 400, {"ok": False, "error": "INVALID_RECOVERY_ACTION", "message": f"Unsupported action '{action_norm}'."}

    fingerprint = hashlib.sha256(f"{clean_id}:{action_norm}".encode("utf-8")).hexdigest()
    idem_state, cached_or_err = IDEMPOTENCY_STORE.check_or_reserve(idempotency_key, fingerprint)
    if idem_state == "CONFLICT":
        return 409, {"ok": False, "error": "IDEMPOTENCY_CONFLICT", **(cached_or_err or {})}
    if idem_state == "REPLAY" and cached_or_err is not None:
        return 200, {**cached_or_err, "idempotent_replay": True}

    trace_id = new_trace_id()
    try:
        info = diagnose_case(clean_id)
        chosen_action = info["diagnosis"]["recovery_action"] if action_norm == "AUTO" else action_norm
        amount_minor = int(info["amount_minor"])
        currency = str(info["currency"])

        if chosen_action == "NONE":
            resp = {
                "ok": True,
                "trace_id": trace_id,
                "case_id": clean_id,
                "executed_action": "NO_ACTION_REQUIRED",
                "gateway_status": info["gateway_status"],
                "message": "Payment is already healthy or refunded; no recovery action needed.",
            }
            IDEMPOTENCY_STORE.commit(idempotency_key, resp)
            return 200, resp

        gateway_result: dict[str, Any] = {}
        new_status = info["gateway_status"]
        external_action_id = ""

        # 1. REAL RAZORPAY CAPTURE (`authorized` -> `captured`)
        if chosen_action == "CAPTURE_ORPHANED_AUTHORIZED":
            if info["gateway_status"] != "authorized":
                IDEMPOTENCY_STORE.release(idempotency_key)
                return 422, {
                    "ok": False,
                    "error": "INVALID_CAPTURE_STATE",
                    "message": f"Cannot capture payment in '{info['gateway_status']}' state (must be 'authorized').",
                }
            gateway_result = razorpay_request(
                "POST",
                f"/payments/pay_{clean_id}/capture",
                {"amount": amount_minor, "currency": currency},
            )
            new_status = str(gateway_result.get("status") or "captured")
            external_action_id = str(gateway_result.get("id") or f"pay_{clean_id}")

        # 2. REAL RAZORPAY REFUND (`captured` duplicate -> `refunded` + `rfnd_...`)
        elif chosen_action == "REFUND_DUPLICATE_DEBIT":
            if info["gateway_status"] not in ("captured", "paid"):
                IDEMPOTENCY_STORE.release(idempotency_key)
                return 422, {
                    "ok": False,
                    "error": "INVALID_REFUND_STATE",
                    "message": f"Cannot refund payment in '{info['gateway_status']}' state (must be 'captured').",
                }
            gateway_result = razorpay_request(
                "POST",
                f"/payments/pay_{clean_id}/refund",
                {
                    "amount": amount_minor,
                    "speed": "normal",
                    "notes": {"reason": "Duplicate student fee payment auto-refunded by Payment Helper", "trace_id": trace_id},
                },
            )
            new_status = "refunded"
            external_action_id = str(gateway_result.get("id") or "")

        # 3. REAL RAZORPAY SMART RETRY PAYMENT LINK (`failed` / `402` -> live `https://rzp.io/...`)
        elif chosen_action == "ISSUE_SMART_RETRY_LINK":
            if amount_minor < 100:
                amount_minor = 10000  # minimum ₹100 fallback if 0
            gateway_result = razorpay_request(
                "POST",
                "/payment_links",
                {
                    "amount": amount_minor,
                    "currency": currency,
                    "description": f"Smart Fee Recovery Retry for Ref {clean_id}",
                    "notes": {"original_case_id": clean_id, "trace_id": trace_id},
                },
            )
            new_status = "retry_link_issued"
            external_action_id = str(gateway_result.get("id") or "")

        # 4. NPCI UDIR / RBI T+5 SETTLEMENT TRACE + AWS SNS DISPATCH
        elif chosen_action == "ESCALATE_NPCI_UDIR_TRACE":
            sns_arn = os.getenv("RECON_SNS_TOPIC_ARN", "").strip()
            sns_msg_id = ""
            trace_packet = {
                "circular": "RBI/2019-20/67",
                "npci_flow": "UDIR_T_PLUS_1_ACQUIRER_TRACE",
                "case_id": clean_id,
                "rrn_utr": info["rrn_utr"],
                "amount_inr": info["amount_inr"],
                "failed_hop": info["diagnosis"]["failed_hop"],
                "failed_entity": info["diagnosis"]["failed_entity"],
                "trace_id": trace_id,
            }
            if sns_arn:
                try:
                    import boto3

                    sns = boto3.client("sns", region_name=os.getenv("AWS_REGION", "us-east-1"))
                    pub = sns.publish(
                        TopicArn=sns_arn,
                        Subject=f"[NPCI UDIR Trace] Stuck Settlement {clean_id} (INR {info['amount_inr']})",
                        Message=json.dumps(trace_packet, indent=2),
                    )
                    sns_msg_id = str(pub.get("MessageId") or "")
                except Exception as exc:
                    trace_packet["sns_warning"] = str(exc)[:160]
            gateway_result = {**trace_packet, "sns_message_id": sns_msg_id}
            new_status = "udir_escalated"
            external_action_id = sns_msg_id or trace_id

        # Persist recovered state to DynamoDB with Optimistic Locking!
        updated_record = {
            "case_id": clean_id,
            "rail": "RAZORPAY",
            "currency": currency,
            "amount_minor": amount_minor,
            "payer_id": info["payer_token"],
            "payer_masked": info["payer_masked"],
            "rrn_utr": info["rrn_utr"],
            "gateway_status": new_status,
            "recovery_action_taken": chosen_action,
            "external_action_id": external_action_id,
            "retry_short_url": str(gateway_result.get("short_url") or ""),
            "discrepancy_code": "RECOVERED",
            "event_ts": info["created_ts"],
            "last_trace_id": trace_id,
        }
        ddb_meta: dict[str, Any] = {"saved": False}
        try:
            existing_case = dynamo_store.get_case(clean_id)
            exp_ver = int(existing_case["lock_version"]) if (existing_case and "lock_version" in existing_case) else None
            ddb_meta = dynamo_store.save_case(updated_record, expected_version=exp_ver)
        except dynamo_store.ConcurrencyConflictError as exc:
            IDEMPOTENCY_STORE.release(idempotency_key)
            return 409, {
                "ok": False,
                "error": "DYNAMODB_CONCURRENCY_CONFLICT",
                "message": str(exc),
                "trace_id": trace_id,
            }
        except Exception as exc:
            ddb_meta = {"saved": False, "warning": str(exc)[:160]}

        RECOVERY_HEAP.remove(clean_id)

        # Append immutable SHA-256 hash-linked entry to SQL ledger
        ledger_entry = None
        if ledger is not None:
            try:
                ledger_entry = ledger.append_entry(
                    trace_id=trace_id,
                    event_type="PAYMENT_RECOVERY_EXECUTED",
                    actor=actor,
                    mandate_id="MND_INR_RECOVERY",
                    case_id=clean_id,
                    rail="RAZORPAY",
                    currency=currency,
                    amount_minor=amount_minor,
                    verdict="ALLOW",
                    reason_code=chosen_action,
                    settlement_status=new_status.upper(),
                    payload={
                        "action": chosen_action,
                        "external_action_id": external_action_id,
                        "retry_short_url": gateway_result.get("short_url", ""),
                        "failed_hop": info["diagnosis"]["failed_hop"],
                        "payer_token": info["payer_token"],
                    },
                    external_action_id=external_action_id,
                    rrn_utr=info["rrn_utr"],
                )
            except Exception:
                ledger_entry = None

        result_payload = {
            "ok": True,
            "trace_id": trace_id,
            "case_id": clean_id,
            "executed_action": chosen_action,
            "previous_status": info["gateway_status"],
            "new_status": new_status,
            "amount_inr": info["amount_inr"],
            "currency": currency,
            "payer_token": info["payer_token"],
            "payer_masked": info["payer_masked"],
            "external_action_id": external_action_id,
            "retry_short_url": str(gateway_result.get("short_url") or ""),
            "dynamodb": ddb_meta,
            "ledger_entry_hash": (ledger_entry or {}).get("entry_hash", ""),
        }
        IDEMPOTENCY_STORE.commit(idempotency_key, result_payload)
        return 200, result_payload

    except UpstreamGatewayError as exc:
        IDEMPOTENCY_STORE.release(idempotency_key)
        return exc.http_status, {
            "ok": False,
            "trace_id": trace_id,
            "error": exc.error_code,
            "message": exc.message,
        }
    except Exception as exc:
        IDEMPOTENCY_STORE.release(idempotency_key)
        return 500, {
            "ok": False,
            "trace_id": trace_id,
            "error": "RECOVERY_ENGINE_ERROR",
            "message": str(exc),
        }
