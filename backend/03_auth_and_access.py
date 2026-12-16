import hashlib
import hmac
import secrets
import threading
import time

# #5 Authentication, #28 Session Management, #29 2FA, #90 Brute Force, #91 Account Lockout, #92 Password Reset
class AuthSecurityManager:
    def __init__(self, max_failures: int = 5, lockout_seconds: int = 300, session_ttl: int = 3600):
        self.max_failures = max_failures
        self.lockout_seconds = lockout_seconds
        self.session_ttl = session_ttl
        self._sessions: dict[str, dict] = {}
        self._failures: dict[str, list[float]] = {}
        self._lockouts: dict[str, float] = {}
        self._reset_tokens: dict[str, dict] = {}
        self._lock = threading.Lock()

    def is_locked_out(self, principal: str) -> tuple[bool, int]:
        now = time.time()
        with self._lock:
            until = self._lockouts.get(principal, 0.0)
            if until > now:
                return True, int(until - now)
            return False, 0

    def record_failed_attempt(self, principal: str):
        now = time.time()
        with self._lock:
            recent = [t for t in self._failures.get(principal, []) if (now - t) < 300]
            recent.append(now)
            self._failures[principal] = recent
            if len(recent) >= self.max_failures:
                self._lockouts[principal] = now + self.lockout_seconds

    def clear_failures(self, principal: str):
        with self._lock:
            self._failures.pop(principal, None)
            self._lockouts.pop(principal, None)

    def create_session(self, email: str, role: str = "MERCHANT", mfa_verified: bool = True) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._sessions[token] = {
                "email": email,
                "role": role,
                "mfa_verified": mfa_verified,  # #29 2FA OTP verified flag
                "expires_at": time.time() + self.session_ttl,
            }
        return token

    def get_session(self, token: str) -> dict | None:
        if not token:
            return None
        with self._lock:
            sess = self._sessions.get(token)
            if not sess:
                return None
            if time.time() > sess["expires_at"]:
                self._sessions.pop(token, None)
                return None
            return sess

    def revoke_session(self, token: str):
        with self._lock:
            self._sessions.pop(token, None)

    def create_password_reset_token(self, email: str) -> str:
        # #92 Single-use, time-bound, non-enumerating password reset token
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        with self._lock:
            self._reset_tokens[token_hash] = {
                "email": email,
                "expires_at": time.time() + 900,
                "used": False,
            }
        return raw_token

    def consume_password_reset_token(self, raw_token: str) -> str | None:
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        with self._lock:
            rec = self._reset_tokens.get(token_hash)
            if not rec or rec["used"] or time.time() > rec["expires_at"]:
                return None
            rec["used"] = True
            return rec["email"]

AUTH_MANAGER = AuthSecurityManager()

# #6 Authorization, #34 Principle of Least Privilege, #89 IDOR Ownership Verification
ROLE_PERMISSIONS: dict[str, set[str]] = {
    "MERCHANT": {"read:own_shop", "write:own_payout", "verify:own_kyc"},
    "RISK_ANALYST": {"read:all_ledgers", "decide:quarantine", "reverse:saga"},
    "SYSTEM_WORKER": {"read:kyc", "write:audit_log"},
}

def authorize_action(session: dict | None, permission: str, resource_owner_email: str | None = None) -> bool:
    if not session or not session.get("mfa_verified"):
        return False
    role = session.get("role", "MERCHANT")
    if permission not in ROLE_PERMISSIONS.get(role, set()):
        return False
    # #89 IDOR Prevention: Enforce strict resource ownership for non-admin roles
    if resource_owner_email and role == "MERCHANT":
        return hmac.compare_digest(session.get("email", ""), resource_owner_email)
    return True
