import concurrent.futures
import json
import time
import tracemalloc
import urllib.error
import urllib.request

# #77 Performance Budgets (SLO Targets)
PERFORMANCE_BUDGETS = {
    "cpp_hot_path_max_us": 50.0,
    "api_p95_max_ms": 200.0,
    "max_memory_growth_mb": 32.0,
}

# #65 Debugging, #66 Profiling & #71 Memory Leak Detection
def profile_callable(fn, *args, **kwargs) -> dict:
    tracemalloc.start()
    snap_before = tracemalloc.take_snapshot()
    t0 = time.perf_counter()
    result = fn(*args, **kwargs)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
    snap_after = tracemalloc.take_snapshot()
    tracemalloc.stop()

    stats = snap_after.compare_to(snap_before, "lineno")
    net_bytes = sum(s.size_diff for s in stats)
    net_mb = round(net_bytes / (1024 * 1024), 4)
    return {
        "result": result,
        "elapsed_ms": elapsed_ms,
        "net_memory_diff_mb": net_mb,
        "within_latency_budget": elapsed_ms <= PERFORMANCE_BUDGETS["api_p95_max_ms"],
        "within_memory_budget": net_mb <= PERFORMANCE_BUDGETS["max_memory_growth_mb"],
    }

# #64 Concurrent Load Testing Against Live Gateway
def run_concurrent_load_test(base_url: str = "http://127.0.0.1:8000", total_requests: int = 40, concurrency: int = 8) -> dict:
    def _hit(_idx: int):
        t0 = time.perf_counter()
        req = urllib.request.Request(f"{base_url}/healthz", method="GET")
        try:
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                code = resp.status
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception:
            code = 0
        return code, (time.perf_counter() - t0) * 1000.0

    t_start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        outcomes = list(pool.map(_hit, range(total_requests)))
    wall_sec = max(time.perf_counter() - t_start, 1e-6)

    latencies = sorted(lat for _, lat in outcomes)
    ok_count = sum(1 for code, _ in outcomes if code == 200)
    rate_limited = sum(1 for code, _ in outcomes if code == 429)
    p50 = round(latencies[len(latencies) // 2], 2) if latencies else 0.0
    p95 = round(latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))], 2) if latencies else 0.0

    return {
        "total_requests": total_requests,
        "concurrency": concurrency,
        "http_200_ok": ok_count,
        "http_429_rate_limited": rate_limited,
        "throughput_rps": round(total_requests / wall_sec, 1),
        "p50_ms": p50,
        "p95_ms": p95,
        "meets_p95_budget": p95 <= PERFORMANCE_BUDGETS["api_p95_max_ms"],
    }
