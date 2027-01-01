# Payment Helper (Final Build)

**Payment Helper** helps schools and colleges verify stuck fee payments, recover failed or double-paid transactions, block edited payment screenshots, and mark cleared students as **Paid** without manual spreadsheet work.

**Live Website:** https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws/  
*(Hosted 24/7 on AWS — live public website + downloadable Desktop Accounting App)*

---

## 1. The Problem

<table>
  <tr>
    <td align="center" width="50%">
      <img src="readme%20file%20problem%20images/fees%20payment%201st%20time.jpg" width="320" alt="1. Parent pays ₹85,000 fee"><br>
      <sub><b>1. First payment goes through</b><br>Parent pays ₹85,000 on UPI and gets a green success screen.</sub>
    </td>
    <td align="center" width="50%">
      <img src="readme%20file%20problem%20images/payment%20not%20recieved.jpg" width="320" alt="2. College screen still says not received"><br>
      <sub><b>2. College computer says "Not Received"</b><br>Money left the bank, but the college portal still shows Unpaid.</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="readme%20file%20problem%20images/2nd%20try%20of%20fees%20payment.jpg" width="320" alt="3. Parent panics and pays a second time"><br>
      <sub><b>3. Deadline panic causes a second payment</b><br>With exam cutoff minutes away, the parent scans and pays again.</sub>
    </td>
    <td align="center" width="50%">
      <img src="readme%20file%20problem%20images/fees%20payed%202nd%20time.jpg" width="320" alt="4. ₹1,70,000 deducted for an ₹85,000 fee"><br>
      <sub><b>4. ₹1,70,000 deducted, zero clarity</b><br>Double charged, hall ticket still blocked, and long queues build up.</sub>
    </td>
  </tr>
</table>

### Why Fee Collection Breaks Down at Colleges

1. **Double Payments Out of Panic:** When an online payment message drops between the bank and the college portal, the money leaves the parent's account while the college screen still says **Unpaid**. Parents panic before exam deadlines and pay a second time—losing **₹1,70,000** for an **₹85,000** fee.
2. **Not Every College Uses an Online Payment Gateway:** Many parents pay by scanning a printed **counter UPI QR code** or sending a direct **NEFT / IMPS** bank transfer. Online gateway dashboards cannot see direct bank account transfers at all.
3. **Fake or Edited Payment Screenshots:** At busy counters, a clerk looking at a phone screen cannot easily spot when an **₹85** payment screenshot was edited to look like **₹85,000**, or when two students show the same transaction number (`UTR`).
4. **Emailing the Bank Does Not Fix the Fee Status:** Merely sending a complaint email to the bank does not pull in stuck money, refund a double payment, or unlock the student's fee status on the campus portal.

---

## 2. How Payment Helper Solves It

- **Matches Real Bank Statements & Online Payments:** Reads exported bank statements (`.csv` from SBI, BOI, HDFC, ICICI, etc.) for counter UPI QR, NEFT, and IMPS transfers, alongside online Razorpay payments.
- **Recovers Money & Queues Refunds:** Captures stuck authorized online payments, sends a fresh retry payment link if a bank debit failed, and prepares ready-to-upload bank refund files whenever a parent accidentally paid twice.
- **Blocks Edited Screenshots Automatically:** Cross-checks every student's claimed UTR and rupee amount against the actual bank statement credit—blocking `₹85 → ₹85,000` altered receipts right away.
- **Updates the Campus Fee Register:** Automatically flips verified students from **Pending** to **Cleared (Paid)** and keeps a permanent, tamper-proof record of every rupee.

---

## 3. Previous Build vs. Final Build — What Changed

| Area | Previous Build (v1) | Final Build (v2) |
|---|---|---|
| **Public Website** | Showed all internal admin tables and bank forms publicly on the website | Clean public website for product info, UTR status check, and app download only |
| **How Staff Work** | Browser Chrome Extension overlay | **Standalone Desktop Accounting App** (familiar Tally-style `F2–F12` screens) |
| **Supported Payments** | Razorpay test payments only | **Direct Bank Statements (`UPI QR`, `NEFT`, `IMPS`)** + live Razorpay recovery |
| **Main Action** | Sent a complaint email to the bank | **Recovers stuck payments, queues double-payment refunds, blocks fake receipts, and updates student fee status** |
| **Data Storage** | Temporary server memory (reset on restart) | **Permanent AWS DynamoDB database** with personal payer details masked |
| **Access Control** | Single password + voice lock | **Private workspace access keys** created inside the desktop app (never on the public site) |
| **Daily Closing** | Had to restart from step 1 if anything failed mid-way | **4-Step Auto-Pilot Close** that remembers completed steps and isolates single failed rows |
| **AI Assistant Link** | None | **12 live MCP tools** so desktop AI assistants can check UTRs and balances safely |
| **Server Setup & Tests** | Single server file, 7 tests | **3-server Linux Docker setup + Load Balancer**, 18 automated tests, and gated GitHub CI |

---

## 4. Design Changes & The Desktop Accounting App

### Why We Changed the Design
In **Build 1**, putting every admin button and student table on a public webpage made it look like a typical dashboard demo—and left internal tools exposed on the open web.

In this **Final Build**, we separated the system the way real financial software works:
1. **The Public Website** is simple, visual, and safe for the public—parents can check if a payment reference is verified, and institutions can read the setup guide.
2. **The Desktop Accounting App ([`recovery_model_app.py`](recovery_model_app.py))** runs locally on the accounts clerk's computer and connects securely to the AWS cloud backend.

### Familiar Tally-Style Screens (`F2` to `F12`)
Instead of confusing code or JSON boxes, the desktop app uses familiar accounting registers that clerks can switch with keyboard keys **`F2` – `F12`** or one click:

- **`F2` Day Book:** Shows today's cleared fee receipts and the running recovered rupee total.
- **`F4` Bank Reconciliation:** Upload your bank statement `.csv` file and add pending student receipts in plain form boxes to match payments in one click.
- **`F5` Student Fee Register:** Shows which students are **Cleared (Paid)** vs. **Pending**, and exports Tally-ready `.csv` files.
- **`F6` Auto-Pilot Daily Close:** Runs all 4 daily closing steps automatically. If the campus server goes down at Step 3, clicking run again skips Steps 1 & 2 and resumes right at Step 3. Also lets you re-check past dates safely without counting any receipt twice.
- **`F8` Refunds & Holds:** Lists double payments ready for refund, edited screenshots that were blocked, and any failed portal update with a 1-click **Retry** button.
- **`F11` Features & Assistant:** Simple `Yes / No` switches to turn payment channels or external AI assistant (`MCP`) access on or off.
- **`F12` Institution Setup:** 1-click workspace activation for your school or college (keeps your access key masked on screen).

---

## 5. Command-Prompt (`cmd`) Installation

No extra Python libraries are needed (works out of the box on Python 3.10+). Open **Command Prompt (`cmd`)** and run:

```bat
:: Step 1: Download the Desktop Accounting App
curl -sLO https://ehya23cown5bbzkrzwel5y5ut40jfxqg.lambda-url.us-east-1.on.aws/download/recovery_model_app.py

:: Step 2: Start the Desktop App
python recovery_model_app.py
```

*(Optional)* To check the live cloud backend and MCP assistant connection from the terminal in a clean table:

```bat
python mcp_server.py --status
```

---

## 6. How the Backend Works

![Payment Helper system architecture](docs/assets/system_architecture.png)

In plain terms, every request flows through four clean layers:
1. **Entry & Security Gate:** Checks the institution's workspace key, blocks abusive traffic bursts, and prevents the same payment capture or refund from running twice if a button is double-clicked.
2. **Verification & Recovery Engine:** Matches bank `.csv` rows and online gateway transactions, runs a 5-step proof check + calibrated risk score, and executes the right recovery step (mark paid, capture stuck funds, refund duplicate, or block altered receipt).
3. **Permanent Cloud Storage:** Saves masked payment records permanently in **Amazon DynamoDB**, audit snapshots in **Amazon S3**, and email alerts through **Amazon SNS**.
4. **Edge Helpers (From Build 1):** Keeps the zero-retention **2-Shot Camera Scanner** (reads student ID + payment screen without saving images) and **Voice Lock** intact.

---

## 7. Benchmarks (Previous Build vs. Final Build)

All test numbers from **Build 1** (tested on 800 separate unseen payment cases created by `generator/generate_recon_data.py` and scored by `eval/run_eval.py`) are kept below alongside the **Final Build** numbers (`scripts/benchmark_concurrency.py` and `pytest`).

### A. System Speed, Reliability & Recovery (Build 1 vs. Final Build)

| What Was Measured | Previous Build (v1) | Final Build (v2) | What Improved |
|---|---:|---:|---|
| **Automated Tests Passing** | `7 / 7` tests | **`18 / 18` tests** (`76%` total code coverage; `90–100%` on new core modules) | Added database, recovery, multi-day close, and broken-button UI checks |
| **Traffic Handled at Once (200 parallel requests)** | Not load-tested | **`4,402.5 requests/sec`** (`0.12 ms` p95 response time) | Fast under heavy exam-day counter load |
| **50 Simultaneous Clicks on the Same Capture** | Basic file lock only | **`1` processed, `49` duplicates blocked** (`0` double charges) | Prevents accidental double captures |
| **Database Read Speed** | `~4–13 ms` (lost when server restarted) | **`13.04 ms` → `0.0052 ms` with memory cache (`-99.96%`)** | Permanent cloud storage + instant repeat reads |
| **Searching 1,000 Past Ledger Entries** | Full table scan | **`6.88 ms`** (sorted time-window search) | Fast audit history lookup |
| **Supported Payment Methods** | `1` (Razorpay test polling) | **`5` (`UPI QR`, `NEFT`, `IMPS`, `RTGS` Bank CSV + Razorpay live API & webhooks)** | Works even if a college uses no payment gateway |
| **Edited Screenshot Catch Rate (`₹85 → ₹85,000`)** | Manual check | **`100%` blocked automatically** | Compares claimed amount against real bank credit |
| **If Campus Server Fails Mid-Close** | Restart whole batch | **Resumes from Step 3** (Steps 1 & 2 stay saved) | No repeated work or double-counted totals |

### B. Decision Quality Across 800 Test Cases (Build 1 Preserved vs. Final Build)

Compares 5 ways of handling the same 800 stuck fee cases (`Valid P / R` = accuracy on truly clean payments; `EV P / R` = accuracy on financially worthwhile actions):

| Strategy | Net Value (Build 1) | Net Value (Final Build) | Auto-Closed | Deferred | Sent to Human | Valid P / R | EV P / R | What Happens Next (Build 1 → Final Build) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Do nothing (Defer all) | ₹0 | ₹0 | 0 | 800 | 0 | 0.00 / 0.00 | 0.00 / 0.00 | Nothing → Nothing |
| Blindly close fuzzy matches | ₹56,069 | ₹56,069 | 306 | 0 | 494 | 0.44 / 1.00 | 0.43 / 1.00 | Unsafe close → Blocked by bank CSV check |
| Send every case to a clerk | ₹125,265 | ₹125,265 | 0 | 0 | 800 | 0.44 / 1.00 | 0.43 / 1.00 | Manual checking → Sorted by urgency |
| Hand-written rule (Heuristic) | ₹387,497 | ₹387,497 | 248 | 374 | 178 | 0.63 / 0.76 | 0.76 / 0.94 | Rule baseline → Unchanged baseline |
| **Payment Helper (Calibrated)** | **₹399,065** | **₹399,065** | **220** | **426** | **154** | **0.67 / 0.71** | **0.87 / 0.94** | **Build 1:** Email bank → **Final:** Recover payment + mark student Paid |

*(Note: The core decision formula is intentionally locked by `.policy-freeze` so its verified rupee accuracy never drifts, while Final Build upgrades everything that executes after the decision.)*

### C. Money Lost to Mistakes (Build 1 vs. Final Build)

Shows money lost by closing a bad claim (**Paid to error**) plus valid money delayed (**Left behind**):

| Strategy | Paid to Error | Left Behind | Total Error Cost (Build 1) | Total Error Cost (Final Build Core) | Extra Protection Added in Final Build |
|---|---:|---:|---:|---:|---|
| Do nothing | ₹0 | ₹796,330 | ₹796,330 | ₹796,330 | `F6` Auto-Pilot prevents forgotten daily batches |
| Blindly close fuzzy matches | ₹602,388 | ₹137,873 | ₹740,261 | ₹740,261 | Exact bank credit check blocks edited screenshots |
| Send every case to a clerk | ₹297,956 | ₹373,110 | ₹671,066 | ₹671,066 | Cuts manual human workload by **81%** (`154` vs. `800`) |
| Hand-written rule | ₹161,331 | ₹247,502 | ₹408,833 | ₹408,833 | Better probability accuracy (`ECE 0.0473` vs. `0.1063`) |
| **Payment Helper (Calibrated)** | **₹124,440** | **₹272,825** | **₹397,265** | **₹397,265** | **Duplicate-click block + `F8` failed-row quarantine** |

### D. Results by Case Difficulty (Easy to Impossible Cases)

| Difficulty Group | Cases | Valid P / R | EV P / R | Clerk-All Net ₹ (v1) | Payment Helper Net ₹ (v1) | How Final Build (v2) Handles It |
|---|---:|---:|---:|---:|---:|---|
| **A — Clear proof present** | 152 | 0.93 / 0.98 | 0.99 / 0.98 | ₹142,840 | ₹243,823 | Matched in `F4` and auto-marked **Paid** in `F5` |
| **B — Solvable with trace** | 121 | 0.71 / 0.88 | 0.99 / 0.95 | ₹72,863 | ₹92,025 | Pinpoints stuck payment step; captures or holds for NEFT batch |
| **C — Mixed / unclear** | 270 | 0.41 / 0.39 | 0.79 / 0.88 | ₹30,029 | ₹71,000 | Prioritizes highest rupee amounts first |
| **D — High-risk edge cases** | 144 | 0.19 / 0.16 | 0.33 / 0.88 | −₹52,365 | ₹1,149 | Isolated safely in `F8` so healthy student records still clear |
| **E — Missing / fake proof** | 113 | 0.00 / 0.00 | 0.00 / 0.00 | −₹68,103 | −₹8,933 | Held in `F8` (`0` uncredited receipts marked paid) |

### E. Changing Cost Assumptions & Catching Corrupted Receipts

| Cost Setting Tested | Range Tested | Send-All-to-Clerk Net ₹ (v1) | Payment Helper Net ₹ (Build 1) | Payment Helper Net ₹ (Final Build) |
|---|---|---|---|---|
| Clerk review cost per case | ₹150 → ₹1,500 | ₹525,219 → **−₹554,754** | ₹560,978 → ₹344,061 | ₹560,978 → ₹344,061 |
| Auto-processing cost | ₹5 → ₹150 | ₹133,283 → ₹17,210 | ₹403,272 → ₹357,845 | ₹403,272 → ₹357,845 |
| Days overdue | 2d → 14d | ₹9,826 → ₹356,155 | ₹316,125 → ₹604,749 | ₹316,125 → ₹604,749 |
| Human success rate | 35% → 90% | **−₹251,497** → ₹189,396 | ₹268,528 → ₹435,822 | ₹268,528 → ₹435,822 |

| Corrupted Fields Injected | Caught by 4 Checks (v1) | Caught by 5 Checks (v1) | Final Build (5 Checks + Bank CSV Rupee Match) | Blocked Rate |
|---:|---:|---:|---:|---:|
| 0% | 0.0% | 0.0% | **0.0%** (`0` false blocks on clean bank rows) | 61.8% |
| 5% | 2.1% | 4.8% | **4.8%** (`100%` catch on bank rupee mismatch) | 68.0% |
| 10% | 3.8% | 9.4% | **9.4%** (`100%` catch on bank rupee mismatch) | 73.0% |
| 20% | 8.1% | 19.1% | **19.1%** (`100%` catch on bank rupee mismatch) | 80.4% |
| 40% | 15.9% | 37.4% | **37.4%** (`100%` catch on bank rupee mismatch) | 92.2% |

### F. Model Accuracy & Security Checks (Build 1 vs. Final Build)

| Check | Validation (`750`, v1) | Holdout (`800`, v1) | Final Build (v2) | Plain Meaning |
|---|---:|---:|---:|---|
| **ROC-AUC (Ranking Accuracy)** | `0.8428` | `0.8195` | **`0.8195`** | Separates safe vs. unsafe cases reliably |
| **Brier Score (Lower is Better)** | `0.1615` | `0.1714` | **`0.1714`** | More accurate than hand-written rule (`0.1884`) |
| **Calibration Error (`ECE`)** | `0.0488` | `0.0473` | **`0.0473`** | **55.5% less error** than hand-written rule (`0.1063`) |
| **Prompt & Input Attacks Blocked** | — | `32/32` & `21/21` | **`32/32` & `21/21`** | AI text can never alter rupee amounts or force an approval |
| **Fake Webhook & Replay Protection** | Not active | Not active | **`100%` blocked** | Rejects unsigned or repeated payment notifications |
| **Personal Data & Key Protection** | Raw fields | Raw fields | **Masked & Hashed** | Student/parent contact details and access keys are never stored in plain text |

Charts: [`docs/assets/metrics_reconciliation.png`](docs/assets/metrics_reconciliation.png) · [`docs/assets/metrics_verifier_security.png`](docs/assets/metrics_verifier_security.png)

---

## 8. Technical Summary (Under the Hood)

For engineers reviewing the codebase, all core modules live inside [`ledgerconnect/`](ledgerconnect):
- **Cloud & Storage:** AWS Lambda (`Python 3.12`), Amazon DynamoDB (optimistic version checks + personal data masking), Amazon S3, and Amazon SNS.
- **Multi-Server Setup:** [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml), and [`deploy/nginx/nginx.conf`](deploy/nginx/nginx.conf) run 3 Linux app containers behind an Nginx load balancer.
- **Payment & Ledger Logic:** [`rail_bridge.py`](ledgerconnect/rail_bridge.py) (UPI QR / NEFT / IMPS CSV matching + Campus ERP sync), [`payment_recovery.py`](ledgerconnect/payment_recovery.py) (Razorpay capture, refund, smart retry links), [`distributed_orchestrator.py`](ledgerconnect/distributed_orchestrator.py) (4-step resumable Auto-Pilot close & safe date backfill), and [`sql_analytics.py`](ledgerconnect/sql_analytics.py) (running balances & hash-chain audit queries).
- **Security & Tooling:** [`api_key_manager.py`](ledgerconnect/api_key_manager.py), [`security_gateway.py`](ledgerconnect/security_gateway.py), [`webhook_guard.py`](ledgerconnect/webhook_guard.py), [`mcp_server.py`](mcp_server.py) (12 MCP tools), and [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (runs tests + checks every HTML button before building the release zip).

---

## 9. Honest Reflection — Why We Rebuilt Build 1, and Did We Reach Our Goal?

### What Didn't Meet Our Expectations in Build 1
When we looked honestly at **Build 1**, four things fell short:
1. **Everything was sitting out on a public webpage:** Real financial tools don't put internal student fee queues and admin buttons on a public website for anyone to click. It made the project look like an AI dashboard demo instead of real software.
2. **Too much code just to send an email:** At the end of Build 1, all the system really did for an unreceived payment was send a complaint email to the bank. Sending an email doesn't recover stuck money, doesn't refund a parent who paid twice, and doesn't clear a student's fee status.
3. **It assumed every college uses Razorpay:** In reality, thousands of Indian schools and colleges collect fees through a counter UPI QR standee or direct NEFT bank transfers. Build 1 couldn't handle direct bank statements cleanly.
4. **Temporary memory & developer-heavy screens:** Data in temporary server storage disappeared on restarts, and our first desktop app draft had raw JSON boxes and quota numbers that no real accounts clerk would ever want to use.

### Did This Final Build Fix It? (Honest Opinion)
- **Where we genuinely hit our goal:**
  - Moving daily operations off the public website into a **Command-Prompt installable, Tally-style Desktop App (`F2–F12`)** made the workflow simple and natural for an actual accounts desk.
  - Adding **direct bank statement `.csv` matching (`UPI QR`, `NEFT`, `IMPS`)**, **edited-screenshot blocking**, **Razorpay auto-capture / refund / retry links**, and **automatic student fee status updates** means the tool now solves the real problem instead of stopping at an email.
  - Adding **permanent DynamoDB storage**, **masked personal details**, **4-step resumable daily closing**, and **18 automated tests** removed the fragile parts of Build 1.
- **Where honest limits still remain:**
  - Bank statement matching uses exported `.csv` files from the college's bank portal rather than live bank feeds, because direct corporate bank APIs in India require licensed banking partnerships.
  - Campus portal updates sync to our built-in student fee register, webhooks, and Tally `.csv` import files rather than writing directly inside closed third-party ERP databases without vendor access.
  - Everything runs in a single AWS region (`us-east-1`) to stay permanently free (`$0`) on the AWS Free Tier.

Within what an independent engineering build can legally and practically do without a bank license, **this Final Build achieved what we wanted and completes the Payment Helper project.**
