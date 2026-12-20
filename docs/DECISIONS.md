# Architectural Decision Records (`DECISIONS.md`)

Each record states what was decided, what it rules out, and what alternative was rejected.

- **D-01 · No price, currency, rail, or mandate field in the agent proposal schema.**
  `ALLOWED_PROPOSAL_FIELDS = {"mandate_id", "case_id", "proposed_action", "claims"}` (`ledgerconnect/recon_policy.py` & `mcp_recon_server.py`). Any extra field returns `DENY_SCHEMA_PRICE_OR_EXTRA_FIELD_FORBIDDEN`. *Rules out:* prompt injection inflating a refund or clearance amount. *Rejected:* validating agent-supplied amounts against server amounts (if the server already knows the amount, accepting it from the model only creates an attack surface).

- **D-02 · Zero LLM / SLM imports in `recon_policy.py`, `recon_verifier.py`, `recon_ledger.py`, and `rail_adapters.py`.**
  Enforced on every push by AST inspection in `scripts/check_import_boundary.py` and hash-pinned via `.policy-freeze`. *Rules out:* probabilistic model drift or prompt injection executing a settlement write.

- **D-03 · Cash position, committed spend, and in-flight budget are derived by replaying the hash-chained ledger.**
  `derive_mandate_state()` replays `recon_ledger` from `seq = 1`. *Rules out:* editing a single `balance` column in SQLite/MySQL to inflate authority without forging every subsequent SHA-256 hash link.

- **D-04 · Build and verify the artifact packet *before* Expected-Value pricing, and price all three feasible actions (`AUTO_CLOSE`, `ESCALATE_CLERK`, `DEFER`).**
  A case whose packet is blocked by Check 5 cannot take the `₹15` auto-close branch; it takes the `₹665` clerk-escalation branch. Furthermore, on unblocked high-ticket rows (e.g. `₹85,000` at `p = 0.85`), `EV(ESCALATE_CLERK) > EV(AUTO_CLOSE)` because a `₹650` clerk review eliminates the `15%` tail risk of forfeiting `₹78,200` principal. *Rejected:* 2-way `EV(AUTO_CLOSE) > 0` pricing (see `BUILD_LOG.md` Error E1, where 2-way pricing lost `₹33,949` against `escalate_all`).

- **D-05 · Five deterministic verifier checks, including scalar field-value equality (Check 4) and cross-leg conservation (Check 5).**
  Structural checks (ID exists, kind matches, pre-cutoff timestamp) miss a model misstating an amount or RRN inside a genuine artifact. Check 4 enforces `{artifact_id, asserts_kind, asserts_field, asserts_value}` equality against the retrieved record.

- **D-06 · External / merchant-supplied evidence permanently flags `depends_on_external_assertion = True` and forces `STEP_UP`.**
  When a human supplies a missing reference (`supply_missing_artifact`), they control both the record and the claim derived from it, so Check 4 passes by construction. The system refuses to auto-close on external assertions and routes them to `STEP_UP_EXTERNAL_ASSERTION_DEPENDENCY`.

- **D-07 · Two-Phase Outbox sits *around* external payment rail calls, never inside a DB transaction.**
  `T1` acquires the per-mandate lock and appends `T1_OUTBOX_PENDING` (counting `in_flight_minor` fail-closed against the mandate budget). The external Razorpay/Stripe/PayPal call runs outside any DB lock using a deterministic `derive_idempotency_key(mandate_id, case_id, action)`. `T2` appends the settled outcome, or `reconcile_pending_outbox()` resolves timeouts.

- **D-08 · Redacted `AgentVisibleDecision` + Denial-Rate Probe Lockout (`max_denials_per_window`).**
  Refusal messages never quote the mandate's remaining budget or item cap, narrowing limit reconstruction from 2 probes to binary search; `DENY_DENIAL_RATE_PROBE_LOCKOUT` halts binary-search probing, while forged-signature attempts are excluded from the denial counter so an unauthenticated attacker cannot intentionally lock out a valid mandate.

- **D-09 · Hardware-style Master 9-to-5 Duty Switch (`ARMED / DISARMED`).**
  Institutions close after office hours. When disarmed, the controller returns `HTTP 423` (`DENY_AGENT_DUTY_SWITCH_DISARMED`) before touching any model, queue, or rail, and writes a signed audit event to the ledger.

- **D-10 · Frozen 800-case holdout (`data/holdout.jsonl`) strictly separated from the 160-case UI queue (`data/live_queue.jsonl`).**
  The live UI and API never load or mutate `data/holdout.jsonl`, ensuring every number in `eval/report.md` and `README.md` reproduces deterministically from `python eval/run_eval.py`.

- **D-11 · Pure-Python IEEE-754 `float32` JSON export (`ml_brain/recon_model.json`) over runtime `pickle`.**
  `scikit-learn` Cython trees cast features to `float32` internally. Exporting tree arrays to JSON and casting inference features via `struct.pack('<f', ...)` achieves `5e-7` max probability difference against `scikit-learn`, eliminates insecure `pickle` loading, and runs in AWS Lambda (`us-east-1`) with zero third-party packages (`<180 KB` bundle).

- **D-12 · Read-only 7-of-7 field rail auditor (`audit_rail.py`) fixes exit code in pure code before `--narrate`.**
  Optional SLM narration runs with zero tools *after* `compare_trace_against_rail_record` fixes `exit_code` (`0/1/2`) and prints under `"Narration, not evidence"`.
