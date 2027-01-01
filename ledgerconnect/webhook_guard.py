import hashlib
import hmac
import time

_SEEN_EVENTS: set[str] = set()
_STATS = {
    "accepted": 0,
    "rejected_bad_sig": 0,
    "duplicates_blocked": 0,
    "last_event_id": "",
    "last_event_type": "",
    "last_event_at": "",
}


def verify_signature(raw_body: bytes, signature: str, secret: str) -> bool:
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def parse_razorpay_event(payload: dict) -> dict | None:
    event_type = str(payload.get("event") or "").strip()
    if event_type not in ("payment.captured", "payment.failed", "payment_link.paid"):
        return None
    ent = (
        payload.get("payload", {})
        .get("payment", {})
        .get("entity", {})
    )
    pid = str(ent.get("id") or payload.get("payload", {}).get("payment_link", {}).get("entity", {}).get("id") or "").strip()
    if not pid:
        return None
    amount = int(ent.get("amount") or 0)
    acquirer = ent.get("acquirer_data") or {}
    utr = str(acquirer.get("rrn") or acquirer.get("upi_transaction_id") or pid)
    ts = int(ent.get("created_at") or time.time())
    ist = time.gmtime(ts + 19800)
    return {
        "case_id": pid,
        "rail": "RAZORPAY",
        "currency": str(ent.get("currency") or "INR"),
        "amount_minor": amount,
        "payer_id": str(ent.get("email") or ent.get("contact") or "razorpay_webhook"),
        "rrn_utr": utr,
        "discrepancy_code": "RCN_01_DROPPED_WEBHOOK",
        "event_ts": ts,
        "received_date": time.strftime("%d %b %Y", ist),
        "received_time": time.strftime("%I:%M %p", ist),
        "source": f"webhook:{event_type}",
    }


def is_duplicate(event_id: str) -> bool:
    if not event_id:
        return False
    if event_id in _SEEN_EVENTS:
        return True
    _SEEN_EVENTS.add(event_id)
    return False


def record_stat(kind: str, event_id: str = "", event_type: str = "") -> None:
    if kind in _STATS:
        _STATS[kind] += 1
    if event_id:
        _STATS["last_event_id"] = event_id
    if event_type:
        _STATS["last_event_type"] = event_type
    _STATS["last_event_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def get_stats() -> dict:
    return dict(_STATS)
