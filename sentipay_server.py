import base64
import ctypes
import hashlib
import importlib.util as _ilu
import json
import os
import secrets
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from cpp_mysql_engine import SettleHoldSwitch

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PORTAL_PATH = os.path.join(BASE_DIR, "sentipay_portal.html")

SENTIS_RATES = {"INR": 100.0, "JPY": 180.0, "USD": 1.20, "EUR": 1.10, "GBP": 0.95, "AED": 4.40, "SGD": 1.60, "AUD": 1.80}

SWITCH = SettleHoldSwitch(db_password=os.getenv("MYSQL_PASSWORD", "sentinel2026"))
SWITCH.lib.cpp_scan_binary_tamper.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
SWITCH.lib.cpp_scan_binary_tamper.restype = ctypes.c_int

FUND_ACCOUNTS: dict[str, dict] = {}
RECENT_PAYOUTS: list[dict] = []

_rt_spec = _ilu.spec_from_file_location("gw_rt", os.path.join(BASE_DIR, "backend", "12_governance_and_wiring.py"))
_rt_mod = _ilu.module_from_spec(_rt_spec)
_rt_spec.loader.exec_module(_rt_mod)
RUNTIME = _rt_mod.BackendRuntime(BASE_DIR)

# Shared portal state, so every open screen sees the same data.
STATE_PATH = os.path.join(BASE_DIR, "sentipay_state.json")
STATE_LOCK = threading.Lock()


SESSIONS: dict[str, str] = {}


def load_state() -> dict:
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"accounts": {}}


def write_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_PATH)


def now_ms():
    return int(time.time() * 1000)


def find_merchant(state, mid):
    return next((a for a in state["accounts"].values() if a["db"] and a["db"]["mid"] == mid), None)


def credit(payee, payer, payout):
    db = payee["db"]
    db["bal"] = round(db["bal"] + payout["amt"], 2)
    db["pay"].insert(0, {"id": "pay_" + payout["id"][5:], "cust": payer["db"]["name"], "amt": payout["amt"],
        "note": payout["why"], "status": "captured", "method": "SentiPay", "t": now_ms(), "made": now_ms(),
        "ev": [{"t": now_ms(), "text": "Payment captured by SentiPay"}]})
    payee["version"] += 1


FX_CODE = {"IN": "INR", "JP": "JPY", "US": "USD", "EU": "EUR", "GB": "GBP", "AE": "AED", "SG": "SGD", "AU": "AUD"}
RECENT_TRANSFERS: dict[str, list] = {}


def ensure_merchant(db):
    """Add the shop to MySQL only if missing, so an existing balance is never reset."""
    inr = round(db["bal"] * SENTIS_RATES["INR"], 2)
    conn = SWITCH._connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT IGNORE INTO merchants (merchant_id, business_name, category_policy,
                   verified_average_ticket_size, historical_standard_deviation,
                   baseline_transactions_per_minute, rolling_settlement_cap_inr, merchant_discount_rate,
                   available_nodal_balance_inr, quarantined_escrow_balance_inr, ewma_current_baseline)
                   VALUES (%s, %s, 'STANDARD', 25000, 6250, 1.2, 1000000, 0.02, %s, 0, 25000)""",
                (db["mid"], db["name"], inr),
            )
        conn.commit()
    finally:
        conn.close()


class SentiPayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        print(f"[SentiPay HTTP] {self.address_string()} - {fmt % args}", flush=True)

    def _send_json(self, code: int, body: dict, trace_id: str | None = None):
        tid = trace_id or _rt_mod.obs.generate_trace_id()
        raw = json.dumps(body, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        RUNTIME.apply_headers(self, tid, is_static=False)
        self.end_headers()
        self.wfile.write(raw)

    def _send_html(self, file_path: str):
        tid = _rt_mod.obs.generate_trace_id()
        try:
            safe_path = _rt_mod.sec.resolve_safe_path(BASE_DIR, os.path.basename(file_path))
        except PermissionError:
            self._send_json(403, {"error": "Forbidden path"}, trace_id=tid)
            return
        if not os.path.exists(safe_path):
            self._send_json(404, {"error": "sentipay_portal.html not found"}, trace_id=tid)
            return
        with open(safe_path, "rb") as f:
            html = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html)))
        RUNTIME.apply_headers(self, tid, is_static=False)
        self.end_headers()
        self.wfile.write(html)

    def _email(self):
        return SESSIONS.get(self.headers.get("X-SP", ""))

    def _session(self, email, token):
        raw = json.dumps({"email": email, "token": token}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _app_api(self, path, data):
        """Accounts, per-account state and shop-to-shop transfers."""
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._send_json(415, {"error": "JSON required"})
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))
        if path == "/v1/logout":
            SESSIONS.pop(self.headers.get("X-SP", ""), None)
            return self._session(None, "")
        with STATE_LOCK:
            state = load_state()
            accounts = state["accounts"]
            if path in ("/v1/signup", "/v1/login"):
                # Sandbox: the email only picks which shop to open. Passwords are ignored.
                if not email:
                    return self._send_json(400, {"error": "Type any email to continue"})
                if email not in accounts:
                    accounts[email] = {"version": 0, "db": None}
                    write_state(state)
                token = secrets.token_urlsafe(24)
                SESSIONS[token] = email
                return self._session(email, token)

            me = accounts.get(self._email())
            if not me:
                return self._send_json(401, {"error": "Please sign in"})
            if path == "/v1/app":
                if data.get("version") != me["version"]:
                    return self._send_json(409, {"error": "State is out of date"})
                me["db"], me["version"] = data.get("db"), me["version"] + 1
                write_state(state)
                return self._send_json(200, {"version": me["version"]})
            if not me["db"]:
                return self._send_json(400, {"error": "Finish account setup first"})

            if path == "/v1/decide":
                payout = next((o for o in me["db"]["out"] if o["id"] == data.get("id")), None)
                if data.get("reverse"):
                    if not payout or payout["status"] != "processed" or not payout.get("to"):
                        return self._send_json(400, {"error": "Only a cleared shop payment can be reversed"})
                    payee = find_merchant(state, payout["to"])
                    if payee["db"]["bal"] < payout["amt"]:
                        return self._send_json(400, {"error": "The receiving shop has too little balance"})
                    saga = getattr(SWITCH, "saga_reverse_payout", None)
                    if not saga:
                        return self._send_json(501, {"error": "The engine has no saga_reverse_payout"})
                    res = saga(payout["id"][5:])
                    print(f"[SAGA REVERSAL] {payout['id']} -> {res}", flush=True)
                    if res is False or (isinstance(res, dict) and (res.get("error") or res.get("http_code", 200) >= 400)):
                        return self._send_json(409, {"error": "The engine refused the reversal"})
                    amt = payout["amt"]
                    payout["status"], payout["decided"] = "reversed", now_ms()
                    me["db"]["bal"] = round(me["db"]["bal"] + amt, 2)
                    payee["db"]["bal"] = round(payee["db"]["bal"] - amt, 2)
                    for p in payee["db"]["pay"]:
                        if p["id"] == "pay_" + payout["id"][5:]:
                            p.update(status="refunded", paid=True, refunds=[{"amt": amt, "why": "Reversed"}])
                            p["ev"].append({"t": now_ms(), "text": "Refunded: saga reversal"})
                    me["version"] += 1
                    payee["version"] += 1
                    write_state(state)
                    return self._send_json(200, {"status": "reversed"})
                if not payout or payout["status"] != "queued" or not payout.get("to"):
                    return self._send_json(400, {"error": "Nothing to decide"})
                payout["decided"] = now_ms()
                if data.get("approve"):
                    payout["status"] = "processed"
                    payout["utr"] = f"SP{now_ms()}"
                    credit(find_merchant(state, payout["to"]), me, payout)
                else:
                    payout["status"] = "rejected"
                    me["db"]["bal"] = round(me["db"]["bal"] + payout["amt"], 2)
                me["version"] += 1
                write_state(state)
                return self._send_json(200, {"status": payout["status"]})

            # /v1/transfer
            payee = find_merchant(state, str(data.get("to", "")).strip().upper())
            amount = round(float(data.get("sentis", 0)), 2)
            note = str(data.get("note", "")).strip()[:80]
            if not payee or payee is me:
                return self._send_json(404, {"error": "No other shop has that SentiPay ID"})
            if not 0 < amount <= me["db"]["bal"]:
                return self._send_json(400, {"error": "Enter an amount within your balance"})
            if not note:
                return self._send_json(400, {"error": "Enter the contract or invoice number"})
            event_id = "evt_sp_" + secrets.token_hex(5)
            ensure_merchant(me["db"])
            mid, now = me["db"]["mid"], time.time()
            recent = [t for t in RECENT_TRANSFERS.get(mid, []) if now - t < 60] + [now]
            RECENT_TRANSFERS[mid] = recent
            attack = bool(data.get("attack"))
            burst = len(recent) > 3
            count = 18 if attack else len(recent)
            ring = 6 if attack else 1
            linked_risk = 88.0 if attack or burst else 15.0
            ist_hour = 2 if attack else int((now + 19800) // 3600 % 24)
            payload = {
                "event_id": event_id,
                "merchant_id": me["db"]["mid"],
                "beneficiary_hash": hashlib.sha256(payee["db"]["mid"].encode()).hexdigest()[:24],
                "current_transaction_amount": round(amount * SENTIS_RATES["INR"], 2),
                "ist_hour": ist_hour,
                "transactions_in_window": count,
                "connected_ring_size": ring,
                "maximum_linked_account_risk": linked_risk,
                "document_tamper_score": 12.0,
            }
            raw = json.dumps(payload, sort_keys=True).encode()
            res = SWITCH.process_payout(payload, SWITCH.sign_payload(raw), raw_body=raw)
            if res.get("http_code", 200) >= 400:
                return self._send_json(res["http_code"], {"error": f"Risk engine refused the payment: {res}"})
            held = res.get("state") == "SHADOW_QUARANTINE"
            payout = {"id": "pout_" + event_id, "to": payee["db"]["mid"], "n": payee["db"]["name"],
                "c": payee["db"]["country"], "amt": amount, "why": note, "t": now_ms(),
                "status": "queued" if held else "processed", "utr": "" if held else f"SP{now_ms()}"}
            me["db"]["bal"] = round(me["db"]["bal"] - amount, 2)
            me["db"]["out"].insert(0, payout)
            me["version"] += 1
            if not held:
                credit(payee, me, payout)
            write_state(state)
            foreign = round(amount * SENTIS_RATES.get(FX_CODE.get(payout["c"]), 1.0), 2)
            print("\n".join(["", "=" * 80,
                f"[TRANSFER TRACE] {event_id} | {me['db']['name']} -> {payee['db']['name']}",
                f"  1 FX       : {amount} SENTIS = INR {payload['current_transaction_amount']} = {foreign} {FX_CODE.get(payout['c'])}",
                f"  2 Signals  : hour={ist_hour} window={count} ring={ring} simulated_attack={attack}",
                f"  3 Scoring  : drift={res.get('drift_ratio')} ml={res.get('ml_prob')} final={res.get('final_score')} cutoff={res.get('cutoff')}",
                f"  4 Ledger   : state={res.get('state')} audit={res.get('audit_hash')} latency_ms={res.get('latency_ms')}",
                f"  5 Response : {payout['status']}", "=" * 80]), flush=True)
            return self._send_json(200, {"status": payout["status"]})

    def do_GET(self):
        ctx = RUNTIME.begin_request(self.client_address[0], self.path)
        path = ctx["path"]
        if not ctx["allowed"]:
            self._send_json(429, {"error": "Rate limit exceeded", "retry_after_sec": ctx["retry_after"]}, trace_id=ctx["trace_id"])
            RUNTIME.end_request(ctx, 429, "RATE_LIMIT_429")
            return

        if path == "/healthz":
            self._send_json(200, _rt_mod.obs.build_liveness_payload(), trace_id=ctx["trace_id"])
            RUNTIME.end_request(ctx, 200)
            return

        if path == "/readyz":
            try:
                c = SWITCH._connect()
                c.ping(reconnect=True)
                c.close()
                db_ok = True
            except Exception:
                db_ok = False
            code, body = _rt_mod.obs.build_readiness_payload(db_ok, SWITCH.lib is not None, _rt_mod.resil.MYSQL_CIRCUIT.state)
            self._send_json(code, body, trace_id=ctx["trace_id"])
            RUNTIME.end_request(ctx, code)
            return

        if path == "/metrics":
            self._send_json(200, _rt_mod.obs.TELEMETRY.snapshot(), trace_id=ctx["trace_id"])
            RUNTIME.end_request(ctx, 200)
            return

        if path == "/openapi.json":
            self._send_json(200, _rt_mod.hooks.OPENAPI_SPEC, trace_id=ctx["trace_id"])
            RUNTIME.end_request(ctx, 200)
            return

        if path in ("/", "/index.html"):
            self._send_html(PORTAL_PATH)
            RUNTIME.end_request(ctx, 200)
            return

        if path == "/v1/shops":
            with STATE_LOCK:
                accounts = load_state()["accounts"]
            return self._send_json(200, {"shops": [
                {"email": e, "name": a["db"]["name"], "country": a["db"]["country"], "mid": a["db"]["mid"]}
                for e, a in accounts.items() if a["db"]]})

        if path in ("/v1/app", "/v1/lookup"):
            with STATE_LOCK:
                state = load_state()
            me = state["accounts"].get(self._email())
            if not me:
                return self._send_json(401, {"error": "Please sign in"})
            if path == "/v1/app":
                return self._send_json(200, {"version": me["version"], "db": me["db"]})
            other = find_merchant(state, self.path.partition("?id=")[2].upper())
            if not other:
                return self._send_json(404, {"error": "No shop has that SentiPay ID"})
            return self._send_json(200, {"name": other["db"]["name"], "country": other["db"]["country"]})

        if path == "/v1/state":
            conn = SWITCH._connect()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT
                            merchant_id,
                            business_name,
                            category_policy,
                            verified_average_ticket_size,
                            available_nodal_balance_inr
                        FROM merchants
                        ORDER BY merchant_id ASC
                        """
                    )
                    merchants = cur.fetchall()

                    cur.execute(
                        """
                        SELECT
                            l.event_id,
                            l.merchant_id,
                            l.beneficiary_hash,
                            l.current_transaction_amount,
                            l.settlement_state,
                            l.created_at
                        FROM risk_ledger l
                        ORDER BY l.ledger_id DESC
                        LIMIT 20
                        """
                    )
                    ledger_rows = cur.fetchall()

                ben_lookup = {
                    fa["beneficiary_hash"]: fa for fa in FUND_ACCOUNTS.values()
                }
                vendor_payouts = []
                for row in ledger_rows:
                    ext_status = (
                        "queued"
                        if row["settlement_state"] == "SHADOW_QUARANTINE"
                        else "processed"
                    )
                    inr_amt = float(row["current_transaction_amount"])
                    sentis_amt = round(inr_amt / SENTIS_RATES["INR"], 2)
                    fa = ben_lookup.get(row["beneficiary_hash"])
                    curr = fa["currency"] if fa else "JPY"
                    foreign_amt = round(sentis_amt * SENTIS_RATES.get(curr, 1.0), 2)
                    vendor_payouts.append(
                        {
                            "payout_id": f"pout_{row['event_id']}",
                            "merchant_id": row["merchant_id"],
                            "beneficiary": fa["vendor_name"]
                            if fa
                            else row["beneficiary_hash"],
                            "amount_sentis": sentis_amt,
                            "debited_inr": inr_amt,
                            "settled_amount": f"{foreign_amt:,.2f} {curr}",
                            "status": ext_status,
                            "timestamp": str(row["created_at"]),
                        }
                    )

                self._send_json(
                    200,
                    {
                        "rates": SENTIS_RATES,
                        "merchants": merchants,
                        "fund_accounts": list(FUND_ACCOUNTS.values()),
                        "recent_payouts": RECENT_PAYOUTS[:20] or vendor_payouts,
                    },
                )
            except Exception as exc:
                self._send_json(500, {"error": f"State query failed: {exc}"})
            finally:
                conn.close()
            return

        self._send_json(404, {"error": "Endpoint not found"})

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        length = int(self.headers.get("Content-Length", 0))
        try:
            raw_req = self.rfile.read(length).decode("utf-8") if length else "{}"
            data = json.loads(raw_req)
        except Exception:
            self._send_json(400, {"error": "Invalid JSON body"})
            return

        if path in ("/v1/signup", "/v1/login", "/v1/logout", "/v1/app", "/v1/transfer", "/v1/decide"):
            self._app_api(path, data)
            return

        if path == "/v1/kyc/verify":
            doc_content = str(data.get("doc_content", ""))
            raw_doc = doc_content.encode("utf-8", errors="replace")
            try:
                files = [base64.b64decode(x, validate=True) for x in data.get("doc_b64", [])] or [raw_doc]
            except ValueError:
                self._send_json(400, {"error": "Invalid document encoding"})
                return
            tampered = max(SWITCH.lib.cpp_scan_binary_tamper(f, len(f)) for f in files)

            if tampered == 1:
                print(
                    "\033[91m[KYC ALERT - C++17 BINARY SCANNER] "
                    "Tampered KYC document signature detected -> HTTP 422 REJECTED\033[0m",
                    flush=True,
                )
                self._send_json(
                    422,
                    {
                        "status": "KYC_REJECTED_TAMPER_DETECTED",
                        "message": "Document failed C++17 binary integrity verification.",
                    },
                )
                return

            role = str(data.get("role", "BUYER")).strip().upper()

            if role == "BUYER":
                m_id = (
                    str(data.get("merchant_id", "MERCH_BLR_CHOCO")).strip().upper()
                    or "MERCH_BLR_CHOCO"
                )
                b_name = (
                    str(
                        data.get(
                            "business_name", "Bengaluru Artisanal Chocolates Pvt Ltd"
                        )
                    ).strip()
                    or "Bengaluru Artisanal Chocolates Pvt Ltd"
                )
                pan_id = str(data.get("pan", "AABCB4829K")).strip().upper()
                policy = (
                    str(data.get("category_policy", "STANDARD")).strip().upper()
                    or "STANDARD"
                )
                avg_sentis = float(data.get("avg_order_sentis", 250.0))
                avg_inr = round(avg_sentis * SENTIS_RATES["INR"], 2)
                std_dev_inr = round(avg_inr * 0.25, 2)
                initial_nodal_inr = 5000000.00

                conn = SWITCH._connect()
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            INSERT INTO merchants (
                                merchant_id,
                                business_name,
                                category_policy,
                                verified_average_ticket_size,
                                historical_standard_deviation,
                                baseline_transactions_per_minute,
                                rolling_settlement_cap_inr,
                                merchant_discount_rate,
                                available_nodal_balance_inr,
                                quarantined_escrow_balance_inr,
                                ewma_current_baseline
                            ) VALUES (%s, %s, %s, %s, %s, 1.2, 1000000.00, 0.0200, %s, 0.00, %s)
                            ON DUPLICATE KEY UPDATE
                                business_name = VALUES(business_name),
                                category_policy = VALUES(category_policy),
                                verified_average_ticket_size = VALUES(verified_average_ticket_size),
                                historical_standard_deviation = VALUES(historical_standard_deviation),
                                available_nodal_balance_inr = VALUES(available_nodal_balance_inr),
                                ewma_current_baseline = VALUES(ewma_current_baseline)
                            """,
                            (
                                m_id,
                                b_name,
                                policy,
                                avg_inr,
                                std_dev_inr,
                                initial_nodal_inr,
                                avg_inr,
                            ),
                        )
                    conn.commit()
                finally:
                    conn.close()

                print(
                    f"[KYC VERIFIED] Buyer Shop Activated in MySQL | "
                    f"Merchant={m_id} ({b_name}) | PAN={pan_id} | Policy={policy} | "
                    f"AvgTicket=Rs.{avg_inr:,.2f} | NodalWallet=50,000.00 SENTIS",
                    flush=True,
                )

                self._send_json(
                    200,
                    {
                        "status": "PERMITTED_ACTIVE",
                        "merchant_id": m_id,
                        "business_name": b_name,
                        "category_policy": policy,
                        "wallet_sentis": 50000.0,
                        "wallet_inr": initial_nodal_inr,
                    },
                )
                return

            # VENDOR / FOREIGN SUPPLIER ONBOARDING
            v_name = (
                str(
                    data.get("vendor_name", "Kyoto Matcha & Cocoa Extracts Ltd")
                ).strip()
                or "Kyoto Matcha & Cocoa Extracts Ltd"
            )
            acct_no = (
                str(data.get("account_number", "JP-MUFG-009482716")).strip()
                or "JP-MUFG-009482716"
            )
            swift = str(data.get("swift_code", "BOTKJPJT")).strip().upper() or "BOTKJPJT"
            curr = str(data.get("currency", data.get("country", "JPY"))).strip().upper()
            if curr not in SENTIS_RATES:
                curr = "JPY"

            ben_hash = hashlib.sha256(f"{v_name}:{acct_no}".encode("utf-8")).hexdigest()[
                :24
            ]
            fa_id = f"fa_{curr.lower()}_{ben_hash[:8]}"

            fund_account = {
                "fund_account_id": fa_id,
                "vendor_name": v_name,
                "account_number": acct_no,
                "swift_code": swift,
                "currency": curr,
                "beneficiary_hash": ben_hash,
                "status": "PERMITTED_VERIFIED",
            }
            FUND_ACCOUNTS[fa_id] = fund_account

            print(
                f"[KYC VERIFIED] Foreign Supplier Fund Account Issued | "
                f"FundAccount={fa_id} | Supplier={v_name} | SWIFT={swift} | Currency={curr}",
                flush=True,
            )

            self._send_json(
                200,
                {
                    "status": "PERMITTED_ACTIVE",
                    "fund_account": fund_account,
                },
            )
            return

        if path == "/v1/payouts":
            fa_id = str(data.get("fund_account_id", "")).strip()
            fa = FUND_ACCOUNTS.get(fa_id)
            if not fa:
                self._send_json(
                    400, {"error": "Select a verified supplier Fund Account first."}
                )
                return

            merchant_id = (
                str(data.get("merchant_id", "MERCH_BLR_CHOCO")).strip().upper()
                or "MERCH_BLR_CHOCO"
            )
            sentis_amt = float(data.get("sentis_amount", 240.0))
            inr_amt = round(sentis_amt * SENTIS_RATES["INR"], 2)
            curr = fa["currency"]
            foreign_amt = round(sentis_amt * SENTIS_RATES.get(curr, 1.0), 2)
            event_id = (
                str(data.get("event_id", "")).strip()
                or f"evt_sp_{int(time.time() * 1000) % 10000000}"
            )

            payload = {
                "event_id": event_id,
                "merchant_id": merchant_id,
                "beneficiary_hash": fa["beneficiary_hash"],
                "current_transaction_amount": inr_amt,
                "ist_hour": int(data.get("ist_hour", 14)),
                "transactions_in_window": int(data.get("transactions_in_window", 1)),
                "connected_ring_size": int(data.get("connected_ring_size", 1)),
                "maximum_linked_account_risk": float(
                    data.get("maximum_linked_account_risk", 15.0)
                ),
                "document_tamper_score": float(
                    data.get("document_tamper_score", 12.0)
                ),
            }

            raw_body = json.dumps(payload, sort_keys=True).encode("utf-8")
            sig = SWITCH.sign_payload(raw_body)
            res = SWITCH.process_payout(payload, sig, raw_body=raw_body)

            if res.get("http_code") == 404:
                self._send_json(
                    404,
                    {
                        "error": f"Merchant {merchant_id} not onboarded yet. Complete Buyer KYC first."
                    },
                )
                return

            internal_state = res.get("state", "CLEARED_FOR_SETTLEMENT")
            ext_status = (
                "queued" if internal_state == "SHADOW_QUARANTINE" else "processed"
            )
            utr = f"SENTIPAY{int(time.time() * 100) % 100000000:08d}"
            ts_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

            print("\n" + "=" * 92)
            print(
                f"[SENTIPAY LIVE BACKEND TRACE] Event={event_id} | "
                f"Merchant={merchant_id} -> {fa['vendor_name']}"
            )
            print(
                f"  Stage 1 [FX Conversion]    : "
                f"{sentis_amt:,.2f} SENTIS -> Rs. {inr_amt:,.2f} INR -> {foreign_amt:,.2f} {curr}"
            )
            print(
                f"  Stage 2 [C++17 Hot Path]   : "
                f"Drift={res.get('drift_ratio', 0.0)}x | MuleRingSize={res.get('ring_size', 1)} | "
                f"Policy={res.get('policy', 'STANDARD')} (Cutoff={res.get('cutoff', 62.0)})"
            )
            print(
                f"  Stage 3 [ML + Rule Brain]  : "
                f"Calibrated_ML_Prob={res.get('ml_prob', 0.0)} | "
                f"Blended_Score={res.get('final_score', 0.0)} / 100"
            )
            print(
                f"  Stage 4 [MySQL ACID Lock]  : "
                f"State={internal_state} | AuditHash={res.get('audit_hash', 'N/A')} | "
                f"Latency={res.get('latency_ms', 0.0)} ms"
            )
            print(
                f"  Stage 5 [Vendor Response]  : "
                f"HTTP 200 OK -> status='{ext_status}' (Deceptive Shadow Containment Active)"
                if ext_status == "queued"
                else f"  Stage 5 [Vendor Response]  : "
                f"HTTP 200 OK -> status='{ext_status}' (Settled to Nodal Clearing)"
            )
            print("=" * 92 + "\n", flush=True)

            vendor_receipt = {
                "payout_id": f"pout_{event_id}",
                "status": ext_status,
                "amount_sentis": sentis_amt,
                "debited_inr": inr_amt,
                "settled_amount": f"{foreign_amt:,.2f} {curr}",
                "beneficiary": fa["vendor_name"],
                "utr": utr,
                "timestamp": ts_iso,
                "message": (
                    "Payout accepted and queued for cross-border settlement."
                    if ext_status == "queued"
                    else "Cross-border settlement processed successfully."
                ),
            }
            RECENT_PAYOUTS.insert(0, vendor_receipt)
            self._send_json(200, vendor_receipt)
            return

        self._send_json(404, {"error": "Endpoint not found"})


if __name__ == "__main__":
    host, port = os.getenv("SENTIPAY_HOST", "127.0.0.1"), 8000
    server = ThreadingHTTPServer((host, port), SentiPayHandler)
    _rt_mod.resil.install_graceful_shutdown(server, [RUNTIME.shutdown])
    print(f"SentiPay Live Sandbox running at http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down SentiPay server...", flush=True)
        server.server_close()