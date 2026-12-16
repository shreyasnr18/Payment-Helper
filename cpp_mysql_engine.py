import ctypes
import hashlib
import hmac
import importlib.util as _ilu
import json
import math
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional

import joblib
import pandas as pd
import pymysql


BASE_DIR = Path(__file__).resolve().parent
DLL_PATH = BASE_DIR / "cpp_core" / "risk_core.dll"
MODEL_PATH = BASE_DIR / "ml_brain" / "risk_model.joblib"

ZERO_HASH = "0" * 64


def _load_backend_mod(name: str, filename: str):
    path = os.path.join(BASE_DIR, "backend", filename)
    spec = _ilu.spec_from_file_location(name, path)
    mod = _ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_RESIL = _load_backend_mod("db_resil", "05_resilience_and_faults.py")
_DBMOD = _load_backend_mod("db_stor", "06_database_and_storage.py")


class SettleHoldSwitch:
    def __init__(self, db_password: Optional[str] = None):
        self.webhook_secret = os.getenv("RAZORPAY_WEBHOOK_SECRET")
        if not self.webhook_secret:
            raise RuntimeError(
                "Set the RAZORPAY_WEBHOOK_SECRET environment variable before "
                "processing webhooks."
            )

        if db_password is None:
            db_password = os.getenv("DB_PASSWORD", "")

        self.db_config = {
            "host": os.getenv("DB_HOST", "127.0.0.1"),
            "user": os.getenv("DB_USER", "root"),
            "password": db_password,
            "database": os.getenv("DB_NAME", "risk_engine_db"),
            "cursorclass": pymysql.cursors.DictCursor,
            "autocommit": False,
        }

        self.pool = _DBMOD.MySQLConnectionPool(self.db_config, pool_size=6)

        self.lib = self._load_cpp_dll()
        self.ml_bundle = (
            joblib.load(MODEL_PATH) if MODEL_PATH.is_file() else None
        )

        if self.ml_bundle is not None:
            self._warm_up_model()

    def _warm_up_model(self) -> None:
        feature_cols = self.ml_bundle.get("feature_cols")
        model = self.ml_bundle.get("calibrated_gb")

        if not feature_cols or model is None:
            raise ValueError(
                "The ML bundle must contain 'feature_cols' and 'calibrated_gb'."
            )

        warm_values = [1.0, 0.0, 1.0, 0.0, 10.0, 15.0, 0.0]
        if len(feature_cols) != len(warm_values):
            raise ValueError(
                "The ML model expects "
                f"{len(feature_cols)} features, but this code supplies "
                f"{len(warm_values)}."
            )

        warm_frame = pd.DataFrame([warm_values], columns=feature_cols)
        model.predict_proba(warm_frame)

    def _load_cpp_dll(self):
        if not DLL_PATH.is_file():
            raise FileNotFoundError(f"C++ DLL not found: {DLL_PATH}")

        lib = ctypes.CDLL(str(DLL_PATH))

        # Numeric functions.
        double_functions = (
            "compute_drift_ratio",
            "compute_deviation_score",
            "compute_new_baseline",
            "compute_final_risk_score",
            "cpp_get_policy_cutoff",
            "cpp_get_ring_max_risk",
        )
        for function_name in double_functions:
            function = getattr(lib, function_name)
            function.restype = ctypes.c_double

        lib.compute_drift_ratio.argtypes = [
            ctypes.c_double,
            ctypes.c_double,
        ]
        lib.compute_deviation_score.argtypes = [
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_double,
        ]
        lib.compute_new_baseline.argtypes = [
            ctypes.c_double,
            ctypes.c_double,
        ]
        lib.compute_final_risk_score.argtypes = [
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_double,
        ]
        lib.cpp_get_policy_cutoff.argtypes = [ctypes.c_char_p]
        lib.cpp_get_ring_max_risk.argtypes = [ctypes.c_char_p]

        # Graph functions.
        lib.cpp_add_graph_edge.argtypes = [
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_double,
        ]
        lib.cpp_add_graph_edge.restype = ctypes.c_int

        lib.cpp_get_ring_size.argtypes = [ctypes.c_char_p]
        lib.cpp_get_ring_size.restype = ctypes.c_int

        # Benchmark function.
        lib.cpp_benchmark_hot_path.argtypes = [ctypes.c_int]
        lib.cpp_benchmark_hot_path.restype = ctypes.c_int64

        return lib

    def _connect(self):
        if not _RESIL.MYSQL_CIRCUIT.can_execute():
            raise RuntimeError("MySQL circuit breaker is OPEN — failing closed")
        try:
            conn = _RESIL.retry_with_exponential_backoff(self.pool.acquire, max_retries=3)
            _RESIL.MYSQL_CIRCUIT.record_success()
            return conn
        except Exception:
            _RESIL.MYSQL_CIRCUIT.record_failure()
            raise

    def sign_payload(self, raw_bytes: bytes) -> str:
        """Return the HMAC-SHA256 signature for a payload.

        The webhook secret is loaded as text from the environment, while
        hmac.new() requires its key to be bytes. Encode it exactly once here.
        """
        secret = getattr(self, "webhook_secret", None)
        if not secret:
            secret = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")

        if isinstance(secret, str):
            secret = secret.encode("utf-8")

        if not isinstance(secret, (bytes, bytearray)) or not secret:
            raise RuntimeError(
                "RAZORPAY_WEBHOOK_SECRET is missing or invalid. "
                "Set it to a non-empty secret before signing payloads."
            )

        if not isinstance(raw_bytes, (bytes, bytearray)):
            raise TypeError("raw_bytes must be bytes or bytearray.")

        return hmac.new(bytes(secret), bytes(raw_bytes), hashlib.sha256).hexdigest()

    @staticmethod
    def _sha256(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    @staticmethod
    def _required_payload_value(payload: dict, key: str) -> Any:
        if key not in payload or payload[key] is None:
            raise ValueError(f"Missing required payload field: {key}")
        return payload[key]

    @staticmethod
    def _finite_float(value: Any, field_name: str) -> float:
        try:
            result = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} must be numeric.") from exc

        if not math.isfinite(result):
            raise ValueError(f"{field_name} must be a finite number.")
        return result

    def process_payout(
        self,
        payload: dict,
        signature_hex: str,
        raw_body: Optional[bytes] = None,
    ) -> dict:
        started_at = time.perf_counter()

        if not isinstance(payload, dict):
            raise ValueError("payload must be a dictionary.")

        event_id = str(self._required_payload_value(payload, "event_id"))
        merchant_id = str(self._required_payload_value(payload, "merchant_id"))
        beneficiary_hash = str(
            self._required_payload_value(payload, "beneficiary_hash")
        )

        # Razorpay signs the original request bytes. Pass raw_body from the
        # HTTP request handler for real webhook verification. The canonical
        # JSON fallback is retained for callers using this class directly.
        if raw_body is None:
            raw_body = json.dumps(
                payload,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")

        expected_signature = self.sign_payload(raw_body)
        if not isinstance(signature_hex, str) or not hmac.compare_digest(
            expected_signature,
            signature_hex.strip().lower(),
        ):
            return {
                "event_id": event_id,
                "http_code": 401,
                "state": "HMAC_REJECTED",
            }

        payload_hash = hashlib.sha256(raw_body).hexdigest()

        conn = self._connect()
        try:
            with conn.cursor() as cur:
                # Idempotency check. The database must also have a UNIQUE
                # constraint on event_id to protect against concurrent inserts.
                cur.execute(
                    """
                    SELECT payload_sha256, settlement_state
                    FROM risk_ledger
                    WHERE event_id = %s
                    """,
                    (event_id,),
                )
                existing = cur.fetchone()

                if existing:
                    conn.rollback()

                    if existing["payload_sha256"] != payload_hash:
                        return {
                            "event_id": event_id,
                            "http_code": 422,
                            "state": "HTTP_422_MUTATED_IDEMPOTENCY_REJECTED",
                            "latency_ms": round(
                                (time.perf_counter() - started_at) * 1000, 3
                            ),
                        }

                    return {
                        "event_id": event_id,
                        "http_code": 200,
                        "state": (
                            "IDEMPOTENT_REPLAY_CACHED "
                            f"({existing['settlement_state']})"
                        ),
                        "latency_ms": round(
                            (time.perf_counter() - started_at) * 1000, 3
                        ),
                    }

                cur.execute(
                    """
                    SELECT *
                    FROM merchants
                    WHERE merchant_id = %s
                    FOR UPDATE
                    """,
                    (merchant_id,),
                )
                merchant = cur.fetchone()

                if not merchant:
                    conn.rollback()
                    return {
                        "event_id": event_id,
                        "http_code": 404,
                        "state": "UNKNOWN_MERCHANT",
                    }

                amount = self._finite_float(
                    self._required_payload_value(
                        payload, "current_transaction_amount"
                    ),
                    "current_transaction_amount",
                )
                if amount <= 0:
                    raise ValueError(
                        "current_transaction_amount must be greater than zero."
                    )

                avg_ticket = self._finite_float(
                    merchant["verified_average_ticket_size"],
                    "verified_average_ticket_size",
                )
                std_dev = self._finite_float(
                    merchant["historical_standard_deviation"],
                    "historical_standard_deviation",
                )
                previous_baseline = self._finite_float(
                    merchant["ewma_current_baseline"],
                    "ewma_current_baseline",
                )
                baseline_tpm = self._finite_float(
                    merchant["baseline_transactions_per_minute"],
                    "baseline_transactions_per_minute",
                )
                category_policy = str(merchant["category_policy"])

                linked_account_risk = self._finite_float(
                    payload.get("maximum_linked_account_risk", 15.0),
                    "maximum_linked_account_risk",
                )
                transactions_in_window = self._finite_float(
                    payload.get("transactions_in_window", 1),
                    "transactions_in_window",
                )
                tamper_score = self._finite_float(
                    payload.get("document_tamper_score", 15.0),
                    "document_tamper_score",
                )

                merchant_bytes = merchant_id.encode("utf-8")
                beneficiary_bytes = beneficiary_hash.encode("utf-8")

                self.lib.cpp_add_graph_edge(
                    merchant_bytes,
                    beneficiary_bytes,
                    linked_account_risk,
                )

                ring_size = max(
                    int(payload.get("connected_ring_size", 1)),
                    int(self.lib.cpp_get_ring_size(beneficiary_bytes)),
                )
                ring_max_risk = max(
                    linked_account_risk,
                    float(
                        self.lib.cpp_get_ring_max_risk(beneficiary_bytes)
                    ),
                )

                drift_ratio = float(
                    self.lib.compute_drift_ratio(amount, avg_ticket)
                )
                deviation_score = float(
                    self.lib.compute_deviation_score(
                        amount, avg_ticket, std_dev
                    )
                )
                new_baseline = float(
                    self.lib.compute_new_baseline(
                        amount, previous_baseline
                    )
                )

                velocity_burst = (
                    transactions_in_window / 2.0
                ) / max(baseline_tpm, 0.1)

                ring_contagion = (
                    0.0
                    if ring_size <= 1
                    else ring_max_risk * (1.0 - (1.0 / ring_size))
                )

                cpp_rule_score = float(
                    self.lib.compute_final_risk_score(
                        tamper_score,
                        ring_contagion,
                        min(velocity_burst * 12.0, 100.0),
                    )
                )

                policy_cutoff = float(
                    self.lib.cpp_get_policy_cutoff(
                        category_policy.encode("utf-8")
                    )
                )

                ist_hour = int(payload.get("ist_hour", 14))
                odd_hour = 1.0 if 1 <= ist_hour <= 4 else 0.0

                if self.ml_bundle is not None:
                    feature_values = [
                        drift_ratio,
                        deviation_score,
                        velocity_burst,
                        ring_contagion,
                        tamper_score,
                        cpp_rule_score,
                        odd_hour,
                    ]
                    feature_cols = self.ml_bundle["feature_cols"]

                    if len(feature_cols) != len(feature_values):
                        raise ValueError(
                            "ML feature count does not match the configured "
                            "feature columns."
                        )

                    feature_frame = pd.DataFrame(
                        [feature_values],
                        columns=feature_cols,
                    )
                    ml_probability = float(
                        self.ml_bundle["calibrated_gb"].predict_proba(
                            feature_frame
                        )[0, 1]
                    )
                else:
                    ml_probability = min(cpp_rule_score / 100.0, 0.99)

                blended_score = round(
                    (0.60 * ml_probability * 100.0)
                    + (0.40 * cpp_rule_score),
                    2,
                )

                settlement_state = (
                    "SHADOW_QUARANTINE"
                    if blended_score >= policy_cutoff
                    else "CLEARED_FOR_SETTLEMENT"
                )

                if settlement_state == "SHADOW_QUARANTINE":
                    cur.execute(
                        """
                        UPDATE merchants
                        SET quarantined_escrow_balance_inr =
                            quarantined_escrow_balance_inr + %s
                        WHERE merchant_id = %s
                        """,
                        (amount, merchant_id),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE merchants
                        SET available_nodal_balance_inr =
                                available_nodal_balance_inr - %s,
                            ewma_current_baseline = %s
                        WHERE merchant_id = %s
                        """,
                        (amount, new_baseline, merchant_id),
                    )

                cur.execute(
                    """
                    SELECT current_audit_hash
                    FROM risk_ledger
                    ORDER BY ledger_id DESC
                    LIMIT 1
                    """
                )
                last_row = cur.fetchone()
                previous_hash = (
                    last_row["current_audit_hash"]
                    if last_row
                    else ZERO_HASH
                )

                current_hash = self._sha256(
                    f"{previous_hash}|{event_id}|"
                    f"{blended_score:.4f}|{settlement_state}"
                )

                cur.execute(
                    """
                    INSERT INTO risk_ledger
                    (
                        event_id,
                        merchant_id,
                        beneficiary_hash,
                        current_transaction_amount,
                        drift_ratio,
                        deviation_score,
                        new_baseline,
                        ml_fraud_probability,
                        final_risk_score,
                        policy_cutoff_used,
                        settlement_state,
                        payload_sha256,
                        prev_audit_hash,
                        current_audit_hash
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s)
                    """,
                    (
                        event_id,
                        merchant_id,
                        beneficiary_hash,
                        amount,
                        round(drift_ratio, 4),
                        round(deviation_score, 4),
                        round(new_baseline, 2),
                        round(ml_probability, 4),
                        blended_score,
                        policy_cutoff,
                        settlement_state,
                        payload_hash,
                        previous_hash,
                        current_hash,
                    ),
                )

                cur.execute(
                    """
                    INSERT INTO entity_edges
                        (source_entity, target_entity, risk_hint)
                    VALUES (%s, %s, %s)
                    """,
                    (merchant_id, beneficiary_hash, blended_score),
                )

            conn.commit()

            return {
                "event_id": event_id,
                "merchant_id": merchant_id,
                "policy": category_policy,
                "cutoff": policy_cutoff,
                "http_code": 200,
                "state": settlement_state,
                "amount_inr": amount,
                "drift_ratio": round(drift_ratio, 2),
                "ring_size": ring_size,
                "ml_prob": round(ml_probability, 4),
                "final_score": blended_score,
                "audit_hash": current_hash[:16],
                "latency_ms": round(
                    (time.perf_counter() - started_at) * 1000, 3
                ),
            }

        except Exception:
            conn.rollback()
            raise
        finally:
            self.pool.release(conn)

    def saga_reverse_payout(self, event_id: str) -> bool:
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT *
                    FROM risk_ledger
                    WHERE event_id = %s
                    FOR UPDATE
                    """,
                    (event_id,),
                )
                row = cur.fetchone()

                if not row:
                    conn.rollback()
                    return False

                # Do not credit the merchant for a quarantined payout, and
                # do not allow the same payout to be reversed twice.
                if row["settlement_state"] != "CLEARED_FOR_SETTLEMENT":
                    conn.rollback()
                    return False

                cur.execute(
                    """
                    UPDATE risk_ledger
                    SET settlement_state = 'SAGA_REVERSED'
                    WHERE event_id = %s
                    """,
                    (event_id,),
                )

                cur.execute(
                    """
                    UPDATE merchants
                    SET available_nodal_balance_inr =
                        available_nodal_balance_inr + %s
                    WHERE merchant_id = %s
                    """,
                    (
                        row["current_transaction_amount"],
                        row["merchant_id"],
                    ),
                )

            conn.commit()
            return True

        except Exception:
            conn.rollback()
            raise
        finally:
            self.pool.release(conn)


if __name__ == "__main__":
    print(
        "SettleHoldSwitch is ready to be imported and initialized by your "
        "application. Configure the environment variables first."
    )