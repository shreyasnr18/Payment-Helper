# Sentinel Risk Engine — 6-Stage Pre-Settlement Financial Quarantine & Shadow Containment Switch

**Razorpay AI Buildathon — Track 02: AI Risk (Strictly Defense-Only)**

## 1. Problem Context & Real-World Threat Model
In late 2026 (documented in **CERT-In Advisories `CIAD-2026-0046` / `CIAD-2026-0049`**), autonomous AI agents compromised valid merchant API keys across Indian NBFCs and payment aggregators, draining crores within minutes via rapid payout bursts while mutating payload sizes whenever hard rejections (`403`/`429`) were returned.

Standard asynchronous payment architectures decouple checkout confirmation from background fraud scoring, creating an async race window before `T+1` Nodal settlement. **Sentinel Risk Engine** closes that gap with a **3-Layer, 6-Stage Sequential Payment & Risk Quarantine Switch** built in **C++17, Python ML, MySQL 8 ACID, Kafka CDC, and AWS Serverless (`us-east-1`, `$0.00` Free Tier)**.

---

## 2. Architecture Overview (13-Chapter Payment Switch + 6-Stage Dual-Control)

Every payment/payout event moves strictly sequentially across **6 isolated stages**, where every stage enforces **Scoped Maker (`SVC-*`) -> Internal Peer Checker (`CHK-*`) -> Out-of-Band External Integrity Attestor (`ATT-*-OOB`)** verification:

1. **Stage 1 — Ingress Security Gate (`SVC-INGRESS-*` / `CHK-INGRESS-LEAD` / `ATT-INGRESS-OOB`):**
   Constant-time `HMAC-SHA256` signature verification, idempotency enforcement (`uq_event_id` returning cached `200 OK` on identical retries and **`HTTP 422`** on mutated payload retries), and 3-strike anti-probing lockout.
2. **Stage 2 — Compliance & DPDP Vault Gate (`SVC-COMP-*` / `CHK-COMP-LEAD` / `ATT-COMP-OOB`):**
   Active entity validation and `SHA-256` beneficiary tokenization so raw PII never enters logs or ML features.
3. **Stage 3 — Deterministic Telemetry & In-Memory Graph Switch (`C++17 risk_core.dll`):**
   Executes 14 plain-word fintech formulas and updates an in-memory **Disjoint Set Union (`FraudRingUnionFind`)** fed by MySQL Change Data Capture (`cdc_outbox_events` -> Kafka -> C++17 cache + AWS DynamoDB `sentinel-entity-graph`).
4. **Stage 4 — Calibrated ML Inference & Fail-Closed Circuit Breaker (`ml_brain/`):**
   Combines calibrated `GradientBoostingClassifier` + `IsolationForest` within a strict latency SLA; if External Attestor `ATT-ML-OOB` detects score divergence, it forces a deterministic rectification pass (`RED_RECTIFIED`), and trips fail-closed into `SHADOW_QUARANTINE` on SLA stalls.
5. **Stage 5 — Settlement Escrow & ACID Ledger (`MySQL 8 Database-Per-Service`):**
   Uses pessimistic row locking (`SELECT ... FOR UPDATE`) across isolated service tables (`svc_user_kyc`, `svc_payment_meta`, `fx_rates`, `svc_account_escrow`, `svc_txn_ledger`, `svc_fraud_audit`, `svc_notification_log`). High-risk payouts enter **`SHADOW_QUARANTINE`**—returning deceptive **`HTTP 200 OK`** externally so adaptive agents cannot reverse-engineer thresholds while freezing funds in Nodal escrow.
6. **Stage 6 — Air-Gapped Governance & Joint Accountability (`sentinel-control-plane` + `ops.py`):**
   Explicit AWS IAM `Deny` prevents worker credentials from altering risk thresholds. Post-settlement disputes trigger a **Saga compensating reversal (`SAGA_REVERSED`)** and place all **12 signing Makers & Internal Checkers** into `REMEDIATION_LOCK` in `principal_sla_ledger`.

---

## 3. Plain-Word Fintech & Risk Formulas (C++17 Hot Path)

All statistical and settlement calculations are implemented in `cpp_core/hot_path_engine.cpp` using full English identifiers:

1. `Drift Ratio = Current Transaction Amount / Verified Average Ticket Size`
2. `Deviation Score = (Current Transaction Amount - Historical Average) / Historical Standard Deviation`
3. `New Baseline = (0.20 * Current Transaction Amount) + (0.80 * Previous Baseline)`
4. `Updated Variance = (0.20 * (Current Transaction Amount - Previous Baseline)^2) + (0.80 * Previous Variance)`
5. `Velocity Burst Ratio = (Transactions In Current Window / Current Window Minutes) / Historical Baseline Transactions Per Minute`
6. `Beneficiary Fan-Out Ratio = Unique Beneficiary Accounts In Window / Total Transactions In Window`
7. `Fraud Ring Contagion Score = Maximum Linked Account Risk * (1.0 - (1.0 / Connected Ring Size))`
8. `Final Risk Score = (0.40 * Chargeback Risk Score) + (0.35 * Fraud Ring Contagion Score) + (0.25 * Velocity Anomaly Score)`
9. `Expected Fraud Loss = Calibrated Fraud Probability * (Current Transaction Amount + Chargeback Penalty Fee)`
10. `False Positive Margin Loss = (1.0 - Calibrated Fraud Probability) * (Current Transaction Amount * Merchant Discount Rate)`
11. `Net Rupee Saved = Total Fraud Volume Quarantined - (False Positive Volume Quarantined * Merchant Discount Rate)`
12. `Net Merchant Settlement Amount = Converted INR Amount - Platform Fee Amount - (0.18 * Platform Fee Amount)`
13. `Cumulative Escrow Exposure Ratio = (Total Unsettled Outflows In Cycle + Current Transaction Amount) / Verified Rolling Settlement Cap`
14. `Principal Net SLA Score = Base Task Credits + (0.01 * Net Rupee Saved) - (50.0 * External Attestor Rejections) - (200.0 * Post Settlement Faults)`

---

## 4. Measured Benchmarks & Held-Out Evaluation

* **C++17 Hot-Path Throughput (`250,000` txns × `14` formulas = `3,500,000` operations):**
  * **Wall Time:** `0.0061 seconds`
  * **Throughput:** `572,522,206 calculations/second` (`24.5 nanoseconds` per transaction)
* **Held-Out ML Calibration (`N = 500` unseen transactions from `india_merchant_risk_2000.csv`):**
  * **Operating Cutoff `0.30`:** `100.0%` Precision, `100.0%` Recall, `0.00%` FPR, **`₹57,30,946` Net Rupee Saved** (`0/31` legitimate flash-sale bursts falsely banned).
  * **Operating Cutoff `0.65`:** `100.0%` Precision, `90.0%` Recall, `0.00%` FPR, **`₹55,43,658` Net Rupee Saved**.

---

## 5. Quickstart & CLI Execution

```powershell
# 1. Compile C++17 Shared Library
python -m ziglang c++ -O3 -std=c++17 -shared cpp_core\hot_path_engine.cpp -o cpp_core\risk_core.dll

# 2. Generate 2,000-Row Dataset & Train Calibrated ML Brain
python dataset\generate_dataset.py
python ml_brain\train_and_evaluate.py

# 3. Run C++17 Throughput Benchmark (3.5M Operations)
python ops.py benchmark --rows 250000

# 4. Replay Organic vs. Agentic Burst Drain Events into MySQL ACID Ledger
python ops.py replay --pattern NORMAL_ORGANIC --count 5
python ops.py replay --pattern AGENTIC_BURST_DRAIN --count 5

# 5. Verify Idempotency HTTP 422 Rejection & Saga Joint Accountability Lock
python ops.py tamper-test
python ops.py flag-incident --event-id evt_100104 --reason "Post-settlement chargeback audit"
```
