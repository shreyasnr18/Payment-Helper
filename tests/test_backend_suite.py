import importlib.util
import os
import sys
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

def _load(filename: str):
    path = os.path.join(ROOT_DIR, "backend", filename)
    spec = importlib.util.spec_from_file_location(filename[:-3], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

cfg = _load("01_config_and_secrets.py")
gw = _load("02_traffic_and_gateway.py")
auth = _load("03_auth_and_access.py")
sec = _load("04_input_and_web_security.py")
resil = _load("05_resilience_and_faults.py")
cache_q = _load("07_caching_and_queues.py")
hooks = _load("09_webhooks_and_openapi.py")
prof = _load("11_testing_and_profiling.py")

class TestSettleHoldBackendSuite(unittest.TestCase):
    def test_01_rate_limiter_enforces_429(self):
        limiter = gw.SlidingWindowRateLimiter(max_requests=3, window_seconds=60)
        self.assertTrue(limiter.allow("10.0.0.1")[0])
        self.assertTrue(limiter.allow("10.0.0.1")[0])
        self.assertTrue(limiter.allow("10.0.0.1")[0])
        allowed, retry_after = limiter.allow("10.0.0.1")
        self.assertFalse(allowed)
        self.assertGreaterEqual(retry_after, 1)

    def test_02_auth_lockout_idor_and_password_reset(self):
        mgr = auth.AuthSecurityManager(max_failures=3, lockout_seconds=60)
        for _ in range(3):
            mgr.record_failed_attempt("attacker@evil.com")
        locked, _ = mgr.is_locked_out("attacker@evil.com")
        self.assertTrue(locked)

        tok = mgr.create_session("aarav@nandichoco.in", role="MERCHANT", mfa_verified=True)
        sess = mgr.get_session(tok)
        self.assertTrue(auth.authorize_action(sess, "write:own_payout", "aarav@nandichoco.in"))
        self.assertFalse(auth.authorize_action(sess, "write:own_payout", "haruto@hoshinocacao.jp"))

        reset_tok = mgr.create_password_reset_token("aarav@nandichoco.in")
        self.assertEqual(mgr.consume_password_reset_token(reset_tok), "aarav@nandichoco.in")
        self.assertIsNone(mgr.consume_password_reset_token(reset_tok))

    def test_03_web_security_guards(self):
        cleaned = sec.filter_allowed_fields({"sentis": 240, "is_admin": True, "role": "SUPERUSER"}, {"sentis"})
        self.assertEqual(cleaned, {"sentis": 240})

        with self.assertRaises(PermissionError):
            sec.resolve_safe_path(ROOT_DIR, "../../Windows/System32/drivers/etc/hosts")

        ok_ssrf, _ = sec.validate_outbound_webhook_url("http://127.0.0")
        self.assertFalse(ok_ssrf)
        self.assertEqual(sec.validate_safe_redirect("https://evil.com", {"sentipay.local"}), "/")

    def test_04_circuit_breaker_and_idempotency(self):
        cb = resil.ServiceCircuitBreaker("test-db", failure_threshold=2, reset_timeout_sec=10)
        cb.record_failure()
        cb.record_failure()
        self.assertEqual(cb.state, "OPEN")
        self.assertFalse(cb.allow_request() if hasattr(cb, "allow_request") else cb.can_execute())

        guard = resil.IdempotencyGuard()
        guard.check_or_store("evt_1", "hash_a", {"status": "processed"})
        self.assertEqual(guard.check_or_store("evt_1", "hash_a")[0], "REPLAY_HIT")
        self.assertEqual(guard.check_or_store("evt_1", "hash_mutated")[0], "MUTATED_CONFLICT")

    def test_05_cache_invalidation_and_webhooks(self):
        cache = cache_q.TTLCacheStore(default_ttl_sec=60)
        cache.set("merchant:MERCH_1", {"bal": 5000})
        self.assertEqual(cache.get("merchant:MERCH_1")["bal"], 5000)
        cache.invalidate("merchant:")
        self.assertIsNone(cache.get("merchant:MERCH_1"))

        sig = hooks.sign_webhook_event(b"secret", b'{"amt":240}')
        ok, _ = hooks.verify_webhook_signature(b"secret", b'{"amt":240}', sig)
        self.assertTrue(ok)

    def test_06_memory_and_latency_profiler(self):
        report = prof.profile_callable(lambda: sum(i * i for i in range(10000)))
        self.assertTrue(report["within_latency_budget"])
        self.assertTrue(report["within_memory_budget"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
