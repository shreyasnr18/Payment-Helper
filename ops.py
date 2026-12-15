import argparse
import csv
import json
import os
from cpp_mysql_engine import SettleHoldSwitch

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(BASE_DIR, "dataset", "india_merchant_risk_2000.csv")


def cmd_benchmark(args):
    sw = SettleHoldSwitch()
    ns = sw.lib.cpp_benchmark_hot_path(args.rows)
    sec = ns / 1e9
    ops = args.rows * 4
    print("\n[C++17 HOT-PATH BENCHMARK]")
    print(f"Transactions : {args.rows:,} ({ops:,} plain-word formula evaluations)")
    print(f"Wall Time    : {sec:.4f} s ({ns / args.rows:.1f} ns/txn)")
    print(f"Throughput   : {ops / sec:,.0f} calculations/sec\n")


def cmd_replay(args):
    sw = SettleHoldSwitch()
    matched = []
    with open(CSV_PATH, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["attack_pattern"] == args.pattern:
                matched.append(row)
                if len(matched) >= args.count:
                    break

    print(f"\n[DISPATCHING {len(matched)} PAYOUTS | PATTERN={args.pattern}]")
    print("-" * 116)
    print(
        f"{'Event ID':<11} | {'Merchant':<13} | {'Policy':<14} | {'Cutoff':>6} | "
        f"{'Amount INR':>11} | {'Drift':>6} | {'Score':>6} | {'State':<23} | {'ms':>6}"
    )
    print("-" * 116)
    for r in matched:
        payload = {
            "event_id": r["event_id"],
            "merchant_id": r["merchant_id"],
            "beneficiary_hash": r["beneficiary_hash"],
            "current_transaction_amount": float(r["current_transaction_amount"]),
            "ist_hour": int(r["ist_hour"]),
            "transactions_in_window": int(r["transactions_in_window"]),
            "connected_ring_size": int(r["connected_ring_size"]),
            "maximum_linked_account_risk": float(r["maximum_linked_account_risk"]),
            "document_tamper_score": float(r["document_tamper_score"]),
        }
        raw_body = json.dumps(payload, sort_keys=True).encode("utf-8")
        sig = sw.sign_payload(raw_body)
        res = sw.process_payout(payload, sig, raw_body=raw_body)

        print(
            f"{res['event_id']:<11} | {res['merchant_id']:<13} | {res['policy']:<14} | "
            f"{res['cutoff']:>6.1f} | {res['amount_inr']:>11,.2f} | {res['drift_ratio']:>5.2f}x | "
            f"{res['final_score']:>6.2f} | {res['state']:<23} | {res['latency_ms']:>6.2f}"
        )
    print("-" * 116 + "\n")


def cmd_tamper_test(_args):
    sw = SettleHoldSwitch()
    base_payload = {
        "event_id": "evt_tamper_99901",
        "merchant_id": "MERCH_BLR_001",
        "beneficiary_hash": "clean_vpa_hash_001",
        "current_transaction_amount": 15000.0,
        "ist_hour": 14,
        "transactions_in_window": 1,
        "connected_ring_size": 1,
        "maximum_linked_account_risk": 12.0,
        "document_tamper_score": 10.0,
    }
    raw1 = json.dumps(base_payload, sort_keys=True).encode("utf-8")
    sig1 = sw.sign_payload(raw1)
    print("\n[1. ORIGINAL SIGNED PAYOUT]")
    print(sw.process_payout(base_payload, sig1, raw_body=raw1))

    print("\n[2. EXACT RETRY (IDEMPOTENT CACHE HIT)]")
    print(sw.process_payout(base_payload, sig1, raw_body=raw1))

    mutated = dict(base_payload, current_transaction_amount=95000.0)
    raw2 = json.dumps(mutated, sort_keys=True).encode("utf-8")
    sig2 = sw.sign_payload(raw2)
    print("\n[3. MUTATED PAYLOAD WITH SAME EVENT_ID (HTTP 422 REJECTION)]")
    print(sw.process_payout(mutated, sig2, raw_body=raw2))



def cmd_reverse(args):
    sw = SettleHoldSwitch()
    ok = sw.saga_reverse_payout(args.event_id)
    print(
        f"\n[SAGA COMPENSATING REVERSAL] event_id={args.event_id} -> "
        f"{'SAGA_REVERSED' if ok else 'NOT_FOUND'}\n"
    )


def main():
    parser = argparse.ArgumentParser(description="SettleHold Risk Operations CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bench = sub.add_parser("benchmark")
    p_bench.add_argument("--rows", type=int, default=250000)
    p_bench.set_defaults(func=cmd_benchmark)

    p_rep = sub.add_parser("replay")
    p_rep.add_argument("--pattern", default="AGENTIC_BURST_DRAIN")
    p_rep.add_argument("--count", type=int, default=5)
    p_rep.set_defaults(func=cmd_replay)

    p_tamper = sub.add_parser("tamper-test")
    p_tamper.set_defaults(func=cmd_tamper_test)

    p_rev = sub.add_parser("reverse")
    p_rev.add_argument("--event-id", required=True)
    p_rev.set_defaults(func=cmd_reverse)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

