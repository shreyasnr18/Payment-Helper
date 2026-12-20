"""Comprehensive Invariant, Statistical, Cryptographic & Multi-Rail Tests for Track 04 Controller."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from lambda_handler import route_http_request
from ledgerconnect.rail_adapters import compare_trace_against_rail_record
from ledgerconnect.recon_classifier import assert_no_leaks
from ledgerconnect.recon_controller import ReconControllerPlane
from ledgerconnect.recon_ledger import AppendOnlyReconLedger, compute_recon_entry_hash
from ledgerconnect.recon_verifier import retrieve_case_artifacts, verify_claim_packet
from mcp_recon_server import handle_mcp_call


class TestTrack04FinanceController(unittest.TestCase):
    def setUp(self) -> None:
        self.plane = ReconControllerPlane(db_path=":memory:")

    def test_01_import_boundary_and_policy_freeze_pass(self) -> None:
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT_DIR, "scripts", "check_import_boundary.py")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

    def test_02_anti_leak_guard_blocks_latent_fields(self) -> None:
        with self.assertRaises(AssertionError):
            assert_no_leaks({"amount_minor": 1000, "_is_safe_to_close": 1})
        with self.assertRaises(AssertionError):
            assert_no_leaks(["completeness", "_tier"])

    def test_03_db_triggers_forbid_update_and_delete_on_ledger(self) -> None:
        ledger = AppendOnlyReconLedger(db_path=":memory:")
        entry = ledger.append_entry(
            trace_id="trc_trig_1",
            event_type="POLICY_EVALUATED",
            actor="test",
            mandate_id="mnd_1",
            case_id="CASE_1",
            rail="RAZORPAY",
            currency="INR",
            amount_minor=50_000,
            verdict="ALLOW",
            reason_code="ALLOW_AUTO_CLOSE_EV_POSITIVE",
            settlement_status="SETTLED",
            payload={"ok": True},
            now_ts=1_766_000_000,
        )
        conn = ledger._conn()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("UPDATE recon_ledger SET amount_minor = 999999 WHERE seq = ?", (entry["seq"],))
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM recon_ledger WHERE seq = ?", (entry["seq"],))
        self.assertTrue(ledger.verify_chain()["valid"])

    def test_04_five_check_verifier_catches_field_value_corruption_and_external_provenance(self) -> None:
        case = next(iter(self.plane._cases.values()))
        # Construct clean case copy with all required artifacts present before cutoff
        spec = self.plane.rulebook["discrepancy_codes"][case["discrepancy_code"]]
        ev_ts = 1_766_000_000
        clean_arts = [
            {
                "artifact_id": f"art_t_{i}",
                "kind": req["kind"],
                "source_system": "GATEWAY",
                "created_at": ev_ts + 20,
                "fields": {req["check_field"]: "412988001122" if ("rrn" in req["check_field"] or "utr" in req["check_field"]) else 150_000},
                "provenance": "system_feed",
            }
            for i, req in enumerate(spec["required_artifacts"])
        ]
        clean_case = {**case, "amount_minor": 150_000, "event_ts": ev_ts, "window_cutoff_ts": ev_ts + 3600, "artifacts": clean_arts}
        ret = retrieve_case_artifacts(clean_case, self.plane.rulebook)
        good_claims = [
            {
                "artifact_id": a["artifact_id"],
                "asserts_kind": a["kind"],
                "asserts_field": spec["required_artifacts"][i]["check_field"],
                "asserts_value": a["fields"][spec["required_artifacts"][i]["check_field"]],
            }
            for i, a in enumerate(ret)
        ]

        v_ok = verify_claim_packet(case=clean_case, retrieved_artifacts=ret, drafted_claims=good_claims, rulebook=self.plane.rulebook)
        self.assertFalse(v_ok["blocked"])
        self.assertFalse(v_ok["depends_on_external_assertion"])

        # Corrupt scalar value inside an otherwise valid, pre-cutoff artifact -> 4-check misses it, 5-check blocks it!
        bad_val_claims = [{**good_claims[0], "asserts_value": 999_999}] + good_claims[1:]
        v_4check = verify_claim_packet(case=clean_case, retrieved_artifacts=ret, drafted_claims=bad_val_claims, rulebook=self.plane.rulebook, enforce_field_check=False)
        v_5check = verify_claim_packet(case=clean_case, retrieved_artifacts=ret, drafted_claims=bad_val_claims, rulebook=self.plane.rulebook, enforce_field_check=True)
        self.assertFalse(v_4check["blocked"])
        self.assertTrue(v_5check["blocked"])
        self.assertEqual(v_5check["counts"]["value_mismatch"], 1)

        # External assertion provenance flag
        ext_arts = [{**clean_arts[0], "provenance": "external_assertion"}] + clean_arts[1:]
        v_ext = verify_claim_packet(case=clean_case, retrieved_artifacts=ext_arts, drafted_claims=good_claims, rulebook=self.plane.rulebook)
        self.assertTrue(v_ext["depends_on_external_assertion"])

    def test_05_duty_switch_kill_and_two_phase_outbox_timeout_reconcile_and_7field_auditor(self) -> None:
        # Disarm switch -> HTTP 423
        self.plane.set_duty_switch(False)
        code_off, res_off = self.plane.run_batch_close(limit=10)
        self.assertEqual(code_off, 423)

        # Re-arm switch
        self.plane.set_duty_switch(True)
        # Inject one clean low-ticket Tier-A case to test Two-Phase Outbox timeout -> reconcile -> 7-field audit
        _, ing = self.plane.ingest_custom_batch(
            [
                {
                    "case_id": "TEST_OUTBOX_01",
                    "discrepancy_code": "RCN_01_DROPPED_WEBHOOK",
                    "rail": "RAZORPAY",
                    "currency": "INR",
                    "amount_minor": 120_000,
                    "rrn_utr": "412988123456",
                }
            ]
        )
        self.assertEqual(ing["loaded_records"], 1)

        code_t, res_t = self.plane.run_single_case("TEST_OUTBOX_01", simulate_rail_timeout=True)
        self.assertEqual(code_t, 202)
        self.assertEqual(res_t["settlement_status"], "IN_FLIGHT_PENDING_RECON")

        # In-flight spend must be counted fail-closed before reconcile runs!
        derived_mid = self.plane.ledger.derive_mandate_state("mnd_ctrl_inr_01")
        self.assertEqual(derived_mid["in_flight_minor"], 120_000)

        # Sweep reconciler -> settles T2 outbox
        sweep = self.plane.reconcile_pending_outbox()
        self.assertEqual(sweep["settled"], 1)

        # 7-of-7 field auditor matches & lying narration cannot change exit_code == 0
        audit = self.plane.audit_trace(res_t["trace_id"], narrate=True)
        self.assertEqual(audit["overall"], "MATCH")
        self.assertEqual(audit["exit_code"], 0)
        self.assertEqual(audit["matched_count"], 7)

        # Verify lying narration independence directly on compare_trace_against_rail_record
        mismatch = compare_trace_against_rail_record(
            {"rail": "RAZORPAY", "external_order_id": "ord_1", "external_action_id": "act_1", "settlement_status": "SETTLED", "amount_minor": 100, "currency": "INR", "rrn_utr": "411"},
            {"rail": "RAZORPAY", "external_order_id": "ord_1", "external_action_id": "act_1", "status": "SETTLED", "amount_minor": 999, "currency": "INR", "rrn_utr": "411"},
        )
        self.assertEqual(mismatch["overall"], "MISMATCH")
        self.assertEqual(mismatch["exit_code"], 1)

    def test_06_mcp_boundary_rejects_price_fields_and_webcrypto_preimage_matches(self) -> None:
        bad = handle_mcp_call(
            self.plane,
            "propose_close",
            {"case_id": "QUE00001", "proposed_action": "CLEAR_RECEIPT", "claims": [], "amount_minor": 100},
        )
        self.assertEqual(bad["verdict"], "DENY")
        self.assertEqual(bad["reason_code"], "DENY_SCHEMA_PRICE_OR_EXTRA_FIELD_FORBIDDEN")

        # HTTP router test for /api/health, batch-close, and WebCrypto hash preimage parity
        from lambda_handler import get_controller

        get_controller()._load_default_queue()
        route_http_request(method="POST", path="/api/v1/controller/duty-switch", headers={"Content-Type": "application/json"}, raw_body=b'{"armed":true}')
        code_h, _, body_h = route_http_request(method="GET", path="/api/health", headers={}, raw_body=b"")
        self.assertEqual(code_h, 200)
        health = json.loads(body_h.decode("utf-8"))
        self.assertEqual(health["p_safe_source"], "learned")

        code_b, _, body_b = route_http_request(
            method="POST",
            path="/api/v1/controller/batch-close",
            headers={"Content-Type": "application/json"},
            raw_body=json.dumps({"limit": 55}).encode("utf-8"),
        )
        self.assertEqual(code_b, 200)
        b_res = json.loads(body_b.decode("utf-8"))
        self.assertEqual(b_res["total_cases"], 55)

        code_s, _, body_s = route_http_request(method="GET", path="/api/v1/controller/snapshot", headers={}, raw_body=b"")
        snap = json.loads(body_s.decode("utf-8"))
        top_entry = snap["ledger_entries"][0]
        preimage = (
            f"v1|{top_entry['seq']}|{top_entry['trace_id']}|{top_entry['event_type']}|{top_entry['mandate_id']}|"
            f"{top_entry['case_id']}|{top_entry['rail']}|{top_entry['currency']}|{top_entry['amount_minor']}|"
            f"{top_entry['verdict']}|{top_entry['reason_code']}|{top_entry['settlement_status']}|"
            f"{top_entry['payload_hash']}|{top_entry['prev_hash']}"
        )
        browser_sha = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
        self.assertEqual(browser_sha, top_entry["entry_hash"])
        self.assertEqual(
            browser_sha,
            compute_recon_entry_hash(
                seq=top_entry["seq"],
                trace_id=top_entry["trace_id"],
                event_type=top_entry["event_type"],
                mandate_id=top_entry["mandate_id"],
                case_id=top_entry["case_id"],
                rail=top_entry["rail"],
                currency=top_entry["currency"],
                amount_minor=top_entry["amount_minor"],
                verdict=top_entry["verdict"],
                reason_code=top_entry["reason_code"],
                settlement_status=top_entry["settlement_status"],
                payload_hash=top_entry["payload_hash"],
                prev_hash=top_entry["prev_hash"],
            ),
        )

    def test_07_concurrent_acid_isolation_prevents_double_close(self) -> None:
        import threading

        self.plane.ingest_custom_batch(
            [
                {
                    "case_id": "RACE_CASE_01",
                    "discrepancy_code": "RCN_01_DROPPED_WEBHOOK",
                    "rail": "RAZORPAY",
                    "currency": "INR",
                    "amount_minor": 120_000,
                    "rrn_utr": "412988999888",
                }
            ]
        )
        results: list[tuple[int, dict]] = []
        lock = threading.Lock()

        def worker() -> None:
            out = self.plane.run_single_case("RACE_CASE_01")
            with lock:
                results.append(out)

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        codes = sorted(r[0] for r in results)
        # Exactly one thread succeeds (200 ALLOW); the concurrent duplicate is refused (403 DENY_DUPLICATE_IN_FLIGHT_CASE)
        self.assertEqual(codes, [200, 403])
        self.assertTrue(any(r[1].get("reason_code") == "DENY_DUPLICATE_IN_FLIGHT_CASE" for r in results))


if __name__ == "__main__":
    unittest.main()
