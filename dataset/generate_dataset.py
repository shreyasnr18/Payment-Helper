import csv
import hashlib
import os
import random

random.seed(42)

OUTPUT_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "india_merchant_risk_2000.csv")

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

        ist_hour = random.randint(0, 23)
        roll = random.random()

        if roll < 0.865:
            inr_amount = max(250.0, random.gauss(avg_ticket, std_dev * 1.6))
            txns_in_window = max(1, int(random.gauss(base_tpm * 2.2, 1.8)))
            ring_size = random.choices([1, 2, 3, 4], weights=[0.80, 0.12, 0.05, 0.03])[0]
            ring_max_risk = random.uniform(5.0, 52.0)
            document_tamper_score = random.uniform(5.0, 54.0)
            attack_pattern = "NORMAL_ORGANIC"
            is_fraud = 0

        elif roll < 0.935:
            ist_hour = random.choices([2, 11, 15, 21], weights=[0.25, 0.25, 0.25, 0.25])[0]
            inr_amount = avg_ticket * random.uniform(3.8, 9.5)
            txns_in_window = max(5, int(base_tpm * random.uniform(4.0, 10.0)))
            ring_size = random.choices([1, 2, 3, 4, 5], weights=[0.35, 0.25, 0.20, 0.12, 0.08])[0]
            ring_max_risk = random.uniform(28.0, 72.0)
            document_tamper_score = random.uniform(25.0, 68.0)
            attack_pattern = "LEGIT_FLASH_SALE"
            is_fraud = 0

        elif roll < 0.970:
            ist_hour = random.choices([1, 2, 3, 4, 14], weights=[0.20, 0.20, 0.20, 0.20, 0.20])[0]
            inr_amount = avg_ticket * random.uniform(3.5, 12.5)
            txns_in_window = random.randint(6, 28)
            ring_size = random.randint(2, 8)
            ring_max_risk = random.uniform(42.0, 92.0)
            document_tamper_score = random.uniform(36.0, 90.0)
            attack_pattern = "AGENTIC_BURST_DRAIN"
            is_fraud = 1

        else:
            inr_amount = avg_ticket * random.uniform(0.75, 2.2)
            txns_in_window = random.randint(2, 8)
            ring_size = random.randint(2, 8)
            ring_max_risk = random.uniform(38.0, 86.0)
            document_tamper_score = random.uniform(32.0, 82.0)
            attack_pattern = "MULE_RING_SMURFING"
            is_fraud = 1

        inr_amount = round(inr_amount, 2)
        beneficiary_hash = (
            random.choice(MULE_RING_VPAS)
            if is_fraud == 1
            else hashlib.sha256(f"clean_vpa_{merchant_id}_{idx % 40}".encode()).hexdigest()[:24]
        )

        rows.append([
            event_id, merchant_id, category_policy, beneficiary_hash,
            inr_amount, avg_ticket, std_dev, base_tpm, rolling_cap, mdr,
            ist_hour, txns_in_window, ring_size, round(ring_max_risk, 2),
            round(document_tamper_score, 2), attack_pattern, is_fraud
        ])

    headers = [
        "event_id", "merchant_id", "category_policy", "beneficiary_hash",
        "current_transaction_amount", "verified_average_ticket_size",
        "historical_standard_deviation", "baseline_transactions_per_minute",
        "rolling_settlement_cap_inr", "merchant_discount_rate", "ist_hour",
        "transactions_in_window", "connected_ring_size", "maximum_linked_account_risk",
        "document_tamper_score", "attack_pattern", "is_fraud"
    ]

    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)

    fraud_count = sum(r[-1] for r in rows)
    print(f"Generated {len(rows)} rows -> {OUTPUT_CSV} (Fraud: {fraud_count} | Legitimate: {len(rows) - fraud_count})")

if __name__ == "__main__":
    generate()
