"""API Gateway Security Layer: HS256 JWT Auth, PCI/RBI Tokenization Vault,
O(1) Idempotency Hash Map, Server Identity, and Coordinated HTTP 4xx/5xx Errors.

Zero third-party dependencies (pure Python 3.12 stdlib).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import threading
import time
from typing import Any


SERVER_ID = os.getenv("SERVER_ID", "aws-lambda-us-east-1").strip()
GATEWAY_ID = "payment-helper-apigw-v1"


def _jwt_secret() -> bytes:
    raw = (
        os.getenv("JWT_SECRET", "").strip()
        or os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
        or "ph-dev-jwt-hmac-key-change-in-prod-2026"
    )
    return raw.encode("utf-8")


def _token_salt() -> bytes:
    raw = os.getenv("TOKEN_VAULT_SALT", "ph-pci-token-vault-salt-v1").strip()
    return raw.encode("utf-8")


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode((s + pad).encode("ascii"))


# ---------------------------------------------------------------------------
# 1. Stateless HS256 JWT Authentication (Works across Load-Balanced Servers)
# ---------------------------------------------------------------------------
def issue_jwt(subject: str, role: str = "finance_admin", ttl_sec: int = 3600) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": subject,
        "role": role,
        "iat": now,
        "exp": now + max(60, int(ttl_sec)),
        "iss": GATEWAY_ID,
    }
    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(_jwt_secret(), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def verify_jwt(token: str) -> tuple[bool, dict[str, Any]]:
    if not token or token.count(".") != 2:
        return False, {"code": "JWT_MALFORMED", "message": "Bearer token must be a 3-part JWT."}
    h_b64, p_b64, s_b64 = token.strip().split(".")
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    expected_sig = hmac.new(_jwt_secret(), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(s_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return False, {"code": "JWT_BAD_SIGNATURE", "message": "JWT cryptographic signature mismatch."}
        claims = json.loads(_b64url_decode(p_b64).decode("utf-8"))
    except Exception:
        return False, {"code": "JWT_DECODE_ERROR", "message": "Unable to decode JWT claims."}

    if int(claims.get("exp", 0)) < int(time.time()):
        return False, {"code": "JWT_EXPIRED", "message": "JWT has expired; re-authenticate."}
    return True, claims


def extract_bearer_token(headers: dict[str, str]) -> str:
    for k, v in (headers or {}).items():
        if k.lower() == "authorization" and str(v).lower().startswith("bearer "):
            return str(v)[7:].strip()
    return ""


# ---------------------------------------------------------------------------
# 2. Payment Tokenization at Rest (Replaces Raw Card / VPA / Email / Phone)
# ---------------------------------------------------------------------------
_TOKEN_VAULT: dict[str, dict[str, str]] = {}
_VAULT_LOCK = threading.Lock()


def mask_sensitive_identifier(raw: str) -> str:
    val = (raw or "").strip()
    if not val or val.startswith("tok_payer_"):
        return val or "anonymous"
    if "@" in val:
        local, _, domain = val.partition("@")
        prefix = local[:1] if local else "*"
        return f"{prefix}***@{domain}"
    digits = re.sub(r"\D", "", val)
    if len(digits) >= 10:
        return f"+**{digits[-4:]}"
    if len(val) > 4:
        return f"{val[:2]}***{val[-2:]}"
    return "***"


def tokenize_payer_pii(raw_identifier: str) -> tuple[str, str]:
    """Convert raw payer VPA/card/email/phone into an irreversible at-rest token + masked hint."""
    clean = (raw_identifier or "").strip()
    if not clean:
        return "tok_payer_anonymous", "anonymous"
    if clean.startswith("tok_payer_"):
        with _VAULT_LOCK:
            meta = _TOKEN_VAULT.get(clean)
        return clean, (meta["masked"] if meta else clean)

    digest = hmac.new(_token_salt(), clean.lower().encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    token = f"tok_payer_{digest}"
    masked = mask_sensitive_identifier(clean)
    with _VAULT_LOCK:
        _TOKEN_VAULT[token] = {"masked": masked, "created_at": str(int(time.time()))}
    return token, masked


def lookup_token_masked(token: str) -> str:
    with _VAULT_LOCK:
        entry = _TOKEN_VAULT.get(token)
    return entry["masked"] if entry else token


# ---------------------------------------------------------------------------
# 3. O(1) Hash Map Idempotency Engine (Prevents Double Capture / Double Refund)
# ---------------------------------------------------------------------------
class IdempotencyRegistry:
    """O(1) hash-map idempotency guard for mutating payment recovery calls."""

    def __init__(self, ttl_sec: int = 86400) -> None:
        self.ttl_sec = ttl_sec
        self._map: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def check_or_reserve(self, key: str, payload_fingerprint: str) -> tuple[str, dict[str, Any] | None]:
        """Returns ('NEW', None), ('REPLAY', cached_resp), or ('CONFLICT', err_info)."""
        if not key:
            return "NEW", None
        now = time.time()
        with self._lock:
            existing = self._map.get(key)
            if existing and (now - existing["ts"]) < self.ttl_sec:
                if existing["fingerprint"] != payload_fingerprint:
                    return "CONFLICT", {
                        "reason": "IDEMPOTENCY_PAYLOAD_MISMATCH",
                        "message": "Idempotency-Key already used with different payment parameters.",
                    }
                if existing["state"] == "IN_FLIGHT":
                    return "CONFLICT", {
                        "reason": "IDEMPOTENCY_IN_FLIGHT",
                        "message": "Concurrent request with same Idempotency-Key is currently executing.",
                    }
                return "REPLAY", existing["response"]

            self._map[key] = {
                "fingerprint": payload_fingerprint,
                "state": "IN_FLIGHT",
                "response": None,
                "ts": now,
            }
            return "NEW", None

    def commit(self, key: str, response: dict[str, Any]) -> None:
        if not key:
            return
        with self._lock:
            if key in self._map:
                self._map[key]["state"] = "COMPLETED"
                self._map[key]["response"] = response

    def release(self, key: str) -> None:
        if not key:
            return
        with self._lock:
            self._map.pop(key, None)

    def size(self) -> int:
        with self._lock:
            return len(self._map)


IDEMPOTENCY_STORE = IdempotencyRegistry()


# ---------------------------------------------------------------------------
# 4. Coordinated RFC-7807 Style HTTP 4xx / 5xx Error Catalog
# ---------------------------------------------------------------------------
HTTP_STATUS_TITLES: dict[int, str] = {
    400: "Bad Request",
    401: "Unauthorized",
    402: "Payment Required",
    403: "Forbidden",
    404: "Not Found",
    409: "Conflict",
    422: "Unprocessable Entity",
    429: "Too Many Requests",
    500: "Internal Server Error",
    502: "Bad Gateway",
    503: "Service Unavailable",
    504: "Gateway Timeout",
}


def build_error_payload(
    status: int,
    error_code: str,
    detail: str,
    trace_id: str = "",
    **extra: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ok": False,
        "status": status,
        "title": HTTP_STATUS_TITLES.get(status, "Error"),
        "error": error_code,
        "message": detail,
        "gateway": GATEWAY_ID,
        "served_by": SERVER_ID,
    }
    if trace_id:
        payload["trace_id"] = trace_id
    payload.update(extra)
    return payload


def gateway_headers(trace_id: str = "", extra: dict[str, str] | None = None) -> dict[str, str]:
    hdrs = {
        "X-Served-By": SERVER_ID,
        "X-API-Gateway": GATEWAY_ID,
    }
    if trace_id:
        hdrs["X-Trace-Id"] = trace_id
    if extra:
        hdrs.update(extra)
    return hdrs
