import hashlib
import hmac
import json
import time

# #41 Webhooks: Constant-Time HMAC-SHA256 Signing & Replay Window Verification
def sign_webhook_event(secret_bytes: bytes, payload_bytes: bytes) -> str:
    return hmac.new(secret_bytes, payload_bytes, hashlib.sha256).hexdigest()

def verify_webhook_signature(secret_bytes: bytes, payload_bytes: bytes, received_sig: str, timestamp_sec: int | None = None, max_age_sec: int = 300) -> tuple[bool, str]:
    if not received_sig:
        return False, "Missing X-SentiPay-Signature header"
    if timestamp_sec is not None and abs(int(time.time()) - int(timestamp_sec)) > max_age_sec:
        return False, "Webhook timestamp outside 300s replay window"
    expected = sign_webhook_event(secret_bytes, payload_bytes)
    if not hmac.compare_digest(expected, received_sig.strip()):
        return False, "Invalid HMAC-SHA256 signature"
    return True, "OK"

# #62 OpenAPI 3.0 Specification (/openapi.json)
OPENAPI_SPEC = {
    "openapi": "3.0.3",
    "info": {
        "title": "SentiPay & SettleHold Risk Switch API",
        "version": "2.2.0",
        "description": "Pre-Settlement Payout Quarantine Switch & Cross-Border SENTIS Gateway (Razorpay Track 02: AI Risk).",
    },
    "paths": {
        "/healthz": {"get": {"summary": "Liveness probe"}},
        "/readyz": {"get": {"summary": "Readiness probe (MySQL + C++17 DLL + Circuit Breaker)"}},
        "/metrics": {"get": {"summary": "Live latency p50/p99, error groups, and SLO alerts"}},
        "/v1/kyc/verify": {"post": {"summary": "C++17 binary tamper scan & merchant/supplier onboarding"}},
        "/v1/payouts": {"post": {"summary": "Signed cross-border SENTIS payout with Shadow Quarantine"}},
        "/v1/transfer": {"post": {"summary": "Shop-to-shop SENTIS settlement with rolling velocity & attack detection"}},
        "/v1/decide": {"post": {"summary": "Risk analyst quarantine decision or Saga compensating reversal"}},
    },
}

def render_openapi_json() -> str:
    return json.dumps(OPENAPI_SPEC, indent=2)
