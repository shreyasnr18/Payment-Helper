import threading
import time

# #61 API Versioning: Normalize both /v1/... and /api/v1/... routes cleanly
SUPPORTED_API_VERSIONS = ("v1", "v2")

def normalize_api_route(raw_path: str) -> tuple[str, str]:
    clean = raw_path.split("?", 1)[0]
    if clean.startswith("/api/v1/"):
        return "v1", clean.replace("/api/v1/", "/v1/", 1)
    if clean.startswith("/api/v2/"):
        return "v2", clean.replace("/api/v2/", "/v1/", 1)
    if clean.startswith("/v1/"):
        return "v1", clean
    return "v1", clean

# #2 Rate Limiting: Sliding-Window Token/Request Limiter (returns HTTP 429 when exceeded)
class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int = 60, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, client_key: str) -> tuple[bool, int]:
        now = time.time()
        with self._lock:
            timestamps = [t for t in self._buckets.get(client_key, []) if (now - t) < self.window_seconds]
            if len(timestamps) >= self.max_requests:
                self._buckets[client_key] = timestamps
                retry_after = max(1, int(self.window_seconds - (now - timestamps[0])))
                return False, retry_after
            timestamps.append(now)
            self._buckets[client_key] = timestamps
            return True, 0

GATEWAY_LIMITER = SlidingWindowRateLimiter(max_requests=60, window_seconds=60)

# #1 Load Balancing & #22 Reverse Proxies / #23 API Gateways / #15 CDNs
class LeastConnectionsBalancer:
    def __init__(self, upstream_nodes: list[str]):
        self.active_conns = {node: 0 for node in upstream_nodes}
        self._lock = threading.Lock()

    def acquire_node(self) -> str:
        with self._lock:
            chosen = min(self.active_conns, key=self.active_conns.get)
            self.active_conns[chosen] += 1
            return chosen

    def release_node(self, node: str):
        with self._lock:
            if node in self.active_conns and self.active_conns[node] > 0:
                self.active_conns[node] -= 1

RISK_WORKER_POOL = LeastConnectionsBalancer(["cpp-worker-01", "cpp-worker-02"])

def apply_gateway_cache_headers(handler, is_static: bool = False):
    # #15 CDNs & #22 Reverse Proxy cache directives
    if is_static:
        handler.send_header("Cache-Control", "public, max-age=3600")
    else:
        handler.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        handler.send_header("X-Gateway-Node", "sentipay-edge-blr-01")
