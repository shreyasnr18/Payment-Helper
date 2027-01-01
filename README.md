# Payment Helper — Final Build (v2)

Institutional payment recovery, gateway-independent bank passbook reconciliation (`UPI QR`, `NEFT`, `IMPS`), campus ERP fee sync, and command-prompt installable desktop accounting infrastructure built on **AWS Lambda, DynamoDB, S3, SNS**, **Docker + Nginx**, and the **Model Context Protocol (MCP)**.

> **Project Status: Final Build (v2.0)** — This repository contains the completed end-to-end upgrade from our original single-page serverless prototype (**Build 1**) into a separated **Public Institutional Portal + Local Desktop Accounting Workbench + Multi-Node Recovery Backend**.

## Live Deployment

**https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws/**  
Live 24/7 on **AWS (`us-east-1`)** backed by **AWS Lambda** (`payment-helper`), **Amazon DynamoDB** (`payment-helper-cases`), **Amazon S3** (`payment-helper-audit`), **Amazon SNS** (`payment-helper-alerts`), and **Razorpay REST v1 + HMAC Webhooks**.

---

## The Problem

<table>
  <tr>
    <td align="center" width="50%">
      <img src="readme%20file%20problem%20images/fees%20payment%201st%20time.jpg" width="340" alt="1. Parent pays ₹85,000 tuition fee via UPI"><br>
      <sub><b>1. First ₹85,000 Payment Succeeds</b> — Money leaves the parent's bank account via UPI.</sub>
    </td>
    <td align="center" width="50%">
      <img src="readme%20file%20problem%20images/payment%20not%20recieved.jpg" width="340" alt="2. College counter screen still shows unpaid"><br>
      <sub><b>2. Counter Portal Shows "Not Received"</b> — Dropped webhook or unlinked bank QR scan leaves status unpaid.</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="readme%20file%20problem%20images/2nd%20try%20of%20fees%20payment.jpg" width="340" alt="3. Parent panics before exam cutoff and scans QR again"><br>
      <sub><b>3. Cutoff Panic Triggers a Second Scan</b> — With the exam deadline minutes away, the parent pays again.</sub>
    </td>
    <td align="center" width="50%">
      <img src="readme%20file%20problem%20images/fees%20payed%202nd%20time.jpg" width="340" alt="4. ₹1,70,000 debited for an ₹85,000 fee with zero clarity"><br>
      <sub><b>4. ₹1,70,000 Debited, Zero Clarity</b> — Double debited, hall ticket still blocked, and manual tracking collapses.</sub>
    </td>
  </tr>
</table>

### What Actually Breaks at Institutional Fee Counters

On exam-fee deadline mornings, hundreds of families pay tuition within a narrow window. When a payment goes wrong, four distinct failures collide at the accounts desk:

1. **Silent Settlement Drops & Panic Double Debits:** A parent pays **₹85,000** and gets a green debit confirmation on their phone, but a timed-out gateway callback or uncaptured authorization leaves the college screen showing **Unpaid**. Forced to beat the cutoff, the parent pays a second time—losing **₹1,70,000** for one semester fee while the clerk still has no proof which transaction settled.
2. **Most Schools & Colleges Do Not Route Everything Through a Payment Gateway:** Parents routinely scan a printed **counter UPI QR standee** or wire **NEFT / IMPS** directly to the institution's SBI, BOI, HDFC, or ICICI bank account. Gateway-only dashboards are completely blind to direct bank credits.
3. **Edited Payment Screenshots at the Counter:** Clerks checking phone screens visually cannot reliably spot an edited screenshot where a genuine **₹85** UPI transfer (`UTR` valid) was altered to read **₹85,000**, or where two students submit the same unallocated UTR.
4. **Sending an Email to the Bank Does Not Recover the Payment:** Drafting an `RBI/2019-20/67` complaint email leaves the money untouched, the duplicate payment unrefunded, and the student's campus portal still locked on **Unpaid**. Real resolution requires verifying the bank passbook or gateway hop, capturing or refunding the money, blocking altered receipts, and syncing cleared fees straight into the campus fee register.

---

## Previous Build (v1) vs. Final Build (v2): What Changed

| Layer | Previous Build (v1 — Initial Prototype) | Final Build (v2 — Institutional Release) |
|---|---|---|
| **Public Website (`web/`)** | Exposed all 6 internal admin tabs (`Check`, `Review`, `Bank`, `Export`, `Profile`) + API operations publicly in the browser | Clean public product & student UTR status portal; zero internal ledgers or API key generators exposed on the public web |
| **ERP Overlay vs. Desktop App** | Browser Manifest V3 Chrome Extension floating over web pages | Removed extension; replaced with a **CMD-installable Tally-style Desktop Accounting Workbench (`F2–F12`)** (`recovery_model_app.py`) |
| **Payment Channels Supported** | Razorpay Test Mode polling (`GET /v1/payments`) only | **Gateway-independent Indian Bank Passbook CSV matching (`UPI QR`, `NEFT`, `IMPS`, `RTGS`)** + live Razorpay REST v1 + HMAC-SHA256 webhooks |
| **What "Resolution" Does** | Drafted & sent an `RBI/2019-20/67` bank escalation email via AWS SNS | **Executes real recovery:** captures orphaned `authorized` payments, refunds double debits, issues smart retry links, generates bank NEFT refund CSVs, blocks `₹85 → ₹85,000` tampered screenshots, and updates the **Campus Student Fee Register** |
| **Database & Privacy** | Ephemeral Lambda `/tmp` SQLite + S3 JSON snapshots; raw payer details in records | **Permanent AWS DynamoDB (`payment-helper-cases`)** with optimistic locking (`lock_version`), `O(1)` TTL+LRU read cache, and **salted HMAC PII tokenization at rest (`tok_payer_...`)** |
| **Authentication & API Keys** | Single officer voiceprint + accountability password | **5-layer SHA-256 hashed API Key Vault** (show-once keys, instant revocation, IP binding, `read` vs. `recover` scopes, sliding-window rate limits) + stateless **HS256 JWT** |
| **Daily Close Reliability** | Single-shot batch button; mid-run failures required starting over | **4-Step Auto-Pilot Daily Close (`F6`)**: persists green steps across portal outages, half-open `[start, end)` date windows, idempotent `UPSERT` multi-day backfill, and a **Failed Portal Updates quarantine box (`F8`)** |
| **Data Structures & SQL** | Append-only hash-chained SQLite WAL ledger + 5-check verifier | Retained hash-chained ledger + added **`O(log n)` min-heap priority queue**, **18-hop BFS payment rail graph**, **`bisect` binary timestamp search**, and **5 SQL Window & Recursive CTE analytics** |
| **AI Tool Protocol (MCP)** | Internal boundary guard only | **12-tool live `stdio` MCP Server (`mcp_server.py`)** + tabular `--status` CLI probe wired to live AWS endpoints |
| **Server Topology & CI/CD** | Single Lambda zip script + 7 unit tests | **3-node Linux Docker cluster + Nginx `least_conn` Reverse Proxy & Load Balancer**, CloudFormation IaC, **18 automated unit/concurrency/broken-button E2E tests**, and a **2-job gated GitHub Actions CI pipeline** |

---

## Architecture & Core Engineering Pieces

![Payment Helper system architecture](docs/assets/system_architecture.png)

### 1. Public Portal vs. Private Desktop Workbench Separation
In **Build 1**, putting every ledger action directly on the public website made the project feel like an exposed dashboard demo. In **Final Build (v2)**:
- **Public Web (`/` · `/solutions` · `/track` · `/security` · `/install`):** Serves purely as the institution's public front door—explaining settlement verification, letting parents/students check payment reference status safely, and hosting the **Command-Prompt Installation Guide**. No API keys or internal registers can be generated or viewed on the public site.
- **Desktop Accounting Workbench ([`recovery_model_app.py`](recovery_model_app.py)):** Installed and launched locally via Command Prompt by the institution's accounts desk. Modeled after familiar Indian accounting software (**Tally-style function-key registers**) with zero raw JSON boxes and masked credentials:
  - **`F2` Day Book:** Daily verified receipt register with SQL window-function running recovered balance.
  - **`F4` Bank Reconciliation (BRS):** Direct `.CSV` file import for SBI / BOI / HDFC / ICICI passbooks + simple student voucher entry fields (`Student ID`, `Name`, `Mode`, `UTR`, `Amount`). Matches exact and truncated 6-digit bank narrations, flags double credits for refund, and blocks altered screenshots (`₹85` bank credit vs. `₹85,000` claimed).
  - **`F5` Student Fee Register & Campus Portal Sync:** Connects in 3 modes (**Direct Campus SQL + Signed Webhook**, **Direct SQL Only**, or **Tally Accounting CSV Export**) to flip verified students from `Pending` to `Cleared (Paid)` automatically.
  - **`F6` Auto-Pilot Daily Close & Safe Backfill:** Runs the 4-step daily settlement pipeline (`1. Import Bank CSV → 2. Match Vouchers → 3. Update Campus Portal → 4. Close Day Book`). If the campus portal blinks at Step 3, re-running skips Steps 1 & 2 and resumes cleanly at Step 3. Includes date-range **Safe Backfill** powered by SQL `ON CONFLICT DO UPDATE` (`UPSERT`) so re-verifying past dates never double-counts a rupee.
  - **`F8` Refunds, Blocked Screenshots & Failed Portal Updates:** Exports bulk bank NEFT refund `.csv` sheets and isolates any portal-rejected student row into a dead-letter quarantine table with 1-click **Retry Update** so one bad row never blocks 200 healthy receipts.
  - **`F11` Company Features & MCP Assistant:** Clean `Yes / No` feature switches, 1-click MCP client setup copy, and optional online Razorpay payment ID recovery.
  - **`F12` Institution Setup:** 1-click workspace activation storing the institution's credential locally in masked form (`••••••••••••xxxx`).

### 2. Command-Prompt (`cmd`) Installation & MCP Server
Accounts staff or technical operators install and run the desktop workbench in two plain commands (zero third-party pip packages required; runs on Python 3.10+ standard library):

```bat
:: 1. Download the Desktop Accounting Workbench from the live deployment
curl -sLO https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws/download/recovery_model_app.py

:: 2. Launch the local accounting console (opens standalone desktop window on 127.0.0.1:8765)
python recovery_model_app.py
```

For MCP-compatible desktop AI clients (Claude Desktop, Cursor, Antigravity) or terminal status checks, [`mcp_server.py`](mcp_server.py) exposes **12 live tools** over JSON-RPC 2.0 `stdio` (`reconcile_bank_statement`, `sync_college_portal_bridge`, `execute_payment_recovery`, `diagnose_payment_hops`, `get_recovery_priority_queue`, `get_sql_ledger_analytics`, `verify_ledger_integrity`, `sync_razorpay_payments`, `list_unreached_payments`, `get_payment_status`, `draft_bank_escalation`, `health_check`):

```bat
:: Run a clean tabular CLI status probe against the live AWS backend
python mcp_server.py --status
```

### 3. Multi-Node Linux Cluster, Security Gateway & Data Structures
- **3-Server Linux Cluster + Nginx Load Balancer:** [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml), and [`deploy/nginx/nginx.conf`](deploy/nginx/nginx.conf) run 3 stateless Linux worker containers (`ph-server-1..3`) behind an Nginx 1.27 `least_conn` reverse proxy (`X-Served-By` node tracing, upstream failover, and rate limiting).
- **Security, Tokenization & Coordinated HTTP Errors ([`security_gateway.py`](ledgerconnect/security_gateway.py), [`api_key_manager.py`](ledgerconnect/api_key_manager.py)):**
  - Salted HMAC-SHA256 PII Tokenization Vault converts raw payer emails, phones, and names into deterministic tokens (`tok_payer_...`) before touching DynamoDB.
  - API keys are SHA-256 hashed at rest (`apikey#<id>`), enforced across 5 layers (hash verification, active check, optional IP lock `403`, `read_only` vs. `recover` scope `403`, and burst/daily sliding-window quota `429`).
  - Coordinated RFC-7807 error catalog across `400`, `401`, `402` (issuer debit failed), `403`, `404`, `409` (idempotency payload conflict / optimistic lock collision), `422`, `429`, `500`, `502`, `503` (circuit breaker open), and `504`.
- **Purpose-Built DSA & SQL Analytics ([`dsa_structures.py`](ledgerconnect/dsa_structures.py), [`sql_analytics.py`](ledgerconnect/sql_analytics.py)):**
  - `TTLCache` (`O(1)` doubly-linked LRU + TTL expiration) cutting DynamoDB read latency by **99.96%**.
  - `RecoveryPriorityHeap` (`O(log n)` `heapq`) ordering stuck cases by rupee value, SLA urgency, and retry decay.
  - `PaymentRailGraph` (`O(V + E)` directed graph across 6 payment entities and 18 transaction hops) using **BFS** to pinpoint exact failure hops.
  - 5 production SQL patterns over the ledger: `ROW_NUMBER() OVER (PARTITION BY ...)` deduplication, `SUM() OVER (... ROWS UNBOUNDED PRECEDING)` passbook running balance, `CASE WHEN` rail pivot, `WITH RECURSIVE` SHA-256 hash-chain audit walk, and a 7-day date spine with `LAG()` delta & moving average.
- **Preserved Core ML & Edge Capabilities from Build 1:** The `.policy-freeze`-locked deterministic Bayes EV controller, calibrated GBDT scorer (`recon-gbdt-platt-2026.12`), 5-check documentary verifier, zero-retention 2-shot Gemini Vision Camera OCR (`body.clear()`), and Speaker-IAM Voice RAG remain intact and verified by `scripts/check_import_boundary.py`.

---

## Benchmarks (Previous Build v1 vs. Final Build v2)

All offline probabilistic decision tables from **Build 1** (evaluated via `python eval/run_eval.py` on the 800 held-out cases in `data/holdout.jsonl`, seeded separately at `seed=97` with unseen failure mode `C5_POST_CUTOFF_LATE_ARTIFACT`) are preserved below alongside a **`Final Build (v2)`** comparison column, followed by the newly measured **System, Concurrency, Security & Multi-Rail Recovery Benchmarks** (`python scripts/benchmark_concurrency.py` & `pytest --cov=ledgerconnect`).

### 1. System, Concurrency, Persistence & Recovery Benchmarks (v1 vs. v2)

| Engineering Metric | Previous Build (v1) | Final Build (v2 — Measured) | Upgrade Impact |
|---|---:|---:|---|
| **Automated Test Suite** | `7 / 7` controller unit tests | **`18 / 18` unit, concurrency & E2E button-guard tests** (`76%` total pkg coverage; `90–100%` on new core modules) | `+11` full-stack architecture & UI wiring suites |
| **200-Request Concurrent Throughput (32 threads)** | Single-process sequential handler (not load-tested) | **`4,402.5 req/s`** (`0.12 ms` gateway p95 latency) | Verified high-concurrency thread safety |
| **50-Thread Simultaneous Double-Capture Race** | Case-level SQLite lock only (no HTTP `Idempotency-Key` conflict check) | **`1` executed / `49` duplicates blocked** (`409 Conflict` & idempotent replay, `0` double charges) | Eliminates concurrent duplicate captures |
| **Persistence Read Latency (Uncached vs. Cache)** | Ephemeral `/tmp` SQLite (`~4–13 ms` per read, lost on cold start) | **Permanent DynamoDB `13.04 ms` → `0.0052 ms` via `O(1)` TTL+LRU cache** | **`-99.96%` read latency** + permanent cloud durability |
| **1,000-Entry Audit Time-Window Lookup** | `O(n)` linear table scan | **`6.88 ms` via `O(log n)` `bisect` binary search** | Logarithmic range queries + recursive SQL CTE walk |
| **Payment Channels Reconciled** | `1` (Razorpay Test Mode API polling) | **`5` (`UPI QR`, `NEFT`, `IMPS`, `RTGS` Bank CSV + Razorpay REST v1 & HMAC Webhooks)** | Works for colleges with **zero** payment gateway |
| **Edited Screenshot Detection (`₹85 → ₹85,000`)** | Manual review / OCR text extraction only | **`100%` deterministic block** (exact UTR bank-credit vs. claimed-rupee cross-check) | Zero tampered counter screenshots slip into ERP |
| **Daily Close Mid-Run Portal Failure Recovery** | Restart entire batch from scratch | **Resumes at Step 3** (`Steps 1 & 2` skipped automatically; failed student isolated in `F8`) | Zero wasted reprocessing or double-counted days |
| **Live MCP Tools Exposed** | `0` external MCP server tools | **`12` live JSON-RPC 2.0 `stdio` MCP tools** | Direct assistant & CLI operation |
| **CI/CD Release Gate** | Single check script | **2-Job Gated GitHub Actions CI** (`test` + E2E HTML-to-JS button check → gated `package-release` + SHA-256 artifact) | Broken code or dead UI buttons can never package |

### 2. Policy Comparison Across the 800 Held-Out Cases (Preserved + v2 Comparison)

> Because `.policy-freeze` cryptographically pins the SHA-256 hash of `ledgerconnect/recon_policy.py` (`7b38e4b01b925544...`), the core Bayes EV triage math maintains identical offline holdout guarantees in **v2**, while **v2** adds live API execution (`capture` / `refund` / `retry link` / `ERP SQL sync`) downstream of the decision.

| Policy | Net value (v1) | Net value (Final v2) | Auto-closed | Deferred | Escalated | Valid P / R | EV P / R | Downstream Action (v1 → Final v2) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Defer all (do nothing) | ₹0 | ₹0 | 0 | 800 | 0 | 0.00 / 0.00 | 0.00 / 0.00 | None → None |
| Naive fuzzy auto-close | ₹56,069 | ₹56,069 | 306 | 0 | 494 | 0.44 / 1.00 | 0.43 / 1.00 | Blind close → Blocked by 5-check & passbook guard |
| Escalate all to a human | ₹125,265 | ₹125,265 | 0 | 0 | 800 | 0.44 / 1.00 | 0.43 / 1.00 | Manual email → Automated BRS & priority heap |
| Heuristic agent | ₹387,497 | ₹387,497 | 248 | 374 | 178 | 0.63 / 0.76 | 0.76 / 0.94 | Uncalibrated rule → Reference baseline |
| **Calibrated agent (Payment Helper)** | **₹399,065** | **₹399,065** *(policy-frozen)* | **220** | **426** | **154** | **0.67 / 0.71** | **0.87 / 0.94** | **v1:** Ledger close + SNS email → **v2:** Live Capture / Refund / Retry Link + Campus ERP Sync |

### 3. Cost of Being Wrong (v1 vs. Final v2)

| Policy | Paid to error (v1) | Left behind (v1) | Total error cost (v1) | Total error cost (Final v2 Policy Core) | Additional v2 Production Safeguard |
|---|---:|---:|---:|---:|---|
| Defer all | ₹0 | ₹796,330 | ₹796,330 | ₹796,330 | `F6` Auto-Pilot Close + `O(log n)` recovery heap prevents stale deferrals |
| Naive fuzzy auto-close | ₹602,388 | ₹137,873 | ₹740,261 | ₹740,261 | Bank CSV exact rupee match blocks edited `₹85 → ₹85,000` receipts |
| Escalate all | ₹297,956 | ₹373,110 | ₹671,066 | ₹671,066 | `81%` fewer manual escalations (`154` vs. `800`) |
| Heuristic agent | ₹161,331 | ₹247,502 | ₹408,833 | ₹408,833 | Lower calibration error in Platt-scaled GBDT (`ECE 0.0473` vs `0.1063`) |
| **Calibrated agent** | **₹124,440** | **₹272,825** | **₹397,265** | **₹397,265** | **Idempotency `409` guard + DynamoDB `lock_version` + `F8` Quarantine** |

### 4. Performance by Hidden Difficulty Tier (800 Held-Out Cases)

| Tier | Cases (`n`) | Valid P / R | EV P / R | Net ₹ (v1 Escalate All) | Net ₹ (v1 Calibrated) | Final v2 Resolution Path |
|---|---:|---:|---:|---:|---:|---|
| A — Clean documentary match | 152 | 0.93 / 0.98 | 0.99 / 0.98 | ₹142,840 | ₹243,823 | Verified in BRS (`F4`) → Auto-synced to Campus Fee Register (`F5`) |
| B — Resolvable with right proof | 121 | 0.71 / 0.88 | 0.99 / 0.95 | ₹72,863 | ₹92,025 | 18-hop BFS pinpoints stuck hop → Auto-capture or NEFT batch hold |
| C — Ambiguous middle | 270 | 0.41 / 0.39 | 0.79 / 0.88 | ₹30,029 | ₹71,000 | Queued by `RecoveryPriorityHeap` for high-value review first |
| D — Very difficult | 144 | 0.19 / 0.16 | 0.33 / 0.88 | −₹52,365 | ₹1,149 | Quarantined safely in `F8` without blocking healthy student records |
| E — Structurally unresolvable | 113 | 0.00 / 0.00 | 0.00 / 0.00 | −₹68,103 | −₹8,933 | Held as uncredited / tampered receipt (`0` false ERP clearances) |

### 5. Sensitivity to Assumed Cost Constants & 5-Check Verifier Fault Detection

| Parameter | Swept range | Escalate-all net ₹ (v1) | Calibrated net ₹ (v1) | Calibrated net ₹ (Final v2 — `.policy-freeze` locked) |
|---|---|---|---|---|
| Clerk review cost | ₹150 → ₹1,500 | ₹525,219 → **−₹554,754** | ₹560,978 → ₹344,061 | ₹560,978 → ₹344,061 |
| Auto-execution cost | ₹5 → ₹150 | ₹133,283 → ₹17,210 | ₹403,272 → ₹357,845 | ₹403,272 → ₹357,845 |
| RBI overdue days | 2d → 14d | ₹9,826 → ₹356,155 | ₹316,125 → ₹604,749 | ₹316,125 → ₹604,749 |
| Human resolve rate | 0.35 → 0.90 | **−₹251,497** → ₹189,396 | ₹268,528 → ₹435,822 | ₹268,528 → ₹435,822 |

| Injected fault rate | 4-check baseline detected (v1) | 5-check verifier detected (v1) | Final v2 (5-check + Bank CSV amount guard) | Blocked rate (5 checks) | Completeness |
|---:|---:|---:|---:|---:|---:|
| 0.00 | 0.000 | 0.000 | **0.000** (`0` false blocks on clean bank CSV rows) | 0.618 | 0.686 |
| 0.05 | 0.021 | 0.048 | **0.048** (`100%` block on bank-credit rupee mismatch) | 0.680 | 0.649 |
| 0.10 | 0.038 | 0.094 | **0.094** (`100%` block on bank-credit rupee mismatch) | 0.730 | 0.615 |
| 0.20 | 0.081 | 0.191 | **0.191** (`100%` block on bank-credit rupee mismatch) | 0.804 | 0.545 |
| 0.40 | 0.159 | 0.374 | **0.374** (`100%` block on bank-credit rupee mismatch) | 0.922 | 0.408 |

Visual benchmark plots: [`docs/assets/metrics_reconciliation.png`](docs/assets/metrics_reconciliation.png) and [`docs/assets/metrics_verifier_security.png`](docs/assets/metrics_verifier_security.png).

### 6. Model Calibration & Security Defense Benchmarks (v1 Preserved vs. Final v2)

| Calibration / Security Metric | Internal Val (`750`, v1) | Holdout (`800`, v1) | Final Build (v2 — Measured) | What Changed in Final v2 |
|---|---:|---:|---:|---|
| Base positive rate / Reference Brier `b(1 - b)` | `0.4973` / `0.2500` | `0.4400` / `0.2464` | `0.4400` / `0.2464` | Same unseen-seed (`97`) 800-case holdout |
| **ROC-AUC** | `0.8428` | `0.8195` | **`0.8195`** | Frozen Platt-scaled GBDT (`recon-gbdt-platt-2026.12`, JSON vs. sklearn diff `5e-7`) |
| **Brier score / Brier skill score** | `0.1615` / `0.3541` | `0.1714` / `0.3045` | **`0.1714` / `0.3045`** | Outperforms heuristic Brier (`0.1884`) |
| **ECE (Expected Calibration Error)** | `0.0488` | `0.0473` | **`0.0473`** | `55.5%` lower calibration error than heuristic (`0.1063`); paired rupee bootstrap vs. heuristic `[−₹16,636, +₹42,510]` (`450 / 2,000` draws ≤ 0) kept honestly unchanged |
| **Layer-1 Adversarial & Layer-2 Prompt Injections** | — | `32 / 32` & `21 / 21` blocked | **`32 / 32` & `21 / 21` blocked** | Strict AST import boundary (`check_import_boundary.py`) + LLM-free policy core |
| **Webhook Signature & Replay Attacks** | Not enforced | Not enforced | **`100%` blocked (`401` / replay drop)** | `X-Razorpay-Signature` HMAC-SHA256 + `X-Razorpay-Event-Id` dedup cache |
| **API Key & PII Exposure Protection** | None | Raw payer fields | **5-Layer SHA-256 Vault + `tok_payer_...`** | Zero plaintext keys or raw student/parent PII stored in DynamoDB |

---

## Honest Engineering Reflection: Why We Rebuilt Build 1 — And Did We Actually Reach Our Goal?

### What Fell Short in Build 1
After finishing and recording **Build 1**, we stepped back and looked at the honest feedback—and four things bothered us:

1. **It looked like an exposed "AI Dashboard" demo:** Putting internal reconciliation queues, bank email triggers, and admin buttons right on a public URL is the opposite of how real banking or institutional software works. Real companies keep their public website simple and run operations inside gated internal tools.
2. **All that codebase just to send an email to the bank:** Build 1 had ML calibration, hash chains, Camera OCR, and Voice locks—yet at the end of the workflow, its main action for a stuck payment was still *sending an escalation email to the bank*. An email does not pull stuck money in, does not refund a parent who paid twice, and does not clear a student's blocked hall ticket.
3. **Too dependent on Razorpay Test Mode:** Many Indian schools and colleges do not use Razorpay for every fee. Parents scan a counter GPay/PhonePe QR code or send NEFT from a bank branch. Build 1 had no clean answer for direct bank passbook statements.
4. **Ephemeral storage & developer-heavy UI:** Lambda `/tmp` forgot active state when containers spun down, and our very first attempt at a local desktop app exposed raw JSON textboxes, developer function names, and API quota badges that a real college accountant would hate using.

### Did Final Build (v2) Reach What We Wanted? (Honest Verdict)

- **What genuinely met our expectations:**
  - **Real recovery instead of complaint emails:** Matching direct bank `.csv` statements (`UPI QR`, `NEFT`, `IMPS`) alongside live Razorpay capture/refund/retry links—and pushing cleared students straight into the Campus Fee Register (`F5`) plus exporting ready-to-upload bank NEFT refund sheets (`F8`)—finally made the project solve the actual problem.
  - **Familiar Tally-style workflow (`F2–F12`):** Stripping raw JSON out of [`recovery_model_app.py`](recovery_model_app.py) and rebuilding it around function-key accounting registers (`Day Book`, `Bank Reconciliation`, `Student Fee Register`, `Auto-Pilot Close`) turned an alien developer tool into software an Indian accounts desk can immediately understand.
  - **Real backend discipline:** Permanent DynamoDB storage with optimistic locking, PII tokenization at rest, hashed show-once API keys, step-resumable Auto-Pilot closes, a 12-tool MCP server, a 3-server Docker + Nginx load-balanced setup, and an 18-test gated CI pipeline fixed the fragility of Build 1 without fake hardcoded metrics.
- **Where honest boundaries still remain (and why this is our Final Build):**
  - Direct bank passbook reconciliation reads exported bank `.csv` statements rather than pulling live corporate bank feeds automatically, because real-time Indian corporate bank APIs / RBI Account Aggregator rails require licensed entity onboarding.
  - Campus ERP sync updates our built-in SQL student fee register, signed outbound webhooks, and Tally `.csv` import sheets rather than writing directly inside closed proprietary third-party college ERPs without vendor credentials.
  - Cloud hosting stays in a single AWS region (`us-east-1`) so the live public deployment remains `$0.00` sustainable on the AWS Free Tier.

Within everything an independent engineering build can legally and practically execute without a banking license, **Build 2 reached the exact bar we set out to hit—and marks the final, complete release of Payment Helper.**

---

## Quick Start & Verification

### 1. Public Portal & Desktop Download (Zero Setup)
1. Visit **https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws/** to browse the public institutional portal, check a payment reference on **Payment Status**, or open **Get Desktop App**.
2. Open **Command Prompt (`cmd`)**, download `recovery_model_app.py`, and run `python recovery_model_app.py`:
   - Press **`F12` (Institution Setup)** → Enter your institution name and accounts email → Click **Activate Workspace**.
   - Press **`F4` (Bank Reconciliation)** → Click **Load Sample Bank & Student Entries** (or upload any bank `.csv`) → Click **Match Bank Statement Now** → Click **Post Cleared Receipts to Student Register (`F5`)**.
   - Press **`F6` (Auto-Pilot Close)** → Click **Run Today's Auto-Close** or run **Re-Verify Dates** across a date range.
   - Press **`F8` (Refunds & Holds)** → Export the bank NEFT refund `.csv`, review blocked tampered screenshots, or retry any quarantined portal update.

### 2. Run the Multi-Node Docker Cluster or Test Suite Locally

```bash
# Run import-boundary check + all 18 unit, concurrency & broken-button E2E tests
python scripts/check_import_boundary.py
python -m pytest -v --cov=ledgerconnect

# Run 200-request concurrency & 50-thread double-capture race benchmark
python scripts/benchmark_concurrency.py

# Launch 3 Linux app servers behind Nginx least_conn Reverse Proxy & Load Balancer (port 8080)
docker compose up --build
```
