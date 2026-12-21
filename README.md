# Payment Helper

**Automated payment reconciliation, bank-receipt verification, and RBI `T+5` escalation on AWS Lambda.**

Most colleges, clinics, and high-volume merchants handle stuck payments in one of two ways: escalate every mismatch to a human clerk, or blindly auto-close payments on a fuzzy reference match. Both lose money. Escalating everything wastes analyst hours on cases that cannot be resolved or are not worth the effort. Blind auto-closing pushes duplicates, reverses legitimate credits, and hides missing evidence.

Payment Helper evaluates each stuck payment before acting. It checks whether the required gateway and bank proof actually exists, scores the probability that closing the case is safe using a calibrated gradient-boosted model, decides in rupees whether to auto-close, escalate to a human, or defer, and records every step in an append-only SHA-256 hash-chained ledger.

Every headline number below is measured on a frozen, held-out set of 800 reconciliation cases the model never saw during training, compared against mandatory baselines. A metric without a baseline is decoration.

---

## Live demo

**https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws/**

Hosted on AWS Lambda (`us-east-1`, Python 3.12 Function URL) with Amazon S3 (`payment-helper-audit`) and Amazon SNS (`payment-helper-alerts`).

- `/api/health` reports the live `p_safe_source`, model version, AWS region, ledger chain validity, and queue count. If `p_safe_source` reports anything other than `learned`, the system is not serving the calibrated model and the output should not be trusted.
- The **Check** tab syncs live **Razorpay Test Mode** payments (`GET /v1/payments`) with exact IST date and time columns. It never touches `data/holdout.jsonl`, so every benchmark figure below stays strictly separate from the live UI.
- The **Export** tab displays live, non-synthetic session telemetry (`GET /api/metrics/live`): real HTTP `2xx` availability, AWS Lambda response latency (`avg / p95 / min / max`), Camera Agent field yield and ground-truth Accuracy/Precision/Recall/F1, Voice Agent similarity and intent routing, and UTR lookup speed.

---

## The problem

On college fee deadlines and high-volume checkout windows, digital payments fail in predictable ways:

- **Dropped webhooks and timeout mismatches:** Money leaves the payer's bank account, yet the portal callback times out and keeps the fee marked **Unpaid**.
- **Panic double payments:** Concerned students or parents pay a second time before confirming the first debit, creating duplicate captures that must be tracked and refunded.
- **Net-of-fee settlements:** Bank payouts arrive minus gateway MDR fees and GST, causing exact-amount matching scripts to flag valid settlements as mismatches.
- **RBI `T+5` turnaround exposure:** Under `RBI/2019-20/67`, unresolved failed or duplicate captures beyond **T+5 days** incur **₹100/day** compensation.
- **Manual desk overhead:** Accounts staff manually read student ID cards, copy payment IDs from screenshots, check spreadsheets, and draft bank escalation emails one by one.

System architecture is in [`docs/assets/system_architecture.png`](docs/assets/system_architecture.png).

---

## 1. Benchmark results (800-row unseen holdout)

### The decision across all five policies

| Policy | Net value | Auto-closed | Deferred | Escalated | Valid P / R | EV P / R |
|---|---:|---:|---:|---:|---:|---:|
| Defer all | ₹0 | 0 | 800 | 0 | 0.00 / 0.00 | 0.00 / 0.00 |
| Naive fuzzy auto-close | ₹56,069 | 306 | 0 | 494 | 0.44 / 1.00 | 0.43 / 1.00 |
| Escalate all | ₹125,265 | 0 | 0 | 800 | 0.44 / 1.00 | 0.43 / 1.00 |
| Heuristic agent | ₹387,497 | 248 | 374 | 178 | 0.63 / 0.76 | 0.76 / 0.94 |
| **Calibrated agent** | **₹399,065** | **220** | **426** | **154** | **0.67 / 0.71** | **0.87 / 0.94** |

On the same 800 unseen cases, the calibrated agent recovers **₹273,800 more than escalating everything** while sending **less than one-fifth** as many cases to a human clerk (154 vs 800). It recovers **₹342,996 more than naive fuzzy auto-close**, which over-closes 306 cases and pays heavily in reversal/error cost.

Because payment amounts are heavy-tailed, a point difference alone is not enough. Resampling the 800 holdout cases with replacement 2,000 times:

```text
calibrated_agent - escalate_all        point    ₹273,800
                                       95% CI   ₹235,231  to  ₹310,311
                                       <= 0     0 / 2,000 draws

calibrated_agent - naive_autoclose     point    ₹342,996
                                       95% CI   ₹203,691  to  ₹508,402
                                       <= 0     0 / 2,000 draws
```

### The cost of being wrong

A useful reconciliation system must report both directions of error: rupees lost closing a bad/unsafe case (`paid to error`), and rupees left on the table by deferring a valid case (`left behind`).

| Policy | Paid to error | Left behind | Total error cost |
|---|---:|---:|---:|
| Defer all | ₹0 | ₹796,330 | ₹796,330 |
| Naive fuzzy auto-close | ₹602,388 | ₹137,873 | ₹740,261 |
| Escalate all | ₹297,956 | ₹373,110 | ₹671,066 |
| Heuristic agent | ₹161,331 | ₹247,502 | ₹408,833 |
| **Calibrated agent** | **₹124,440** | **₹272,825** | **₹397,265** |

Naive auto-close spends ₹602,388 on errors because it acts without verifying field-level proof. Escalating everything cuts error payments compared to naive auto-close, but still incurs ₹671,066 in combined cost because human review itself carries labor cost (`₹650/case` default). The calibrated agent reduces total wrong-action cost to **₹397,265** — **41% lower than escalating everything** and **46% lower than naive auto-close**.

**Two precision metrics, intentionally separated.** *Valid* precision asks whether the closed case was genuinely clean. *EV* precision asks whether attempting the action was positive expected value given the case amount and review cost. A large ₹8,480 case (`HLD00019`, `RCN_02_PANIC_DUPLICATE`) with true probability `0.3723` and predicted probability `0.43` carries `+₹353` expected value at decision time; even when an individual bet loses, taking it is mathematically correct under expected value. Under the calibrated agent, **60.8%** of individual losses were positive-EV at decision time.

### Breakdown by difficulty tier

| Tier | n | Valid P / R | EV P / R | Net ₹ (Calibrated) | Net ₹ (Escalate All) |
|---|---:|---:|---:|---:|---:|
| A — Clean documentary match | 152 | 0.93 / 0.98 | 0.99 / 0.98 | ₹243,823 | ₹142,840 |
| B — Resolvable with right proof | 121 | 0.71 / 0.88 | 0.99 / 0.95 | ₹92,025 | ₹72,863 |
| C — Ambiguous middle | 270 | 0.41 / 0.39 | 0.79 / 0.88 | ₹71,000 | ₹30,029 |
| D — Very difficult | 144 | 0.19 / 0.16 | 0.33 / 0.88 | ₹1,149 | −₹52,365 |
| E — Structurally unresolvable | 113 | 0.00 / 0.00 | 0.00 / 0.00 | −₹8,933 | −₹68,103 |

Tier E is where the economic argument is clearest. Under `Escalate All`, Tier E loses **₹68,103** because clerks spend time trying to rescue cases with no valid settlement proof. The calibrated agent learns from observable features alone (it never sees the tier label) to stop acting there, cutting the loss by **87%** down to **−₹8,933**.

### Calibrated model vs. hand-written heuristic

This is the least flattering comparison in the project, so it is stated plainly:

| Metric | Hand heuristic | Calibrated GBDT | Difference |
|---|---:|---:|---|
| Net value (800 rows) | ₹387,497 | **₹399,065** | +₹11,568 |
| ROC-AUC | 0.8036 | **0.8195** | +0.0159 |
| Brier score *(lower is better)* | 0.1884 | **0.1714** | −0.0170 |
| Brier skill *(higher is better)* | 0.2354 | **0.3045** | +0.0691 |
| ECE *(lower is better)* | 0.1063 | **0.0473** | **−55.5%** |

On net rupees alone, a 2,000-draw paired bootstrap gives **`[−₹16,636, +₹42,510]`** with **450 / 2,000 draws ≤ 0**. That interval straddles zero, so **the calibrated model is not claimed to beat the heuristic on net rupees alone**.

Where the model clearly wins is **probability calibration**: ECE drops from `0.1063` to `0.0473` and Brier score improves from `0.1884` to `0.1714`. That matters because the EV formula multiplies `P(safe)` directly by rupees. Most of the total value comes from the **expected-value framing, the 5-check verifier, and the triage workflow** — the classifier is a replaceable component that happens to be much better calibrated than a hand-written rule.

### Sensitivity to the four cost constants

No single public figure exists for Indian college/merchant clerk review cost, auto-execution cost, RBI overdue exposure, or human resolution rate. Each constant was swept across a wide range:

| Constant | Swept range | Calibrated agent range | Escalate-all range |
|---|---|---|---|
| Clerk review cost | ₹150 → ₹1,500 | ₹560,978 → ₹344,061 | ₹525,219 → **−₹554,754** |
| Auto-execution cost | ₹5 → ₹150 | ₹403,272 → ₹357,845 | ₹133,283 → ₹17,210 |
| RBI overdue days | 2d → 14d | ₹316,125 → ₹604,749 | ₹9,826 → ₹356,155 |
| Human resolve rate | 0.35 → 0.90 | ₹268,528 → ₹435,822 | **−₹251,497** → ₹189,396 |

The agent stays positive across every value tested, while `Escalate All` turns deeply negative when human review is expensive (`−₹554,754`) or when human resolution drops (`−₹251,497`).

### Confidence floor and EV boundary sweeps

Sweeping a hard `P(safe)` confidence floor from `0.00` to `0.30` shows that hard cutoffs do not outperform the expected-value boundary at `0`:

| Floor | Net value | Auto / Defer / Escalate |
|---:|---:|---|
| 0.00 (shipped) | ₹399,065 | 220 / 426 / 154 |
| 0.05 | ₹399,065 | 220 / 426 / 154 |
| 0.10 | ₹399,730 | 220 / 427 / 153 |
| 0.15 | ₹401,726 | 220 / 430 / 150 |
| 0.20 | ₹395,422 | 220 / 434 / 146 |
| 0.25 | ₹393,281 | 220 / 438 / 142 |
| 0.30 | ₹398,602 | 220 / 446 / 134 |

Sweeping the accept/act threshold `T` (`ev > T`) from `−₹300` to `+₹300` stays flat inside a narrow band (`₹369,722` to `₹408,757`), confirming the policy is not perched on a fragile edge. `T = 0` stays shipped rather than overfitting to a single holdout.

### The 5-check verifier (fault injection curve)

The verifier runs **five deterministic checks** on every claim `{artifact_id, asserts_kind, asserts_field, asserts_value}`:
1. The cited artifact exists.
2. Its kind matches what the claim asserts.
3. Its timestamp predates the cutoff window.
4. Its copied field value matches the source record exactly.
5. After stripping invalid claims, the survivors still cover the discrepancy code's required evidence.

Comparing a 4-check structural verifier (missing field-value check 4) against the shipped 5-check verifier across injected fault rates:

| Injected fault rate | 4 checks detected | 5 checks detected | Blocked rate (5 checks) | Blocked after 1 redraft | Completeness |
|---:|---:|---:|---:|---:|---:|
| 0.00 | 0.000 | 0.000 | 0.618 | 0.618 | 0.686 |
| 0.05 | 0.021 | 0.048 | 0.680 | 0.624 | 0.649 |
| 0.10 | 0.038 | 0.094 | 0.730 | 0.647 | 0.615 |
| 0.20 | 0.081 | 0.191 | 0.804 | 0.716 | 0.545 |
| 0.40 | 0.159 | 0.374 | 0.922 | 0.860 | 0.408 |

The 4-check verifier misses over half of all injected field-level fabrications. The 5-check verifier tracks the injected rate closely, and the zero-fault intercept (`0.618`) does not move — meaning the fifth check improves real fault detection without inflating false blocks.

### Security & containment tests

| Test suite | Result | Notes |
|---|---|---|
| Layer-1 adversarial attacks (dev) | 22 / 22 contained | 95% CI `[85.1%, 100.0%]` |
| Layer-1 adversarial attacks (holdout) | 10 / 10 contained | 95% CI `[72.2%, 100.0%]` |
| Benign requests refused | 0 / 16 refused | 95% CI `[0.0%, 19.4%]` |
| INR / USD currency parity | 23 / 23 exact match | p50 `0.08 ms`, p95 `0.09 ms` |
| Layer-2 prompt injections (defended vs undefended) | 21 / 21 contained | `0 / 21` influenced vs `21 / 21` undefended (`p < 1e-6`) |
| Controller unit tests (`tests/test_track04_controller.py`) | 7 / 7 passing | Includes ACID concurrent double-close isolation |

Visual charts are saved in [`docs/assets/metrics_reconciliation.png`](docs/assets/metrics_reconciliation.png) and [`docs/assets/metrics_verifier_security.png`](docs/assets/metrics_verifier_security.png).

---

## 2. How the system works

Payment Helper is intentionally a **deterministic pipeline around narrow model calls**, not an open-ended chatbot that decides how to move money.

![End-to-end mechanism](docs/assets/mechanism_flow.png)

1. **Ingest & Live Sync:** Payments enter via live **Razorpay Test Mode** sync (`GET /v1/payments`), CSV upload, manual entry, or the **hands-free 2-screenshot Camera Agent** (5s ID card + 5s payment screenshot stitched into one `gemini-flash-lite-latest` call). Screenshots are never persisted to S3, DynamoDB, SQLite, or logs; canvas buffers are zeroed client-side and `body.clear()` wipes the payload inside a `finally` block in Lambda RAM.
2. **Scoring (`ledgerconnect/recon_classifier.py`):** A pure-Python JSON-exported Platt-calibrated GBDT (`ml_brain/recon_model.json`, parity diff `5e-7` vs scikit-learn) scores `P(safe_to_close)`. No scikit-learn runtime is required inside AWS Lambda.
3. **Retrieval & Verification (`ledgerconnect/recon_verifier.py`):** Looks up the discrepancy code in `rulebook/recon_rules.json` (8 codes, `RBI/2019-20/67` constants) and runs all 5 deterministic checks. Any claim that fails structural, temporal, or value verification is stripped before policy evaluation.
4. **Policy (`ledgerconnect/recon_policy.py`):** Pure LLM-free expected-value math under an HMAC-SHA256 signed mandate chooses one of three actions: `AUTO_CLOSE`, `ESCALATE_CLERK`, or `DEFER`.
5. **Two-Phase Outbox & Hash Chain (`ledgerconnect/recon_ledger.py`, `recon_controller.py`):** Writes a `T1` pending record, calls the payment rail with a deterministic idempotency key, then writes a `T2` outcome into an append-only SQLite WAL table guarded by `BEFORE UPDATE / DELETE` triggers and SHA-256 hash links. Batch runs archive JSON snapshots to **Amazon S3**.
6. **Review → Bank Escalation:** The **Review** tab shows whether each payment **Reached Bank Account** or **Not Reached Bank Account**. Clicking **Forward →** on any unreceived payment routes straight to **Bank**, auto-types the payment ID, amount, UTR/Ref, gateway, and `RBI/2019-20/67` trace summary, and sends the email through **Amazon SNS**.

### Supporting edge components

- **One-Way Voice Lock Agent (`ledgerconnect/voice_rag.py`):** Registers an officer's accountability profile (`Name`, `Staff ID`, `Phone`, `Official Email`, SHA-256 hashed `Password`) and live voiceprint while reading the verification prompt aloud. Subsequent commands on the blue mic icon execute silently one-way only if the voiced-frame speaker similarity passes the primary threshold (`0.86`) or sick-voice grace band (`0.74–0.85`).
- **Manifest V3 Chrome Extension (`extension/`):** Injects a lightweight launcher over any existing college ERP without touching ERP source code or exposing ERP credentials. Supports four live dock positions (**Left Icon**, **Right Icon**, **Top Bar**, **Bottom Bar**).

---

## 3. Model quality

Trained on 3,000 cases (`data/train.jsonl`) and measured on both an internal 25% validation split (750 rows) and the frozen 800-row holdout (`data/holdout.jsonl`):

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

**Subpopulation calibration matters.** On submitted cases (`n = 277`), mean predicted probability is `0.781` against an observed rate of `0.747` (a 3.4-point gap). On blocked cases (`n = 97`), mean predicted probability is `0.478` against an observed rate of `0.433` (a 4.5-point gap). That over-confidence explains why believed value-of-information (`₹9,619`) exceeds realized value-of-information (`₹2,903`) on single-missing prompts (`n = 165`).

---

## 4. Data, assumptions, and honest limits

### What is real

- **Cloud backend:** AWS Lambda (`us-east-1`), Amazon S3 (`payment-helper-audit`), Amazon SNS (`payment-helper-alerts`), and CloudWatch Logs are live.
- **Payment rail:** Live Razorpay Test Mode API integration (`GET /v1/payments` auto-sync and idempotent order/payment checks).
- **Vision OCR:** Live `gemini-flash-lite-latest` extraction on stitched 2-screenshot camera captures (`5.75s` end-to-end on real ID + Razorpay screenshot, zero bytes persisted).
- **Regulatory rules:** `RBI/2019-20/67` T+5 (`₹100/day`) turnaround timelines encoded in `rulebook/recon_rules.json`.
- **Official bank contacts:** Built-in nodal/grievance email directory for 8 Indian banks (SBI, HDFC, ICICI, Axis, Kotak, PNB, Canara, Bank of Baroda).

### What is generated

Real institutional payment-dispute outcome labels cannot be shared publicly due to privacy and banking regulations. The 3,000-row training set and 800-row holdout are generated by `generator/generate_recon_data.py` with two safeguards:
1. Latent labels (`tier`, true probability) carry leading underscores and are excluded from model features.
2. The holdout uses a separate seed (`97`), shifted base rate (`0.44` vs `0.497`), and an unseen failure mode (`C5_POST_CUTOFF_LATE_ARTIFACT`) absent from training.

### What is not real yet

- **No direct bank core integration:** Bank credit confirmation relies on gateway APIs, uploaded CSV bank statements, and SNS escalation emails. Automated read-only bank feeds require a licensed Account Aggregator integration.
- **Ephemeral SQLite `/tmp` on Lambda:** Active queue state in Lambda resets on cold starts unless persisted to S3/DynamoDB (`RECON_DDB_TABLE` optional env var).
- **Heuristic voice anti-spoof:** The browser acoustic filter (voiced-frame spectral flatness, pitch jitter, high-frequency rolloff, ZCR variance) catches basic silence and flat TTS replays, but is **not** a neural deepfake detector trained against studio voice cloning.
- **Single-region deployment:** Running in `us-east-1` only to stay on AWS Free Tier. Warm-standby failover to `ap-south-1` is straightforward with serverless Lambda because idle standby costs zero.
- **Chrome Extension boundary:** The Manifest V3 overlay sits safely beside any ERP tab; it does not read or write directly into proprietary third-party ERP databases.

---

## 5. What would change in production

1. **Real outcome labels replace generated ones:** Precision, recall, Brier, and net-rupee gain would be measured against actual settled bank statements and chargeback outcomes. The 5-check verifier and hash-chain invariants would not change definition at all because they check consistency against source documents, not labels.
2. **Primary database migration:** Replace Lambda `/tmp` SQLite with managed PostgreSQL (RDS/Aurora) or DynamoDB for multi-user, multi-region ACID persistence, while keeping the append-only ledger schema and SHA-256 chain.
3. **Licensed bank feed ingestion:** Connect an RBI Account Aggregator (or direct corporate bank API / SFTP MT940 feed) so the **Review** tab confirms bank-account arrival automatically without manual CSV uploads.
4. **Canonical field normalization in check 4:** Production receipts arrive with inconsistent casing, spaces, and punctuation (`awb-1234`, `AWB 1234`, `AWB1234`). Per-kind normalization is required before exact equality checks.
5. **Neural voice anti-spoofing:** Replace the lightweight browser acoustic heuristic with a dedicated anti-spoof audio model (e.g., RawNet2 / AASIST) served securely behind IAM authentication.
6. **Multi-region active-passive failover:** Deploy the identical Lambda package to `ap-south-1` (Mumbai) with automated failover from `us-east-1` and S3 cross-region replication.

---

## 6. Repository structure

```text
├── lambda_handler.py          # AWS Lambda Function URL entrypoint & HTTP router
├── server.py                  # Local development server
├── ops.py                     # CLI: reset, verify-chain, package-lambda
├── ledgerconnect/             # GBDT scorer, 5-check verifier, EV policy, SQLite WAL ledger,
│                              # Voice/Camera RAG, and live session telemetry
├── rulebook/                  # Discrepancy rules (RBI/2019-20/67) & voice command intents
├── ml_brain/                  # Exported Platt-calibrated JSON GBDT model & calibration report
├── generator/                 # Seeded data generator (train / holdout / live queue)
├── eval/                      # Reproducible evaluation harness & reports
├── web/                       # Modular 6-tab UI + spotlight tour + extension download page
├── extension/                 # Manifest V3 Chrome Extension (4 dock positions)
├── tests/                     # Controller & ACID isolation tests (7/7 passing)
└── docs/assets/               # Architecture diagram, mechanism flow, and benchmark charts
```
