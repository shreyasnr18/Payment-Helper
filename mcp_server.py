"""Live Payment Helper MCP Server (zero external dependencies).

Exposes the live AWS Lambda Payment Helper backend as standard Model Context
Protocol (MCP) tools over stdio so any MCP-compatible AI client (Claude Desktop,
Cursor, Antigravity, custom agents) can operate Payment Helper directly.

Usage:
    python mcp_server.py

Environment variables:
    PAYMENT_HELPER_URL  Live base URL (defaults to the deployed AWS Lambda URL)
    PAYMENT_HELPER_TIMEOUT  HTTP timeout in seconds (default: 20)
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_BASE_URL = "https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws"
BASE_URL = os.environ.get("PAYMENT_HELPER_URL", DEFAULT_BASE_URL).rstrip("/")
API_KEY = os.environ.get("PAYMENT_HELPER_API_KEY", "").strip()
TIMEOUT_SEC = int(os.environ.get("PAYMENT_HELPER_TIMEOUT", "20"))

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "health_check",
        "description": "Check whether the live Payment Helper AWS Lambda backend is online and responsive.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "sync_razorpay_payments",
        "description": "Sync the latest real payments and payment links from Razorpay into Payment Helper.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "list_unreached_payments",
        "description": "List payments that have not yet reached the college bank account.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "description": "Maximum number of payments to return (default 20).",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_payment_status",
        "description": "Look up a single payment by its UTR, Razorpay payment ID, or case ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "12-digit UTR, Razorpay payment ID (e.g. UEFwA3zAN4YMiz), or case ID.",
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "draft_bank_escalation",
        "description": "Draft an RBI T+5 (RBI/2019-20/67) bank escalation email for an unreached payment.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "payment_id": {"type": "string", "description": "Razorpay payment ID or case ID."},
                "amount": {"type": "number", "description": "Payment amount in INR."},
                "utr": {"type": "string", "description": "UTR or gateway reference number."},
                "student_name": {"type": "string", "description": "Student name (optional)."},
                "reason": {"type": "string", "description": "Issue summary (optional)."},
            },
            "required": ["payment_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_live_metrics",
        "description": "Fetch live runtime telemetry (HTTP status counts, latency, camera/voice/payment metrics).",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "diagnose_payment_hops",
        "description": "Run 18-hop UPI / Card Directed Graph BFS diagnosis on a payment ID to pinpoint exact broken hop and recommended recovery.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "case_id": {"type": "string", "description": "Razorpay payment ID (e.g. UEFwA3zAN4YMiz)."}
            },
            "required": ["case_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "execute_payment_recovery",
        "description": "Execute real Razorpay Test Mode payment recovery (auto-capture stuck authorized payment, auto-refund duplicate debit, or issue smart retry link).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "case_id": {"type": "string", "description": "Razorpay payment ID to recover."},
                "action": {
                    "type": "string",
                    "description": "AUTO, CAPTURE_ORPHANED_AUTHORIZED, REFUND_DUPLICATE_DEBIT, ISSUE_SMART_RETRY_LINK, or ESCALATE_NPCI_UDIR_TRACE",
                },
                "idempotency_key": {"type": "string", "description": "Unique idempotency key preventing double execution."},
            },
            "required": ["case_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_recovery_priority_queue",
        "description": "Fetch O(log n) Min-Heap prioritized queue of stuck payments ordered by deadline urgency and amount.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "reconcile_bank_statement",
        "description": "Gateway-independent Direct Bank UPI QR, NEFT, IMPS & RTGS passbook CSV reconciliation + fake receipt detection.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "statement_csv": {"type": "string", "description": "Bank account statement CSV text."},
                "claims": {"type": "array", "description": "List of student/parent fee claim objects."},
            },
            "required": ["statement_csv", "claims"],
            "additionalProperties": False,
        },
    },
    {
        "name": "sync_college_portal_bridge",
        "description": "Push verified recovered fee records directly into the School/College ERP Fee Table and signed callback webhook.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "items": {"type": "array", "description": "Verified fee records to mark PAID_RECOVERED in ERP."}
            },
            "required": ["items"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_sql_ledger_analytics",
        "description": "Run Hybrid SQL Window-Function Passbook Running Balance, Deduplication, Pivot, and Recursive CTE Chain Audit.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
]


def _http_json(method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    url = f"{BASE_URL}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json", "User-Agent": "PaymentHelper-MCP/2.0"}
    if API_KEY:
        headers["X-API-Key"] = API_KEY
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {"ok": True}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return {"ok": False, "http_status": exc.code, "error": body[:500]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def handle_tool_call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(args, dict):
        return {"ok": False, "error": "INVALID_ARGS"}

    if name == "health_check":
        if args:
            return {"ok": False, "error": "EXTRA_FIELDS_FORBIDDEN"}
        return _http_json("GET", "/api/health")

    if name == "sync_razorpay_payments":
        if args:
            return {"ok": False, "error": "EXTRA_FIELDS_FORBIDDEN"}
        return _http_json("GET", "/api/razorpay/sync")

    if name == "list_unreached_payments":
        if set(args.keys()) - {"limit"}:
            return {"ok": False, "error": "EXTRA_FIELDS_FORBIDDEN"}
        limit = max(1, min(50, int(args.get("limit", 20))))
        snap = _http_json("GET", "/api/v1/controller/snapshot")
        if snap.get("ok") is False:
            return snap
        rows = snap.get("queue_preview") or snap.get("cases") or []
        unreached = [
            r for r in rows
            if str(r.get("status", "")).upper() not in ("CLOSED", "MATCHED", "SETTLED", "RECONCILED")
        ]
        return {
            "ok": True,
            "total_unreached": len(unreached),
            "payments": unreached[:limit],
            "source": BASE_URL,
        }

    if name == "get_payment_status":
        if set(args.keys()) != {"query"}:
            return {"ok": False, "error": "EXTRA_FIELDS_FORBIDDEN"}
        q = str(args["query"]).strip()
        if not q:
            return {"ok": False, "error": "EMPTY_QUERY"}
        encoded = urllib.parse.quote(q, safe="")
        res = _http_json("GET", f"/api/v1/controller/utr-lookup?utr={encoded}")
        return res

    if name == "draft_bank_escalation":
        allowed = {"payment_id", "amount", "utr", "student_name", "reason"}
        if not set(args.keys()).issubset(allowed) or "payment_id" not in args:
            return {"ok": False, "error": "INVALID_OR_EXTRA_FIELDS"}
        pid = str(args["payment_id"]).strip()
        utr = str(args.get("utr") or pid).strip()
        amount = args.get("amount", 0)
        student = str(args.get("student_name") or "Student").strip()
        reason = str(args.get("reason") or "Payment debited at gateway but not credited to college bank account").strip()
        subject = f"[RBI T+5 Escalation] Uncredited Fee Payment | Ref: {utr} | ID: {pid}"
        body = (
            f"Dear Nodal Officer / Merchant Settlement Desk,\n\n"
            f"Under RBI circular RBI/2019-20/67 (Harmonisation of Turn Around Time for failed transactions), "
            f"please trace and confirm settlement status for the following payment:\n\n"
            f"- Payment ID: {pid}\n"
            f"- UTR / Reference: {utr}\n"
            f"- Amount (INR): {amount}\n"
            f"- Payer: {student}\n"
            f"- Issue: {reason}\n\n"
            f"Kindly share the bank credit confirmation or ARN/RRN trace within the stipulated T+5 window.\n\n"
            f"Regards,\nAccounts & Fee Reconciliation Desk\nPayment Helper"
        )
        return {
            "ok": True,
            "payment_id": pid,
            "utr": utr,
            "circular": "RBI/2019-20/67",
            "subject": subject,
            "draft_body": body,
            "note": "Draft only. No email was sent automatically.",
        }

    if name == "get_live_metrics":
        if args:
            return {"ok": False, "error": "EXTRA_FIELDS_FORBIDDEN"}
        return _http_json("GET", "/api/metrics/live")

    if name == "diagnose_payment_hops":
        if set(args.keys()) != {"case_id"}:
            return {"ok": False, "error": "EXTRA_FIELDS_FORBIDDEN"}
        cid = urllib.parse.quote(str(args["case_id"]).strip(), safe="")
        return _http_json("GET", f"/api/v1/recovery/diagnose?case_id={cid}")

    if name == "execute_payment_recovery":
        allowed = {"case_id", "action", "idempotency_key"}
        if not set(args.keys()).issubset(allowed) or "case_id" not in args:
            return {"ok": False, "error": "INVALID_OR_EXTRA_FIELDS"}
        return _http_json("POST", "/api/v1/recovery/execute", {
            "case_id": str(args["case_id"]).strip(),
            "action": str(args.get("action") or "AUTO").strip(),
            "idempotency_key": str(args.get("idempotency_key") or f"mcp_{args['case_id']}").strip(),
        })

    if name == "get_recovery_priority_queue":
        if args:
            return {"ok": False, "error": "EXTRA_FIELDS_FORBIDDEN"}
        return _http_json("GET", "/api/v1/recovery/priority-queue")

    if name == "reconcile_bank_statement":
        if set(args.keys()) != {"statement_csv", "claims"}:
            return {"ok": False, "error": "INVALID_OR_EXTRA_FIELDS"}
        return _http_json("POST", "/api/v1/rails/reconcile-statement", {
            "statement_csv": str(args["statement_csv"]),
            "claims": list(args["claims"]),
        })

    if name == "sync_college_portal_bridge":
        if set(args.keys()) != {"items"}:
            return {"ok": False, "error": "INVALID_OR_EXTRA_FIELDS"}
        return _http_json("POST", "/api/v1/bridge/sync-erp", {"items": list(args["items"])})

    if name == "get_sql_ledger_analytics":
        if args:
            return {"ok": False, "error": "EXTRA_FIELDS_FORBIDDEN"}
        return _http_json("GET", "/api/v1/ledger/sql-analytics")

    return {"ok": False, "error": f"UNKNOWN_TOOL:{name}"}


def run_status() -> None:
    def probe(name: str, args: dict[str, Any]) -> tuple[dict[str, Any], str]:
        t0 = time.perf_counter()
        out = handle_tool_call(name, args)
        ms = (time.perf_counter() - t0) * 1000
        return out, f"{ms:.0f}ms"

    h, h_ms = probe("health_check", {})
    m, m_ms = probe("get_live_metrics", {})
    u, u_ms = probe("list_unreached_payments", {"limit": 50})
    d, d_ms = probe("draft_bank_escalation", {"payment_id": "UEFwA3zAN4YMiz", "amount": 85000, "utr": "UEFwA3zAN4YMiz"})

    region = str(h.get("aws_region", "-"))
    h_st = "ok" if h.get("status") == "ok" else "err"
    m_st = "ok" if m.get("ok") is not False else "err"
    u_st = f"ok({u.get('total_unreached', 0)})" if u.get("ok") else "err"
    d_st = "ok" if d.get("ok") else "err"

    rows = [
        ("health_check",            "GET",   h_st,    h_ms,   region,  "/api/health"),
        ("sync_razorpay_payments",  "GET",   "ready", "-",    region,  "/api/razorpay/sync"),
        ("list_unreached_payments", "GET",   u_st,    u_ms,   region,  "/api/v1/controller/snapshot"),
        ("get_payment_status",      "GET",   "ready", "-",    region,  "/api/v1/controller/utr-lookup"),
        ("draft_bank_escalation",   "LOCAL", d_st,    d_ms,   "local", "RBI/2019-20/67"),
        ("get_live_metrics",        "GET",   m_st,    m_ms,   region,  "/api/metrics/live"),
        ("diagnose_payment_hops",   "GET",   "ready", "-",    region,  "/api/v1/recovery/diagnose"),
        ("execute_payment_recovery","POST",  "ready", "-",    region,  "/api/v1/recovery/execute"),
        ("get_recovery_priority_queue","GET","ready", "-",    region,  "/api/v1/recovery/priority-queue"),
    ]
    print(f"{'TOOL':<26}{'METHOD':<8}{'STATUS':<9}{'LATENCY':<9}{'REGION':<11}{'TARGET'}")
    for tool, method, st, lat, reg, target in rows:
        print(f"{tool:<26}{method:<8}{st:<9}{lat:<9}{reg:<11}{target}")


def main() -> None:
    if "--status" in sys.argv:
        run_status()
        return

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        req_id = msg.get("id")
        method = str(msg.get("method", ""))

        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "payment-helper-mcp", "version": "1.0.0"},
                },
            }
        elif method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}
        elif method == "tools/call":
            params = msg.get("params") or {}
            out = handle_tool_call(str(params.get("name", "")), params.get("arguments") or {})
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}],
                    "isError": not bool(out.get("ok", True)),
                },
            }
        elif method.startswith("notifications/"):
            continue
        else:
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {}}

        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
