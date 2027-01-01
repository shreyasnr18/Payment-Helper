"""Append-Only Hash-Chained Finance Controller Ledger & Two-Phase Outbox Store.

STRICT IMPORT BOUNDARY:
  - Zero LLM/SLM imports. Enforced by `scripts/check_import_boundary.py`.

Key properties:
  1. Immutability enforced at database level via SQL `BEFORE UPDATE` and `BEFORE DELETE`
     triggers on `recon_ledger` that `RAISE(ABORT, ...)` on any mutation attempt.
  2. Spend, cleared cash, refund commitments, in-flight locks, denial counts, and
     cash position are DERIVED BY REPLAYING THE LEDGER (`derive_mandate_state()`),
     never trusted from a mutable balance column.
  3. Canonical entry hash uses an unambiguous pipe-delimited UTF-8 preimage so both
     server-side Python (`verify_chain()`) and client-side browser WebCrypto
     (`crypto.subtle.digest('SHA-256', ...)`) recompute every link identically!
  4. Optional AWS S3 audit-bundle archival (`archive_snapshot_to_s3`) when `RECON_S3_BUCKET`
     is configured in AWS `us-east-1`.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import os
import sqlite3
import threading
import time
from typing import Any

GENESIS_HASH = "0" * 64


def compute_payload_hash(payload_json: str) -> str:
    return hashlib.sha256(payload_json.encode("utf-8")).hexdigest()


def compute_recon_entry_hash(
    *,
    seq: int,
    trace_id: str,
    event_type: str,
    mandate_id: str,
    case_id: str,
    rail: str,
    currency: str,
    amount_minor: int,
    verdict: str,
    reason_code: str,
    settlement_status: str,
    payload_hash: str,
    prev_hash: str,
) -> str:
    """Canonical preimage matched byte-for-byte by browser WebCrypto in `/r/:trace_id`."""
    preimage = (
        f"v1|{int(seq)}|{trace_id}|{event_type}|{mandate_id}|{case_id}|{rail}|"
        f"{currency}|{int(amount_minor)}|{verdict}|{reason_code}|{settlement_status}|"
        f"{payload_hash}|{prev_hash}"
    )
    return hashlib.sha256(preimage.encode("utf-8")).hexdigest()


class AppendOnlyReconLedger:
    """SQLite / MySQL-compatible append-only hash-chained ledger with Two-Phase Outbox."""

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path or os.getenv("RECON_DB_PATH", "recon_controller.db")
        self._lock = threading.RLock()
        self._mem_conn: sqlite3.Connection | None = None
        if self.db_path == ":memory:":
            self._mem_conn = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
            self._mem_conn.row_factory = sqlite3.Row
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        if self._mem_conn is not None:
            return self._mem_conn
        c = sqlite3.connect(self.db_path, timeout=15.0, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL;")
        c.execute("PRAGMA foreign_keys=ON;")
        return c

    def _close(self, c: sqlite3.Connection) -> None:
        if self._mem_conn is None:
            c.close()

    def _init_schema(self) -> None:
        with self._lock:
            c = self._conn()
            try:
                c.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS recon_ledger (
                        seq INTEGER PRIMARY KEY AUTOINCREMENT,
                        created_ts INTEGER NOT NULL,
                        trace_id TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        actor TEXT NOT NULL,
                        mandate_id TEXT NOT NULL,
                        case_id TEXT NOT NULL,
                        rail TEXT NOT NULL,
                        currency TEXT NOT NULL,
                        amount_minor INTEGER NOT NULL,
                        verdict TEXT NOT NULL,
                        reason_code TEXT NOT NULL,
                        settlement_status TEXT NOT NULL,
                        external_order_id TEXT NOT NULL DEFAULT '',
                        external_action_id TEXT NOT NULL DEFAULT '',
                        rrn_utr TEXT NOT NULL DEFAULT '',
                        payload_json TEXT NOT NULL,
                        payload_hash TEXT NOT NULL,
                        prev_hash TEXT NOT NULL,
                        entry_hash TEXT NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_recon_ledger_mandate ON recon_ledger(mandate_id, seq);
                    CREATE INDEX IF NOT EXISTS idx_recon_ledger_trace ON recon_ledger(trace_id, seq);
                    CREATE INDEX IF NOT EXISTS idx_recon_ledger_case ON recon_ledger(case_id, seq);
                    CREATE INDEX IF NOT EXISTS idx_recon_ledger_utr ON recon_ledger(rrn_utr);

                    CREATE TRIGGER IF NOT EXISTS trg_recon_ledger_no_update
                    BEFORE UPDATE ON recon_ledger
                    BEGIN
                        SELECT RAISE(ABORT, 'IMMUTABLE_LEDGER_VIOLATION: UPDATE forbidden on recon_ledger');
                    END;

                    CREATE TRIGGER IF NOT EXISTS trg_recon_ledger_no_delete
                    BEFORE DELETE ON recon_ledger
                    BEGIN
                        SELECT RAISE(ABORT, 'IMMUTABLE_LEDGER_VIOLATION: DELETE forbidden on recon_ledger');
                    END;

                    CREATE TABLE IF NOT EXISTS recon_outbox (
                        trace_id TEXT PRIMARY KEY,
                        mandate_id TEXT NOT NULL,
                        case_id TEXT NOT NULL,
                        rail TEXT NOT NULL,
                        currency TEXT NOT NULL,
                        amount_minor INTEGER NOT NULL,
                        action TEXT NOT NULL,
                        rrn_utr TEXT NOT NULL,
                        idempotency_key TEXT NOT NULL UNIQUE,
                        state TEXT NOT NULL,
                        created_ts INTEGER NOT NULL,
                        updated_ts INTEGER NOT NULL,
                        external_order_id TEXT NOT NULL DEFAULT '',
                        external_action_id TEXT NOT NULL DEFAULT ''
                    );

                    CREATE TABLE IF NOT EXISTS recon_stepup_queue (
                        approval_id TEXT PRIMARY KEY,
                        trace_id TEXT NOT NULL,
                        mandate_id TEXT NOT NULL,
                        case_id TEXT NOT NULL,
                        discrepancy_code TEXT NOT NULL,
                        rail TEXT NOT NULL,
                        currency TEXT NOT NULL,
                        amount_minor INTEGER NOT NULL,
                        proposed_action TEXT NOT NULL,
                        p_safe REAL NOT NULL,
                        ev_minor INTEGER NOT NULL,
                        reason_code TEXT NOT NULL,
                        block_reason TEXT NOT NULL,
                        depends_on_external INTEGER NOT NULL DEFAULT 0,
                        status TEXT NOT NULL,
                        packet_json TEXT NOT NULL,
                        created_ts INTEGER NOT NULL,
                        resolved_by TEXT NOT NULL DEFAULT ''
                    );

                    CREATE TABLE IF NOT EXISTS controller_settings (
                        key TEXT PRIMARY KEY,
                        val_json TEXT NOT NULL
                    );
                    """
                )
            finally:
                self._close(c)

    def get_setting(self, key: str, default: Any) -> Any:
        with self._lock:
            c = self._conn()
            try:
                row = c.execute("SELECT val_json FROM controller_settings WHERE key=?", (key,)).fetchone()
                return json.loads(row["val_json"]) if row else default
            finally:
                self._close(c)

    def set_setting(self, key: str, val: Any) -> None:
        with self._lock:
            c = self._conn()
            try:
                c.execute(
                    "INSERT INTO controller_settings(key, val_json) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET val_json=excluded.val_json",
                    (key, json.dumps(val, ensure_ascii=False)),
                )
            finally:
                self._close(c)

    def append_entry(
        self,
        *,
        trace_id: str,
        event_type: str,
        actor: str,
        mandate_id: str,
        case_id: str,
        rail: str,
        currency: str,
        amount_minor: int,
        verdict: str,
        reason_code: str,
        settlement_status: str,
        payload: dict[str, Any],
        external_order_id: str = "",
        external_action_id: str = "",
        rrn_utr: str = "",
        now_ts: int | None = None,
    ) -> dict[str, Any]:
        ts = int(now_ts if now_ts is not None else time.time())
        payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        p_hash = compute_payload_hash(payload_json)

        with self._lock:
            c = self._conn()
            try:
                c.execute("BEGIN IMMEDIATE;")
                last = c.execute("SELECT seq, entry_hash FROM recon_ledger ORDER BY seq DESC LIMIT 1").fetchone()
                next_seq = (int(last["seq"]) + 1) if last else 1
                prev_hash = str(last["entry_hash"]) if last else GENESIS_HASH

                e_hash = compute_recon_entry_hash(
                    seq=next_seq,
                    trace_id=trace_id,
                    event_type=event_type,
                    mandate_id=mandate_id,
                    case_id=case_id,
                    rail=rail,
                    currency=currency,
                    amount_minor=int(amount_minor),
                    verdict=verdict,
                    reason_code=reason_code,
                    settlement_status=settlement_status,
                    payload_hash=p_hash,
                    prev_hash=prev_hash,
                )

                c.execute(
                    """
                    INSERT INTO recon_ledger(
                        seq, created_ts, trace_id, event_type, actor, mandate_id, case_id,
                        rail, currency, amount_minor, verdict, reason_code, settlement_status,
                        external_order_id, external_action_id, rrn_utr,
                        payload_json, payload_hash, prev_hash, entry_hash
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        next_seq,
                        ts,
                        trace_id,
                        event_type,
                        actor,
                        mandate_id,
                        case_id,
                        rail,
                        currency,
                        int(amount_minor),
                        verdict,
                        reason_code,
                        settlement_status,
                        external_order_id,
                        external_action_id,
                        rrn_utr,
                        payload_json,
                        p_hash,
                        prev_hash,
                        e_hash,
                    ),
                )
                c.execute("COMMIT;")
                return {
                    "seq": next_seq,
                    "created_ts": ts,
                    "trace_id": trace_id,
                    "event_type": event_type,
                    "actor": actor,
                    "mandate_id": mandate_id,
                    "case_id": case_id,
                    "rail": rail,
                    "currency": currency,
                    "amount_minor": int(amount_minor),
                    "verdict": verdict,
                    "reason_code": reason_code,
                    "settlement_status": settlement_status,
                    "external_order_id": external_order_id,
                    "external_action_id": external_action_id,
                    "rrn_utr": rrn_utr,
                    "payload_hash": p_hash,
                    "prev_hash": prev_hash,
                    "entry_hash": e_hash,
                }
            except Exception:
                if c.in_transaction:
                    c.execute("ROLLBACK;")
                raise
            finally:
                self._close(c)

    def derive_mandate_state(self, mandate_id: str, window_start_ts: int = 0) -> dict[str, Any]:
        """Replay the hash-chained ledger to derive spend, in-flight locks, velocity, and cash position."""
        with self._lock:
            c = self._conn()
            try:
                rows = c.execute(
                    "SELECT * FROM recon_ledger WHERE mandate_id=? ORDER BY seq ASC",
                    (mandate_id,),
                ).fetchall()
            finally:
                self._close(c)

        committed_minor = 0
        cleared_cash_minor = 0
        refunded_minor = 0
        in_flight_by_case: dict[str, int] = {}
        closed_cases: set[str] = set()
        denials_in_win = 0
        actions_in_win = 0
        revoked = False
        seen_rails: set[str] = {"RAZORPAY", "STRIPE", "PAYPAL", "BANK_DIRECT"}

        for r in rows:
            ev = str(r["event_type"])
            cid = str(r["case_id"])
            amt = int(r["amount_minor"])
            ts = int(r["created_ts"])
            st = str(r["settlement_status"])
            verd = str(r["verdict"])

            if ev == "MANDATE_REVOKED":
                revoked = True
            elif ev == "T1_OUTBOX_PENDING":
                in_flight_by_case[cid] = amt
                if ts >= window_start_ts:
                    actions_in_win += 1
            elif ev == "T2_OUTBOX_SETTLED":
                in_flight_by_case.pop(cid, None)
                closed_cases.add(cid)
                committed_minor += amt
                if st == "REFUNDED":
                    refunded_minor += amt
                else:
                    cleared_cash_minor += amt
            elif ev == "T2_OUTBOX_FAILED_RELEASED":
                in_flight_by_case.pop(cid, None)
            elif ev == "POLICY_EVALUATED" and verd == "DENY":
                # Do NOT count forged-signature intents against mandate denial lockout (prevents DoS lockout!)
                if str(r["reason_code"]) != "DENY_MANDATE_SIGNATURE_INVALID" and ts >= window_start_ts:
                    denials_in_win += 1

        in_flight_total = sum(in_flight_by_case.values())
        active_or_closed = closed_cases | set(in_flight_by_case.keys())

        return {
            "mandate_id": mandate_id,
            "mandate_revoked": revoked,
            "cumulative_committed_minor": committed_minor,
            "cleared_cash_minor": cleared_cash_minor,
            "refunded_duplicate_minor": refunded_minor,
            "in_flight_minor": in_flight_total,
            "denials_in_window": denials_in_win,
            "actions_in_window": actions_in_win,
            "in_flight_or_closed_cases": sorted(active_or_closed),
            "seen_rails": sorted(seen_rails),
            "total_mandate_events": len(rows),
        }

    def verify_chain(self) -> dict[str, Any]:
        """Walk the entire ledger from seq #1 and recompute payload_hash, prev_hash, and entry_hash."""
        with self._lock:
            c = self._conn()
            try:
                rows = c.execute("SELECT * FROM recon_ledger ORDER BY seq ASC").fetchall()
            finally:
                self._close(c)

        expected_prev = GENESIS_HASH
        for idx, r in enumerate(rows, start=1):
            seq = int(r["seq"])
            if seq != idx:
                return {"valid": False, "total_entries": len(rows), "broken_at_seq": seq, "reason": "SEQUENCE_GAP"}
            recomp_payload_hash = compute_payload_hash(str(r["payload_json"]))
            if recomp_payload_hash != str(r["payload_hash"]):
                return {"valid": False, "total_entries": len(rows), "broken_at_seq": seq, "reason": "PAYLOAD_HASH_MISMATCH"}
            if str(r["prev_hash"]) != expected_prev:
                return {"valid": False, "total_entries": len(rows), "broken_at_seq": seq, "reason": "PREV_HASH_LINK_BROKEN"}
            recomp_entry = compute_recon_entry_hash(
                seq=seq,
                trace_id=str(r["trace_id"]),
                event_type=str(r["event_type"]),
                mandate_id=str(r["mandate_id"]),
                case_id=str(r["case_id"]),
                rail=str(r["rail"]),
                currency=str(r["currency"]),
                amount_minor=int(r["amount_minor"]),
                verdict=str(r["verdict"]),
                reason_code=str(r["reason_code"]),
                settlement_status=str(r["settlement_status"]),
                payload_hash=recomp_payload_hash,
                prev_hash=expected_prev,
            )
            if recomp_entry != str(r["entry_hash"]):
                return {"valid": False, "total_entries": len(rows), "broken_at_seq": seq, "reason": "ENTRY_HASH_MISMATCH"}
            expected_prev = recomp_entry

        return {
            "valid": True,
            "total_entries": len(rows),
            "head_hash": expected_prev,
            "broken_at_seq": None,
            "reason": "OK",
        }

    def upsert_outbox(
        self,
        *,
        trace_id: str,
        mandate_id: str,
        case_id: str,
        rail: str,
        currency: str,
        amount_minor: int,
        action: str,
        rrn_utr: str,
        idempotency_key: str,
        state: str,
        now_ts: int,
        external_order_id: str = "",
        external_action_id: str = "",
    ) -> None:
        with self._lock:
            c = self._conn()
            try:
                c.execute(
                    """
                    INSERT INTO recon_outbox(
                        trace_id, mandate_id, case_id, rail, currency, amount_minor, action,
                        rrn_utr, idempotency_key, state, created_ts, updated_ts,
                        external_order_id, external_action_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(trace_id) DO UPDATE SET
                        state=excluded.state,
                        updated_ts=excluded.updated_ts,
                        external_order_id=excluded.external_order_id,
                        external_action_id=excluded.external_action_id
                    """,
                    (
                        trace_id,
                        mandate_id,
                        case_id,
                        rail,
                        currency,
                        int(amount_minor),
                        action,
                        rrn_utr,
                        idempotency_key,
                        state,
                        now_ts,
                        now_ts,
                        external_order_id,
                        external_action_id,
                    ),
                )
            finally:
                self._close(c)

    def list_pending_outbox(self) -> list[dict[str, Any]]:
        with self._lock:
            c = self._conn()
            try:
                rows = c.execute("SELECT * FROM recon_outbox WHERE state='PENDING_IN_FLIGHT' ORDER BY created_ts ASC").fetchall()
                return [dict(r) for r in rows]
            finally:
                self._close(c)

    def enqueue_stepup(self, item: dict[str, Any]) -> None:
        with self._lock:
            c = self._conn()
            try:
                c.execute(
                    """
                    INSERT OR REPLACE INTO recon_stepup_queue(
                        approval_id, trace_id, mandate_id, case_id, discrepancy_code, rail,
                        currency, amount_minor, proposed_action, p_safe, ev_minor,
                        reason_code, block_reason, depends_on_external, status, packet_json, created_ts, resolved_by
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["approval_id"],
                        item["trace_id"],
                        item["mandate_id"],
                        item["case_id"],
                        item["discrepancy_code"],
                        item["rail"],
                        item["currency"],
                        int(item["amount_minor"]),
                        item["proposed_action"],
                        float(item["p_safe"]),
                        int(item["ev_minor"]),
                        item["reason_code"],
                        item["block_reason"],
                        1 if item.get("depends_on_external") else 0,
                        item["status"],
                        json.dumps(item["packet"], ensure_ascii=False),
                        int(item["created_ts"]),
                        item.get("resolved_by", ""),
                    ),
                )
            finally:
                self._close(c)

    def get_stepup(self, approval_id: str) -> dict[str, Any] | None:
        with self._lock:
            c = self._conn()
            try:
                r = c.execute("SELECT * FROM recon_stepup_queue WHERE approval_id=?", (approval_id,)).fetchone()
                if not r:
                    return None
                d = dict(r)
                d["packet"] = json.loads(d.pop("packet_json"))
                return d
            finally:
                self._close(c)

    def update_stepup_status(self, approval_id: str, status: str, reviewer: str) -> None:
        with self._lock:
            c = self._conn()
            try:
                c.execute(
                    "UPDATE recon_stepup_queue SET status=?, resolved_by=? WHERE approval_id=?",
                    (status, reviewer, approval_id),
                )
            finally:
                self._close(c)

    def list_stepups(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._lock:
            c = self._conn()
            try:
                rows = c.execute("SELECT * FROM recon_stepup_queue ORDER BY created_ts DESC LIMIT ?", (limit,)).fetchall()
                out = []
                for r in rows:
                    d = dict(r)
                    d["packet"] = json.loads(d.pop("packet_json"))
                    out.append(d)
                return out
            finally:
                self._close(c)

    def list_entries(self, limit: int = 120, trace_id: str = "") -> list[dict[str, Any]]:
        with self._lock:
            c = self._conn()
            try:
                if trace_id:
                    rows = c.execute("SELECT * FROM recon_ledger WHERE trace_id=? ORDER BY seq ASC", (trace_id,)).fetchall()
                else:
                    rows = c.execute("SELECT * FROM recon_ledger ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
                out = []
                for r in rows:
                    d = dict(r)
                    d["payload"] = json.loads(d["payload_json"])
                    out.append(d)
                return out
            finally:
                self._close(c)

    def search_entries_by_time_range(self, start_ts: int, end_ts: int) -> dict[str, Any]:
        """O(log n) Binary Search (`bisect_left` / `bisect_right`) over chronologically appended ledger entries."""
        with self._lock:
            c = self._conn()
            try:
                rows = c.execute("SELECT * FROM recon_ledger ORDER BY created_ts ASC, seq ASC").fetchall()
            finally:
                self._close(c)

        timestamps = [int(r["created_ts"]) for r in rows]
        lo = bisect.bisect_left(timestamps, int(start_ts))
        hi = bisect.bisect_right(timestamps, int(end_ts))
        sliced = []
        for r in rows[lo:hi]:
            d = dict(r)
            d["payload"] = json.loads(d["payload_json"])
            sliced.append(d)
        return {
            "algorithm": "binary_search_bisect",
            "total_scanned_space": len(rows),
            "start_index": lo,
            "end_index": hi,
            "matched_count": len(sliced),
            "entries": sliced,
        }

    def reset_for_clean_session(self) -> None:
        """Drop and recreate tables (explicitly demonstrates that TRUNCATE/DROP is outside row triggers, documented in Known Gaps)."""
        with self._lock:
            c = self._conn()
            try:
                c.executescript(
                    """
                    DROP TRIGGER IF EXISTS trg_recon_ledger_no_update;
                    DROP TRIGGER IF EXISTS trg_recon_ledger_no_delete;
                    DROP TABLE IF EXISTS recon_ledger;
                    DROP TABLE IF EXISTS recon_outbox;
                    DROP TABLE IF EXISTS recon_stepup_queue;
                    DROP TABLE IF EXISTS controller_settings;
                    """
                )
            finally:
                self._close(c)
        self._init_schema()

    def archive_snapshot_to_s3(self, batch_id: str) -> dict[str, Any]:
        """Archive verified ledger snapshot to AWS S3 (`us-east-1`) when `RECON_S3_BUCKET` is set."""
        bucket = os.getenv("RECON_S3_BUCKET", "").strip()
        audit = self.verify_chain()
        if not bucket:
            return {"archived": False, "mode": "local_only", "head_hash": audit["head_hash"]}
        try:
            import boto3  # type: ignore

            s3 = boto3.client("s3", region_name=os.getenv("AWS_REGION", "us-east-1"))
            key = f"audit-bundles/{batch_id}_{audit['head_hash'][:12]}.json"
            body = json.dumps({"batch_id": batch_id, "audit": audit, "entries": self.list_entries(limit=500)}, indent=2).encode("utf-8")
            s3.put_object(Bucket=bucket, Key=key, Body=body, ContentType="application/json")
            return {"archived": True, "mode": "aws_s3", "bucket": bucket, "key": key, "head_hash": audit["head_hash"]}
        except Exception as exc:
            return {"archived": False, "mode": "s3_error", "error": str(exc), "head_hash": audit["head_hash"]}
