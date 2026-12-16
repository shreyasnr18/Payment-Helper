import json
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone

# #67 UTC Time Zones & #51 Distributed Tracing
def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def generate_trace_id() -> str:
    return uuid.uuid4().hex[:16]

# #16 Logging, #52 Structured JSON Logging, #53 Error Tracking, #50 Alerting
class TelemetryHub:
    def __init__(self):
        self.started_at_utc = utc_now_iso()
        self.start_monotonic = time.monotonic()
        self._lock = threading.Lock()
        self.total_requests = 0
        self.status_counts: dict[str, int] = {"2xx": 0, "4xx": 0, "5xx": 0}
        self.latencies_ms: deque = deque(maxlen=1000)
        self.error_groups: dict[str, int] = {}
        self.alerts_triggered: deque = deque(maxlen=50)

    def log(self, level: str, service: str, trace_id: str, message: str, **meta):
        record = {
            "ts_utc": utc_now_iso(),
            "level": level,
            "service": service,
            "trace_id": trace_id,
            "message": message,
            **meta,
        }
        print(json.dumps(record, default=str), flush=True)

    def record_request(self, status_code: int, latency_ms: float, trace_id: str, error_key: str | None = None):
        with self._lock:
            self.total_requests += 1
            self.latencies_ms.append(round(latency_ms, 3))
            bucket = f"{status_code // 100}xx"
            self.status_counts[bucket] = self.status_counts.get(bucket, 0) + 1
            if error_key:
                self.error_groups[error_key] = self.error_groups.get(error_key, 0) + 1
            if latency_ms > 200.0 or status_code >= 500:
                self.alerts_triggered.append({
                    "ts_utc": utc_now_iso(),
                    "trace_id": trace_id,
                    "reason": f"SLO_BREACH status={status_code} latency_ms={latency_ms:.2f}",
                })

    def snapshot(self) -> dict:
        with self._lock:
            samples = sorted(self.latencies_ms)
            p50 = samples[len(samples) // 2] if samples else 0.0
            p99 = samples[min(len(samples) - 1, int(len(samples) * 0.99))] if samples else 0.0
            return {
                "uptime_seconds": round(time.monotonic() - self.start_monotonic, 2),
                "started_at_utc": self.started_at_utc,
                "total_requests": self.total_requests,
                "status_counts": dict(self.status_counts),
                "latency_p50_ms": p50,
                "latency_p99_ms": p99,
                "tracked_error_groups": dict(self.error_groups),
                "recent_alerts": list(self.alerts_triggered)[-5:],
            }

TELEMETRY = TelemetryHub()

# #48 Health Checks (Liveness & Readiness) & #54 Uptime Monitoring
def build_liveness_payload() -> dict:
    return {"status": "ALIVE", "ts_utc": utc_now_iso()}

def build_readiness_payload(db_ping_ok: bool, dll_loaded: bool, circuit_state: str) -> tuple[int, dict]:
    ready = db_ping_ok and dll_loaded and circuit_state != "OPEN"
    code = 200 if ready else 503
    return code, {
        "status": "READY" if ready else "DEGRADED",
        "mysql_connected": db_ping_ok,
        "cpp17_dll_loaded": dll_loaded,
        "circuit_breaker_state": circuit_state,
        "ts_utc": utc_now_iso(),
    }
