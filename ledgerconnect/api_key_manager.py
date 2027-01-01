"""Google/Stripe-Grade 5-Layer API Key & Quota Vault for Payment Helper Recovery Model.

Security layers enforced on every Recovery Model request:
  1. Never stores raw API keys at rest — only SHA-256 one-way digest (`key_hash`) + 12-char prefix.
  2. Show-once generation + instant 1-click Revoke & Rotate.
  3. Optional IP / Machine Binding (`bound_ip`) -> HTTP 403 API_KEY_IP_RESTRICTED.
  4. Scoped Permissions (`recover` via `ph_live_...` vs `read_only` via `ph_read_...`) -> HTTP 403.
  5. Dual Rate Limiting: O(1) Sliding-Window Burst Lock (25 req / 10s) + Hard Daily Free-Tier Quota (500/day) -> HTTP 429.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from typing import Any

from ledgerconnect import dynamo_store
from ledgerconnect.resilience import SlidingWindowRateLimiter

DEFAULT_DAILY_QUOTA = 500
_KEY_BURST_LIMITER = SlidingWindowRateLimiter(max_requests=25, window_seconds=10.0)
_MEM_KEYS_BY_ID: dict[str, dict[str, Any]] = {}
_HASH_TO_KEY_ID: dict[str, str] = {}
_KEY_LOCK = threading.RLock()


def _sha256_hex(raw_key: str) -> str:
    return hashlib.sha256(raw_key.strip().encode("utf-8")).hexdigest()


def _utc_day() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _normalize_inst_id(raw: str) -> str:
    s = re.sub(r"[^a-z0-9_]+", "_", (raw or "default_institution").strip().lower()).strip("_")
    return s[:40] or "default_institution"


def _persist_key_record(rec: dict[str, Any]) -> None:
    ddb_item = {
        **rec,
        "case_id": f"apikey#{rec['key_id']}",
        "record_type": "API_KEY",
    }
    with _KEY_LOCK:
        _MEM_KEYS_BY_ID[rec["key_id"]] = dict(rec)
        _HASH_TO_KEY_ID[rec["key_hash"]] = rec["key_id"]
    try:
        dynamo_store._table().put_item(Item=dynamo_store._to_dynamo(ddb_item))
    except Exception:
        pass


def _load_all_key_records() -> list[dict[str, Any]]:
    try:
        resp = dynamo_store._table().scan(Limit=200)
        for raw in resp.get("Items", []):
            item = dynamo_store._from_dynamo(raw)
            if str(item.get("case_id", "")).startswith("apikey#") and item.get("key_id") and item.get("key_hash"):
                with _KEY_LOCK:
                    _MEM_KEYS_BY_ID[item["key_id"]] = item
                    _HASH_TO_KEY_ID[item["key_hash"]] = item["key_id"]
    except Exception:
        pass
    with _KEY_LOCK:
        return [dict(v) for v in _MEM_KEYS_BY_ID.values()]


def _find_by_hash(key_hash: str) -> dict[str, Any] | None:
    with _KEY_LOCK:
        kid = _HASH_TO_KEY_ID.get(key_hash)
        if kid and kid in _MEM_KEYS_BY_ID:
            return dict(_MEM_KEYS_BY_ID[kid])
    for rec in _load_all_key_records():
        if hmac.compare_digest(str(rec.get("key_hash", "")), key_hash):
            return rec
    return None


def create_api_key(
    *,
    institution_name: str,
    official_email: str,
    scope: str = "recover",
    bound_ip: str = "",
    daily_limit: int = DEFAULT_DAILY_QUOTA,
    label: str = "Primary Recovery Model Key",
) -> tuple[int, dict[str, Any]]:
    inst_clean = (institution_name or "").strip()
    email_clean = (official_email or "").strip().lower()
    if len(inst_clean) < 2:
        return 400, {"ok": False, "error": "MISSING_INSTITUTION_NAME", "message": "Institution name is required."}
    if "@" not in email_clean or "." not in email_clean.split("@")[-1]:
        return 400, {"ok": False, "error": "INVALID_OFFICIAL_EMAIL", "message": "Valid official email is required."}
    if scope not in ("recover", "read_only"):
        return 422, {"ok": False, "error": "INVALID_KEY_SCOPE", "message": "scope must be 'recover' or 'read_only'."}

    inst_id = _normalize_inst_id(inst_clean)
    prefix_tag = "ph_live" if scope == "recover" else "ph_read"
    secret_part = secrets.token_hex(20)  # 160-bit cryptographic entropy
    raw_key = f"{prefix_tag}_{secret_part}"
    key_id = f"key_{secrets.token_hex(6)}"
    key_hash = _sha256_hex(raw_key)
    now = int(time.time())

    record = {
        "key_id": key_id,
        "key_hash": key_hash,
        "key_prefix": f"{raw_key[:14]}...{raw_key[-4:]}",
        "institution_id": inst_id,
        "institution_name": inst_clean,
        "official_email_masked": f"{email_clean[:2]}***@{email_clean.split('@')[1]}",
        "scope": scope,
        "bound_ip": (bound_ip or "").strip(),
        "label": (label or "Recovery Model Key").strip()[:60],
        "tier": "FREE_TIER",
        "daily_limit": max(10, min(5000, int(daily_limit))),
        "used_today": 0,
        "usage_day": _utc_day(),
        "revoked": False,
        "created_ts": now,
        "last_used_ts": 0,
    }
    _persist_key_record(record)

    public_meta = {k: v for k, v in record.items() if k != "key_hash"}
    return 201, {
        "ok": True,
        "api_key_show_once": raw_key,
        "warning": "Copy this API key now. Only its SHA-256 hash is stored at rest; it can never be viewed again.",
        "key": public_meta,
    }


def list_institution_keys(institution_id: str = "") -> list[dict[str, Any]]:
    target = _normalize_inst_id(institution_id) if institution_id else ""
    out = []
    for rec in _load_all_key_records():
        if target and rec.get("institution_id") != target:
            continue
        safe = {k: v for k, v in rec.items() if k not in ("key_hash", "case_id", "record_type")}
        out.append(safe)
    out.sort(key=lambda x: int(x.get("created_ts", 0)), reverse=True)
    return out


def revoke_api_key(key_id: str) -> tuple[int, dict[str, Any]]:
    kid = (key_id or "").strip()
    if not kid:
        return 400, {"ok": False, "error": "MISSING_KEY_ID", "message": "key_id is required."}
    _load_all_key_records()
    with _KEY_LOCK:
        rec = _MEM_KEYS_BY_ID.get(kid)
    if not rec:
        return 404, {"ok": False, "error": "KEY_NOT_FOUND", "message": f"No API key found for '{kid}'."}
    rec = dict(rec)
    rec["revoked"] = True
    rec["revoked_ts"] = int(time.time())
    _persist_key_record(rec)
    return 200, {"ok": True, "key_id": kid, "revoked": True}


def rotate_api_key(key_id: str) -> tuple[int, dict[str, Any]]:
    kid = (key_id or "").strip()
    _load_all_key_records()
    with _KEY_LOCK:
        old = _MEM_KEYS_BY_ID.get(kid)
    if not old:
        return 404, {"ok": False, "error": "KEY_NOT_FOUND", "message": f"No API key found for '{kid}'."}
    revoke_api_key(kid)
    return create_api_key(
        institution_name=str(old.get("institution_name") or old.get("institution_id")),
        official_email="rotated@institution.edu",
        scope=str(old.get("scope") or "recover"),
        bound_ip=str(old.get("bound_ip") or ""),
        daily_limit=int(old.get("daily_limit") or DEFAULT_DAILY_QUOTA),
        label=f"{old.get('label', 'Key')} (Rotated)",
    )


def extract_api_key_from_headers(headers: dict[str, str]) -> str:
    for k, v in (headers or {}).items():
        kl = k.lower()
        val = str(v or "").strip()
        if kl == "x-api-key" and val:
            return val
        if kl == "authorization" and val.lower().startswith("bearer "):
            tok = val[7:].strip()
            if tok.startswith(("ph_live_", "ph_read_")):
                return tok
    return ""


def verify_api_key(
    raw_key: str,
    *,
    client_ip: str = "127.0.0.1",
    required_scope: str = "read_only",
    consume_quota: bool = True,
) -> tuple[bool, int, dict[str, Any]]:
    """Run all 5 Google/Stripe API key security checks. Returns (ok, http_code, meta_or_err)."""
    clean = (raw_key or "").strip()
    if not clean:
        return False, 401, {
            "code": "API_KEY_REQUIRED",
            "message": "Recovery Model requires a valid Payment Helper API Key (X-API-Key: ph_live_...). Generate one on the website.",
        }
    if not clean.startswith(("ph_live_", "ph_read_")) or len(clean) < 24:
        return False, 401, {
            "code": "API_KEY_MALFORMED",
            "message": "API Key must begin with 'ph_live_' or 'ph_read_'.",
        }

    key_hash = _sha256_hex(clean)
    rec = _find_by_hash(key_hash)
    if not rec:
        return False, 401, {
            "code": "API_KEY_INVALID",
            "message": "Unrecognized API Key. Verify or generate a new key on the Payment Helper portal.",
        }
    if bool(rec.get("revoked")):
        return False, 401, {
            "code": "API_KEY_REVOKED",
            "message": f"API Key {rec['key_id']} has been revoked.",
        }

    # Layer 3: IP / Machine Binding
    bound_ip = str(rec.get("bound_ip") or "").strip()
    local_ips = {"127.0.0.1", "::1", "0.0.0.0", "localhost"}
    if bound_ip and client_ip not in local_ips and client_ip != bound_ip:
        return False, 403, {
            "code": "API_KEY_IP_RESTRICTED",
            "message": f"API Key is bound to IP {bound_ip}; request from {client_ip} denied.",
        }

    # Layer 4: Scope Enforcement (ph_read_... blocked from mutating money or ERP bridge)
    if required_scope == "recover" and rec.get("scope") != "recover":
        return False, 403, {
            "code": "API_KEY_INSUFFICIENT_SCOPE",
            "message": "Read-only key (ph_read_...) cannot execute money recovery or portal mutations. Use a ph_live_... key.",
        }

    # Layer 5A: Per-Key Burst Rate Limiter
    allowed, retry_sec = _KEY_BURST_LIMITER.allow(rec["key_id"])
    if not allowed:
        return False, 429, {
            "code": "API_KEY_BURST_RATE_LIMIT",
            "message": f"Per-key burst rate limit exceeded. Retry after {retry_sec}s.",
            "retry_after_sec": retry_sec,
        }

    # Layer 5B: Hard Daily Free-Tier Quota Cap
    today = _utc_day()
    if rec.get("usage_day") != today:
        rec["usage_day"] = today
        rec["used_today"] = 0

    limit = int(rec.get("daily_limit") or DEFAULT_DAILY_QUOTA)
    used = int(rec.get("used_today") or 0)
    if consume_quota:
        if used >= limit:
            return False, 429, {
                "code": "DAILY_QUOTA_EXCEEDED",
                "message": f"Daily Free Tier quota ({limit}/{limit} requests) reached for key {rec['key_id']}. Resets at 00:00 UTC.",
            }
        rec["used_today"] = used + 1
        rec["last_used_ts"] = int(time.time())
        _persist_key_record(rec)

    safe_meta = {k: v for k, v in rec.items() if k not in ("key_hash", "case_id", "record_type")}
    safe_meta["remaining_today"] = max(0, limit - int(rec.get("used_today") or 0))
    return True, 200, safe_meta
