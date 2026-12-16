import importlib.util
import os
import time

BASE_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))

def _load_mod(filename: str):
    path = os.path.join(BASE_BACKEND_DIR, filename)
    spec = importlib.util.spec_from_file_location(filename[:-3], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

cfg = _load_mod("01_config_and_secrets.py")
gw = _load_mod("02_traffic_and_gateway.py")
auth = _load_mod("03_auth_and_access.py")
sec = _load_mod("04_input_and_web_security.py")
resil = _load_mod("05_resilience_and_faults.py")
db_mod = _load_mod("06_database_and_storage.py")
cache_q = _load_mod("07_caching_and_queues.py")
obs = _load_mod("08_observability_and_ops.py")
hooks = _load_mod("09_webhooks_and_openapi.py")
infra = _load_mod("10_infra_and_scaling.py")
prof = _load_mod("11_testing_and_profiling.py")

# #58 Code Review, #59 Branching, #75 Accessibility, #76 Responsive Design, #78 Technical Debt Standards
ENGINEERING_STANDARDS = {
    "branching_strategy": "GitHub Flow (main + feature/* PRs)",
    "code_review_policy": "Mandatory peer review + automated CI gate before merge",
    "error_standard": "RFC 7807 structured error envelopes with trace_id",
    "ui_compliance": "WCAG AA contrast + mobile viewport responsiveness",
    "technical_debt_register": "Zero hardcoded secrets, 100% parameterized SQL, strict allowlist validation",
}

class BackendRuntime:
    def __init__(self, project_root: str):
        self.project_root = project_root
        infra.sync_infra_files(project_root)
        cache_q.BACKGROUND_WORKER.start()

    def begin_request(self, client_ip: str, raw_path: str) -> dict:
        trace_id = obs.generate_trace_id()
        api_ver, norm_path = gw.normalize_api_route(raw_path)
        allowed, retry_after = gw.GATEWAY_LIMITER.allow(client_ip)
        worker_node = gw.RISK_WORKER_POOL.acquire_node()
        return {
            "trace_id": trace_id,
            "api_version": api_ver,
            "path": norm_path,
            "allowed": allowed,
            "retry_after": retry_after,
            "worker_node": worker_node,
            "t0": time.perf_counter(),
        }

    def end_request(self, ctx: dict, status_code: int, error_key: str | None = None):
        gw.RISK_WORKER_POOL.release_node(ctx["worker_node"])
        latency_ms = (time.perf_counter() - ctx["t0"]) * 1000.0
        obs.TELEMETRY.record_request(status_code, latency_ms, ctx["trace_id"], error_key)
        obs.TELEMETRY.log(
            "ERROR" if status_code >= 500 else ("WARN" if status_code >= 400 else "INFO"),
            "sentipay-gateway",
            ctx["trace_id"],
            f"{ctx['path']} -> {status_code}",
            api_version=ctx["api_version"],
            worker=ctx["worker_node"],
            latency_ms=round(latency_ms, 2),
        )

    def apply_headers(self, handler, trace_id: str, is_static: bool = False):
        sec.apply_web_security_headers(handler, trace_id)
        gw.apply_gateway_cache_headers(handler, is_static=is_static)

    def shutdown(self):
        cache_q.BACKGROUND_WORKER.stop()
