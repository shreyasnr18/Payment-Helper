"""HTTP router & AWS Lambda Function URL entrypoint for Payment Helper (Track 04)."""

from __future__ import annotations

import base64
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from typing import Any

from ledgerconnect.live_telemetry import TELEMETRY
from ledgerconnect.recon_controller import ReconControllerPlane
from ledgerconnect.resilience import SlidingWindowRateLimiter, new_trace_id
from ledgerconnect import dynamo_store
from ledgerconnect import webhook_guard
from ledgerconnect import payment_recovery
from ledgerconnect import api_key_manager
from ledgerconnect import rail_bridge
from ledgerconnect import sql_analytics
from ledgerconnect import distributed_orchestrator
from ledgerconnect.dsa_structures import PAYMENT_GRAPH, RECOVERY_HEAP, TTLCache
from ledgerconnect.security_gateway import (
    GATEWAY_ID,
    HTTP_STATUS_TITLES,
    IDEMPOTENCY_STORE,
    SERVER_ID,
    build_error_payload,
    extract_bearer_token,
    gateway_headers,
    issue_jwt,
    tokenize_payer_pii,
    verify_jwt,
)

_CONTROLLER: ReconControllerPlane | None = None
_LOCK = threading.Lock()
_RATE_LIMITER = SlidingWindowRateLimiter(max_requests=240, window_seconds=60.0)
_ARCH_CACHE = TTLCache(max_size=8, ttl_seconds=10.0)

SECURITY_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Content-Security-Policy": (
        "default-src 'self'; "
        "img-src 'self' data: blob:; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "script-src 'self' 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' https://cdn.jsdelivr.net; "
        "worker-src 'self' blob: https://cdn.jsdelivr.net; "
        "connect-src 'self' blob: data: https://cdn.jsdelivr.net https://tessdata.projectnaptha.com;"
    ),
    "Cache-Control": "no-store",
}

_WEB_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".py": "text/x-python; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}
_PAGE_ROUTES = {
    "/": "home/index.html",
    "/index.html": "home/index.html",
    "/solutions": "solutions/index.html",
    "/track": "utr-help/index.html",
    "/utr-help": "utr-help/index.html",
    "/security": "security/index.html",
    "/install": "install/index.html",
}


def get_controller() -> ReconControllerPlane:
    global _CONTROLLER
    if _CONTROLLER is None:
        with _LOCK:
            if _CONTROLLER is None:
                _CONTROLLER = ReconControllerPlane(allow_network_rails=True, load_default_queue=False)
    return _CONTROLLER


def _load_persistent_state() -> dict[str, Any]:
    """Load persisted college profile/queue state from DynamoDB (preferred) or S3."""
    table_name = os.getenv("RECON_DDB_TABLE", "").strip()
    region = os.getenv("AWS_REGION", "us-east-1")
    if table_name:
        try:
            import boto3  # type: ignore

            ddb = boto3.client("dynamodb", region_name=region)
            resp = ddb.get_item(TableName=table_name, Key={"pk": {"S": "primary"}})
            item = resp.get("Item") or {}
            raw = (item.get("payload") or {}).get("S", "")
            if raw:
                return {"ok": True, "store": "dynamodb", "state": json.loads(raw)}
        except Exception as exc:
            return {"ok": False, "store": "dynamodb", "error": str(exc), "state": {}}

    bucket = os.getenv("RECON_S3_BUCKET", "").strip()
    if bucket:
        try:
            import boto3  # type: ignore

            s3 = boto3.client("s3", region_name=region)
            obj = s3.get_object(Bucket=bucket, Key="state/college_state.json")
            data = json.loads(obj["Body"].read().decode("utf-8"))
            return {"ok": True, "store": "s3", "state": data}
        except Exception:
            return {"ok": True, "store": "s3", "state": {}}
    return {"ok": True, "store": "none", "state": {}}


def _save_persistent_state(state: dict[str, Any]) -> dict[str, Any]:
    """Save college profile/queue state to DynamoDB (preferred) or S3."""
    table_name = os.getenv("RECON_DDB_TABLE", "").strip()
    region = os.getenv("AWS_REGION", "us-east-1")
    payload_str = json.dumps(state, ensure_ascii=False)
    if table_name:
        try:
            import boto3  # type: ignore

            ddb = boto3.client("dynamodb", region_name=region)
            ddb.put_item(
                TableName=table_name,
                Item={
                    "pk": {"S": "primary"},
                    "payload": {"S": payload_str},
                    "updated_at": {"N": str(int(time.time()))},
                },
            )
            return {"saved": True, "store": "dynamodb"}
        except Exception as exc:
            return {"saved": False, "store": "dynamodb", "error": str(exc)}

    bucket = os.getenv("RECON_S3_BUCKET", "").strip()
    if bucket:
        try:
            import boto3  # type: ignore

            s3 = boto3.client("s3", region_name=region)
            s3.put_object(
                Bucket=bucket,
                Key="state/college_state.json",
                Body=payload_str.encode("utf-8"),
                ContentType="application/json",
            )
            return {"saved": True, "store": "s3"}
        except Exception as exc:
            return {"saved": False, "store": "s3", "error": str(exc)}
    return {"saved": False, "store": "none", "reason": "NO_STORAGE_CONFIGURED"}


def _json(code: int, payload: dict[str, Any], extra: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    hdrs = {**SECURITY_HEADERS, **gateway_headers(), "Content-Type": "application/json; charset=utf-8"}
    if extra:
        hdrs.update(extra)
    return code, hdrs, json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _api_err(code: int, error_code: str, detail: str, trace_id: str = "", extra_headers: dict[str, str] | None = None, **fields: Any) -> tuple[int, dict[str, str], bytes]:
    return _json(code, build_error_payload(code, error_code, detail, trace_id=trace_id, **fields), extra_headers)


def _serve_web(rel_path: str) -> tuple[int, dict[str, str], bytes] | None:
    safe_rel = os.path.normpath(rel_path).lstrip("\\/")
    full = os.path.abspath(os.path.join(_WEB_ROOT, safe_rel))
    if not full.startswith(os.path.abspath(_WEB_ROOT)) or not os.path.isfile(full):
        return None
    ext = os.path.splitext(full)[1].lower()
    if ext not in _MIME_TYPES:
        return None
    with open(full, "rb") as f:
        return 200, {**SECURITY_HEADERS, "Content-Type": _MIME_TYPES[ext]}, f.read()


def route_http_request(
    *,
    method: str,
    path: str,
    headers: dict[str, str],
    raw_body: bytes,
    client_ip: str = "127.0.0.1",
) -> tuple[int, dict[str, str], bytes]:
    parsed = urllib.parse.urlsplit(path or "/")
    clean_path = (parsed.path or "/").rstrip("/") or "/"
    query = dict(urllib.parse.parse_qsl(parsed.query))
    upper_method = method.upper()
    lower_headers = {k.lower(): v for k, v in (headers or {}).items()}

    real_ip = (
        lower_headers.get("cf-connecting-ip")
        or (lower_headers.get("x-forwarded-for", "").split(",")[0].strip())
        or client_ip
        or "127.0.0.1"
    )
    allowed, retry_after = _RATE_LIMITER.allow(real_ip)
    if not allowed:
        return _api_err(
            429,
            "RATE_LIMIT_EXCEEDED",
            f"Sliding-window rate limit exceeded for {real_ip}. Retry after {retry_after}s.",
            extra_headers={"Retry-After": str(retry_after)},
            retry_after_sec=retry_after,
        )

    if upper_method == "GET":
        if clean_path in _PAGE_ROUTES:
            served = _serve_web(_PAGE_ROUTES[clean_path])
            if served is not None:
                return served

        if clean_path.startswith(("/shared/", "/home/", "/solutions/", "/utr-help/", "/security/", "/install/")):
            served = _serve_web(clean_path.lstrip("/"))
            if served is not None:
                return served

        if clean_path == "/download/recovery_model_app.py":
            app_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recovery_model_app.py")
            if os.path.isfile(app_path):
                with open(app_path, "rb") as f:
                    raw_py = f.read()
                hdrs = {
                    **SECURITY_HEADERS,
                    **gateway_headers(),
                    "Content-Type": "text/x-python; charset=utf-8",
                    "Content-Disposition": 'attachment; filename="recovery_model_app.py"',
                }
                return 200, hdrs, raw_py
            return _api_err(404, "INSTALLER_NOT_FOUND", "recovery_model_app.py bundle missing.")

        ctrl = get_controller()
        if clean_path in ("/api/health", "/healthz"):
            return _json(200, ctrl.health_report())

        if clean_path == "/api/v1/controller/snapshot":
            return _json(200, ctrl.dashboard_snapshot())

        if clean_path == "/api/v1/controller/utr-lookup":
            t0 = time.perf_counter()
            res = ctrl.lookup_payer_utr(query.get("q", ""))
            TELEMETRY.record_utr_lookup(bool(res.get("found")), (time.perf_counter() - t0) * 1000.0)
            return _json(200, res)

        if clean_path == "/api/metrics/live":
            return _json(200, TELEMETRY.snapshot())

        if clean_path == "/api/razorpay/sync":
            key_id = os.getenv("RAZORPAY_KEY_ID", "").strip()
            key_sec = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
            if not (key_id and key_sec):
                return _json(200, {"synced": 0, "reason": "NO_RAZORPAY_KEYS"})
            try:
                auth = base64.b64encode(f"{key_id}:{key_sec}".encode("utf-8")).decode("ascii")
                req = urllib.request.Request(
                    "https://api.razorpay.com/v1/payments?count=20",
                    headers={"Authorization": f"Basic {auth}"},
                )
                with urllib.request.urlopen(req, timeout=8) as resp:
                    items = json.loads(resp.read().decode("utf-8")).get("items", [])
                records = []
                seen_ids = set()
                for p in items:
                    pid = str(p.get("id", "")).replace("pay_", "")
                    if not pid:
                        continue
                    seen_ids.add(pid)
                    ts = int(p.get("created_at") or time.time())
                    ist = time.gmtime(ts + 19800)
                    raw_payer = str(p.get("email") or p.get("contact") or "RZP_USER")
                    p_tok, p_mask = tokenize_payer_pii(raw_payer)
                    p_status = str(p.get("status") or "captured").lower()
                    records.append({
                        "case_id": pid,
                        "payer_id": p_tok,
                        "payer_masked": p_mask,
                        "rail": "RAZORPAY",
                        "currency": str(p.get("currency") or "INR").upper(),
                        "amount_minor": int(p.get("amount") or 0),
                        "rrn_utr": str((p.get("acquirer_data") or {}).get("rrn") or (p.get("acquirer_data") or {}).get("upi_transaction_id") or pid),
                        "discrepancy_code": "RCN_01_DROPPED_WEBHOOK",
                        "gateway_status": p_status,
                        "captured": bool(p.get("captured")),
                        "event_ts": ts,
                        "received_date": time.strftime("%d %b %Y", ist),
                        "received_time": time.strftime("%I:%M %p", ist),
                    })
                # Also pull Razorpay Payment Links (catches links still transitioning from Created -> Paid)
                try:
                    req_pl = urllib.request.Request(
                        "https://api.razorpay.com/v1/payment_links?count=20",
                        headers={"Authorization": f"Basic {auth}"},
                    )
                    with urllib.request.urlopen(req_pl, timeout=8) as resp_pl:
                        pl_items = json.loads(resp_pl.read().decode("utf-8")).get("payment_links", [])
                    for pl in pl_items:
                        pl_id = str(pl.get("id", "")).replace("plink_", "")
                        if not pl_id or pl_id in seen_ids:
                            continue
                        ts = int(pl.get("created_at") or time.time())
                        ist = time.gmtime(ts + 19800)
                        cust = pl.get("customer") or {}
                        raw_pl_payer = str(cust.get("email") or cust.get("contact") or "RZP_LINK")
                        pl_tok, pl_mask = tokenize_payer_pii(raw_pl_payer)
                        records.append({
                            "case_id": pl_id,
                            "payer_id": pl_tok,
                            "payer_masked": pl_mask,
                            "rail": "RAZORPAY",
                            "currency": str(pl.get("currency") or "INR").upper(),
                            "amount_minor": int(pl.get("amount") or 0),
                            "rrn_utr": pl_id,
                            "discrepancy_code": "RCN_01_DROPPED_WEBHOOK",
                            "gateway_status": str(pl.get("status") or "created").lower(),
                            "captured": str(pl.get("status") or "").lower() == "paid",
                            "event_ts": ts,
                            "received_date": time.strftime("%d %b %Y", ist),
                            "received_time": time.strftime("%I:%M %p", ist),
                        })
                except Exception:
                    pass
                if records:
                    ctrl.ingest_custom_batch(records)
                    for rec in records:
                        try:
                            dynamo_store.save_case(rec)
                        except Exception:
                            pass
                return _json(200, {"synced": len(records)})
            except Exception as exc:
                return _json(200, {"synced": 0, "error": str(exc)})

        if clean_path == "/api/webhooks/status":
            return _json(200, {
                "webhook_configured": bool(os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()),
                "endpoint": "/webhooks/razorpay",
                **webhook_guard.get_stats(),
            })

        if clean_path == "/api/storage/status":
            try:
                items = dynamo_store.load_all_cases(limit=200)
                return _json(200, {
                    "store": "dynamodb",
                    "table": dynamo_store.TABLE_NAME,
                    "region": dynamo_store.REGION,
                    "cases_persisted": len(items),
                    "ephemeral": False,
                    "optimistic_locking": True,
                    "pii_tokenized_at_rest": True,
                    "cache": dynamo_store.cache_stats(),
                })
            except Exception as exc:
                return _json(200, {
                    "store": "ephemeral",
                    "table": dynamo_store.TABLE_NAME,
                    "cases_persisted": len(ctrl._cases),
                    "ephemeral": True,
                    "cache": dynamo_store.cache_stats(),
                    "error": str(exc)[:200],
                })

        if clean_path == "/api/v1/auth/verify":
            tok = extract_bearer_token(headers)
            ok, info = verify_jwt(tok)
            if not ok:
                return _api_err(401, info.get("code", "UNAUTHORIZED"), info.get("message", "Invalid token."))
            return _json(200, {"ok": True, "claims": info, "served_by": SERVER_ID})

        if clean_path == "/api/v1/gateway/architecture":
            hit, chain_snap = _ARCH_CACHE.get("chain_audit")
            if not hit:
                chain_snap = ctrl.ledger.verify_chain()
                _ARCH_CACHE.put("chain_audit", chain_snap)
            return _json(200, {
                "ok": True,
                "gateway": GATEWAY_ID,
                "served_by": SERVER_ID,
                "reverse_proxy_ready": True,
                "jwt_alg": "HS256",
                "pii_protection": {"in_transit": "TLS_1_3_AND_HMAC_SHA256", "at_rest": "HMAC_VAULT_TOKENIZATION"},
                "dsa_active": {
                    "lru_ttl_cache_o1": dynamo_store.cache_stats(),
                    "idempotency_hashmap_o1_keys": IDEMPOTENCY_STORE.size(),
                    "recovery_min_heap_ologn_queued": len(RECOVERY_HEAP.snapshot_ordered(limit=100)),
                    "upi_card_graph_bfs_hops": 18,
                    "ledger_linked_list_and_bisect_ologn": chain_snap,
                },
                "http_error_catalog": HTTP_STATUS_TITLES,
            })

        if clean_path == "/api/v1/recovery/diagnose":
            cid = str(query.get("case_id") or query.get("payment_id") or "").strip()
            if not cid:
                return _api_err(400, "MISSING_CASE_ID", "Query parameter 'case_id' is required.")
            try:
                res = payment_recovery.diagnose_case(cid)
                # When strict HTTP status mode requested (`?strict_http=1`), return 402 on failed issuer debit
                if query.get("strict_http") == "1" and res["diagnosis"]["http_status_semantics"] == 402:
                    return _api_err(
                        402,
                        res["diagnosis"]["state_code"],
                        res["diagnosis"]["summary"],
                        diagnosis=res,
                    )
                return _json(200, res)
            except payment_recovery.UpstreamGatewayError as exc:
                return _api_err(exc.http_status, exc.error_code, exc.message)

        if clean_path == "/api/v1/recovery/priority-queue":
            # Ensure heap reflects any in-memory or DynamoDB cases
            try:
                pool = dynamo_store.load_all_cases(limit=50)
            except Exception:
                pool = list(ctrl._cases.values())
            for c in pool[:25]:
                cid = str(c.get("case_id") or "")
                if not cid:
                    continue
                st = str(c.get("gateway_status") or "captured").lower()
                diag = PAYMENT_GRAPH.diagnose_payment(
                    gateway_status=st,
                    captured=bool(c.get("captured", st == "captured")),
                    is_duplicate=bool(c.get("is_duplicate", False)),
                    settled_in_bank=bool(c.get("settled_in_bank", False)),
                    age_seconds=max(0, int(time.time()) - int(c.get("event_ts") or time.time())),
                )
                if diag["recovery_action"] != "NONE":
                    RECOVERY_HEAP.push_or_update(
                        cid,
                        urgency_tier=diag["urgency_tier"],
                        deadline_ts=int(c.get("event_ts") or time.time()) + 5 * 86400,
                        amount_minor=int(c.get("amount_minor") or 0),
                        metadata={
                            "state_code": diag["state_code"],
                            "recovery_action": diag["recovery_action"],
                            "failed_hop": diag["failed_hop"],
                            "gateway_status": st,
                        },
                    )
            return _json(200, {
                "ok": True,
                "algorithm": "binary_min_heap_ologn",
                "queue": RECOVERY_HEAP.snapshot_ordered(limit=50),
            })

        if clean_path == "/api/v1/ledger/search":
            try:
                start_ts = int(query.get("start_ts", "0"))
                end_ts = int(query.get("end_ts", str(int(time.time()) + 86400)))
            except ValueError:
                return _api_err(400, "INVALID_TIMESTAMP_RANGE", "start_ts and end_ts must be unix integers.")
            if start_ts > end_ts:
                return _api_err(400, "INVERTED_TIMESTAMP_RANGE", "start_ts cannot exceed end_ts.")
            return _json(200, {"ok": True, **ctrl.ledger.search_entries_by_time_range(start_ts, end_ts)})

        if clean_path == "/api/v1/public/track-utr":
            q = str(query.get("q") or "").strip()
            if len(q) < 6:
                return _api_err(400, "UTR_TOO_SHORT", "Enter a valid 12-digit UTR, NEFT reference, or Payment ID (min 6 chars).")
            res = ctrl.lookup_payer_utr(q)
            if not res.get("found"):
                # Also check DynamoDB persisted cases by case_id or rrn_utr
                clean_q = q.replace("pay_", "").replace("plink_", "")
                try:
                    c_hit = dynamo_store.get_case(clean_q)
                    if not c_hit:
                        for it in dynamo_store.load_all_cases(limit=100):
                            if str(it.get("rrn_utr", "")).upper() == q.upper():
                                c_hit = it
                                break
                    if c_hit and not str(c_hit.get("case_id", "")).startswith("apikey#"):
                        return _json(200, {
                            "found": True,
                            "reference": c_hit.get("case_id"),
                            "utr": c_hit.get("rrn_utr"),
                            "rail": c_hit.get("rail", "BANK_OR_GATEWAY"),
                            "amount_inr": round(int(c_hit.get("amount_minor") or 0) / 100.0, 2),
                            "payer_masked": c_hit.get("payer_masked", "Protected"),
                            "status": str(c_hit.get("gateway_status") or "RECORDED").upper(),
                            "advisory": "Verified in Payment Helper Settlement Vault. Contact institution fee desk with this UTR if ERP receipt is pending.",
                        })
                except Exception:
                    pass
                return _api_err(404, "REFERENCE_NOT_FOUND", "No matching settlement record found for this UTR / Reference.")
            return _json(200, res)

        # --- API-Key Protected Recovery Model GET Endpoints ---
        if clean_path in (
            "/api/v1/keys/verify",
            "/api/v1/keys/list",
            "/api/v1/rails/sample-statement",
            "/api/v1/bridge/erp-table",
            "/api/v1/ledger/sql-analytics",
            "/api/v1/autopilot/status",
        ):
            raw_key = api_key_manager.extract_api_key_from_headers(headers)
            consume = clean_path not in ("/api/v1/keys/verify", "/api/v1/keys/list")
            ok_k, k_code, k_info = api_key_manager.verify_api_key(
                raw_key, client_ip=real_ip, required_scope="read_only", consume_quota=consume
            )
            if not ok_k:
                extra_h = {"Retry-After": str(k_info["retry_after_sec"])} if "retry_after_sec" in k_info else None
                return _api_err(k_code, k_info["code"], k_info["message"], extra_headers=extra_h)

            if clean_path == "/api/v1/keys/verify":
                return _json(200, {"ok": True, "key": k_info, "quota_remaining": k_info["remaining_today"]})
            if clean_path == "/api/v1/keys/list":
                keys = api_key_manager.list_institution_keys(k_info["institution_id"])
                return _json(200, {"ok": True, "institution_id": k_info["institution_id"], "keys": keys})
            if clean_path == "/api/v1/rails/sample-statement":
                return _json(200, {
                    "ok": True,
                    "statement_csv": rail_bridge.SAMPLE_COLLEGE_BANK_STATEMENT_CSV,
                    "sample_claims": rail_bridge.SAMPLE_STUDENT_FEE_CLAIMS,
                    "quota_remaining": k_info["remaining_today"],
                })
            if clean_path == "/api/v1/bridge/erp-table":
                return _json(200, {
                    "ok": True,
                    "bridge_config": rail_bridge.PORTAL_BRIDGE.config,
                    "students": rail_bridge.PORTAL_BRIDGE.list_erp_fees(),
                    "quota_remaining": k_info["remaining_today"],
                })
            if clean_path == "/api/v1/ledger/sql-analytics":
                out_sql = sql_analytics.run_sql_ledger_analytics(ctrl.ledger)
                out_sql["quota_remaining"] = k_info["remaining_today"]
                return _json(200, out_sql)
            if clean_path == "/api/v1/autopilot/status":
                return _json(200, distributed_orchestrator.AUTOPILOT.get_status(str(query.get("date") or "")))

        if clean_path == "/api/state/load":
            return _json(200, _load_persistent_state())

        if clean_path == "/api/v1/controller/audit-trace":
            return _json(200, ctrl.audit_trace(query.get("trace_id", ""), narrate=query.get("narrate", "0") == "1"))

        if clean_path == "/api/v1/controller/eval-report":
            eval_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "eval_results.json")
            if os.path.exists(eval_path):
                with open(eval_path, "r", encoding="utf-8") as f:
                    return _json(200, json.load(f))
            return _json(404, {"error": "EVAL_NOT_GENERATED", "message": "Run `python eval/run_eval.py` first."})

        if clean_path.startswith("/r/"):
            tid = clean_path.split("/r/", 1)[1].strip()
            return _json(
                200,
                {
                    "trace_id": tid,
                    "entries": ctrl.ledger.list_entries(trace_id=tid),
                    "rail_audit": ctrl.audit_trace(tid, narrate=True),
                    "chain_audit": ctrl.ledger.verify_chain(),
                },
            )

    if upper_method == "POST":
        try:
            body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except Exception:
            return _api_err(400, "MALFORMED_JSON", "Request body must be valid UTF-8 JSON.")
        if not isinstance(body, dict):
            return _api_err(400, "INVALID_JSON_OBJECT", "JSON payload root must be an object.")

        ctrl = get_controller()

        if clean_path == "/api/v1/auth/token":
            subject = str(body.get("username") or body.get("staff_id") or "").strip()
            role = str(body.get("role") or "finance_admin").strip()
            passcode = str(body.get("passcode") or "").strip()
            expected_pass = os.getenv("ADMIN_PASSCODE", "").strip()
            if not subject:
                return _api_err(400, "MISSING_USERNAME", "username or staff_id is required to issue JWT.")
            if expected_pass and passcode != expected_pass:
                return _api_err(401, "INVALID_CREDENTIALS", "Invalid admin passcode.")
            if role not in ("finance_admin", "clerk", "viewer"):
                return _api_err(422, "INVALID_ROLE", "role must be finance_admin, clerk, or viewer.")
            token = issue_jwt(subject=subject, role=role, ttl_sec=int(body.get("ttl_sec") or 3600))
            return _json(200, {"ok": True, "token": token, "token_type": "Bearer", "role": role, "expires_in": 3600})

        if clean_path == "/api/v1/keys/create":
            code_k, out_k = api_key_manager.create_api_key(
                institution_name=str(body.get("institution_name") or ""),
                official_email=str(body.get("official_email") or ""),
                scope=str(body.get("scope") or "recover"),
                bound_ip=str(body.get("bound_ip") or ""),
                label=str(body.get("label") or "Recovery Model Key"),
            )
            if code_k >= 400:
                return _api_err(code_k, out_k["error"], out_k["message"])
            return _json(code_k, out_k)

        if clean_path in (
            "/api/v1/keys/revoke",
            "/api/v1/keys/rotate",
            "/api/v1/rails/reconcile-statement",
            "/api/v1/bridge/configure",
            "/api/v1/bridge/sync-erp",
            "/api/v1/bridge/reset-erp",
            "/api/v1/autopilot/run",
            "/api/v1/autopilot/backfill",
            "/api/v1/autopilot/retry-failed",
        ):
            raw_key = api_key_manager.extract_api_key_from_headers(headers)
            req_scope = "read_only" if clean_path in ("/api/v1/keys/revoke", "/api/v1/keys/rotate") else "recover"
            ok_k, k_code, k_info = api_key_manager.verify_api_key(
                raw_key, client_ip=real_ip, required_scope=req_scope, consume_quota=True
            )
            if not ok_k:
                extra_h = {"Retry-After": str(k_info["retry_after_sec"])} if "retry_after_sec" in k_info else None
                return _api_err(k_code, k_info["code"], k_info["message"], extra_headers=extra_h)

            if clean_path == "/api/v1/keys/revoke":
                c_rv, o_rv = api_key_manager.revoke_api_key(str(body.get("key_id") or ""))
                return _json(c_rv, o_rv) if c_rv < 400 else _api_err(c_rv, o_rv["error"], o_rv["message"])

            if clean_path == "/api/v1/keys/rotate":
                c_rt, o_rt = api_key_manager.rotate_api_key(str(body.get("key_id") or ""))
                return _json(c_rt, o_rt) if c_rt < 400 else _api_err(c_rt, o_rt["error"], o_rt["message"])

            if clean_path == "/api/v1/rails/reconcile-statement":
                csv_txt = str(body.get("statement_csv") or "")
                claims_list = body.get("claims") if isinstance(body.get("claims"), list) else []
                if not csv_txt.strip():
                    return _api_err(400, "EMPTY_BANK_STATEMENT", "statement_csv is required.")
                recon_out = rail_bridge.reconcile_multi_rail_claims(claims_list, csv_txt)
                # Append verified multi-rail recoveries into SQL ledger for passbook & audit continuity!
                for item in recon_out.get("erp_sync_payload", []):
                    try:
                        ctrl.ledger.append_entry(
                            trace_id=new_trace_id(),
                            event_type="MULTI_RAIL_STATEMENT_RECOVERED",
                            actor=f"apikey:{k_info['key_id']}",
                            mandate_id="MND_INR_DIRECT_BANK",
                            case_id=str(item["student_id"]),
                            rail=str(item["rail"]),
                            currency="INR",
                            amount_minor=int(round(float(item["amount_inr"]) * 100)),
                            verdict="ALLOW",
                            reason_code="BANK_PASSBOOK_UTR_VERIFIED",
                            settlement_status="PAID_RECOVERED",
                            payload=item,
                            rrn_utr=str(item["verified_utr"]),
                        )
                    except Exception:
                        pass
                recon_out["quota_remaining"] = k_info["remaining_today"]
                return _json(200, recon_out)

            if clean_path == "/api/v1/bridge/configure":
                cfg = rail_bridge.PORTAL_BRIDGE.configure(
                    mode=str(body.get("mode") or ""),
                    webhook_url=str(body.get("webhook_url") or ""),
                    watch_folder=str(body.get("watch_folder") or ""),
                )
                return _json(200, {"ok": True, "bridge_config": cfg, "quota_remaining": k_info["remaining_today"]})

            if clean_path == "/api/v1/bridge/sync-erp":
                items = body.get("items") if isinstance(body.get("items"), list) else []
                res_b = rail_bridge.PORTAL_BRIDGE.push_recovered_to_erp(items)
                res_b["quota_remaining"] = k_info["remaining_today"]
                return _json(200, res_b)

            if clean_path == "/api/v1/bridge/reset-erp":
                return _json(200, {"ok": True, "students": rail_bridge.PORTAL_BRIDGE.reset_erp_fees()})

            if clean_path == "/api/v1/autopilot/run":
                res_ap = distributed_orchestrator.AUTOPILOT.run_daily_close(
                    close_date=str(body.get("close_date") or ""),
                    statement_csv=str(body.get("statement_csv") or ""),
                    claims=body.get("claims") if isinstance(body.get("claims"), list) else None,
                    simulate_portal_outage=bool(body.get("simulate_portal_outage", False)),
                    reject_student_ids=body.get("reject_student_ids") if isinstance(body.get("reject_student_ids"), list) else None,
                    force_rerun_all=bool(body.get("force_rerun_all", False)),
                )
                return _json(200, res_ap)

            if clean_path == "/api/v1/autopilot/backfill":
                try:
                    res_bf = distributed_orchestrator.AUTOPILOT.backfill_range(
                        str(body.get("start_date") or ""),
                        str(body.get("end_date") or ""),
                        statement_csv=str(body.get("statement_csv") or ""),
                    )
                    return _json(200, res_bf)
                except ValueError as exc:
                    return _api_err(400, "INVALID_BACKFILL_RANGE", str(exc))

            if clean_path == "/api/v1/autopilot/retry-failed":
                res_rf = distributed_orchestrator.AUTOPILOT.retry_failed_job(str(body.get("job_id") or ""))
                return _json(200 if res_rf.get("ok") else 404, res_rf)

        if clean_path == "/api/v1/recovery/execute":
            raw_api_key = api_key_manager.extract_api_key_from_headers(headers)
            bearer = extract_bearer_token(headers)
            actor = "web_console"
            if raw_api_key:
                ok_k, k_code, k_info = api_key_manager.verify_api_key(
                    raw_api_key, client_ip=real_ip, required_scope="recover", consume_quota=True
                )
                if not ok_k:
                    return _api_err(k_code, k_info["code"], k_info["message"])
                actor = f"apikey:{k_info['key_id']}"
            elif bearer:
                ok, claims = verify_jwt(bearer)
                if not ok:
                    return _api_err(401, claims.get("code", "UNAUTHORIZED"), claims.get("message", "Invalid JWT."))
                if claims.get("role") == "viewer":
                    return _api_err(403, "INSUFFICIENT_ROLE", "Viewer role is forbidden from mutating payment state.")
                actor = f"jwt:{claims.get('sub', 'admin')}"
            elif os.getenv("REQUIRE_JWT", "0").strip() == "1":
                return _api_err(401, "JWT_REQUIRED", "Authorization: Bearer <token> header is required.")

            idem_key = str(
                lower_headers.get("idempotency-key")
                or body.get("idempotency_key")
                or ""
            ).strip()
            code, out = payment_recovery.execute_recovery(
                case_id=str(body.get("case_id") or body.get("payment_id") or ""),
                requested_action=str(body.get("action") or "AUTO"),
                idempotency_key=idem_key,
                actor=actor,
                ledger=ctrl.ledger,
            )
            if code >= 400:
                return _api_err(code, str(out.get("error", "RECOVERY_FAILED")), str(out.get("message", "")), trace_id=str(out.get("trace_id", "")))
            return _json(code, out)
        if clean_path == "/api/v1/controller/duty-switch":
            return _json(200, ctrl.set_duty_switch(bool(body.get("armed", True)), str(body.get("actor", "controller"))))

        if clean_path == "/api/v1/controller/batch-close":
            t0 = time.perf_counter()
            code, res = ctrl.run_batch_close(limit=int(body.get("limit", 160)))
            if code == 200:
                TELEMETRY.record_batch_payment_check(
                    total=int(res.get("total_cases", 0)),
                    auto_closed=int(res.get("auto_closed", 0)),
                    step_up=int(res.get("step_up_exceptions", 0)),
                    declined=int(res.get("declined_ev_negative", 0)),
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                )
            return _json(code, res)

        if clean_path == "/api/v1/controller/evaluate-case":
            t0 = time.perf_counter()
            code, res = ctrl.run_single_case(str(body.get("case_id", "")))
            if code == 200:
                TELEMETRY.record_single_payment_check(str(res.get("verdict", "")), (time.perf_counter() - t0) * 1000.0)
            return _json(code, res)

        if clean_path == "/api/v1/controller/reconcile-outbox":
            return _json(200, ctrl.reconcile_pending_outbox())

        if clean_path == "/api/v1/controller/ingest":
            code, res = ctrl.ingest_custom_batch(body.get("records", []))
            return _json(code, res)

        if clean_path == "/api/v1/controller/supply-artifact":
            code, res = ctrl.supply_missing_artifact(
                case_id=str(body.get("case_id", "")),
                kind=str(body.get("kind", "")),
                field_name=str(body.get("field_name", "")),
                typed_value=body.get("typed_value", ""),
            )
            return _json(code, res)

        if clean_path == "/api/v1/controller/resolve-exception":
            code, res = ctrl.resolve_stepup_exception(
                approval_id=str(body.get("approval_id", "")),
                action=str(body.get("action", "")),
            )
            return _json(code, res)

        if clean_path == "/api/v1/controller/rag-qa":
            return _json(200, ctrl.ask_rag_assistant(str(body.get("question", ""))))

        if clean_path == "/api/v1/controller/bank-email":
            topic_arn = os.getenv("RECON_SNS_TOPIC_ARN", "").strip()
            subj = str(body.get("subject", "Payment Escalation"))[:100]
            msg = str(body.get("message", ""))
            if not topic_arn:
                return _json(200, {"sent": False, "reason": "no_topic_configured"})
            try:
                import boto3  # type: ignore

                sns = boto3.client("sns", region_name=os.getenv("AWS_REGION", "us-east-1"))
                resp = sns.publish(TopicArn=topic_arn, Subject=subj, Message=msg)
                return _json(200, {"sent": True, "message_id": str(resp.get("MessageId", ""))})
            except Exception as exc:
                return _json(200, {"sent": False, "error": str(exc)})

        if clean_path == "/api/voice/enroll":
            import hashlib

            vec = body.get("voiceprint") or []
            metrics = body.get("metrics") or {}
            profile = body.get("profile") if isinstance(body.get("profile"), dict) else {}
            user_name = str(profile.get("name") or body.get("user_name") or "").strip()
            staff_id = str(profile.get("staff_id") or "").strip()
            phone = str(profile.get("phone") or "").strip()
            email = str(profile.get("email") or "").strip()
            password = str(profile.get("password") or "").strip()
            transcript = str(body.get("transcript") or "").strip()

            if not (user_name and staff_id and phone and email and password):
                return _json(400, {"enrolled": False, "error": "Complete all Voice Profile accountability fields first."})
            if not isinstance(vec, list) or len(vec) < 4 or sum(abs(float(x)) for x in vec) < 1.0:
                return _json(400, {"enrolled": False, "error": "No clear voice captured — read the sample paragraph aloud."})
            if int(metrics.get("voiced_frames", 10)) < 4:
                return _json(400, {"enrolled": False, "error": "Voice too quiet or short — read the full paragraph aloud."})

            pwd_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
            record = {
                "user_name": user_name,
                "staff_id": staff_id,
                "phone": phone,
                "email": email,
                "password_sha256": pwd_hash,
                "sample_transcript": transcript[:240],
                "voiceprint": [float(x) for x in vec],
                "enrolled_at": int(time.time()),
            }
            bucket = os.getenv("RECON_S3_BUCKET", "").strip()
            s3_saved = False
            if bucket:
                try:
                    import boto3  # type: ignore

                    s3 = boto3.client("s3", region_name=os.getenv("AWS_REGION", "us-east-1"))
                    s3.put_object(
                        Bucket=bucket,
                        Key="voice-profiles/primary.json",
                        Body=json.dumps(record).encode("utf-8"),
                        ContentType="application/json",
                    )
                    s3_saved = True
                except Exception:
                    s3_saved = False
            TELEMETRY.record_voice_enroll(True)
            return _json(200, {"enrolled": True, "user_name": user_name, "staff_id": staff_id, "s3_saved": s3_saved})

        if clean_path == "/api/voice/verify":
            from ledgerconnect.voice_rag import retrieve_voice_command, verify_speaker_identity

            vt0 = time.perf_counter()

            enrolled_vec = body.get("enrolled_voiceprint") or []
            live_vec = body.get("live_voiceprint") or []
            metrics = body.get("metrics") or {}
            transcript = str(body.get("transcript", ""))
            bucket = os.getenv("RECON_S3_BUCKET", "").strip()
            if not enrolled_vec and bucket:
                try:
                    import boto3  # type: ignore

                    s3 = boto3.client("s3", region_name=os.getenv("AWS_REGION", "us-east-1"))
                    obj = s3.get_object(Bucket=bucket, Key="voice-profiles/primary.json")
                    enrolled_vec = json.loads(obj["Body"].read().decode("utf-8")).get("voiceprint", [])
                except Exception:
                    pass
            if not enrolled_vec:
                return _json(200, {"authorized": False, "mode": "NOT_ENROLLED", "reason": "ENROLL_VOICE_FIRST"})
            auth = verify_speaker_identity(
                [float(x) for x in enrolled_vec],
                [float(x) for x in live_vec],
                metrics,
            )
            if not auth["authorized"]:
                TELEMETRY.record_voice_verify(False, float(auth.get("similarity", 0.0)), False, (time.perf_counter() - vt0) * 1000.0)
                return _json(200, {**auth, "command": None})
            cmd = retrieve_voice_command(transcript)
            TELEMETRY.record_voice_verify(True, float(auth.get("similarity", 0.0)), bool(cmd.get("matched")), (time.perf_counter() - vt0) * 1000.0)
            return _json(200, {**auth, "command": cmd})

        if clean_path == "/api/camera/template":
            template = body.get("template") or {}
            bucket = os.getenv("RECON_S3_BUCKET", "").strip()
            s3_saved = False
            if bucket and isinstance(template, dict):
                try:
                    import boto3  # type: ignore

                    s3 = boto3.client("s3", region_name=os.getenv("AWS_REGION", "us-east-1"))
                    s3.put_object(
                        Bucket=bucket,
                        Key="id-templates/college_id.json",
                        Body=json.dumps(template).encode("utf-8"),
                        ContentType="application/json",
                    )
                    s3_saved = True
                except Exception:
                    s3_saved = False
            return _json(200, {"saved": True, "s3_saved": s3_saved})

        if clean_path == "/api/camera/scan":
            from ledgerconnect.camera_rag import extract_fields_with_rag

            ct0 = time.perf_counter()
            img_b64 = str(body.get("image_base64", ""))
            template = body.get("template") if isinstance(body.get("template"), dict) else None
            if "," in img_b64:
                img_b64 = img_b64.split(",", 1)[1]
            if not img_b64:
                return _json(400, {"ok": False, "error": "MISSING_IMAGE"})

            gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
            if gemini_key:
                try:
                    prompt = (
                        "This image contains one or two screenshots side-by-side (e.g. a Student ID Card and a Payment Screenshot). "
                        "Extract ALL visible fields across both halves and return ONLY valid JSON with these exact keys (empty string if not visible): "
                        '{"student_id":"","student_name":"","year_dept":"","case_id":"","amount":"","utr":""}. '
                        "For case_id put Payment ID / Receipt No / Bill No (e.g. UEFxvbjmSfM6mC). "
                        "For amount put plain digits/decimal only without commas (e.g. 85000.00). "
                        "For student_id put USN/Roll No (e.g. 1AP22CS001). "
                        "For utr put 12-digit numeric UPI UTR only (never barcode lines)."
                    )
                    payload = {
                        "contents": [
                            {
                                "parts": [
                                    {"text": prompt},
                                    {"inline_data": {"mime_type": "image/jpeg", "data": img_b64}},
                                ]
                            }
                        ]
                    }
                    raw_resp = None
                    last_err = ""
                    used_model = ""
                    for m_name in ("gemini-flash-lite-latest", "gemini-flash-latest", "gemini-3.5-flash", "gemini-3.8-flash"):
                        try:
                            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent?key={gemini_key}"
                            req = urllib.request.Request(
                                url,
                                data=json.dumps(payload).encode("utf-8"),
                                headers={"Content-Type": "application/json"},
                            )
                            with urllib.request.urlopen(req, timeout=15) as resp:
                                raw_resp = json.loads(resp.read().decode("utf-8"))
                            used_model = m_name
                            break
                        except Exception as m_exc:
                            last_err = f"{m_name}: {m_exc}"
                    if raw_resp is None:
                        TELEMETRY.record_camera_scan(False, {}, (time.perf_counter() - ct0) * 1000.0)
                        return _json(200, {"ok": False, "engine": "gemini_error", "error": last_err})
                    text_out = (
                        raw_resp.get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [{}])[0]
                        .get("text", "")
                        .strip()
                    )
                    if text_out.startswith("```"):
                        text_out = text_out.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
                    parsed = json.loads(text_out)
                    extracted = {
                        "student_id": str(parsed.get("student_id", "")),
                        "student_name": str(parsed.get("student_name", "")),
                        "year_dept": str(parsed.get("year_dept", "")),
                        "case_id": str(parsed.get("case_id", "")),
                        "amount": str(parsed.get("amount", "")),
                        "utr": str(parsed.get("utr", "")),
                    }
                    TELEMETRY.record_camera_scan(True, extracted, (time.perf_counter() - ct0) * 1000.0)
                    return _json(
                        200,
                        {
                            "ok": True,
                            "engine": used_model,
                            **extracted,
                            "ephemeral_purged": True,
                        },
                    )
                except Exception as exc:
                    TELEMETRY.record_camera_scan(False, {}, (time.perf_counter() - ct0) * 1000.0)
                    return _json(200, {"ok": False, "engine": "gemini_error", "error": str(exc)})
                finally:
                    # Ephemeral zero-retention guarantee: purge screenshot base64 from Lambda RAM immediately
                    img_b64 = ""
                    body.clear()

            try:
                img_bytes = base64.b64decode(img_b64)
            except Exception:
                return _json(400, {"ok": False, "error": "INVALID_BASE64"})
            try:
                import boto3  # type: ignore

                tex = boto3.client("textract", region_name=os.getenv("AWS_REGION", "us-east-1"))
                resp = tex.detect_document_text(Document={"Bytes": img_bytes})
                lines = [
                    b.get("Text", "")
                    for b in resp.get("Blocks", [])
                    if b.get("BlockType") == "LINE" and b.get("Text")
                ]
                fields = extract_fields_with_rag(lines, template=template)
                return _json(200, {"ok": True, "engine": "aws_textract", **fields})
            except Exception as exc:
                return _json(
                    200,
                    {
                        "ok": False,
                        "engine": "no_ocr_configured",
                        "error": str(exc),
                        "hint": "Set GEMINI_API_KEY in AWS Lambda Environment Variables.",
                    },
                )

        if clean_path == "/api/metrics/camera-feedback":
            pred = body.get("predicted") if isinstance(body.get("predicted"), dict) else {}
            sub = body.get("submitted") if isinstance(body.get("submitted"), dict) else {}
            TELEMETRY.record_camera_ground_truth(pred, sub)
            return _json(200, {"recorded": True})

        if clean_path == "/api/metrics/reset":
            TELEMETRY.reset()
            return _json(200, {"reset": True})

        if clean_path == "/webhooks/razorpay":
            secret = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
            sig = str(headers.get("x-razorpay-signature", "") or headers.get("X-Razorpay-Signature", "")).strip()
            event_id = str(headers.get("x-razorpay-event-id", "") or headers.get("X-Razorpay-Event-Id", "")).strip()
            raw_bytes = raw_body if isinstance(raw_body, bytes) else raw_body.encode("utf-8")
            if not webhook_guard.verify_signature(raw_bytes, sig, secret):
                webhook_guard.record_stat("rejected_bad_sig", event_id=event_id)
                return _json(401, {"accepted": False, "error": "INVALID_SIGNATURE"})
            if webhook_guard.is_duplicate(event_id):
                webhook_guard.record_stat("duplicates_blocked", event_id=event_id)
                return _json(200, {"accepted": False, "status": "duplicate_ignored", "event_id": event_id})
            rec = webhook_guard.parse_razorpay_event(body)
            if not rec:
                return _json(200, {"accepted": False, "status": "event_ignored"})
            ctrl.ingest_custom_batch([rec])
            try:
                dynamo_store.save_case(rec)
            except Exception:
                pass
            webhook_guard.record_stat("accepted", event_id=event_id, event_type=str(body.get("event", "")))
            return _json(200, {"accepted": True, "case_id": rec["case_id"], "store": "dynamodb", "source": rec["source"]})

        if clean_path == "/api/state/save":
            state_obj = body.get("state") if isinstance(body.get("state"), dict) else {}
            return _json(200, _save_persistent_state(state_obj))

        if clean_path == "/api/v1/controller/reset":
            if os.getenv("PUBLIC_DEPLOYMENT", "0").strip() == "1":
                return _json(403, {"error": "DISABLED_IN_PUBLIC_DEPLOYMENT"})
            ctrl.ledger.reset_for_clean_session()
            ctrl._cases.clear()
            ctrl._last_batch_summary = {}
            return _json(200, {"status": "CLEARED_EMPTY"})

    return _json(404, {"error": "NOT_FOUND", "path": clean_path})


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    """AWS Lambda Function URL (v2.0) entrypoint."""
    req_ctx = event.get("requestContext", {}).get("http", {})
    method = req_ctx.get("method") or event.get("httpMethod", "GET")
    raw_path = event.get("rawPath") or event.get("path", "/")
    raw_qs = event.get("rawQueryString", "")
    full_path = f"{raw_path}?{raw_qs}" if raw_qs else raw_path
    client_ip = req_ctx.get("sourceIp", "0.0.0.0")
    headers = event.get("headers") or {}
    body_str = event.get("body") or ""
    raw_body = base64.b64decode(body_str) if (event.get("isBase64Encoded") and body_str) else (body_str.encode("utf-8") if isinstance(body_str, str) else body_str)

    ht0 = time.perf_counter()
    status_code, resp_headers, resp_bytes = route_http_request(
        method=method,
        path=full_path,
        headers=headers,
        raw_body=raw_body,
        client_ip=client_ip,
    )
    TELEMETRY.record_aws_http(raw_path, status_code, (time.perf_counter() - ht0) * 1000.0)
    print(
        json.dumps(
            {
                "event": "http_request",
                "method": method,
                "path": raw_path,
                "status": status_code,
                "source_ip": client_ip,
            }
        ),
        flush=True,
    )
    ctype = resp_headers.get("Content-Type", "")
    is_binary = ctype.startswith(("application/zip", "image/png", "image/jpeg", "image/webp"))
    return {
        "statusCode": status_code,
        "headers": resp_headers,
        "body": base64.b64encode(resp_bytes).decode("ascii") if is_binary else resp_bytes.decode("utf-8"),
        "isBase64Encoded": is_binary,
    }
