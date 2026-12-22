# Razorpay Buildathon 2026

# Track 04: AI Finance Tracker

# Payment Helper

Serverless payment reconciliation, bank-receipt verification, and automated RBI `T+5` bank escalation built on AWS Lambda, S3, and SNS.  
Built to stop panic double payments, eliminate manual fee-desk data entry, and give every institution a tamper-evident audit trail.

## Live Demo

**https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws/**  
Deployed on AWS Lambda (`us-east-1`, Python 3.12 Function URL) with Amazon S3 (`payment-helper-audit`), Amazon SNS (`payment-helper-alerts`), and live Razorpay Test Mode sync. The app stays live 24/7 with no local setup required.

---

## The Problem

It is exam-fee deadline morning at a college. The counter closes at 1:30 PM, the exam schedule is pinned to the wall, and a long queue of students and parents is waiting outside.

### 1. The First Payment Goes Through
![Parent shows successful ₹85,000 UPI payment at the college fees counter](readme%20file%20problem%20images/fees%20payment%201st%20time.jpg)

A student and his father step up to the counter. The father has just paid **₹85,000** via UPI and holds up his phone showing the green **Payment Successful** checkmark.

### 2. The Portal Says Nothing Arrived
![Clerk says payment not received while parent insists it succeeded](readme%20file%20problem%20images/payment%20not%20recieved.jpg)

The clerk refreshes the college computer and shakes his head: **"Payment not received, sir."** The webhook or settlement notification timed out between the gateway and the college portal. The money has left the family's bank account, yet the college screen still shows **Unpaid**.

### 3. Panic Leads to a Second Payment
![Parent scans the QR code again to retry the ₹85,000 fee payment](readme%20file%20problem%20images/2nd%20try%20of%20fees%20payment.jpg)

With the deadline minutes away and the queue growing restless behind them, the father cannot risk his son missing exams. **"Let me try once more,"** he says, and scans the QR code a second time.

### 4. Double Debited, Zero Clarity
![Parent shows the second ₹85,000 payment confirmation to the clerk](readme%20file%20problem%20images/fees%20payed%202nd%20time.jpg)

**"Kindly check once again, sir."** Now **₹1,70,000** has been debited from one family for an **₹85,000** fee. Neither the parent nor the clerk can tell whether the first payment is stuck in transit, failed silently, or already sitting inside a bank batch. Under **`RBI/2019-20/67`**, unresolved failed or duplicate captures beyond **T+5 days** trigger **₹100/day** penalty compensation — and across hundreds of students, manual screenshot checking and hand-typed bank emails break down completely.

---

## The Solution

**Payment Helper** sits between a college's existing payment workflow, its payment gateway (Razorpay Test Mode, with adapters for Stripe, PayPal, and Direct Bank feeds), and its bank escalation desk. Instead of guessing or blindly asking clerks to check every receipt by hand, it pulls live payments with exact date and time, verifies whether matching settlement proof exists, scores the safety of closing each case using a calibrated machine-learning model, and applies deterministic expected-value math under signed authority limits. Every action is logged into an append-only SHA-256 hash-chained SQLite WAL ledger backed by Amazon S3. For any payment that has **not reached the college bank account**, a single click forwards all pre-filled details straight to the **Bank** tab and dispatches an `RBI/2019-20/67` escalation email through **Amazon SNS**. On top of the backend, two edge agents remove manual desk work: a hands-free **Camera Agent** that reads ID cards and payment screenshots in seconds with zero image retention, and a **Voice Agent** locked to an authorized officer's voiceprint.

---

## System Design

![Payment Helper flat pipeline architecture](docs/assets/system_architecture.png)

---

## The Pipeline

Each numbered arrow (**1–9**) in the AWS architecture diagram above maps directly to one live step:

1. **Web Portal & Chrome MV3 Extension → AWS Lambda:** Users open the modular 6-tab portal (or the Manifest V3 ERP overlay docked Left, Right, Top, or Bottom) over HTTPS directly against the **`AWS Lambda`** (`payment-helper`) Function URL.
2. **Camera Agent → AWS Lambda:** Holds a student ID card (`5s`) and payment confirmation (`5s`), stitches both frames into one payload, and sends them to `/api/camera/scan` (wiping browser pixel buffers immediately).
3. **Voice Agent → AWS Lambda:** Captures active voiced audio frames from the authorized officer, verifies acoustic anti-spoof metrics and speaker similarity against the enrolled voiceprint, and routes commands through `/api/voice/verify`.
4. **AWS Lambda ↔ SQLite WAL Ledger:** Runs the calibrated GBDT scorer (`P(safe_to_close)`), 5-check deterministic verifier, and LLM-free Bayes EV policy (`AUTO_CLOSE`, `REVIEW → BANK`, or `DEFER`), writing every decision into an append-only SHA-256 hash-chained SQLite WAL ledger guarded by **AWS IAM**.
5. **AWS Lambda → Amazon S3 (`payment-helper-audit`):** Archives immutable `audit-bundles/batch_*.json` snapshots and enrolled `voice-profiles/primary.json` records.
6. **AWS Lambda → Amazon SNS (`payment-helper-alerts`) & CloudWatch:** Publishes stuck-payment escalation alerts to SNS and emits structured JSON invocation logs and latency telemetry to **CloudWatch**.
7. **AWS Lambda ↔ Razorpay Test Mode:** Auto-syncs live test payments (`GET /v1/payments`) with exact IST Date & Time columns and performs idempotent single-case checks.
8. **AWS Lambda ↔ Gemini Vision AI (`gemini-flash-lite-latest`):** Extracts `USN`, `Name`, `Payment ID`, `Amount`, and `UTR` from the stitched 2-screenshot payload inside Lambda RAM, then immediately clears `body.clear()` (**0 bytes retained**).
9. **Amazon SNS → Banks & Gmail:** When a clerk clicks **`Forward →`** on an unreceived payment in **Review**, the **Bank** tab auto-fills every field and RBI `T+5` trace letter and dispatches it via SNS to the official bank nodal email / Gmail inbox.

---

## The Two Autonomous Agents

### 1. Autonomous Camera Agent (Hands-Free 2-Screenshot Scanner)
Built for busy fee counters where clerks otherwise retype USN numbers, payment IDs, and amounts by hand:
- Opens from the green **Camera** square icon on the right side of the top bar.
- **Step 1 (5s countdown):** The user simply holds up the student ID card; after 5 seconds the agent flashes and captures Shot 1 automatically with zero clicking.
- **Step 2 (5s countdown):** The user shows the payment confirmation screen; after 5 seconds the agent captures Shot 2, stitches both frames side-by-side into **one single `gemini-flash-lite-latest` vision call** (`~5.75s` end-to-end), closes the camera, routes to **Profile → Enter Details**, and types every extracted field (`Case ID`, `Student ID`, `Amount`, `UTR`) live letter-by-letter.
- **Zero-retention privacy:** Canvas pixel buffers are zeroed immediately in the browser and `body.clear()` wipes the base64 payload inside a `finally` block in Lambda RAM. No screenshot is ever written to S3, DynamoDB, SQLite, or logs (**0 bytes retained**).

### 2. One-Way Voice Agent (Speaker IAM + Anti-Spoof + Voice RAG)
Built so an authorized finance officer can operate tabs and checks hands-free without talking back and forth:
- Configured inside **Profile → Voice Lock & Accountability Profile** with 5 required accountability fields: Name, Staff ID, Contact Number, Official College Email, and an Accountability Password (stored as a SHA-256 hash in S3).
- While recording for 5 seconds, the officer reads aloud: *"Name, College Name, Role, ID"*.
- Subsequent commands clicked via the blue **Mic** icon run **one-way** (no spoken reply): active voiced frames are checked for spectral flatness, pitch jitter, high-frequency rolloff, and ZCR variance to reject basic synthetic TTS or flat replays, then matched against the enrolled voiceprint (`0.86` primary threshold, `0.74–0.85` sick-voice grace band). Only verified voices execute commands routed through `rulebook/voice_commands.json`.

*(Both agents sit on top of an optional **Manifest V3 Chrome Extension** downloadable from **Profile → Connect ERP** that docks Payment Helper as a floating Left Icon, Right Icon, Top Bar, or Bottom Bar over any existing college ERP.)*

---

## Results

- **+₹273,800 net value recovered** over escalating every payment manually on the held-out benchmark (**2,000-draw bootstrap 95% CI: `[₹235,231, ₹310,311]`**, `0 / 2,000` draws ≤ 0).
- **+₹342,996 net value recovered** over naive fuzzy auto-closing (**95% CI: `[₹203,691, ₹508,402]`**, `0 / 2,000` draws ≤ 0).
- **81% fewer human escalations** (154 escalated vs. 800 under an escalate-all workflow) while cutting total error cost by **41%** (`₹397,265` vs. `₹671,066`).
- **55.5% lower probability calibration error** (`ECE 0.0473` vs. `0.1063` for a hand-written heuristic).
- **32 / 32 Layer-1 adversarial attacks** and **21 / 21 Layer-2 prompt injections** contained (`0 / 21` influenced vs. `21 / 21` undefended, Fisher exact `p < 1e-6`).
- **Live end-to-end execution verified** on AWS Lambda (`us-east-1`), Amazon S3 audit bundles, Amazon SNS email alerts, live Razorpay Test Mode payments (`₹85,000.00` & `₹1,03,500.00`), hands-free 2-screenshot Gemini Vision extraction (`5.75s`), and **7 / 7 passing controller unit tests**.

---

## Benchmarks

### What the benchmark dataset is and how it was tested

Because real Indian institutional payment-dispute outcome records cannot be published due to privacy and banking regulations, the benchmark uses a **seeded synthetic dataset** created by `generator/generate_recon_data.py` **before evaluation**:
- **Training set (`data/train.jsonl`):** 3,000 labeled reconciliation cases representing 8 discrepancy codes (`RCN_01` dropped webhook through `RCN_08` late reversal collision).
- **Held-out test set (`data/holdout.jsonl`):** 800 *completely separate* cases generated with a different random seed (`97`), a lower base success rate (`0.44` vs. `0.497`), and **one unseen failure mode (`C5_POST_CUTOFF_LATE_ARTIFACT`)** that never appeared during training.
- **How every table below was produced:** Running `python eval/run_eval.py` scores all five policies across the exact same 800 held-out cases, computes rupee outcomes using the configured cost constants (default clerk review cost `₹650`), and runs 2,000 bootstrap resamples for confidence intervals. The live web UI never touches `data/holdout.jsonl`.

### 1. Policy comparison across the 800 held-out cases

This table compares what happens when the same 800 stuck payments are handled by five different strategies:
- **Valid P / R:** Precision and Recall on whether a closed payment was genuinely clean.
- **EV P / R:** Precision and Recall on whether taking the action had positive expected value (`EV > 0`) at decision time.

| Policy | Net value | Auto-closed | Deferred | Escalated | Valid P / R | EV P / R |
|---|---:|---:|---:|---:|---:|---:|
| Defer all (do nothing) | ₹0 | 0 | 800 | 0 | 0.00 / 0.00 | 0.00 / 0.00 |
| Naive fuzzy auto-close | ₹56,069 | 306 | 0 | 494 | 0.44 / 1.00 | 0.43 / 1.00 |
| Escalate all to a human | ₹125,265 | 0 | 0 | 800 | 0.44 / 1.00 | 0.43 / 1.00 |
| Heuristic agent | ₹387,497 | 248 | 374 | 178 | 0.63 / 0.76 | 0.76 / 0.94 |
| **Calibrated agent (Payment Helper)** | **₹399,065** | **220** | **426** | **154** | **0.67 / 0.71** | **0.87 / 0.94** |

### 2. Cost of being wrong

Measures both failure directions: rupees lost by closing an unsafe payment (**Paid to error**) plus rupees forfeited by deferring a valid payment (**Left behind**).

| Policy | Paid to error | Left behind | Total error cost |
|---|---:|---:|---:|
| Defer all | ₹0 | ₹796,330 | ₹796,330 |
| Naive fuzzy auto-close | ₹602,388 | ₹137,873 | ₹740,261 |
| Escalate all | ₹297,956 | ₹373,110 | ₹671,066 |
| Heuristic agent | ₹161,331 | ₹247,502 | ₹408,833 |
| **Calibrated agent** | **₹124,440** | **₹272,825** | **₹397,265** |

### 3. Performance by case difficulty tier

Each of the 800 held-out cases belongs to a hidden difficulty tier (never shown to the model) from clean documentary matches (**Tier A**) to structurally unresolvable cases missing valid proof (**Tier E**).

| Tier | Cases (`n`) | Valid P / R | EV P / R | Net ₹ (Calibrated) | Net ₹ (Escalate All) |
|---|---:|---:|---:|---:|---:|
| A — Clean documentary match | 152 | 0.93 / 0.98 | 0.99 / 0.98 | ₹243,823 | ₹142,840 |
| B — Resolvable with right proof | 121 | 0.71 / 0.88 | 0.99 / 0.95 | ₹92,025 | ₹72,863 |
| C — Ambiguous middle | 270 | 0.41 / 0.39 | 0.79 / 0.88 | ₹71,000 | ₹30,029 |
| D — Very difficult | 144 | 0.19 / 0.16 | 0.33 / 0.88 | ₹1,149 | −₹52,365 |
| E — Structurally unresolvable | 113 | 0.00 / 0.00 | 0.00 / 0.00 | −₹8,933 | −₹68,103 |

### 4. Sensitivity to assumed cost constants

Because real clerk labor cost, execution cost, RBI penalty horizon, and human resolution rate vary by institution, each constant was swept individually across a wide range:

| Parameter | Swept range | Calibrated agent net ₹ | Escalate-all net ₹ |
|---|---|---|---|
| Clerk review cost | ₹150 → ₹1,500 | ₹560,978 → ₹344,061 | ₹525,219 → **−₹554,754** |
| Auto-execution cost | ₹5 → ₹150 | ₹403,272 → ₹357,845 | ₹133,283 → ₹17,210 |
| RBI overdue days | 2d → 14d | ₹316,125 → ₹604,749 | ₹9,826 → ₹356,155 |
| Human resolve rate | 0.35 → 0.90 | ₹268,528 → ₹435,822 | **−₹251,497** → ₹189,396 |

### 5. 5-check verifier fault detection curve

Measures how well the verifier catches corrupted field values injected into otherwise valid claims, comparing a 4-check structural baseline against the shipped 5-check verifier.

| Injected fault rate | 4 checks detected | 5 checks detected | Blocked rate (5 checks) | Blocked after 1 redraft | Completeness |
|---:|---:|---:|---:|---:|---:|
| 0.00 | 0.000 | 0.000 | 0.618 | 0.618 | 0.686 |
| 0.05 | 0.021 | 0.048 | 0.680 | 0.624 | 0.649 |
| 0.10 | 0.038 | 0.094 | 0.730 | 0.647 | 0.615 |
| 0.20 | 0.081 | 0.191 | 0.804 | 0.716 | 0.545 |
| 0.40 | 0.159 | 0.374 | 0.922 | 0.860 | 0.408 |

### 6. Live runtime telemetry (collected on the `Export` tab)

In addition to the offline holdout tables above, `ledgerconnect/live_telemetry.py` (`GET /api/metrics/live`) starts at zero and tracks genuine runtime metrics during every live session: AWS Lambda HTTP `2xx` availability and latency (`avg / p95 / min / max ms`), Camera Agent field yield and ground-truth **Accuracy / Precision / Recall / F1**, Voice Agent acoustic similarity and intent routing accuracy, and Razorpay `Check One` + `UTR Lookup` latency.

Visual charts: [`docs/assets/metrics_reconciliation.png`](docs/assets/metrics_reconciliation.png) and [`docs/assets/metrics_verifier_security.png`](docs/assets/metrics_verifier_security.png).

---

## Model Quality

Trained on 3,000 cases (`data/train.jsonl`) and measured on both an internal 25% validation split (`750` rows) and the held-out test set (`800` rows):

```text
                             internal val (750)    holdout (800)
base positive rate                       0.4973           0.4400
reference Brier  b(1 - b)                0.2500           0.2464
ROC-AUC                                  0.8428           0.8195
Brier score                              0.1615           0.1714
Brier skill score                        0.3541           0.3045
ECE (calibration error)                  0.0488           0.0473
mean predicted P(safe)                       --           0.4690  (obs 0.4400)
JSON vs sklearn max diff                   5e-7               --
```

**Honest comparison against the hand-written heuristic:** On net rupees over the 800 held-out cases, the calibrated model beats the heuristic by **₹11,568** (`₹399,065` vs. `₹387,497`), but a 2,000-draw paired bootstrap yields **`[−₹16,636, +₹42,510]`** with `450 / 2,000` draws ≤ 0. So the model is **not** claimed to beat the heuristic on net rupees alone. Its real, statistically clear advantage is **calibration** (`ECE 0.0473` vs. `0.1063`, `Brier 0.1714` vs. `0.1884`), which matters because expected-value math multiplies `P(safe)` directly by rupees.

---

## Data and Its Limits

- **What is real:** AWS Lambda (`us-east-1`), Amazon S3 (`payment-helper-audit`), Amazon SNS (`payment-helper-alerts`), CloudWatch Logs, Razorpay Test Mode API (`GET /v1/payments`), live `gemini-flash-lite-latest` Vision OCR (`5.75s` stitched 2-shot scan, 0 bytes retained), `RBI/2019-20/67` T+5 rules, and official nodal emails for 8 Indian banks.
- **What is generated:** The 3,000 training cases and 800 held-out cases are simulated because real merchant/college payment-outcome labels are private. Latent tier labels are stripped before model inference.
- **What is not real yet:**
  - Direct automated bank-feed reads are not wired (bank confirmation currently uses gateway APIs, CSV uploads, and SNS escalation emails).
  - Active Lambda SQLite state lives in ephemeral `/tmp` storage; immutable snapshots are archived to S3 and optional DynamoDB persistence is supported via `RECON_DDB_TABLE`.
  - Voice anti-spoofing is a lightweight browser acoustic heuristic (blocks silence and flat TTS replays), not a neural deepfake detector trained against studio voice cloning.
  - The deployment runs in a single AWS region (`us-east-1`) to remain on the free tier.
  - The Chrome Extension is a safe UI overlay beside an ERP; it does not directly read or modify proprietary ERP databases.

---

## What Would Change in Production

1. **Real settlement outcome labels** replace the synthetic generator so precision, recall, and rupee gains measure actual bank outcomes. The 5-check verifier and SHA-256 hash chain stay unchanged because they verify internal document consistency.
2. **Managed primary database** (PostgreSQL / RDS or DynamoDB) replaces ephemeral Lambda `/tmp` SQLite for multi-user, multi-region persistence.
3. **Licensed bank feed integration** via an RBI Account Aggregator or direct corporate bank API so the **Review** tab detects bank arrival automatically.
4. **Field canonicalization in check 4** to normalize casing, hyphens, and whitespace in real receipts (`awb-1234` vs `AWB 1234`).
5. **Neural voice anti-spoofing** (e.g., RawNet2 / AASIST) replacing the browser acoustic heuristic.
6. **Multi-region warm standby** (`us-east-1` + `ap-south-1`) with automated failover and S3 cross-region replication.

---

## Deferred Features & Roadmap

- **Multi-user RBAC & SSO:** Currently scoped to one authorized officer voiceprint and accountability password per deployment; full multi-role clerk/auditor accounts are deferred until a managed primary database is attached.
- **Monotone constraints on the GBDT:** Constraining `completeness` and `n_present` monotonically upward would eliminate rare non-monotone probability quirks on single added proofs; deferred to avoid retuning on the current holdout.
- **Automated webhook listener for live merchant accounts:** Currently uses polling (`GET /v1/payments`) for Razorpay Test Mode compatibility without requiring public webhook secret management in a single-tenant demo.

---

## How to Use the Live Demo

Open **https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws/**:

1. **Home:** Scroll through the animated pipeline overview or click **`Start Quick Tour →`** to launch the rectangular spotlight guide starting directly on **`Check`**.
2. **Profile (Top-Right Square Button):**
   - Enter college details and click **`Save Profile`**.
   - Under **Enter Details**, add a payment manually, upload a CSV, or click **`Clear Default Data`**.
   - Under **Voice Lock & Accountability Profile**, fill Name, Staff ID, Phone, Official Email, and Password, then click **`Record & Enroll Voice (5s)`** and say your Name, College Name, Role, and ID aloud.
   - Click **`Connect ERP`** to download the Manifest V3 Chrome Extension (`.zip`) and choose Left Icon, Right Icon, Top Bar, or Bottom Bar.
3. **Camera & Voice Icons (Right Side Below Profile):**
   - Click the **green Camera icon** → hold an ID card for 5s (auto-snaps) → hold a payment screenshot for 5s (auto-snaps) → it closes itself, routes to **Profile**, purges both screenshots, and types the fields live.
   - Click the **blue Mic icon** → speak a command like `"open check"`, `"open review"`, `"open bank"`, or `"open export"`.
4. **Check:** Review live Razorpay Test Mode payments with exact **Date** and **Time** columns. Click **`Check One`** on a row or **`Run Daily Check`** to process the queue and write an audit bundle to AWS S3.
5. **Review:** Check which payments **Reached Bank Account** vs. **Not Reached Bank Account**. Click **`Forward →`** on any unreceived payment to send it straight to **Bank**.
6. **Lookup:** Paste any Payment ID or 12-digit UPI UTR and click **`Check`** to verify its ledger status.
7. **Bank:** Forwarded payments auto-type themselves into the form. Select a bank from the dropdown and click **`Send Email to Bank`** to dispatch via **AWS SNS**.
8. **Export:** Customize your A4 college header/footer, download Excel (`.csv`), Word (`.doc`), MySQL (`.sql`), or Power BI (`.json`) exports, and inspect live session metrics under **Live Runtime Telemetry & Accuracy Metrics**.

---

## Conclusion

Payment Helper shows that solving stuck-payment chaos does not require putting an LLM in charge of money decisions or handing over sensitive ERP credentials. Combining live payment-rail sync, a calibrated probability scorer, a strict 5-check deterministic verifier, expected-value triage math, an immutable SHA-256 ledger, and lightweight edge agents (hands-free Camera OCR, one-way Voice IAM, and a Chrome MV3 overlay) turns hours of manual fee-counter panic into a fast, auditable, serverless workflow running on AWS free-tier infrastructure.
