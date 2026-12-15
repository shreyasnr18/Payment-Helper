import csv
import hashlib
import os
import random

random.seed(42)

OUTPUT_CSV = os.path.join(os.path.dirname(__file__), "india_merchant_risk_2000.csv")

MERCHANT_PROFILES = [
    ("MERCH_BLR_001", "Koramangala Electronics Pvt Ltd", "STANDARD", 18000.0, 4200.0, 0.6, 450000.0, 0.020),
    ("MERCH_BLR_002", "Indiranagar Cloud Kitchens", "STANDARD", 1200.0, 350.0, 3.5, 120000.0, 0.018),
    ("MERCH_MUM_003", "Andheri Festive Apparel", "FESTIVE_RETAIL", 8500.0, 2800.0, 1.4, 600000.0, 0.022),
    ("MERCH_DEL_004", "Connaught Travel & Forex", "HIGH_RISK", 45000.0, 12000.0, 0.3, 900000.0, 0.025),
    ("MERCH_HYD_005", "Gachibowli SaaS Billing", "STANDARD", 24000.0, 5000.0, 0.8, 750000.0, 0.020),
    ("MERCH_CHN_006", "T-Nagar Gold & Bullion", "HIGH_RISK", 65000.0, 15000.0, 0.25, 1200000.0, 0.024),
    ("MERCH_PUN_007", "Hinjewadi EdTech Portal", "STANDARD", 14500.0, 3200.0, 1.1, 500000.0, 0.019),
    ("MERCH_KOL_008", "Salt Lake Logistics Hub", "FESTIVE_RETAIL", 32000.0, 7500.0, 0.7, 800000.0, 0.021),
]

MULE_RING_VPAS = [
    hashlib.sha256(f"mule_ring_vpa_{i}@okicici".encode()).hexdigest()[:24]
    for i in range(1, 7)
]

def generate():
    rows = []
    for idx in range(1, 2001):
        event_id = f"evt_{100000 + idx}"
        merch = random.choice(MERCHANT_PROFILES)
        (
            merchant_id, _, category_policy, avg_ticket, std_dev,
            base_tpm, rolling_cap, mdr
        ) = merch

        currency = random.choices(["INR", "USD", "EUR"], weights=[0.90, 0.07, 0.03])[0]
        fx_rate = {"INR": 1.0, "USD": 84.5, "EUR": 91.2}[currency]
        ist_hour = random.randint(0, 23)

        roll = random.random()

        if roll < 0.870:
            # Normal organic traffic (with occasional noisy spikes)
            inr_amount = max(250.0, random.gauss(avg_ticket, std_dev * 1.35))
            txns_in_window = max(1, int(random.gauss(base_tpm * 2.2, 1.5)))
            unique_beneficiaries = max(1, int(txns_in_window * random.uniform(0.5, 1.0)))
            ring_size = random.choices([1, 2, 3], weights=[0.85, 0.11, 0.04])[0]
            ring_max_risk = random.uniform(5.0, 42.0)
            chargeback_history_score = random.uniform(5.0, 44.0)
            unsettled_cycle = random.uniform(0.05, 0.65) * rolling_cap
            attack_pattern = "NORMAL_ORGANIC"
            is_fraud = 0

        elif roll < 0.935:
            # Legitimate Flash Sale / Vendor Payout Burst (Overlaps heavily with Fraud!)
            ist_hour = random.choices([2, 11, 15, 21], weights=[0.20, 0.30, 0.30, 0.20])[0]
            inr_amount = avg_ticket * random.uniform(3.5, 8.5)
            txns_in_window = max(4, int(base_tpm * random.uniform(3.5, 8.0)))
            unique_beneficiaries = random.randint(1, 4)
            ring_size = random.choices([1, 2, 3, 4], weights=[0.50, 0.25, 0.15, 0.10])[0]
            ring_max_risk = random.uniform(18.0, 58.0)
            chargeback_history_score = random.uniform(15.0, 56.0)
            unsettled_cycle = random.uniform(0.45, 0.95) * rolling_cap
            attack_pattern = "LEGIT_FLASH_SALE"
            is_fraud = 0

        elif roll < 0.970:
            # Autonomous AI Agent Burst Drain (CERT-In CIAD-2026-0046 pattern)
            ist_hour = random.choices([1, 2, 3, 4, 14], weights=[0.22, 0.22, 0.22, 0.22, 0.12])[0]
            inr_amount = avg_ticket * random.uniform(4.2, 13.5)
            txns_in_window = random.randint(7, 30)
            unique_beneficiaries = random.randint(3, 14)
            ring_size = random.randint(2, 8)
            ring_max_risk = random.uniform(48.0, 95.0)
            chargeback_history_score = random.uniform(42.0, 92.0)
            unsettled_cycle = random.uniform(0.60, 1.30) * rolling_cap
            attack_pattern = "AGENTIC_BURST_DRAIN"
            is_fraud = 1

        else:
            # Low-and-Slow Coordinated Mule-Ring Smurfing (Camouflaged near normal ticket size)
            inr_amount = avg_ticket * random.uniform(0.80, 1.85)
            txns_in_window = random.randint(2, 8)
            unique_beneficiaries = random.randint(2, 6)
            ring_size = random.randint(2, 9)
            ring_max_risk = random.uniform(45.0, 90.0)
            chargeback_history_score = random.uniform(38.0, 85.0)
            unsettled_cycle = random.uniform(0.55, 1.15) * rolling_cap
            attack_pattern = "MULE_RING_SMURFING"
            is_fraud = 1

        source_amount = round(inr_amount / fx_rate, 2)
        inr_amount = round(source_amount * fx_rate, 2)
        beneficiary_hash = (
            random.choice(MULE_RING_VPAS)
            if is_fraud == 1
            else hashlib.sha256(f"clean_vpa_{merchant_id}_{idx % 40}".encode()).hexdigest()[:24]
        )

        rows.append([
            event_id, merchant_id, category_policy, beneficiary_hash,
            currency, source_amount, fx_rate, inr_amount,
            avg_ticket, std_dev, base_tpm, rolling_cap, mdr,
            ist_hour, txns_in_window, unique_beneficiaries,
            ring_size, round(ring_max_risk, 2), round(chargeback_history_score, 2),
            round(unsettled_cycle, 2), attack_pattern, is_fraud
        ])

    headers = [
        "event_id", "merchant_id", "category_policy", "beneficiary_hash",
        "source_currency", "source_amount", "locked_exchange_rate", "converted_inr_amount",
        "verified_avg_ticket_inr", "historical_std_dev_inr", "baseline_txns_per_min",
        "rolling_settlement_cap_inr", "merchant_discount_rate", "ist_hour",
        "transactions_in_window", "unique_beneficiaries_in_window",
        "connected_ring_size", "maximum_linked_account_risk", "chargeback_risk_score",
        "unsettled_cycle_outflows_inr", "attack_pattern", "is_fraud"
    ]

    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)

    fraud_count = sum(r[-1] for r in rows)
    print(f"Generated {len(rows)} rows -> {OUTPUT_CSV} (Fraud/Adversarial: {fraud_count} | Legitimate: {len(rows) - fraud_count})")

if __name__ == "__main__":
    generate()
