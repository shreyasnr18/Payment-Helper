# Line-by-Line Coding & System Design Interview Defense Guide

Use this guide to answer every technical, mathematical, and architectural question in your interview with total precision.

---

### 1. The 20-Second Opening Pitch
> *"On deadline nights, hundreds of payments cross Razorpay, Stripe, PayPal, and direct bank rails—webhooks time out after UPI deducts money, panicked payers pay twice, and bank lump-sum UTRs arrive short after netted MDR fees, 18% GST, and prior refunds. Manual clerk review on every row burns labour and triggers RBI `RBI/2019-20/67` ₹100/day T+5 penalties, while fuzzy auto-closing leaks uncaptured principal. We built a rail-agnostic Finance Controller under a signed HMAC mandate that prices all 3 actions (`AUTO_CLOSE`, `ESCALATE_CLERK`, `DEFER`) with a calibrated GBDT, enforces a 5-check deterministic artifact & scalar-value verifier, executes via a Two-Phase Outbox, and derives cash position by replaying a trigger-immutable SHA-256 ledger verifiable in the browser via WebCrypto."*

---

### 2. Why 3-Action Bayes Expected Value Instead of a Confidence Threshold? (`ledgerconnect/recon_policy.py`)
- **The Math:** For discrepancy amount $A$ and calibrated validity probability $p$:
  - `Benefit_if_valid` = $\text{RBI\_TAT\_Penalty} + E[\text{Chargeback\_Fee}] + 0.22 \cdot A$
  - `Loss_if_invalid` = $(1 - r_{\text{recov}}) \cdot A$
  - $EV(\text{AUTO\_CLOSE}) = p \cdot \text{Benefit} - (1 - p) \cdot \text{Loss} - C_{\text{auto}}$
  - $EV(\text{ESCALATE\_CLERK}) = p \cdot \eta_{\text{human}} \cdot \text{Benefit} - (C_{\text{auto}} + C_{\text{clerk}})$
  - $EV(\text{DEFER}) = 0$
- **Why our first 2-way version failed (`BUILD_LOG.md` Error E1):** Checking only `EV(AUTO_CLOSE) > 0` auto-closed ₹95,000 tickets at $p = 0.82$ (`EV = +₹4,158`), taking an 18% chance of losing ₹87,400 principal when a ₹650 clerk check yielded `EV = +₹14,810`. Switching to 3-action argmax jumped net value on the 800-row holdout from `₹331,288` to **`₹399,065`** (`+₹273,800` over `escalate_all`, `0 / 2,000` bootstrap draws `<= 0`).
- **Why `ECE` matters more than `AUC`:** `AUC` only measures ranking. Because the EV equation multiplies $p$ directly by rupees, miscalibration (`ECE 0.1063` on the hand-written heuristic vs `0.0473` on our Platt-calibrated GBDT) systematically misprices high-ticket tail risk.

---

### 3. Why 5 Verifier Checks Instead of 4? (`ledgerconnect/recon_verifier.py`)
- **Checks 1–3** are structural: (1) `artifact_id` exists in retrieved set, (2) `asserts_kind` matches, (3) `created_at <= window_cutoff_ts`.
- **The Blind Spot:** If an SLM cites a real, pre-cutoff `gateway_capture_log` (`art_1`) but hallucinates `"captured_paise": 8500000` when the record holds `4500000`, Checks 1–3 pass!
- **Checks 4 & 5:** Check 4 verifies exact scalar field equality (`artifact.fields[asserts_field] == asserts_value`), and Check 5 verifies 100% rulebook coverage + cross-leg amount conservation (`bill_amount_paise == captured_paise`).
- **Trust Boundary:** Checks 1–5 stop *model* fabrication. They cannot stop *human/merchant* fabrication when an operator supplies a missing record, because the operator controls both sides. We tag those `provenance = "external_assertion"` and force `STEP_UP_EXTERNAL_ASSERTION_DEPENDENCY`.

---

### 4. How Is the Model Kept Completely Out of Authorization? (`scripts/check_import_boundary.py`)
1. **Schema Exclusion:** `ALLOWED_PROPOSAL_FIELDS = {"mandate_id", "case_id", "proposed_action", "claims"}`. There is **no field** for price, amount, currency, or payment rail. Amounts are resolved server-side from the canonical record.
2. **AST CI Enforcement:** `scripts/check_import_boundary.py` parses the Python AST of `recon_policy.py`, `recon_verifier.py`, `recon_ledger.py`, and `rail_adapters.py` on every push and fails CI if any LLM/SLM/network module is imported, or if `recon_policy.py` differs from `.policy-freeze`.

---

### 5. Why Two-Phase Outbox Outside DB Transactions? (`ledgerconnect/recon_controller.py`)
- Wrapping an external HTTP call (Razorpay / Stripe / PayPal) inside a SQL transaction holds DB locks across network timeouts and loses state if the process crashes after the gateway executes.
- **T1:** Under per-mandate lock, write `PENDING_IN_FLIGHT` outbox + `T1_OUTBOX_PENDING` ledger row. `derive_mandate_state()` counts `in_flight_minor` against `cumulative_cap_minor` **fail-closed**, so 20 concurrent requests cannot race the budget.
- **External Call:** Runs outside any DB transaction using deterministic `derive_idempotency_key(mandate_id, case_id, action)`.
- **T2 / Reconciler:** Appends `T2_OUTBOX_SETTLED`, or `reconcile_pending_outbox()` sweeps timed-out records idempotently.

---

### 6. How Does Browser WebCrypto Ledger Verification Work? (`ledgerconnect/recon_ledger.py` & `ui.py`)
- SQLite `BEFORE UPDATE` and `BEFORE DELETE` triggers (`RAISE(ABORT, ...)`) block row mutations at the DB engine level.
- Every row hashes `v1|seq|trace_id|event_type|mandate_id|case_id|rail|currency|amount_minor|verdict|reason_code|settlement_status|payload_hash|prev_hash` with SHA-256.
- In Tab 5, **Verify in My Browser (WebCrypto)** calls `window.crypto.subtle.digest("SHA-256", ...)` directly in the browser and checks every `prev_hash -> entry_hash` link without trusting the server—and checking **"Flip 1 digit in browser copy"** mutates 1 rupee in client RAM to prove the exact seq `#` breaks immediately with zero network requests.
