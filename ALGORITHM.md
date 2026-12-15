# The CGD-Risk Algorithm (Cascade $\rightarrow$ Graph $\rightarrow$ Drift)

**Core Engineering Premise:**  
LLMs are great at inspecting pixels and reading messy documents, but terrible at enforcing hard financial rules, remembering past fraudsters, or staying fast under load.  

Instead of throwing an AI at everything, `CGD-Risk` treats risk evaluation like a **4-stage elimination funnel**: kill obvious junk in C++ memory for ₹0, let Vision AI inspect only clean candidates, link hidden fraud rings via Union-Find graphs, and guard live money with an air-gapped kill-switch.

---

## Stage 1: The C++ Zero-Cost Knock-Out Filter (Before AI Touches Anything)
*My first rule: never waste money or latency sending garbage to an AI—and never let raw user bytes touch an LLM prompt unchecked.*

1. **Replay Lock (`SHA-256`):** Hash the raw file bytes immediately. If we have seen this exact file before, drop it (`O(1)` lookup).
2. **Zero-Copy Header & Stream Audit (`C++17 std::string_view` + `zlib`):** Scan raw image headers for editing signatures (`Photoshop`, `Canva`, `GIMP`). For PDFs, decompress raw `FlateDecode` binary streams and flag `<1.5pt` micro-fonts or `1 1 1 rg` white-on-white hidden text used to prompt-inject AI models.
   * *Result:* Bad uploads die in **~11ms** at **₹0.00 AI cost**.

---

## Stage 2: Visual Forensics + Hard Tax Checksum
*Only clean files reach Vision AI. Even then, we treat the AI as an untrusted advisor, never the final decision-maker.*

3. **Structured Pixel Audit:** Vision AI (`temperature=0.0`) inspects the document for screen-photo moiré, pasted faces, or specimen placeholders (`SAMPLE NAME`), returning strict JSON.
4. **Fail-Closed Circuit Breaker:** If the AI API times out, throws a `503`, or returns broken JSON, the code catches it and defaults to `HOLD_FOR_REVIEW`—never auto-approve.
5. **Indian Tax Grammar Check:** Validate the 10-character PAN format (`^[A-Z]{5}[0-9]{4}[A-Z]$`) and verify the **4th character** (`P` = Individual, `C` = Company, `F` = Firm) against the merchant's signup claim. Mismatch $\rightarrow$ hard reject.

---

## Stage 3: Multi-Hop Fraud-Ring Clustering (C++17 Union-Find)
*An AI model has zero memory between separate signups. Fraudsters exploit this by using 5 genuine PAN cards tied to 1 bank account.*

6. **Salted Attribute Hashing:** Hash the merchant's `PAN`, `Bank Account`, and `Device IP` (`SHA-256`) so raw PII never sits exposed in graph edges.
7. **Disjoint Set Union (`Path-Compressed Union-Find`):** Merge merchants sharing any attribute hash inside contiguous C++ memory (`O(α(N)) ≈ O(1)`). If `cluster_size > 1`, freeze the entire connected ring before settlement activates.

---

## Stage 4: Live Settlement Drift, Idempotency & Air-Gapped Watchdog
*Passing onboarding isn't enough—sleeper fraudsters onboard quietly as a ₹1,000 bakery and dump ₹50,000 stolen captures at 2:00 AM.*

8. **Constant-Time HMAC & Atomic Idempotency:** Verify the webhook signature (`HMAC-SHA256`), then acquire an atomic lock on `event_id` (`ConditionExpression` in DynamoDB / `UNIQUE KEY` in MySQL). If a duplicate `event_id` arrives with an altered rupee amount, reject it immediately (`HTTP 422`).
9. **Sliding-Window Velocity (`C++17 std::deque`):** Track exact per-merchant transaction timestamps in a 60-second sliding window to stop rapid card-testing bursts without fixed-window boundary bugs.
10. **Category-Aware Drift Strategy (`SOLID Strategy Pattern`):** Compare `live_amount / avg_ticket` against merchant-specific policies (`HIGH_RISK: 3.0x`, `STANDARD: 5.0x`, `FESTIVE_RETAIL: 6.5x`) so honest Diwali surges clear while bust-out spikes (`49.5x`) freeze and auto-reverse.
11. **Out-of-Band Air-Gapped Kill-Switch & Shadow Containment:** Isolate the control plane from the AI's IAM permissions. Settlements require a valid HMAC **Dead-Man's Heartbeat**; if an attacker disables our watchdog, all payouts fail closed. Under `SHADOW_CONTAINMENT`, compromised callers receive fake `200 OK` responses while real settlements freeze inside a `FOR UPDATE` SHA-256 hash-chained ledger.

---

## Stage 5: Closed-Loop DPDP Privacy Erasure
12. **Right-to-Erasure Verification:** On a DPDP Section 12 deletion request, look up the citizen's SHA-256 `user_hash`, strip PII rows, purge every historical S3 `VersionId`, re-run the PII scanner to prove zero residual leaks, and write an `ERASED_AND_REVERIFIED` receipt.
