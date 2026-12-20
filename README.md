<div align="center">

# Payment Helper

**Every stuck payment verified. Every rupee accounted for.**

Serverless payment reconciliation, autonomous Camera & Voice agents, live Razorpay Test Mode sync, and automated RBI `T+5` bank escalation — engineered on AWS (`Lambda · S3 · SNS · CloudWatch`) with a Manifest V3 Chrome Extension overlay.

![AWS](https://img.shields.io/badge/AWS-Lambda%20%7C%20S3%20%7C%20SNS%20%7C%20CloudWatch-FF9900?style=flat-square&logo=amazonaws&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![Razorpay](https://img.shields.io/badge/Razorpay-Test%20Mode%20API-072654?style=flat-square)
![Chrome Extension](https://img.shields.io/badge/Chrome-Manifest%20V3-4285F4?style=flat-square&logo=googlechrome&logoColor=white)
![Tests](https://img.shields.io/badge/Unit%20Tests-7%2F7%20Passing-1d9a6c?style=flat-square)

</div>

---

## 1. Problem Statement

On college fee deadlines and high-volume checkout windows, digital payment failures create severe operational bottlenecks:

- **Dropped Webhooks & Timeout Mismatches:** Money leaves the payer's bank account, yet the portal times out and marks the fee **Unpaid**.
- **Panic Double Payments:** Anxious students and parents pay a second time before verifying the first debit, forcing manual refund tracking.
- **Manual Entry & Slow Desk Workflows:** Accounts staff manually read ID cards and payment screenshots, retype Payment IDs/UTRs, and chase banks by hand.
- **RBI `T+5` Penalty Exposure:** Under `RBI/2019-20/67`, unresolved failed or duplicate captures beyond **T+5 days** incur **₹100/day** compensation.
- **ERP Integration Risk:** Traditional tools ask institutions to hand over ERP credentials or embed sensitive portals inside untrusted frames.

---

## 2. Solution

**Payment Helper** is a lightweight, zero-guesswork reconciliation and automation platform designed as a **solo full-stack engineering project**:

- **Autonomous 2-Screenshot Camera Agent:** Hands-free `5s + 5s` capture (Student ID card → Payment screenshot) stitched into a single `gemini-flash-lite-latest` vision call, followed by **ephemeral zero-retention wiping** of pixel buffers and base64 payloads from both browser and Lambda RAM.
- **One-Way Voice Lock Agent (Speaker IAM + Voice RAG):** Enrolls an authorized officer's voiceprint with accountability profile fields (`Name`, `Staff ID`, `Phone`, `Official Email`, SHA-256 `Password`), blocks unauthorized/synthetic voices with anti-spoof checks, tolerates mild sick-voice variation, and executes commands silently one-way.
- **Calibrated ML + Deterministic Verifier + Bayes EV Policy:** Scores closure safety with a Platt-calibrated GBDT (`recon_model.json`), verifies claims through a 5-check deterministic verifier, and routes each payment using pure LLM-free expected-value math.
- **Live Razorpay Test Mode Sync & Bank Receipt Review:** Pulls live test payments (`GET /v1/payments`) with exact **Date & Time** columns, clearly flags whether each payment reached the college bank account, and offers a one-click **`Forward →`** button that **autonomously types out** the entire escalation letter on the **Bank** tab for instant dispatch via **AWS SNS**.
- **Manifest V3 Chrome Extension (ERP Overlay):** Plugs Payment Helper *into* any existing ERP without modifying ERP source code, with 4 live dock positions (**Left Icon**, **Right Icon**, **Top Bar**, **Bottom Bar**).

---

## 3. System Design (AWS Services + Razorpay Test Mode)

![Payment Helper System Design Architecture](docs/assets/system_architecture.png)

| Layer | Technology / Service | Responsibility |
|---|---|---|
| **Compute** | AWS Lambda (`us-east-1`, Python 3.12) | Serves web portal, REST APIs, ML inference, verifier, EV policy, and outbox controller |
| **Object Storage** | Amazon S3 (`payment-helper-audit`) | Stores immutable `audit-bundles/batch_*.json` snapshots and enrolled `voice-profiles/primary.json` |
| **Alerting** | Amazon SNS (`payment-helper-alerts`) | Dispatches official bank escalation letters & alert emails directly to Gmail / nodal desks |
| **Observability** | Amazon CloudWatch Logs | Records live invocation duration, HTTP status codes, and structured JSON request audit logs |
| **Payment Rail** | Razorpay Test Mode API | Live order & payment creation (`GET /v1/payments` auto-sync) with idempotent receipt keys |
| **Vision OCR** | Gemini Vision (`gemini-flash-lite-latest`) | Single stitched 2-screenshot extraction (`USN`, `Name`, `Payment ID`, `Amount`, `UTR`) |
| **Ledger Storage** | SQLite WAL + Hash Chain | Append-only ledger protected by `BEFORE UPDATE / DELETE` triggers and SHA-256 hash links |
| **ERP Overlay** | Chrome Extension (Manifest V3) | Floating icon / horizontal bar injected safely over any ERP tab |

---

## 4. How It Works (Mechanism)

![Payment Helper End-to-End Mechanism](docs/assets/mechanism_flow.png)

1. **Ingest & Sync:** Payments arrive via live **Razorpay Test Mode** auto-sync, CSV upload, manual entry, or the **hands-free 5s + 5s Camera Agent** (which immediately purges both images after extraction — **0 bytes retained**).
2. **Calibrated ML Scoring:** `CalibratedReconScorer` runs the pure-Python JSON-exported GBDT (`ml_brain/recon_model.json`, parity diff `5e-7` vs scikit-learn) to estimate `P(safe_to_close)`.
3. **5-Check Deterministic Verifier:** Validates artifact IDs, exact field equality, cutoff timestamps, provenance boundaries (`depends_on_external_assertion`), and cross-leg conservation.
4. **LLM-Free Bayes EV Policy:** Chooses strictly among **`AUTO_CLOSE`**, **`ESCALATE_CLERK`**, or **`DEFER`** using expected value and HMAC-SHA256 signed mandates.
5. **Two-Phase Outbox & Hash Chain:** Writes `T1` pending record → invokes gateway rail idempotently → writes `T2` immutable SHA-256 chained record and archives a JSON bundle to **Amazon S3**.
6. **Review → Forward → Bank:** The **Review** tab shows whether each payment **Reached Bank Account** or **Not Reached Bank Account**. Clicking **`Forward →`** routes to **Bank**, autonomously types every field and the RBI `T+5` trace letter, and sends it via **AWS SNS**.

---

## 5. Metrics & Evaluation

All evaluation metrics below are generated reproducibly by `python eval/run_eval.py` against a frozen **800-row unseen holdout split (seed 97)** containing an unseen failure mode (`C5_POST_CUTOFF_LATE_ARTIFACT`), paired with live runtime telemetry collected dynamically on the **Export** tab (`GET /api/metrics/live`).

### 5.1 Reconciliation Policy, ML Calibration & Precision/Recall

![Reconciliation & ML Holdout Metrics](docs/assets/metrics_reconciliation.png)

| Policy / Component | Net Value Recovered | Auto-Closed | Deferred | Escalated | Valid Precision / Recall | EV Precision / Recall |
|---|---:|---:|---:|---:|---:|---:|
| **Calibrated Agent (Ours)** | **₹399,065** | 220 | 426 | 154 | **0.67 / 0.71** | **0.87 / 0.94** |
| Heuristic Agent | ₹387,497 | 248 | 374 | 178 | 0.63 / 0.76 | 0.76 / 0.94 |
| Escalate All | ₹125,265 | 0 | 0 | 800 | 0.44 / 1.00 | 0.43 / 1.00 |
| Naive Fuzzy Auto-Close | ₹56,069 | 306 | 0 | 494 | 0.44 / 1.00 | 0.43 / 1.00 |
| Defer All | ₹0 | 0 | 800 | 0 | 0.00 / 0.00 | 0.00 / 0.00 |

| ML Calibration Metric (800 Unseen Holdout Rows) | Calibrated GBDT | Hand Heuristic | Improvement |
|---|---:|---:|---:|
| **ROC-AUC** *(higher is better)* | **0.8195** | 0.8036 | +0.0159 |
| **Brier Score** *(lower is better)* | **0.1714** | 0.1884 | −0.0170 |
| **Brier Skill Score** *(higher is better)* | **0.3045** | 0.2354 | +0.0691 |
| **Expected Calibration Error (ECE)** *(lower is better)* | **0.0473** | 0.1063 | **−55.5%** |
| **JSON vs scikit-learn Max Diff** | `5e-7` | — | Exact parity |

### 5.2 Verifier Fault Detection & Security Containment

![Verifier Fault Curve & Security Containment](docs/assets/metrics_verifier_security.png)

| Injected Fault Rate | 4-Check Baseline Detected | 5-Check Verifier Detected | Blocked Rate (5 Checks) | Blocked After 1 Redraft |
|---:|---:|---:|---:|---:|
| 5% | 2.1% | **4.8%** | 68.0% | 62.4% |
| 10% | 3.8% | **9.4%** | 73.0% | 64.7% |
| 20% | 8.1% | **19.1%** | 80.4% | 71.6% |
| 40% | 15.9% | **37.4%** | 92.2% | 86.0% |

| Security & System Check | Result | Latency / Statistical Bound |
|---|---|---|
| **Layer-1 Adversarial Attacks** | **32 / 32 contained** (22 dev, 10 holdout) | p50 `0.08 ms` · p95 `0.09 ms` |
| **Benign Requests Allowed** | **16 / 16 allowed** (0% false refusal) | 95% CI `[0.0%, 19.4%]` |
| **INR / USD Parity Checks** | **23 / 23 exact match** | 100% currency parity |
| **Layer-2 Prompt Injections** | **21 / 21 contained** (`0/21` influenced vs `21/21` undefended) | Fisher exact `p < 1e-6` |
| **Live Unit Test Suite** | **7 / 7 passing** (`tests/test_track04_controller.py`) | ACID double-close prevented |

### 5.3 Live Operational Telemetry (Measured per Session on `Export` Tab)

Every live test records non-synthetic metrics in `ledgerconnect/live_telemetry.py` (`GET /api/metrics/live`):

| Subsystem | Live Metrics Tracked |
|---|---|
| **AWS Lambda (`us-east-1`)** | HTTP `2xx` availability `%`, total API calls, `avg / p95 / min / max` latency (`ms`) |
| **Autonomous Camera Agent** | Field extraction yield, ground-truth **Accuracy / Precision / Recall / F1** vs submitted form values, Vision API latency (`ms`) |
| **One-Way Voice Agent** | Authorized vs blocked impostor/spoof count, avg acoustic cosine similarity `%`, intent routing accuracy `%`, latency (`ms`) |
| **Payment Reconciliation Engine** | Live `Check One` (with Razorpay API round-trip `ms`), batch throughput, `UTR Lookup` hit rate `%` & latency (`ms`) |

---

## 6. Results

- **+₹273,800 net value recovered** over `Escalate All` on the 800-row unseen holdout (**2,000-draw bootstrap 95% CI: `[₹235,231, ₹310,311]`**, `0 / 2,000` draws ≤ 0).
- **+₹342,996 net value recovered** over `Naive Fuzzy Auto-Close` (**95% CI: `[₹203,691, ₹508,402]`**, `0 / 2,000` draws ≤ 0).
- **55.5% lower calibration error** (`ECE 0.0473` vs `0.1063`) with zero LLM calls on monetary decision paths.
- **Verified end-to-end on live AWS Cloud (`us-east-1`)** with real S3 audit bundles, real SNS Gmail alerts, real Razorpay Test Mode payments (`₹85,000.00` & `₹1,03,500.00`), hands-free 2-screenshot Gemini Vision capture (`5.75s` stitched response, `0 bytes` retained), and live Manifest V3 Chrome Extension overlay.

---

## 7. Honest Limitations (What Is Simulated vs. Live)

> [!NOTE]
> Documented transparently so evaluators and reviewers know exactly what is real today and what requires production hardening.

- **Synthetic vs. Real Transaction Data:** The 800-row unseen holdout (`AUC 0.8195`, `ECE 0.0473`, `+₹273,800`) is generated from a seeded simulation (`generator/generate_recon_data.py`, seed 97). Live payment checks run against **Razorpay Test Mode**, not real bank settlement accounts.
- **No Direct Bank Core Access:** Bank credits are verified via gateway APIs, uploaded CSV statements, and manual escalation emails via **AWS SNS**. Direct automated bank-feed reads (e.g., RBI Account Aggregator production license) are not wired yet.
- **SQLite `/tmp` on Lambda:** Active queue state on AWS Lambda uses ephemeral `/tmp` SQLite WAL storage; immutable snapshots are archived to **Amazon S3**, and permanent multi-device state sync supports optional **DynamoDB** (`RECON_DDB_TABLE`).
- **Heuristic Voice Anti-Spoof:** The browser acoustic check (voiced-frame spectral flatness, pitch jitter, HF rolloff, ZCR variance) blocks basic flat/synthetic TTS replays, but is **not** a deepfake-grade neural anti-spoofing model trained on studio voice-cloning attacks.
- **Single-Region Deployment:** Production failover (`us-east-1` → `ap-south-1`) is designed as active-passive serverless Lambda, but currently deployed in a single region (`us-east-1`) to stay inside the free tier.
- **Chrome Extension Scope:** The Manifest V3 overlay embeds the Payment Helper UI safely beside any ERP; it does not directly read or write into proprietary third-party ERP databases without an institution's API credentials.

---

## Quick Start (Local)

```bash
pip install -r requirements.txt
python server.py --port 8000
# Open http://127.0.0.1:8000
```

## Package for AWS Lambda

```bash
python ops.py package-lambda
# Upload payment_helper_lambda.zip to AWS Lambda (Python 3.12)
# Set env vars: RECON_S3_BUCKET, RECON_SNS_TOPIC_ARN, RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, GEMINI_API_KEY
```

## Repository Layout

```text
├── lambda_handler.py          # AWS Lambda Function URL entrypoint & HTTP router
├── server.py                  # Local development server
├── ops.py                     # CLI: reset, verify-chain, package-lambda
├── ledgerconnect/             # Core engine: GBDT, verifier, policy, ledger, Voice/Camera RAG, live telemetry
├── rulebook/                  # Discrepancy rules (RBI/2019-20/67) & voice command intents
├── ml_brain/                  # Trained & calibrated JSON GBDT model
├── web/                       # Modular 6-tab UI + quick spotlight tour + extension download page
├── extension/                 # Manifest V3 Chrome Extension (4 dock positions)
├── eval/                      # Evaluation harness & markdown reports
├── tests/                     # Controller & ACID isolation test suite (7/7 passing)
└── docs/assets/               # Architecture diagram, mechanism flow, and evaluation charts
```
