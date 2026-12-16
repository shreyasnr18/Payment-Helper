import os
import sys

# #68 Character Encoding: Enforce UTF-8 across runtime I/O
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# #60 Semantic Versioning (MAJOR.MINOR.PATCH)
SEMANTIC_VERSION = "2.2.0"

# #3 Environment Variables & #56 Staging Environments
APP_ENV = os.getenv("SENTIPAY_ENV", "production").lower()
VALID_ENVS = {"development", "testing", "staging", "production"}
if APP_ENV not in VALID_ENVS:
    APP_ENV = "production"

# #4 Secrets Management: Load sensitive credentials strictly from environment
def get_required_secret(var_name: str, fallback: str | None = None) -> str:
    val = os.getenv(var_name, fallback)
    if not val:
        raise RuntimeError(f"Missing required secret environment variable: {var_name}")
    return val

# #55 Feature Flags: Runtime toggles without redeploying code
FEATURE_FLAGS: dict[str, bool] = {
    "ENABLE_SHADOW_QUARANTINE": True,
    "ENABLE_SAGA_REVERSAL": True,
    "ENABLE_RATE_LIMITING": True,
    "ENABLE_CIRCUIT_BREAKER": True,
    "ENABLE_DISTRIBUTED_TRACING": True,
    "ENABLE_ASYNC_AUDIT_WORKER": True,
}

def is_feature_enabled(flag_name: str) -> bool:
    return bool(FEATURE_FLAGS.get(flag_name, False))
