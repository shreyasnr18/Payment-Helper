"""Gateway-Independent Multi-Rail Bank Statement Engine & School/College Portal Bridge.

Handles the 50%+ of Indian school/college fee payments that NEVER touch Razorpay:
  - Direct Bank UPI QR Code Stickers (GPay / PhonePe / Paytm -> SBI / BOI / HDFC Current Account)
  - Direct NEFT / RTGS / IMPS Parent Bank Transfers

Plus bridges verified recoveries straight into any School/College ERP via 3 modes:
  1. Outbound HMAC-Signed Webhook Callback (`POST` to college ERP endpoint)
  2. Direct SQL Student Fee Table (`erp_student_fees` atomic `UNPAID` -> `PAID_RECOVERED` update)
  3. Legacy Tally / Closed ERP Import CSV & Corporate Netbanking NEFT Bulk-Refund CSV
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import os
import re
import sqlite3
import threading
import time
import urllib.request
from typing import Any


# Regexes extracting real Indian payment rail identifiers from messy bank passbook narrations
_UPI_UTR_RE = re.compile(r"(?:UPI(?:/CR|/DR|/P2A|/P2M)?[/-])(\d{12})\b", re.IGNORECASE)
_IMPS_UTR_RE = re.compile(r"(?:IMPS(?:/P2A|/AB)?[/-])(\d{12})\b", re.IGNORECASE)
_NEFT_UTR_RE = re.compile(r"\b([A-Z]{4}[NHR]\d{11,16})\b", re.IGNORECASE)
_GENERIC_12_RE = re.compile(r"\b(\d{12})\b")

SAMPLE_COLLEGE_BANK_STATEMENT_CSV = """txn_date,narration,credit_inr,debit_inr,balance_inr
2026-12-31,BY TRANSFER-UPI/CR/436519283746/AARAV SHARMA/OKAXIS/1MS22CS001,85000.00,0.00,485000.00
2026-12-31,NEFT*SBINN26365009182*DIYA NAIR TUITION FEE*1MS22CS014,91500.00,0.00,576500.00
2026-12-31,BY TRANSFER-UPI/CR/436599887766/ROHAN K/OKHDFCBANK,85000.00,0.00,661500.00
2026-12-31,BY TRANSFER-UPI/CR/436599887799/ROHAN K/OKHDFCBANK,85000.00,0.00,746500.00
2026-12-31,BY TRANSFER-UPI/CR/436511112222/FAKE SCREENSHOT STUDENT/OKICICI,85.00,0.00,746585.00
2026-12-31,IMPS/P2A/436544556677/PRIYA MENON HOSTEL FEE,62000.00,0.00,808585.00
"""

SAMPLE_STUDENT_FEE_CLAIMS = [
    {"student_id": "1MS22CS001", "student_name": "Aarav Sharma", "rail": "UPI_QR", "claimed_utr": "436519283746", "claimed_amount_inr": 85000.0, "age_minutes": 45},
    {"student_id": "1MS22CS014", "student_name": "Diya Nair", "rail": "NEFT", "claimed_utr": "SBINN26365009182", "claimed_amount_inr": 91500.0, "age_minutes": 90},
    {"student_id": "1MS22EC008", "student_name": "Rohan Kulkarni", "rail": "UPI_QR", "claimed_utr": "436599887799", "claimed_amount_inr": 85000.0, "age_minutes": 30},
    {"student_id": "1MS22ME019", "student_name": "Vikram Das", "rail": "UPI_QR", "claimed_utr": "436511112222", "claimed_amount_inr": 85000.0, "age_minutes": 180},
    {"student_id": "1MS22IS022", "student_name": "Sneha Reddy", "rail": "NEFT", "claimed_utr": "HDFCN26365990011", "claimed_amount_inr": 91500.0, "age_minutes": 25},
    {"student_id": "1MS22CS031", "student_name": "Karan Mehta", "rail": "IMPS", "claimed_utr": "837465", "claimed_amount_inr": 62000.0, "age_minutes": 60},
]


def extract_utr_and_rail_from_narration(narration: str) -> tuple[str, str, str]:
    """Return (utr, detected_rail, payer_tag) from messy Indian bank statement narration."""
    text = (narration or "").strip()
    m_upi = _UPI_UTR_RE.search(text)
    if m_upi:
        parts = [p.strip() for p in text.split("/") if p.strip()]
        payer = parts[3] if len(parts) > 3 else "UPI_PAYER"
        return m_upi.group(1).upper(), "UPI_QR", payer

    m_imps = _IMPS_UTR_RE.search(text)
    if m_imps:
        parts = [p.strip() for p in text.split("/") if p.strip()]
        payer = parts[3] if len(parts) > 3 else "IMPS_PAYER"
        return m_imps.group(1).upper(), "IMPS", payer

    m_neft = _NEFT_UTR_RE.search(text)
    if m_neft:
        parts = [p.strip() for p in re.split(r"[\*/\-]", text) if p.strip()]
        payer = parts[2] if len(parts) > 2 else "NEFT_PAYER"
        return m_neft.group(1).upper(), "NEFT", payer

    m_gen = _GENERIC_12_RE.search(text)
    if m_gen:
        return m_gen.group(1), "BANK_TRANSFER", "BANK_PAYER"
    return "", "UNKNOWN", "UNKNOWN"


def parse_bank_statement_csv(csv_text: str) -> dict[str, Any]:
    """Build O(1) full-UTR + O(1) truncated-suffix6 hash maps + duplicate payer detector."""
    reader = csv.DictReader(io.StringIO((csv_text or "").strip()))
    exact_map: dict[str, dict[str, Any]] = {}
    suffix6_map: dict[str, list[dict[str, Any]]] = {}
    payer_amount_counts: dict[tuple[str, float], list[str]] = {}
    parsed_rows: list[dict[str, Any]] = []

    for idx, row in enumerate(reader, start=1):
        norm = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
        narration = norm.get("narration") or norm.get("description") or norm.get("particulars") or ""
        raw_cr = (norm.get("credit_inr") or norm.get("credit") or norm.get("deposit") or "0").replace(",", "")
        try:
            credit_inr = round(float(raw_cr or 0.0), 2)
        except ValueError:
            credit_inr = 0.0
        if credit_inr <= 0:
            continue

        utr, rail, payer_tag = extract_utr_and_rail_from_narration(narration)
        if not utr:
            utr = f"ROW_{idx}"
        entry = {
            "row_num": idx,
            "txn_date": norm.get("txn_date") or norm.get("date") or "",
            "narration": narration,
            "utr": utr,
            "rail": rail,
            "payer_tag": payer_tag.upper(),
            "credit_inr": credit_inr,
        }
        parsed_rows.append(entry)
        exact_map[utr] = entry
        if len(utr) >= 6:
            suffix6_map.setdefault(utr[-6:], []).append(entry)
        if payer_tag != "UNKNOWN":
            payer_amount_counts.setdefault((payer_tag.upper(), credit_inr), []).append(utr)

    duplicate_utrs: set[str] = set()
    for (_payer, _amt), utrs in payer_amount_counts.items():
        if len(utrs) > 1:
            # First UTR is canonical fee credit; subsequent credits from same payer/amount are double-pays!
            for extra_utr in utrs[1:]:
                duplicate_utrs.add(extra_utr)

    return {
        "rows_parsed": len(parsed_rows),
        "exact_map": exact_map,
        "suffix6_map": suffix6_map,
        "duplicate_utrs": duplicate_utrs,
        "rows": parsed_rows,
    }


def reconcile_multi_rail_claims(
    claims: list[dict[str, Any]],
    statement_csv: str,
) -> dict[str, Any]:
    """Deterministically reconcile UPI QR, NEFT, IMPS & RTGS fee claims against real bank passbook CSV."""
    idx = parse_bank_statement_csv(statement_csv)
    exact_map = idx["exact_map"]
    suffix6_map = idx["suffix6_map"]
    dup_utrs = idx["duplicate_utrs"]

    results: list[dict[str, Any]] = []
    erp_cleared: list[dict[str, Any]] = []
    neft_refunds: list[dict[str, Any]] = []
    fraud_alerts = 0

    for c in claims:
        sid = str(c.get("student_id") or "").strip().upper()
        sname = str(c.get("student_name") or "Student").strip()
        rail = str(c.get("rail") or "UPI_QR").strip().upper()
        claimed_utr = re.sub(r"[^A-Za-z0-9]", "", str(c.get("claimed_utr") or "")).upper()
        claimed_amt = round(float(c.get("claimed_amount_inr") or 0.0), 2)
        age_min = int(c.get("age_minutes") or 60)

        matched = exact_map.get(claimed_utr)
        match_mode = "EXACT_UTR_O1" if matched else "NONE"
        if not matched and len(claimed_utr) == 6:
            cands = [e for e in suffix6_map.get(claimed_utr, []) if abs(e["credit_inr"] - claimed_amt) < 0.01]
            if len(cands) == 1:
                matched = cands[0]
                match_mode = "TRUNCATED_SUFFIX6_MATCH"

        if matched:
            actual_amt = matched["credit_inr"]
            if abs(actual_amt - claimed_amt) >= 0.01:
                fraud_alerts += 1
                verdict = "TAMPERED_AMOUNT_MISMATCH_BLOCKED"
                action = f"BLOCK FEE RECEIPT — Student claimed ₹{claimed_amt:,.2f}, bank credited only ₹{actual_amt:,.2f} (Edited screenshot alert)."
            elif matched["utr"] in dup_utrs:
                verdict = "DUPLICATE_BANK_CREDIT_REFUND_QUEUED"
                action = f"Double {matched['rail']} credit detected from {matched['payer_tag']}. Added ₹{actual_amt:,.2f} to Corporate NEFT Refund Batch."
                neft_refunds.append({
                    "student_id": sid,
                    "student_name": sname,
                    "duplicate_utr": matched["utr"],
                    "refund_amount_inr": actual_amt,
                    "rail": "NEFT_BULK_REFUND",
                })
            else:
                verdict = "RECOVERED_VERIFIED_IN_BANK"
                action = f"Verified ₹{actual_amt:,.2f} in bank passbook ({match_mode}). Ready to push PAID to School/College Portal."
                erp_cleared.append({
                    "student_id": sid,
                    "student_name": sname,
                    "verified_utr": matched["utr"],
                    "amount_inr": actual_amt,
                    "rail": matched["rail"],
                    "status": "PAID_RECOVERED",
                })
            results.append({
                "student_id": sid,
                "student_name": sname,
                "rail": matched["rail"],
                "claimed_utr": claimed_utr,
                "verified_utr": matched["utr"],
                "claimed_amount_inr": claimed_amt,
                "bank_credited_inr": actual_amt,
                "verdict": verdict,
                "match_mode": match_mode,
                "recovery_output": action,
            })
        else:
            # No bank credit yet — apply RBI rail-specific settlement window!
            if rail in ("NEFT", "RTGS") and age_min < 120:
                verdict = "IN_TRANSIT_RBI_NEFT_BATCH"
                action = f"NEFT settles in 30-min RBI clearing batches ({age_min}m elapsed). Hold double-pay; re-check next batch."
            elif age_min >= 1440:
                verdict = "BREACHED_T_PLUS_1_NODAL_TRACE"
                action = f"Uncredited past RBI T+1 window ({age_min // 60}h). Generated NPCI UDIR / Bank Nodal Trace Packet."
            else:
                fraud_alerts += 1
                verdict = "UNCREDITED_UTR_HOLD_RECEIPT"
                action = "UTR absent from bank statement. Do NOT issue fee receipt until next statement sync."
            results.append({
                "student_id": sid,
                "student_name": sname,
                "rail": rail,
                "claimed_utr": claimed_utr,
                "verified_utr": "",
                "claimed_amount_inr": claimed_amt,
                "bank_credited_inr": 0.0,
                "verdict": verdict,
                "match_mode": "NOT_IN_STATEMENT",
                "recovery_output": action,
            })

    return {
        "ok": True,
        "statement_rows_indexed": idx["rows_parsed"],
        "claims_evaluated": len(claims),
        "recovered_for_erp_sync": len(erp_cleared),
        "duplicate_refunds_queued": len(neft_refunds),
        "fraud_or_uncredited_holds": fraud_alerts,
        "results": results,
        "erp_sync_payload": erp_cleared,
        "neft_refund_batch": neft_refunds,
        "erp_import_csv": _to_csv(erp_cleared, ["student_id", "student_name", "verified_utr", "amount_inr", "rail", "status"]),
        "neft_refund_csv": _to_csv(neft_refunds, ["student_id", "student_name", "duplicate_utr", "refund_amount_inr", "rail"]),
    }


def _to_csv(rows: list[dict[str, Any]], fieldnames: list[str]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for r in rows:
        writer.writerow({k: r.get(k, "") for k in fieldnames})
    return buf.getvalue()


# ---------------------------------------------------------------------------
# School / College Portal Bridge (Webhook + Direct SQL Fee Table + CSV Watch)
# ---------------------------------------------------------------------------
class PortalBridgeManager:
    """Bridges Recovery Model verdicts directly into a School / College ERP Fee Table."""

    def __init__(self, db_path: str | None = None) -> None:
        default_db = "/tmp/campus_erp_bridge.db" if os.name != "nt" else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "recon_controller.db")
        self.db_path = db_path or os.getenv("ERP_BRIDGE_DB_PATH", default_db)
        self._lock = threading.RLock()
        self.config: dict[str, Any] = {
            "mode": "DIRECT_SQL_AND_WEBHOOK",
            "webhook_url": "",
            "webhook_secret": "erp_bridge_hmac_2026",
            "watch_folder": "sync_outbox/",
        }
        self._init_erp_table()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db_path, timeout=10.0)
        c.row_factory = sqlite3.Row
        return c

    def _init_erp_table(self) -> None:
        with self._lock:
            c = self._conn()
            try:
                c.execute(
                    """
                    CREATE TABLE IF NOT EXISTS erp_student_fees (
                        student_id TEXT PRIMARY KEY,
                        student_name TEXT NOT NULL,
                        fee_due_inr REAL NOT NULL,
                        fee_status TEXT NOT NULL DEFAULT 'UNPAID',
                        verified_utr TEXT NOT NULL DEFAULT '',
                        payment_rail TEXT NOT NULL DEFAULT '',
                        updated_ts INTEGER NOT NULL
                    )
                    """
                )
                count = c.execute("SELECT COUNT(*) AS n FROM erp_student_fees").fetchone()["n"]
                if count == 0:
                    now = int(time.time())
                    seeds = [
                        ("1MS22CS001", "Aarav Sharma", 85000.0, "UNPAID", "", "", now),
                        ("1MS22CS014", "Diya Nair", 91500.0, "UNPAID", "", "", now),
                        ("1MS22EC008", "Rohan Kulkarni", 85000.0, "UNPAID", "", "", now),
                        ("1MS22ME019", "Vikram Das", 85000.0, "UNPAID", "", "", now),
                        ("1MS22IS022", "Sneha Reddy", 91500.0, "UNPAID", "", "", now),
                        ("1MS22CS031", "Karan Mehta", 62000.0, "UNPAID", "", "", now),
                    ]
                    c.executemany(
                        "INSERT OR IGNORE INTO erp_student_fees VALUES (?, ?, ?, ?, ?, ?, ?)",
                        seeds,
                    )
                c.commit()
            finally:
                c.close()

    def configure(self, *, mode: str = "", webhook_url: str = "", watch_folder: str = "") -> dict[str, Any]:
        with self._lock:
            if mode:
                self.config["mode"] = mode.strip().upper()
            if webhook_url is not None:
                self.config["webhook_url"] = webhook_url.strip()
            if watch_folder:
                self.config["watch_folder"] = watch_folder.strip()
            return dict(self.config)

    def list_erp_fees(self) -> list[dict[str, Any]]:
        with self._lock:
            c = self._conn()
            try:
                rows = c.execute("SELECT * FROM erp_student_fees ORDER BY student_id ASC").fetchall()
                return [dict(r) for r in rows]
            finally:
                c.close()

    def reset_erp_fees(self) -> list[dict[str, Any]]:
        with self._lock:
            c = self._conn()
            try:
                c.execute("UPDATE erp_student_fees SET fee_status='UNPAID', verified_utr='', payment_rail='', updated_ts=?", (int(time.time()),))
                c.commit()
            finally:
                c.close()
        return self.list_erp_fees()

    def push_recovered_to_erp(self, cleared_items: list[dict[str, Any]]) -> dict[str, Any]:
        """Update Direct SQL Student Fee Table + fire HMAC-signed outbound webhook if configured."""
        updated = 0
        now = int(time.time())
        with self._lock:
            c = self._conn()
            try:
                for item in cleared_items:
                    sid = str(item.get("student_id") or "").strip().upper()
                    utr = str(item.get("verified_utr") or "").strip()
                    rail = str(item.get("rail") or "BANK_DIRECT").strip()
                    amt = float(item.get("amount_inr") or 0.0)
                    sname = str(item.get("student_name") or "Student").strip()
                    if not sid or not utr:
                        continue
                    cur = c.execute(
                        "UPDATE erp_student_fees SET fee_status='PAID_RECOVERED', verified_utr=?, payment_rail=?, updated_ts=? WHERE student_id=?",
                        (utr, rail, now, sid),
                    )
                    if cur.rowcount == 0:
                        c.execute(
                            "INSERT INTO erp_student_fees VALUES (?, ?, ?, 'PAID_RECOVERED', ?, ?, ?)",
                            (sid, sname, amt, utr, rail, now),
                        )
                    updated += 1
                c.commit()
            finally:
                c.close()

        webhook_delivery = {"configured": bool(self.config.get("webhook_url")), "delivered": False}
        wh_url = str(self.config.get("webhook_url") or "").strip()
        if wh_url.startswith(("http://", "https://")) and cleared_items:
            raw_payload = json.dumps({"event": "erp.fees_recovered", "items": cleared_items, "ts": now}).encode("utf-8")
            sig = hmac.new(str(self.config["webhook_secret"]).encode("utf-8"), raw_payload, hashlib.sha256).hexdigest()
            try:
                req = urllib.request.Request(
                    wh_url,
                    data=raw_payload,
                    headers={"Content-Type": "application/json", "X-PaymentHelper-Signature": sig},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    webhook_delivery = {"configured": True, "delivered": True, "http_status": resp.status}
            except Exception as exc:
                webhook_delivery = {"configured": True, "delivered": False, "error": str(exc)[:160]}

        return {
            "ok": True,
            "bridge_mode": self.config["mode"],
            "sql_rows_updated": updated,
            "webhook_delivery": webhook_delivery,
            "erp_table": self.list_erp_fees(),
        }


PORTAL_BRIDGE = PortalBridgeManager()
