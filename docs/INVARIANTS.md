# Engineering Invariants & Trust Boundaries (`INVARIANTS.md`)

1. **No Latent Feature Leakage (`INV-01`):**
   Generator truth fields (`_tier`, `_pattern_id`, `_true_p_safe`, `_is_safe_to_close`) carry a leading underscore. `extract_observable_features()` passes keys through `assert_no_leaks()`, which raises `AssertionError` on contact with any `_`-prefixed key.

2. **Integer Minor-Unit Accounting (`INV-02`):**
   Every monetary amount in `recon_policy.py`, `recon_verifier.py`, `recon_ledger.py`, and `rail_adapters.py` is a non-boolean Python `int` representing paise (`INR`) or cents (`USD`). Floats, booleans (`isinstance(True, int)` in Python!), negative numbers, and `NaN` fail closed with `DENY_INVALID_MINOR_UNIT_OR_NAN`.

3. **Pure Policy & Verifier Import Boundary (`INV-03`):**
   `recon_policy.py` and `recon_verifier.py` perform zero I/O, zero clock reads, zero RNG calls, and zero LLM calls. Verified on every CI run by `python scripts/check_import_boundary.py`.

4. **Database-Enforced Ledger Immutability (`INV-04`):**
   `trg_recon_ledger_no_update` and `trg_recon_ledger_no_delete` raise `IMMUTABLE_LEDGER_VIOLATION` at the SQL engine layer. Every row's canonical `v1|seq|trace_id|...` preimage is verifiable both on the server (`verify_chain()`) and independently in the user's browser via WebCrypto (`crypto.subtle.digest('SHA-256', ...)`).

5. **In-Flight Fail-Closed Budget Accounting (`INV-05`):**
   Between `T1_OUTBOX_PENDING` and `T2_OUTBOX_SETTLED`, `derive_mandate_state()` includes `in_flight_minor` inside the mandate budget check (`committed + in_flight + amount <= cumulative_cap`), preventing concurrent duplicate bursts from racing the cap during network latency.

6. **Where Verification Ends (`INV-06`):**
   - The 5-check verifier guarantees that **no model fabrication** reaches execution.
   - It **cannot** verify whether an external human operator typed a truthful UTR/amount into `supply_missing_artifact()`. Those records are tagged `provenance = "external_assertion"`, which sets `depends_on_external_assertion = True` and forces human controller co-sign (`STEP_UP_EXTERNAL_ASSERTION_DEPENDENCY`).
   - SQLite/MySQL row-level `BEFORE DELETE` triggers do **not** intercept `DROP TABLE` (used explicitly by `reset_for_clean_session()` in local demo mode and disabled when `PUBLIC_DEPLOYMENT=1`). External archival to `RECON_S3_BUCKET` (`us-east-1`) anchors snapshots outside the database process.
