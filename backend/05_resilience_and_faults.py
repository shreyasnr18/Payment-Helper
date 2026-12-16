import random
import signal
import threading
import time

# #8 HTTP Status Codes (Centralized Semantic Registry)
HTTP_STATUS = {
    "OK": 200,
    "CREATED": 201,
    "NO_CONTENT": 204,
    "BAD_REQUEST": 400,
    "UNAUTHORIZED": 401,
    "FORBIDDEN": 403,
    "NOT_FOUND": 404,
    "CONFLICT": 409,
    "UNPROCESSABLE_ENTITY": 422,
    "TOO_MANY_REQUESTS": 429,
    "INTERNAL_ERROR": 500,
    "SERVICE_UNAVAILABLE": 503,
    "GATEWAY_TIMEOUT": 504,
}

# #18 Timeouts & #19 Exponential Backoff with Full Jitter
DEFAULT_DB_TIMEOUT_SEC = 5.0
DEFAULT_HTTP_TIMEOUT_SEC = 3.0

def retry_with_exponential_backoff(fn, max_retries: int = 3, base_delay_sec: float = 0.15):
    last_exc = None
    for attempt in range(max_retries):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt == max_retries - 1:
                break
            sleep_sec = (base_delay_sec * (2 ** attempt)) + random.uniform(0.0, 0.05)
            time.sleep(sleep_sec)
    raise last_exc

# #21 Circuit Breaker (CLOSED -> OPEN -> HALF_OPEN)
class ServiceCircuitBreaker:
    def __init__(self, name: str, failure_threshold: int = 5, reset_timeout_sec: float = 15.0):
        self.name = name
        self.failure_threshold = failure_threshold
        self.reset_timeout_sec = reset_timeout_sec
        self.state = "CLOSED"
        self.consecutive_failures = 0
        self.opened_at = 0.0
        self._lock = threading.Lock()

    def can_execute(self) -> bool:
        with self._lock:
            if self.state == "CLOSED":
                return True
            if self.state == "OPEN":
                if (time.time() - self.opened_at) >= self.reset_timeout_sec:
                    self.state = "HALF_OPEN"
                    return True
                return False
            return True

    def record_success(self):
        with self._lock:
            self.consecutive_failures = 0
            self.state = "CLOSED"

    def record_failure(self):
        with self._lock:
            self.consecutive_failures += 1
            if self.consecutive_failures >= self.failure_threshold:
                self.state = "OPEN"
                self.opened_at = time.time()

MYSQL_CIRCUIT = ServiceCircuitBreaker("mysql-acid-primary")

# #20 Idempotency Key Registry & #35 Race-Condition Striped Locks
class IdempotencyGuard:
    def __init__(self, ttl_seconds: int = 86400):
        self.ttl_seconds = ttl_seconds
        self._records: dict[str, dict] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._global_lock = threading.Lock()

    def lock_for_key(self, idempotency_key: str) -> threading.Lock:
        with self._global_lock:
            if idempotency_key not in self._locks:
                self._locks[idempotency_key] = threading.Lock()
            return self._locks[idempotency_key]

    def check_or_store(self, idempotency_key: str, payload_hash: str, response_body: dict | None = None) -> tuple[str, dict | None]:
        now = time.time()
        with self._global_lock:
            existing = self._records.get(idempotency_key)
            if existing and (now - existing["ts"]) < self.ttl_seconds:
                if existing["hash"] != payload_hash:
                    return "MUTATED_CONFLICT", None
                return "REPLAY_HIT", existing["response"]
            if response_body is not None:
                self._records[idempotency_key] = {"hash": payload_hash, "response": response_body, "ts": now}
            return "NEW", None

IDEMPOTENCY_GUARD = IdempotencyGuard()

# #49 Graceful Shutdown Coordinator
SHUTDOWN_EVENT = threading.Event()

def install_graceful_shutdown(server_instance, cleanup_callbacks: list | None = None):
    def _handle_signal(signum, _frame):
        if SHUTDOWN_EVENT.is_set():
            return
        SHUTDOWN_EVENT.set()
        print(f"\n[GRACEFUL SHUTDOWN] Signal {signum} received — draining active connections...", flush=True)
        for cb in cleanup_callbacks or []:
            try:
                cb()
            except Exception:
                pass
        threading.Thread(target=server_instance.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

