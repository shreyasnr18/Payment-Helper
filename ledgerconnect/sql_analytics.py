"""Hybrid SQL Window-Function & Recursive-CTE Ledger Analytics (`recon_ledger`).

Implements the 5 core fintech SQL patterns directly inside SQLite 3.35+ SQL engine:
  1. Deduplication (`ROW_NUMBER() OVER (PARTITION BY case_id, reason_code ORDER BY created_ts DESC, seq DESC)`)
  2. Running Recovered Passbook Balance (`SUM(...) OVER (ORDER BY created_ts, seq ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)`)
  3. CFO Settlement Status Pivot (`COALESCE(SUM(CASE WHEN ... END), 0)`)
  4. Depth-Guarded Recursive CTE Hash-Chain Walk (`WITH RECURSIVE chain_walk`)
  5. Date Spine + `LAG()` + 7-Day Moving Average (`ROWS BETWEEN 6 PRECEDING AND CURRENT ROW`)
"""

from __future__ import annotations

import sqlite3
from typing import Any

from ledgerconnect.recon_ledger import GENESIS_HASH, AppendOnlyReconLedger


def run_sql_ledger_analytics(ledger: AppendOnlyReconLedger) -> dict[str, Any]:
    with ledger._lock:
        conn: sqlite3.Connection = ledger._conn()
        try:
            # 1. Pattern 1: Deduplication with ROW_NUMBER() OVER (PARTITION BY ...)
            dedup_rows = conn.execute(
                """
                WITH ranked AS (
                    SELECT
                        seq,
                        case_id,
                        rail,
                        reason_code,
                        settlement_status,
                        amount_minor,
                        created_ts,
                        ROW_NUMBER() OVER (
                            PARTITION BY case_id, reason_code
                            ORDER BY created_ts DESC, seq DESC
                        ) AS rn
                    FROM recon_ledger
                )
                SELECT
                    seq,
                    case_id,
                    rail,
                    reason_code,
                    settlement_status,
                    ROUND(amount_minor / 100.0, 2) AS amount_inr,
                    CASE WHEN rn = 1 THEN 0 ELSE 1 END AS is_duplicate
                FROM ranked
                ORDER BY seq DESC
                LIMIT 25
                """
            ).fetchall()

            # 2. Pattern 2: Running Passbook Balance with explicit ROWS frame
            passbook_rows = conn.execute(
                """
                SELECT
                    seq,
                    case_id,
                    rail,
                    settlement_status,
                    ROUND(amount_minor / 100.0, 2) AS amount_inr,
                    ROUND(
                        SUM(CASE WHEN verdict = 'ALLOW' THEN amount_minor ELSE 0 END) OVER (
                            ORDER BY created_ts ASC, seq ASC
                            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                        ) / 100.0,
                        2
                    ) AS running_recovered_inr
                FROM recon_ledger
                ORDER BY seq DESC
                LIMIT 25
                """
            ).fetchall()

            # 3. Pattern 9: Wide CFO Pivot Matrix per Payment Rail
            pivot_rows = conn.execute(
                """
                SELECT
                    rail,
                    COUNT(*) AS total_events,
                    ROUND(COALESCE(SUM(CASE WHEN settlement_status IN ('CAPTURED', 'SETTLED', 'PAID_RECOVERED') THEN amount_minor END), 0) / 100.0, 2) AS captured_inr,
                    ROUND(COALESCE(SUM(CASE WHEN settlement_status = 'REFUNDED' THEN amount_minor END), 0) / 100.0, 2) AS refunded_inr,
                    ROUND(COALESCE(SUM(CASE WHEN settlement_status = 'RETRY_LINK_ISSUED' THEN amount_minor END), 0) / 100.0, 2) AS retry_links_inr,
                    ROUND(COALESCE(SUM(CASE WHEN settlement_status = 'UDIR_ESCALATED' THEN amount_minor END), 0) / 100.0, 2) AS udir_trace_inr
                FROM recon_ledger
                GROUP BY rail
                ORDER BY rail ASC
                """
            ).fetchall()

            # 4. Pattern 11: Depth-Guarded Recursive CTE walking prev_hash -> entry_hash from GENESIS
            total_count = int(conn.execute("SELECT COUNT(*) AS n FROM recon_ledger").fetchone()["n"])
            chain_row = conn.execute(
                """
                WITH RECURSIVE chain_walk(seq, entry_hash, depth) AS (
                    SELECT seq, entry_hash, 1
                    FROM recon_ledger
                    WHERE prev_hash = ? AND seq = 1
                    UNION ALL
                    SELECT l.seq, l.entry_hash, cw.depth + 1
                    FROM recon_ledger l
                    JOIN chain_walk cw ON l.prev_hash = cw.entry_hash AND l.seq = cw.seq + 1
                    WHERE cw.depth < 10000
                )
                SELECT COUNT(*) AS linked_nodes, COALESCE(MAX(depth), 0) AS max_depth
                FROM chain_walk
                """,
                (GENESIS_HASH,),
            ).fetchone()

            # 5. Pattern 3 & 12: 7-Day Date Spine + LAG() Day-over-Day + 7-Day Moving Average
            trend_rows = conn.execute(
                """
                WITH RECURSIVE date_spine(day_offset, day_str) AS (
                    SELECT 6, date('now', '-6 days')
                    UNION ALL
                    SELECT day_offset - 1, date('now', '-' || (day_offset - 1) || ' days')
                    FROM date_spine
                    WHERE day_offset > 0
                ),
                daily_agg AS (
                    SELECT
                        date(created_ts, 'unixepoch') AS txn_day,
                        SUM(amount_minor) / 100.0 AS daily_inr
                    FROM recon_ledger
                    WHERE verdict = 'ALLOW'
                    GROUP BY date(created_ts, 'unixepoch')
                ),
                joined AS (
                    SELECT
                        ds.day_str,
                        COALESCE(da.daily_inr, 0.0) AS daily_inr,
                        LAG(COALESCE(da.daily_inr, 0.0)) OVER (ORDER BY ds.day_str ASC) AS prev_day_inr,
                        ROUND(
                            AVG(COALESCE(da.daily_inr, 0.0)) OVER (
                                ORDER BY ds.day_str ASC
                                ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
                            ),
                            2
                        ) AS moving_avg_7d_inr
                    FROM date_spine ds
                    LEFT JOIN daily_agg da ON ds.day_str = da.txn_day
                )
                SELECT
                    day_str,
                    ROUND(daily_inr, 2) AS daily_inr,
                    prev_day_inr,
                    ROUND(((daily_inr - prev_day_inr) * 100.0) / NULLIF(prev_day_inr, 0.0), 2) AS dod_growth_pct,
                    moving_avg_7d_inr
                FROM joined
                ORDER BY day_str ASC
                """
            ).fetchall()

            linked_nodes = int(chain_row["linked_nodes"]) if chain_row else 0
            return {
                "ok": True,
                "sql_engine": f"SQLite {sqlite3.sqlite_version} Window & Recursive CTE Engine",
                "recursive_cte_chain_audit": {
                    "total_ledger_rows": total_count,
                    "reachable_from_genesis": linked_nodes,
                    "chain_intact_in_sql": linked_nodes == total_count,
                },
                "cfo_rail_pivot": [dict(r) for r in pivot_rows],
                "passbook_running_balance": [dict(r) for r in passbook_rows],
                "deduplicated_events": [dict(r) for r in dedup_rows],
                "seven_day_moving_average": [dict(r) for r in trend_rows],
            }
        finally:
            ledger._close(conn)
