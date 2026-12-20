"""Production backend fundamentals (PDF 1): Rate Limiting, Circuit Breaker, Backoff, and Tracing.

All classes are written in plain Python standard library with O(1) operations
so every line is transparent and easy to explain in systems interviews.
"""

from __future__ import annotations

from collections import deque
import json
import secrets
import threading
import time
from typing import Any, Callable, TypeVar

T = TypeVar("T")


class SlidingWindowRateLimiter:
    """Per-IP sliding window rate limiter using collections.deque — O(1) amortized (PDF 1 #2, #90)."""

    def __init__(self, max_requests: int = 180, window_seconds: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._windows: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, client_key: str) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            q = self._windows.setdefault(client_key, deque())
            while q and (now - q[0]) > self.window_seconds:
                q.popleft()
            if len(q) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0


class CircuitBreaker:
    """Three-state Circuit Breaker: CLOSED -> OPEN -> HALF_OPEN (PDF 1 #21)."""

    def __init__(self, name: str, failure_threshold: int = 3, recovery_timeout_sec: float = 20.0) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout_sec = recovery_timeout_sec
        self.state = "CLOSED"
        self.failure_count = 0
        self.opened_at = 0.0
        self._lock = threading.Lock()

    def can_execute(self) -> bool:
        with self._lock:
            if self.state == "CLOSED":
                return True
            if self.state == "OPEN":
                if (time.monotonic() - self.opened_at) >= self.recovery_timeout_sec:
                    self.state = "HALF_OPEN"
                    return True
                return False
            return True  # HALF_OPEN allows probe call

    def record_success(self) -> None:
        with self._lock:
            self.failure_count = 0
            self.state = "CLOSED"

    def record_failure(self) -> None:
        with self._lock:
            self.failure_count += 1
            if self.failure_count >= self.failure_threshold:
                self.state = "OPEN"
                self.opened_at = time.monotonic()


def retry_with_backoff(fn: Callable[[], T], retries: int = 2, base_delay_sec: float = 0.05) -> T:
    """Retry transient failures with exponential backoff: base * 2^attempt (PDF 1 #19)."""
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(base_delay_sec * (2 ** attempt))
    assert last_exc is not None
    raise last_exc


def new_trace_id() -> str:
    """Generate a 16-hex-character distributed trace ID shared across all 6 agent crews (PDF 1 #51)."""
    return f"trc_{secrets.token_hex(8)}"


def log_structured(level: str, service: str, trace_id: str, message: str, **fields: Any) -> dict[str, Any]:
    """Emit structured JSON log record for observability (PDF 1 #52)."""
    record = {
        "ts_utc_ms": int(time.time() * 1000),
        "level": level.upper(),
        "service": service,
        "trace_id": trace_id,
        "message": message,
        **fields,
    }
    print(json.dumps(record, ensure_ascii=False), flush=True)
    return record
