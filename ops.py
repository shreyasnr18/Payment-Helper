import argparse
import csv
import json
import os
from cpp_mysql_engine import SentinelSixStageSwitch

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(BASE_DIR, "dataset", "india_merchant_risk_2000.csv")


def cmd_benchmark(args):
    sw = SentinelSixStageSwitch()
    ns = sw.lib.cpp_benchmark_hot_path(args.rows)
    sec = ns / 1e9
    total_ops = args.rows * 14
    ops_per_sec = total_ops / max(sec, 1e-9)
    avg_ns = ns / max(args.rows, 1)
    print("\n================================================================================")
    print(f" C++17 HOT-PATH THROUGHPUT BENCHMARK ({args.rows:,} TXNS x 14 FORMULAS = {total_ops:,} OPS)")
    print("================================================================================")
    print(f" Total Wall Time     : {sec:.4f} seconds")
    print(f" Calculation Rate    : {ops_per_sec:,.0f} calculations/second")
    print(f" Mean Per-Txn Latency: {avg_ns:,.1f} nanoseconds ({avg_ns/1000.0:.3f} microseconds)")
    print("================================================================================\n")


def cmd_replay(args):
    sw = SentinelSixStageSwitch()
    with open(CSV_PATH, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    subset = [r for r in rows if r["attack_pattern"] == args.pattern][:args.count] if args.pattern != "ALL" else rows[:args.count]
    print(f"\n[DISPATCHING {len(subset)} EVENTS | PATTERN={args.pattern} | FORCE_ATTESTOR_DRIFT={args.drift_test}]")
    print("-" * 116)
    print(f"{'Event ID':<11} | {'Merchant':<13} | {'Gross INR':>11} | {'Drift':>6} | {'Ring':>4} | {'Score':>6} | {'State':<23} | {'Seal Hash':<16} | {'ms':>6}")
    print("-" * 116)
    for r in subset:
        payload = {
            "event_id": r["event_id"],
            "merchant_id": r["merchant_id"],
            "beneficiary_hash": r["beneficiary_hash"],
            "source_currency": r["source_currency"],
            "source_amount": float(r["source_amount"]),
            "ist_hour": int(r["ist_hour"]),
            "transactions_in_window": int(r["transactions_in_window"]),
            "unique_beneficiaries_in_window": int(r["unique_beneficiaries_in_window"]),
            "connected_ring_size": int(r["connected_ring_size"]),
            "maximum_linked_account_risk": float(r["maximum_linked_account_risk"]),
            "chargeback_risk_score": float(r["chargeback_risk_score"]),
        }
        sig = sw.sign_payload(json.dumps(payload, sort_keys=True).encode("utf-8"))
        res = sw.process_event(payload, sig, force_attestor_drift_test=args.drift_test)
        if "state" in res and "gross_inr" in res:
            rect_tag = " [RECTIFIED]" if res["stage4_rectified"] else ""
            print(f"{res['event_id']:<11} | {res['merchant_id']:<13} | {res['gross_inr']:>11,.2f} | {res['drift_ratio']:>5.2f}x | {res['ring_size']:>4} | {res['final_risk_score']:>6.2f} | {res['state']:<23} | {res['final_seal_hash']:<16} | {res['latency_ms']:>6.2f}{rect_tag}")
        else:
            print(f"{res['event_id']:<11} | HTTP {res['http_code']} -> {res['state']}")
    synced = sw.sync_cdc_graph_cache()
    print("-" * 116)
    print(f"CDC Outbox -> In-Memory C++17 Graph Cache Synced: {synced} edges\n")


def cmd_tamper_test(args):
    sw = SentinelSixStageSwitch()
    payload = {
        "event_id": "evt_tamper_99901",
        "merchant_id": "MERCH_BLR_001",
        "beneficiary_hash": "clean_vpa_hash_001",
        "source_currency": "INR",
        "source_amount": 15000.0,
        "ist_hour": 14,
        "transactions_in_window": 1,
        "unique_beneficiaries_in_window": 1,
        "connected_ring_size": 1,
        "maximum_linked_account_risk": 10.0,
        "chargeback_risk_score": 12.0,
    }
    sig = sw.sign_payload(json.dumps(payload, sort_keys=True).encode("utf-8"))
    print("\n[TEST 1: ORIGINAL SIGNED WEBHOOK]")
    print(sw.process_event(payload, sig))

    print("\n[TEST 2: EXACT REPLAY (IDEMPOTENT CACHE HIT)]")
    print(sw.process_event(payload, sig))

    print("\n[TEST 3: MUTATED PAYLOAD WITH SAME EVENT_ID (HTTP 422 REJECTION)]")
    mutated = dict(payload, source_amount=950000.0)
    mutated_sig = sw.sign_payload(json.dumps(mutated, sort_keys=True).encode("utf-8"))
    print(sw.process_event(mutated, mutated_sig))


def cmd_incident(args):
    sw = SentinelSixStageSwitch()
    locked = sw.trigger_post_settlement_fault(args.event_id, args.reason)
    if locked:
        print(f"\n[SAGA REVERSAL & JOINT ACCOUNTABILITY LOCK EXECUTED FOR {args.event_id}]")
        print(f"Locked Principals ({len(locked)}): {', '.join(locked)}\n")
    else:
        print(f"\nEvent {args.event_id} not found in svc_txn_ledger.\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sentinel 6-Stage Core Banking & Risk Switch CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bench = sub.add_parser("benchmark", help="Run C++17 14-formula throughput benchmark")
    p_bench.add_argument("--rows", type=int, default=250000)
    p_bench.set_defaults(func=cmd_benchmark)

    p_rep = sub.add_parser("replay", help="Execute dataset transactions through the 6-stage switch")
    p_rep.add_argument("--pattern", default="ALL", choices=["ALL", "NORMAL_ORGANIC", "LEGIT_FLASH_SALE", "AGENTIC_BURST_DRAIN", "MULE_RING_SMURFING"])
    p_rep.add_argument("--count", type=int, default=10)
    p_rep.add_argument("--drift-test", action="store_true", help="Trigger Stage 4 External Attestor RED rectification")
    p_rep.set_defaults(func=cmd_replay)

    p_tamper = sub.add_parser("tamper-test", help="Verify idempotency & HTTP 422 mutated payload rejection")
    p_tamper.set_defaults(func=cmd_tamper_test)

    p_inc = sub.add_parser("flag-incident", help="Trigger Saga rollback & lock all 6 signing stage principals")
    p_inc.add_argument("--event-id", required=True)
    p_inc.add_argument("--reason", default="Post-settlement chargeback dispute")
    p_inc.set_defaults(func=cmd_incident)

    args = parser.parse_args()
    args.func(args)
