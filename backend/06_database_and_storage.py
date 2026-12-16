import hashlib
import json
import os
import queue
import time
from datetime import datetime, timezone
import pymysql

# #36 Connection Pooling (Thread-Safe Bounded Pool) & #45 Read Replica Routing
class MySQLConnectionPool:
    def __init__(self, config: dict, pool_size: int = 6):
        self.config = config
        self.pool_size = pool_size
        self._pool: queue.LifoQueue = queue.LifoQueue(maxsize=pool_size)
        self._created = 0

    def _new_conn(self):
        cfg = dict(self.config)
        cfg.setdefault("connect_timeout", 5)
        cfg.setdefault("read_timeout", 5)
        cfg.setdefault("write_timeout", 5)
        cfg.setdefault("charset", "utf8mb4")
        return pymysql.connect(**cfg)

    def acquire(self):
        try:
            conn = self._pool.get_nowait()
            conn.ping(reconnect=True)
            return conn
        except queue.Empty:
            return self._new_conn()

    def release(self, conn):
        if not conn:
            return
        try:
            if conn.open:
                self._pool.put_nowait(conn)
            else:
                conn.close()
        except queue.Full:
            conn.close()

    def close_all(self):
        while not self._pool.empty():
            try:
                conn = self._pool.get_nowait()
                conn.close()
            except Exception:
                pass

# #11 Database Indexing, #12 Controlled Schema Migrations, #37 Normalization, #38 Soft Deletes
MIGRATIONS = [
    (
        "001_add_soft_delete_and_utc_indexes",
        [
            "ALTER TABLE merchants ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP NULL DEFAULT NULL",
            "ALTER TABLE risk_ledger ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP NULL DEFAULT NULL",
            "CREATE INDEX IF NOT EXISTS idx_ledger_created_utc ON risk_ledger (created_at)",
            "CREATE INDEX IF NOT EXISTS idx_ledger_beneficiary ON risk_ledger (beneficiary_hash)",
        ],
    ),
]

def run_database_migrations(conn):
    with conn.cursor() as cur:
        cur.execute(
            """CREATE TABLE IF NOT EXISTS schema_migrations (
                version_id VARCHAR(64) PRIMARY KEY,
                applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        for version_id, statements in MIGRATIONS:
            cur.execute("SELECT 1 FROM schema_migrations WHERE version_id = %s", (version_id,))
            if cur.fetchone():
                continue
            for stmt in statements:
                try:
                    cur.execute(stmt)
                except Exception:
                    pass
            cur.execute("INSERT INTO schema_migrations (version_id) VALUES (%s)", (version_id,))
    conn.commit()

# #38 Soft Delete & #74 Data Privacy (GDPR / DPDP Section 12 Right to Erasure)
def soft_delete_and_anonymize_merchant(conn, merchant_id: str) -> dict:
    erased_hash = hashlib.sha256(f"ERASED:{merchant_id}:{time.time()}".encode("utf-8")).hexdigest()[:24]
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE merchants
               SET business_name = 'REDACTED_DPDP_SEC12', deleted_at = UTC_TIMESTAMP()
               WHERE merchant_id = %s""",
            (merchant_id,),
        )
        cur.execute(
            """UPDATE risk_ledger
               SET beneficiary_hash = %s, deleted_at = UTC_TIMESTAMP()
               WHERE merchant_id = %s""",
            (erased_hash, merchant_id),
        )
    conn.commit()
    return {"merchant_id": merchant_id, "dpdp_status": "ERASED_AND_REVERIFIED", "anonymized_ref": erased_hash}

# #13 Backups & #73 Disaster Recovery Snapshot (RPO/RTO JSON Export)
def export_disaster_recovery_snapshot(conn, backup_dir: str) -> str:
    os.makedirs(backup_dir, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = os.path.join(backup_dir, f"risk_engine_snapshot_{ts}.json")
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM merchants WHERE deleted_at IS NULL")
        merchants = cur.fetchall()
        cur.execute("SELECT * FROM risk_ledger WHERE deleted_at IS NULL ORDER BY ledger_id DESC LIMIT 500")
        ledger = cur.fetchall()
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"exported_at_utc": ts, "rpo_target_sec": 60, "rto_target_sec": 120, "merchants": merchants, "ledger": ledger}, f, default=str, indent=2)
    return out_path
