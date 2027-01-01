"""Comprehensive Unit & Integration Tests for Production Payment Helper Architecture:
- HS256 JWT Auth & RBAC (401 / 403)
- At-Rest Tokenization Vault (PCI/RBI PII scrubbing)
- Coordinated HTTP 400, 401, 402, 403, 404, 409, 422, 429, 502, 503, 504 errors
- 5 DSAs: O(1) TTLCache, O(1) Idempotency Hash Map, O(log n) Min-Heap, O(V+E) 18-Hop BFS Graph,
  SHA-256 Hash-Linked List + O(log n) Binary Search (bisect)
- DynamoDB Optimistic Locking Concurrency Control (ConditionalCheckFailedException -> 409)
- Real Razorpay Recovery Engine (Auto-Capture, Auto-Refund, Smart Retry Link, NPCI UDIR Trace)
- Signed Webhook Guard & MCP Server schema validation
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import unittest
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

from lambda_handler import route_http_request
from ledgerconnect import dynamo_store, payment_recovery, webhook_guard
from ledgerconnect.dsa_structures import PAYMENT_GRAPH, RecoveryPriorityHeap, TTLCache
from ledgerconnect.recon_ledger import AppendOnlyReconLedger
from ledgerconnect.resilience import CircuitBreaker, SlidingWindowRateLimiter, retry_with_backoff
from ledgerconnect.security_gateway import (
    IdempotencyRegistry,
    issue_jwt,
    lookup_token_masked,
    mask_sensitive_identifier,
    tokenize_payer_pii,
    verify_jwt,
)
import mcp_server


class TestProductionArchitecture(unittest.TestCase):
    def test_01_jwt_auth_and_tamper_detection(self) -> None:
        tok = issue_jwt("staff_01", role="finance_admin", ttl_sec=600)
        ok, claims = verify_jwt(tok)
        self.assertTrue(ok)
        self.assertEqual(claims["sub"], "staff_01")
        self.assertEqual(claims["role"], "finance_admin")

        # Tampered payload or signature must fail 401
        parts = tok.split(".")
        tampered = f"{parts[0]}.{parts[1]}.AAAA{parts[2][4:]}"
        ok2, err2 = verify_jwt(tampered)
        self.assertFalse(ok2)
        self.assertIn("JWT", err2["code"])

        ok3, _ = verify_jwt("not-a-jwt")
        self.assertFalse(ok3)

    def test_02_tokenization_at_rest_never_exposes_raw_pii(self) -> None:
        tok1, mask1 = tokenize_payer_pii("arjun.rao@college.edu")
        self.assertTrue(tok1.startswith("tok_payer_"))
        self.assertNotIn("arjun.rao", tok1)
        self.assertEqual(mask1, "a***@college.edu")
        self.assertEqual(lookup_token_masked(tok1), "a***@college.edu")

        tok2, mask2 = tokenize_payer_pii("+919876543210")
        self.assertTrue(tok2.startswith("tok_payer_"))
        self.assertEqual(mask2, "+**3210")

        # Deterministic token for duplicate matching without storing raw PII
        tok1_again, _ = tokenize_payer_pii("ARJUN.RAO@college.edu")
        self.assertEqual(tok1, tok1_again)
        self.assertEqual(mask_sensitive_identifier("ab"), "***")

    def test_03_dsa_ttl_cache_min_heap_and_18_hop_graph_bfs(self) -> None:
        # 1. O(1) LRU + TTL Cache
        cache = TTLCache(max_size=8, ttl_seconds=0.08)
        miss, _ = cache.get("k1")
        self.assertFalse(miss)
        cache.put("k1", {"v": 100})
        hit, val = cache.get("k1")
        self.assertTrue(hit)
        self.assertEqual(val["v"], 100)
        time.sleep(0.1)
        expired, _ = cache.get("k1")
        self.assertFalse(expired)
        self.assertGreaterEqual(cache.stats()["misses"], 2)

        # 2. O(log n) Min-Heap Priority Scheduler
        heap = RecoveryPriorityHeap()
        heap.push_or_update("C_RETRY", urgency_tier=4, deadline_ts=2000, amount_minor=500000, metadata={"a": 1})
        heap.push_or_update("C_AUTH_SMALL", urgency_tier=1, deadline_ts=1500, amount_minor=100000, metadata={"a": 2})
        heap.push_or_update("C_AUTH_LARGE", urgency_tier=1, deadline_ts=1500, amount_minor=950000, metadata={"a": 3})
        heap.push_or_update("C_DUP", urgency_tier=2, deadline_ts=1200, amount_minor=850000, metadata={"a": 4})

        snap = heap.snapshot_ordered()
        self.assertEqual([x["case_id"] for x in snap], ["C_AUTH_LARGE", "C_AUTH_SMALL", "C_DUP", "C_RETRY"])
        top = heap.pop_most_urgent()
        self.assertIsNotNone(top)
        assert top is not None
        self.assertEqual(top["case_id"], "C_AUTH_LARGE")

        # 3. O(V + E) 6-Entity / 18-Hop Payment Rail Graph BFS
        bfs_order = PAYMENT_GRAPH.bfs_entity_order("INIT_DEVICE")
        self.assertEqual(bfs_order[0], "INIT_DEVICE")
        self.assertEqual(len(bfs_order), 6)

        d_auth = PAYMENT_GRAPH.diagnose_payment(
            gateway_status="authorized", captured=False, is_duplicate=False, settled_in_bank=False, age_seconds=300
        )
        self.assertEqual(d_auth["failed_hop"], 16)
        self.assertEqual(d_auth["recovery_action"], "CAPTURE_ORPHANED_AUTHORIZED")

        d_fail = PAYMENT_GRAPH.diagnose_payment(
            gateway_status="failed", captured=False, is_duplicate=False, settled_in_bank=False, age_seconds=60
        )
        self.assertEqual(d_fail["failed_hop"], 11)
        self.assertEqual(d_fail["http_status_semantics"], 402)
        self.assertEqual(d_fail["recovery_action"], "ISSUE_SMART_RETRY_LINK")

        d_dup = PAYMENT_GRAPH.diagnose_payment(
            gateway_status="captured", captured=True, is_duplicate=True, settled_in_bank=False, age_seconds=120
        )
        self.assertEqual(d_dup["failed_hop"], 12)
        self.assertEqual(d_dup["recovery_action"], "REFUND_DUPLICATE_DEBIT")

        d_udir = PAYMENT_GRAPH.diagnose_payment(
            gateway_status="captured", captured=True, is_duplicate=False, settled_in_bank=False, age_seconds=120000
        )
        self.assertEqual(d_udir["failed_hop"], 14)
        self.assertEqual(d_udir["recovery_action"], "ESCALATE_NPCI_UDIR_TRACE")

    def test_04_ledger_hash_linked_list_and_binary_search(self) -> None:
        ledger = AppendOnlyReconLedger(":memory:")
        for idx, ts in enumerate([1000, 2000, 3000, 4000, 5000], start=1):
            ledger.append_entry(
                trace_id=f"trc_{idx}",
                event_type="PAYMENT_RECOVERY_EXECUTED",
                actor="tester",
                mandate_id="MND_TEST",
                case_id=f"CASE_{idx}",
                rail="RAZORPAY",
                currency="INR",
                amount_minor=8500000,
                verdict="ALLOW",
                reason_code="CAPTURE_ORPHANED_AUTHORIZED",
                settlement_status="CAPTURED",
                payload={"idx": idx},
                now_ts=ts,
            )
        chain = ledger.verify_chain()
        self.assertTrue(chain["valid"])
        self.assertEqual(chain["total_entries"], 5)

        res = ledger.search_entries_by_time_range(2000, 4000)
        self.assertEqual(res["algorithm"], "binary_search_bisect")
        self.assertEqual(res["matched_count"], 3)
        self.assertEqual([e["case_id"] for e in res["entries"]], ["CASE_2", "CASE_3", "CASE_4"])

    def test_05_dynamodb_optimistic_locking_and_pii_sanitization(self) -> None:
        fake_table = MagicMock()
        err_resp = {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Version mismatch"}}
        fake_table.put_item.side_effect = [
            {},
            ClientError(err_resp, "PutItem"),
        ]
        with patch("ledgerconnect.dynamo_store._table", return_value=fake_table):
            out = dynamo_store.save_case(
                {"case_id": "PAY999", "payer_id": "student@college.edu", "amount_minor": 8500000},
                expected_version=1,
            )
            self.assertTrue(out["saved"])
            self.assertEqual(out["lock_version"], 2)
            self.assertTrue(out["payer_token"].startswith("tok_payer_"))

            with self.assertRaises(dynamo_store.ConcurrencyConflictError):
                dynamo_store.save_case(
                    {"case_id": "PAY999", "payer_id": "student@college.edu", "amount_minor": 8500000},
                    expected_version=1,
                )

    def test_06_coordinated_http_errors_and_gateway_routes(self) -> None:
        # 400 Malformed JSON
        c400, h400, b400 = route_http_request(method="POST", path="/api/v1/auth/token", headers={}, raw_body=b"{bad")
        self.assertEqual(c400, 400)
        self.assertIn("X-Served-By", h400)
        self.assertEqual(json.loads(b400)["status"], 400)

        # 422 Invalid Role
        c422, _, _ = route_http_request(
            method="POST",
            path="/api/v1/auth/token",
            headers={},
            raw_body=json.dumps({"username": "u1", "role": "super_hacker"}).encode(),
        )
        self.assertEqual(c422, 422)

        # 200 Issue JWT -> 403 Viewer role forbidden from executing recovery
        c200, _, b200 = route_http_request(
            method="POST",
            path="/api/v1/auth/token",
            headers={},
            raw_body=json.dumps({"username": "auditor1", "role": "viewer"}).encode(),
        )
        self.assertEqual(c200, 200)
        viewer_jwt = json.loads(b200)["token"]

        c403, _, _ = route_http_request(
            method="POST",
            path="/api/v1/recovery/execute",
            headers={"Authorization": f"Bearer {viewer_jwt}"},
            raw_body=json.dumps({"case_id": "PAY1"}).encode(),
        )
        self.assertEqual(c403, 403)

        # 401 Invalid Bearer JWT
        c401, _, _ = route_http_request(
            method="GET",
            path="/api/v1/auth/verify",
            headers={"Authorization": "Bearer invalid.jwt.token"},
            raw_body=b"",
        )
        self.assertEqual(c401, 401)

        # 404 Unknown Route & Architecture Endpoint
        c404, _, _ = route_http_request(method="GET", path="/api/v1/does-not-exist", headers={}, raw_body=b"")
        self.assertEqual(c404, 404)

        c_arch, _, b_arch = route_http_request(method="GET", path="/api/v1/gateway/architecture", headers={}, raw_body=b"")
        self.assertEqual(c_arch, 200)
        self.assertIn("402", json.loads(b_arch)["http_error_catalog"])

    def test_07_live_recovery_actions_capture_refund_retry_and_409_idempotency(self) -> None:
        fake_table = MagicMock()
        fake_table.get_item.return_value = {}
        fake_table.scan.return_value = {"Items": []}
        fake_table.put_item.return_value = {}

        def fake_rzp(method: str, path: str, payload=None, timeout=8.0):
            if method == "GET" and "AUTH01" in path:
                return {"id": "pay_AUTH01", "status": "authorized", "captured": False, "amount": 8500000, "currency": "INR", "email": "s1@clg.edu"}
            if method == "POST" and path.endswith("/capture"):
                return {"id": "pay_AUTH01", "status": "captured", "captured": True}
            if method == "GET" and "FAIL01" in path:
                return {"id": "pay_FAIL01", "status": "failed", "captured": False, "amount": 9150000, "currency": "INR", "error_description": "UPI PIN incorrect"}
            if method == "POST" and path == "/payment_links":
                return {"id": "plink_NEW01", "short_url": "https://rzp.io/rzp/smartRetry01"}
            if method == "GET" and "DUP01" in path:
                return {"id": "pay_DUP01", "status": "captured", "captured": True, "amount": 8500000, "currency": "INR", "email": "dup@clg.edu"}
            if method == "POST" and path.endswith("/refund"):
                return {"id": "rfnd_998877", "status": "processed"}
            raise payment_recovery.UpstreamGatewayError(404, "NOT_FOUND", "missing")

        with patch.dict(os.environ, {"RAZORPAY_KEY_ID": "rzp_test_x", "RAZORPAY_KEY_SECRET": "sec_x"}), \
             patch("ledgerconnect.dynamo_store._table", return_value=fake_table), \
             patch("ledgerconnect.payment_recovery.razorpay_request", side_effect=fake_rzp):

            # 402 Payment Required on failed issuer debit in strict_http mode
            c402, _, b402 = route_http_request(
                method="GET",
                path="/api/v1/recovery/diagnose?case_id=FAIL01&strict_http=1",
                headers={},
                raw_body=b"",
            )
            self.assertEqual(c402, 402)
            self.assertEqual(json.loads(b402)["error"], "ISSUER_DEBIT_FAILED")

            # Auto-Capture orphaned authorized payment
            admin_jwt = issue_jwt("admin_1", role="finance_admin")
            c_cap, _, b_cap = route_http_request(
                method="POST",
                path="/api/v1/recovery/execute",
                headers={"Authorization": f"Bearer {admin_jwt}", "Idempotency-Key": "idem_cap_001"},
                raw_body=json.dumps({"case_id": "AUTH01", "action": "AUTO"}).encode(),
            )
            self.assertEqual(c_cap, 200)
            d_cap = json.loads(b_cap)
            self.assertEqual(d_cap["executed_action"], "CAPTURE_ORPHANED_AUTHORIZED")
            self.assertEqual(d_cap["new_status"], "captured")

            # Same Idempotency-Key with SAME payload -> safe idempotent replay
            c_rep, _, b_rep = route_http_request(
                method="POST",
                path="/api/v1/recovery/execute",
                headers={"Authorization": f"Bearer {admin_jwt}", "Idempotency-Key": "idem_cap_001"},
                raw_body=json.dumps({"case_id": "AUTH01", "action": "AUTO"}).encode(),
            )
            self.assertEqual(c_rep, 200)
            self.assertTrue(json.loads(b_rep).get("idempotent_replay"))

            # Same Idempotency-Key with DIFFERENT payload -> 409 Conflict!
            c409, _, _ = route_http_request(
                method="POST",
                path="/api/v1/recovery/execute",
                headers={"Authorization": f"Bearer {admin_jwt}", "Idempotency-Key": "idem_cap_001"},
                raw_body=json.dumps({"case_id": "FAIL01", "action": "ISSUE_SMART_RETRY_LINK"}).encode(),
            )
            self.assertEqual(c409, 409)

            # Smart Retry Link recovery on failed debit
            c_lnk, _, b_lnk = route_http_request(
                method="POST",
                path="/api/v1/recovery/execute",
                headers={"Authorization": f"Bearer {admin_jwt}", "Idempotency-Key": "idem_lnk_001"},
                raw_body=json.dumps({"case_id": "FAIL01", "action": "AUTO"}).encode(),
            )
            self.assertEqual(c_lnk, 200)
            self.assertEqual(json.loads(b_lnk)["retry_short_url"], "https://rzp.io/rzp/smartRetry01")

            # Auto-Refund duplicate debit
            c_ref, _, b_ref = route_http_request(
                method="POST",
                path="/api/v1/recovery/execute",
                headers={"Authorization": f"Bearer {admin_jwt}", "Idempotency-Key": "idem_ref_001"},
                raw_body=json.dumps({"case_id": "DUP01", "action": "REFUND_DUPLICATE_DEBIT"}).encode(),
            )
            self.assertEqual(c_ref, 200)
            self.assertEqual(json.loads(b_ref)["external_action_id"], "rfnd_998877")

    def test_08_webhook_hmac_resilience_and_mcp_tools(self) -> None:
        raw = json.dumps({
            "event": "payment.captured",
            "payload": {"payment": {"entity": {"id": "pay_WH99", "amount": 8500000, "currency": "INR", "email": "wh@clg.edu"}}},
        }).encode()
        sig = hmac.new(b"wh_secret_123", raw, hashlib.sha256).hexdigest()
        self.assertTrue(webhook_guard.verify_signature(raw, sig, "wh_secret_123"))
        self.assertFalse(webhook_guard.verify_signature(raw, "bad_sig", "wh_secret_123"))
        rec = webhook_guard.parse_razorpay_event(json.loads(raw))
        self.assertIsNotNone(rec)

        # Rate limiter 429 + Circuit Breaker + Retry Backoff
        rl = SlidingWindowRateLimiter(max_requests=2, window_seconds=60.0)
        self.assertTrue(rl.allow("10.0.0.1")[0])
        self.assertTrue(rl.allow("10.0.0.1")[0])
        allowed3, retry_sec = rl.allow("10.0.0.1")
        self.assertFalse(allowed3)
        self.assertGreaterEqual(retry_sec, 1)

        cb = CircuitBreaker("test_cb", failure_threshold=2, recovery_timeout_sec=0.05)
        cb.record_failure()
        cb.record_failure()
        self.assertFalse(cb.can_execute())
        time.sleep(0.06)
        self.assertTrue(cb.can_execute())
        cb.record_success()
        self.assertEqual(cb.state, "CLOSED")

        attempts = {"n": 0}
        def flaky():
            attempts["n"] += 1
            if attempts["n"] < 2:
                raise RuntimeError("transient")
            return "ok"
        self.assertEqual(retry_with_backoff(flaky, retries=2, base_delay_sec=0.01), "ok")

        # MCP tools schema check (all 12 tools)
        self.assertEqual(len(mcp_server.MCP_TOOLS), 12)
        bad_extra = mcp_server.handle_tool_call("diagnose_payment_hops", {"case_id": "X", "extra": 1})
        self.assertFalse(bad_extra["ok"])

    def test_09_camera_rag_voice_rag_telemetry_and_upstream_error_mapping(self) -> None:
        from decimal import Decimal
        import socket
        import urllib.error
        from ledgerconnect import camera_rag, voice_rag
        from ledgerconnect.live_telemetry import TELEMETRY

        # Camera RAG extraction & OCR confusion correction
        extracted = camera_rag.extract_fields_with_rag([
            "APEX INSTITUTE OF TECHNOLOGY",
            "Name: Aarav Sharma",
            "USN: 1MS22CS0O1",
            "Branch: CSE 2023-2027",
            "Order ID: UEFwA3zAN4YMiz",
            "Amount Paid: INR 85,000.00",
            "UTR: 412398765432",
        ])
        self.assertEqual(extracted["student_id"], "1MS22CS001")
        self.assertEqual(extracted["student_name"], "Aarav Sharma")
        self.assertEqual(extracted["utr"], "412398765432")
        self.assertEqual(extracted["amount"], "85000.00")

        # Voice RAG anti-spoof + speaker match + sick-voice grace + intent routing
        vec_ref = [0.4, 0.5, 0.6, 0.3]
        good_acoustics = {"voiced_frames": 12, "spectral_flatness": 0.22, "pitch_jitter": 0.03, "hf_rolloff_ratio": 0.3, "zcr_variance": 0.02}
        v_ok = voice_rag.verify_speaker_identity(vec_ref, vec_ref, good_acoustics)
        self.assertTrue(v_ok["authorized"])
        self.assertEqual(v_ok["mode"], "VERIFIED_PRIMARY")

        v_spoof = voice_rag.verify_speaker_identity(vec_ref, vec_ref, {"voiced_frames": 10, "spectral_flatness": 0.95})
        self.assertFalse(v_spoof["authorized"])
        self.assertEqual(v_spoof["mode"], "BLOCKED_SPOOF")

        v_deny = voice_rag.verify_speaker_identity(vec_ref, [-0.4, -0.5, 0.1, 0.0], good_acoustics)
        self.assertFalse(v_deny["authorized"])

        cmd = voice_rag.retrieve_voice_command("please check utr 412398765432")
        self.assertIn("intent", cmd)

        # Live Telemetry full recording & snapshot
        TELEMETRY.reset()
        TELEMETRY.record_aws_http("/api/health", 200, 14.2)
        TELEMETRY.record_aws_http("/api/bad", 404, 3.1)
        TELEMETRY.record_camera_scan(True, extracted, 120.5)
        TELEMETRY.record_camera_ground_truth(extracted, extracted)
        TELEMETRY.record_utr_lookup(True, 5.2)
        TELEMETRY.record_single_payment_check("ALLOW", 8.4)
        TELEMETRY.record_batch_payment_check(total=4, auto_closed=3, step_up=1, declined=0, elapsed_ms=22.0)
        snap = TELEMETRY.snapshot()
        self.assertIn("aws_runtime", snap)

        # DynamoDB get_case + load_all_cases + Decimal conversion
        fake_tbl = MagicMock()
        fake_tbl.get_item.return_value = {"Item": {"case_id": "D1", "amount_minor": Decimal("8500000"), "tags": [Decimal("1.5")]}}
        fake_tbl.scan.return_value = {"Items": [{"case_id": "D1", "amount_minor": Decimal("8500000"), "event_ts": Decimal("100")}]}
        with patch("ledgerconnect.dynamo_store._table", return_value=fake_tbl):
            dynamo_store.CASE_CACHE.invalidate()
            got = dynamo_store.get_case("D1")
            self.assertIsNotNone(got)
            all_c = dynamo_store.load_all_cases(limit=10, bypass_cache=True)
            self.assertEqual(len(all_c), 1)
            all_cached = dynamo_store.load_all_cases(limit=10, bypass_cache=False)
            self.assertEqual(len(all_cached), 1)

        # Razorpay upstream HTTP error mapping (503 missing keys, 504 timeout, 502 bad gateway) + UDIR escalation
        with patch.dict(os.environ, {"RAZORPAY_KEY_ID": "", "RAZORPAY_KEY_SECRET": ""}):
            with self.assertRaises(payment_recovery.UpstreamGatewayError) as ctx503:
                payment_recovery.razorpay_request("GET", "/payments/pay_1")
            self.assertEqual(ctx503.exception.http_status, 503)

        with patch.dict(os.environ, {"RAZORPAY_KEY_ID": "k", "RAZORPAY_KEY_SECRET": "s"}):
            with patch("urllib.request.urlopen", side_effect=socket.timeout("timed out")):
                with self.assertRaises(payment_recovery.UpstreamGatewayError) as ctx504:
                    payment_recovery.razorpay_request("POST", "/payments/pay_1/capture", {"amount": 100})
                self.assertEqual(ctx504.exception.http_status, 504)

            with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("dns failure")):
                with self.assertRaises(payment_recovery.UpstreamGatewayError) as ctx502:
                    payment_recovery.razorpay_request("POST", "/payments/pay_1/capture", {"amount": 100})
                self.assertEqual(ctx502.exception.http_status, 502)

            payment_recovery._RAZORPAY_BREAKER.record_success()

        # Live Webhook HTTP route (401 -> 200 -> duplicate_ignored) + Ledger binary search route + Priority Queue route
        raw_wh = json.dumps({
            "event": "payment.captured",
            "payload": {"payment": {"entity": {"id": "pay_LIVEWH1", "amount": 8500000, "currency": "INR", "email": "x@y.com"}}},
        }).encode()
        good_sig = hmac.new(b"live_wh_sec", raw_wh, hashlib.sha256).hexdigest()
        with patch.dict(os.environ, {"RAZORPAY_WEBHOOK_SECRET": "live_wh_sec"}), \
             patch("ledgerconnect.dynamo_store._table", return_value=fake_tbl):
            c_bad, _, _ = route_http_request(method="POST", path="/webhooks/razorpay", headers={"X-Razorpay-Signature": "wrong"}, raw_body=raw_wh)
            self.assertEqual(c_bad, 401)
            c_ok, _, _ = route_http_request(
                method="POST",
                path="/webhooks/razorpay",
                headers={"X-Razorpay-Signature": good_sig, "X-Razorpay-Event-Id": "evt_live_99"},
                raw_body=raw_wh,
            )
            self.assertEqual(c_ok, 200)
            c_dup, _, b_dup = route_http_request(
                method="POST",
                path="/webhooks/razorpay",
                headers={"X-Razorpay-Signature": good_sig, "X-Razorpay-Event-Id": "evt_live_99"},
                raw_body=raw_wh,
            )
            self.assertEqual(c_dup, 200)
            self.assertEqual(json.loads(b_dup)["status"], "duplicate_ignored")

            c_pq, _, _ = route_http_request(method="GET", path="/api/v1/recovery/priority-queue", headers={}, raw_body=b"")
            self.assertEqual(c_pq, 200)
            c_ls, _, _ = route_http_request(method="GET", path="/api/v1/ledger/search?start_ts=0&end_ts=2000000000", headers={}, raw_body=b"")
            self.assertEqual(c_ls, 200)

    def test_10_api_key_5_layers_multi_rail_bank_statement_erp_bridge_and_sql_analytics(self) -> None:
        from ledgerconnect import api_key_manager, rail_bridge
        fake_tbl = MagicMock()
        fake_tbl.scan.return_value = {"Items": []}
        fake_tbl.put_item.return_value = {}

        with patch("ledgerconnect.dynamo_store._table", return_value=fake_tbl):
            # 1. Missing API Key -> 401
            c401_no_key, _, _ = route_http_request(method="GET", path="/api/v1/keys/verify", headers={}, raw_body=b"")
            self.assertEqual(c401_no_key, 401)

            # 2. Issue Show-Once Recovery Admin Key (201) & Read-Only Key + IP-Bound Key
            c201, _, b201 = route_http_request(
                method="POST",
                path="/api/v1/keys/create",
                headers={},
                raw_body=json.dumps({
                    "institution_name": "Apex Institute",
                    "official_email": "accounts@apex.edu.in",
                    "scope": "recover",
                }).encode(),
            )
            self.assertEqual(c201, 201)
            live_payload = json.loads(b201)
            live_key = live_payload["api_key_show_once"]
            live_kid = live_payload["key"]["key_id"]
            self.assertTrue(live_key.startswith("ph_live_"))

            _, read_out = api_key_manager.create_api_key(
                institution_name="Apex Institute",
                official_email="auditor@apex.edu.in",
                scope="read_only",
            )
            read_key = read_out["api_key_show_once"]

            _, ip_out = api_key_manager.create_api_key(
                institution_name="Apex Institute",
                official_email="ip@apex.edu.in",
                scope="recover",
                bound_ip="203.0.113.55",
                daily_limit=10,
            )
            ip_key = ip_out["api_key_show_once"]

            # Layer 3: IP Binding -> 403 from unauthorized external IP
            c403_ip, _, _ = route_http_request(
                method="GET",
                path="/api/v1/keys/verify",
                headers={"X-API-Key": ip_key},
                raw_body=b"",
                client_ip="198.51.100.99",
            )
            self.assertEqual(c403_ip, 403)

            # Layer 4: Read-only key blocked from writing to School/College ERP Bridge -> 403
            c403_scope, _, _ = route_http_request(
                method="POST",
                path="/api/v1/bridge/sync-erp",
                headers={"X-API-Key": read_key},
                raw_body=json.dumps({"items": []}).encode(),
            )
            self.assertEqual(c403_scope, 403)

            # 3. Direct Bank UPI QR / NEFT / IMPS Passbook Reconciliation (Zero Razorpay!)
            c_rec, _, b_rec = route_http_request(
                method="POST",
                path="/api/v1/rails/reconcile-statement",
                headers={"X-API-Key": live_key},
                raw_body=json.dumps({
                    "statement_csv": rail_bridge.SAMPLE_COLLEGE_BANK_STATEMENT_CSV,
                    "claims": rail_bridge.SAMPLE_STUDENT_FEE_CLAIMS,
                }).encode(),
            )
            self.assertEqual(c_rec, 200)
            recon_data = json.loads(b_rec)
            # Aarav (UPI QR) & Diya (NEFT) recovered, Rohan (double UPI QR) queued for NEFT refund, Vikram (85 vs 85000) blocked as tampered!
            self.assertEqual(recon_data["recovered_for_erp_sync"], 2)
            self.assertEqual(recon_data["duplicate_refunds_queued"], 1)
            self.assertGreaterEqual(recon_data["fraud_or_uncredited_holds"], 1)
            verdicts_by_sid = {r["student_id"]: r["verdict"] for r in recon_data["results"]}
            self.assertEqual(verdicts_by_sid["1MS22CS001"], "RECOVERED_VERIFIED_IN_BANK")
            self.assertEqual(verdicts_by_sid["1MS22CS014"], "RECOVERED_VERIFIED_IN_BANK")
            self.assertEqual(verdicts_by_sid["1MS22EC008"], "DUPLICATE_BANK_CREDIT_REFUND_QUEUED")
            self.assertEqual(verdicts_by_sid["1MS22ME019"], "TAMPERED_AMOUNT_MISMATCH_BLOCKED")
            self.assertEqual(verdicts_by_sid["1MS22IS022"], "IN_TRANSIT_RBI_NEFT_BATCH")

            # 4. Push Verified Recoveries into School/College Portal Bridge -> flips UNPAID to PAID_RECOVERED
            c_br, _, b_br = route_http_request(
                method="POST",
                path="/api/v1/bridge/sync-erp",
                headers={"X-API-Key": live_key},
                raw_body=json.dumps({"items": recon_data["erp_sync_payload"]}).encode(),
            )
            self.assertEqual(c_br, 200)
            erp_students = {s["student_id"]: s for s in json.loads(b_br)["erp_table"]}
            self.assertEqual(erp_students["1MS22CS001"]["fee_status"], "PAID_RECOVERED")
            self.assertEqual(erp_students["1MS22CS014"]["fee_status"], "PAID_RECOVERED")
            self.assertEqual(erp_students["1MS22ME019"]["fee_status"], "UNPAID")

            # 5. Hybrid SQL Window-Function & Recursive CTE Analytics
            c_sql, _, b_sql = route_http_request(
                method="GET",
                path="/api/v1/ledger/sql-analytics",
                headers={"X-API-Key": live_key},
                raw_body=b"",
            )
            self.assertEqual(c_sql, 200)
            sql_data = json.loads(b_sql)
            self.assertTrue(sql_data["recursive_cte_chain_audit"]["chain_intact_in_sql"])
            self.assertEqual(len(sql_data["seven_day_moving_average"]), 7)

            # 6. Instant Key Revocation -> 401 on next call
            c_rev, _, _ = route_http_request(
                method="POST",
                path="/api/v1/keys/revoke",
                headers={"X-API-Key": live_key},
                raw_body=json.dumps({"key_id": live_kid}).encode(),
            )
            self.assertEqual(c_rev, 200)
            c401_after, _, _ = route_http_request(
                method="GET",
                path="/api/v1/keys/verify",
                headers={"X-API-Key": live_key},
                raw_body=b"",
            )
            self.assertEqual(c401_after, 401)

            # 7. Public Website Pages, Nano Banana Banner Images & Command-Prompt Desktop App Download
            import re as _re
            for pub_route in ("/", "/solutions", "/track", "/security", "/install"):
                cp, _, bp = route_http_request(method="GET", path=pub_route, headers={}, raw_body=b"")
                self.assertEqual(cp, 200, f"Expected 200 on {pub_route}")
                html_txt = bp.decode("utf-8")
                self.assertNotIn("Create API Key", html_txt, f"API key generation must not appear on public page {pub_route}")
                # Strip <script>, <style>, and HTML tags to verify visible copy contains zero '/' or '//'
                visible = _re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", html_txt, flags=_re.DOTALL | _re.IGNORECASE)
                visible = _re.sub(r"<[^>]+>", " ", visible)
                self.assertNotIn("/", visible, f"Found visible '/' symbol in public copy of {pub_route}")

            # Verify /access public API key page is removed (404)
            c_acc, _, _ = route_http_request(method="GET", path="/access", headers={}, raw_body=b"")
            self.assertEqual(c_acc, 404)

            # Verify binary Nano Banana 3D white character illustrations & Desktop Launcher serve cleanly
            for asset in (
                "/shared/assets/illus_1_qr.jpg",
                "/shared/assets/illus_2_audit.jpg",
                "/shared/assets/illus_3_verified.jpg",
                "/shared/assets/illus_4_install.jpg",
                "/download/recovery_model_app.py",
            ):
                ca, ha, ba = route_http_request(method="GET", path=asset, headers={}, raw_body=b"")
                self.assertEqual(ca, 200, f"Expected 200 on {asset}")
                self.assertGreater(len(ba), 1000)

            # Verify Desktop Console hides rate-limit numbers & raw vault labels from users
            _, _, app_bytes = route_http_request(method="GET", path="/download/recovery_model_app.py", headers={}, raw_body=b"")
            app_txt = app_bytes.decode("utf-8")
            self.assertNotIn("500 per day", app_txt)
            self.assertNotIn("Quota:", app_txt)
            self.assertNotIn("Hashed Vault", app_txt)

    def test_11_autopilot_step_resume_backfill_failed_box_and_broken_button_guard(self) -> None:
        import glob
        import re
        import tempfile
        import recovery_model_app
        from ledgerconnect import api_key_manager, rail_bridge
        from ledgerconnect.distributed_orchestrator import AutoPilotOrchestrator, parse_iso_day_window

        # 1. Half-open [start, end) date window check (exact 86,400s, zero midnight overlap)
        d1, s1, e1 = parse_iso_day_window("2026-12-29")
        d2, s2, e2 = parse_iso_day_window("2026-12-30")
        self.assertEqual(d1, "2026-12-29")
        self.assertEqual(e1 - s1, 86400)
        self.assertEqual(e1, s2)  # Half-open boundary touches cleanly without 1-second overlap

        with tempfile.TemporaryDirectory() as tmpdir:
            orch_db = os.path.join(tmpdir, "autopilot_test.db")
            erp_db = os.path.join(tmpdir, "erp_test.db")
            orch = AutoPilotOrchestrator(db_path=orch_db)
            bridge = rail_bridge.PortalBridgeManager(db_path=erp_db)

            # 2. Simulate Campus Portal Outage at Step 3 -> Steps 1 & 2 succeed, Step 3 pauses
            paused = orch.run_daily_close(
                close_date="2026-12-31",
                simulate_portal_outage=True,
                bridge=bridge,
            )
            self.assertEqual(paused["run_status"], "PARTIAL_FAILURE_PAUSED")
            step_map = {s["step_key"]: s["status"] for s in paused["steps"]}
            self.assertEqual(step_map["import_statement"], "SUCCESS")
            self.assertEqual(step_map["match_vouchers"], "SUCCESS")
            self.assertEqual(step_map["sync_portal"], "FAILED")
            self.assertEqual(step_map["close_day_book"], "PENDING")

            # Resume after outage clears -> Steps 1 & 2 are SKIPPED (already green!), Steps 3 & 4 finish
            resumed = orch.run_daily_close(
                close_date="2026-12-31",
                simulate_portal_outage=False,
                bridge=bridge,
            )
            self.assertEqual(resumed["run_status"], "COMPLETED")
            self.assertEqual(resumed["skipped_already_green_steps"], ["import_statement", "match_vouchers"])
            self.assertEqual(resumed["executed_steps"], ["sync_portal", "close_day_book"])

            # 3. Quarantine Failed Student Portal Update (Dead-Letter Failed Updates Box) + 1-Click Retry
            bridge.reset_erp_fees()
            isolated = orch.run_daily_close(
                close_date="2026-12-27",
                reject_student_ids=["1MS22CS001"],
                force_rerun_all=True,
                bridge=bridge,
            )
            self.assertEqual(len(isolated["failed_updates_box"]), 1)
            failed_job = isolated["failed_updates_box"][0]
            self.assertEqual(failed_job["job_id"], "2026-12-27:1MS22CS001")

            # Healthy student (1MS22CS014) still cleared, rejected student (1MS22CS001) stayed UNPAID
            students_mid = {s["student_id"]: s["fee_status"] for s in bridge.list_erp_fees()}
            self.assertEqual(students_mid["1MS22CS014"], "PAID_RECOVERED")
            self.assertEqual(students_mid["1MS22CS001"], "UNPAID")

            # Retry from Failed Updates Box -> resolves cleanly and updates campus portal
            retried = orch.retry_failed_job("2026-12-27:1MS22CS001", bridge=bridge)
            self.assertTrue(retried["ok"])
            self.assertEqual(len(retried["failed_updates_box"]), 0)
            students_after = {s["student_id"]: s["fee_status"] for s in bridge.list_erp_fees()}
            self.assertEqual(students_after["1MS22CS001"], "PAID_RECOVERED")

            # 4. Multi-Day Historical Backfill Idempotency (Running twice produces zero duplicate rows or sums)
            bf1 = orch.backfill_range("2026-12-28", "2026-12-30", bridge=bridge)
            self.assertEqual(bf1["days_backfilled"], 3)
            totals_first = {r["close_date"]: r["verified_inr"] for r in orch.list_daily_closes(limit=20)}

            bf2 = orch.backfill_range("2026-12-28", "2026-12-30", bridge=bridge)
            self.assertEqual(bf2["days_backfilled"], 3)
            totals_second = {r["close_date"]: r["verified_inr"] for r in orch.list_daily_closes(limit=20)}
            self.assertEqual(totals_first, totals_second)

            # 5. Verify HTTP API routes for Auto-Pilot
            fake_tbl = MagicMock()
            fake_tbl.scan.return_value = {"Items": []}
            fake_tbl.put_item.return_value = {}
            with patch("ledgerconnect.dynamo_store._table", return_value=fake_tbl), \
                 patch("ledgerconnect.distributed_orchestrator.AUTOPILOT", orch):
                _, key_payload = api_key_manager.create_api_key(
                    institution_name="National Degree College",
                    official_email="accounts@ndc.edu.in",
                    scope="recover",
                )
                ak = key_payload["api_key_show_once"]
                cs, _, bs = route_http_request(method="GET", path="/api/v1/autopilot/status", headers={"X-API-Key": ak}, raw_body=b"")
                self.assertEqual(cs, 200)
                self.assertTrue(json.loads(bs)["ok"])

                cr, _, br = route_http_request(
                    method="POST",
                    path="/api/v1/autopilot/run",
                    headers={"X-API-Key": ak},
                    raw_body=json.dumps({"close_date": "2026-12-26"}).encode(),
                )
                self.assertEqual(cr, 200)
                self.assertEqual(json.loads(br)["run_status"], "COMPLETED")

                cbf, _, bbf = route_http_request(
                    method="POST",
                    path="/api/v1/autopilot/backfill",
                    headers={"X-API-Key": ak},
                    raw_body=json.dumps({"start_date": "2026-12-24", "end_date": "2026-12-25"}).encode(),
                )
                self.assertEqual(cbf, 200)
                self.assertEqual(json.loads(bbf)["days_backfilled"], 2)

        # 6. Broken-Button E2E HTML-to-JS Guard (Scans every onclick="fn(...)" in web/ and Desktop App)
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        shared_js_path = os.path.join(repo_root, "web", "shared", "app.js")
        shared_js = open(shared_js_path, encoding="utf-8").read() if os.path.isfile(shared_js_path) else ""
        fn_def_pattern = re.compile(r"(?:function\s+([A-Za-z_$][\w$]*)\s*\(|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=)")
        onclick_pattern = re.compile(r'onclick\s*=\s*["\']([A-Za-z_$][\w$]*)\s*\(')

        def extract_defined_fns(js_source: str) -> set[str]:
            found: set[str] = set()
            for m in fn_def_pattern.finditer(js_source):
                name = m.group(1) or m.group(2)
                if name:
                    found.add(name)
            return found

        shared_fns = extract_defined_fns(shared_js)
        html_files = glob.glob(os.path.join(repo_root, "web", "**", "*.html"), recursive=True)
        self.assertGreaterEqual(len(html_files), 5)

        for hf in html_files:
            txt = open(hf, encoding="utf-8").read()
            inline_scripts = "\n".join(re.findall(r"<script\b[^>]*>(.*?)</script>", txt, flags=re.DOTALL | re.IGNORECASE))
            available_fns = shared_fns | extract_defined_fns(inline_scripts)
            for m in onclick_pattern.finditer(txt):
                fn_name = m.group(1)
                self.assertIn(fn_name, available_fns, f"Broken onclick='{fn_name}(...)' in {hf}")

        # Scan Desktop Workbench HTML (recovery_model_app.py) for broken buttons & stray '/' symbols
        desktop_html = recovery_model_app.DESKTOP_HTML
        desktop_scripts = "\n".join(re.findall(r"<script\b[^>]*>(.*?)</script>", desktop_html, flags=re.DOTALL | re.IGNORECASE))
        desktop_fns = extract_defined_fns(desktop_scripts)
        desktop_clicks = [m.group(1) for m in onclick_pattern.finditer(desktop_html)]
        self.assertGreaterEqual(len(desktop_clicks), 15)
        for fn_name in desktop_clicks:
            self.assertIn(fn_name, desktop_fns, f"Broken onclick='{fn_name}(...)' in recovery_model_app.py")

        visible_desktop = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", desktop_html, flags=re.DOTALL | re.IGNORECASE)
        visible_desktop = re.sub(r"<[^>]+>", " ", visible_desktop)
        self.assertNotIn("/", visible_desktop, "Found visible '/' symbol in Desktop App UI copy")


if __name__ == "__main__":
    unittest.main()
