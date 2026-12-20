# Build Log — Errors Found and Corrected (`BUILD_LOG.md`)

Dated record of real mathematical, code, and reporting defects caught during development and auditing. None were silently patched over; each changed either the decision rule, the test harness, or the documented trust boundary.

### E1 · 2-Way vs 3-Way Bayes Expected-Value Pricing Lost ₹33,949 Against Manual Review
- **What happened:** On the first full run of `eval/run_eval.py` against `data/holdout.jsonl` (`n = 800`), `calibrated_agent` netted `₹331,288` while `escalate_all` netted `₹365,237` (`agent - escalate_all = −₹33,949`, `1,402 / 2,000` bootstrap draws `<= 0`).
- **Root cause:** When `packet_blocked == False`, `compute_expected_value()` only checked whether `EV(AUTO_CLOSE) > 0` (comparing against `DEFER`), completely ignoring `EV(ESCALATE_CLERK)`. On a `₹95,000` tuition discrepancy at `p_safe = 0.82`, `EV(AUTO_CLOSE)` is positive (`+₹4,158`), so v1 auto-closed it—accepting an `18%` chance of forfeiting `₹87,400` principal (`₹15,732` expected loss) when a `₹650` clerk review (`EV = +₹14,810`) would have eliminated that tail loss!
- **Fix:** Priced all three feasible actions (`DEFER`, `AUTO_CLOSE` when unblocked, `ESCALATE_CLERK`) and added `STEP_UP_EV_FAVORS_HUMAN_REVIEW` whenever `EV(ESCALATE_CLERK) > EV(AUTO_CLOSE)`. Net value rose from `₹331,288` to **`₹399,065`**, beating `escalate_all` across all `2,000 / 2,000` bootstrap draws (`+₹273,800`, 95% CI `[₹235,231, ₹310,311]`) and even at an implausibly cheap `₹150` clerk cost (`₹560,978` vs `₹525,219`).

### E2 · Multi-Rail `INR -> USD` Mirror Scaled Constants Without Scaling Ticket Amount
- **What happened:** Layer 1 multi-rail parity initially reported `25 / 26` instead of `26 / 26`.
- **Root cause:** `scale_constants_for_currency()` divided operational rupee constants by `84` for `USD`, while the mirror test in `eval/run_eval.py` relabelled `currency="INR" -> "USD"` on `amount_minor = 1,500,000` without dividing `amount_minor` or mandate caps by `84`—silently turning a `₹15,000` fee into a `$15,000` (`₹12.6L`) high-stakes ticket that triggered `STEP_UP_EV_FAVORS_HUMAN_REVIEW` on `USD` only!
- **Fix:** Scaled mirrored `amount_minor`, mandate caps, and ledger state by the same `1 / 84` factor in the mirror harness (`23 / 23` eligible numeric cases now agree identically on verdict and reason code).

### E3 · Reporting Bug: Hardcoded `(0%)` String Next to `{benign_refused} / {benign_total}`
- **What happened:** Before E1's benign-fixture ticket bound was tightened (`<= ₹25,000` autonomous range), 1 high-ticket Tier-A row routed to `STEP_UP`, and `eval/report.md` printed: ``False-refusal rate: `1 / 16` (`0%`, 95% Wilson CI `1.1%` to `28.3%`)``.
- **Root cause:** The markdown template computed the Wilson CI dynamically from `benign_refused` while printing a literal `"0%"` string beside it. Fixed immediately to compute the percentage dynamically from `benign_refused / benign_total`.

### E4 · Stale 2-Way Rule Left Inside VOI Counterfactual Scorer (`−₹400,094` Artifact)
- **What happened:** After upgrading `recon_policy.py` and `score_policy_on_dataset()` to the 3-action Bayes EV rule in E1, `run_subpop_and_voi_eval()` in `eval/run_eval.py` still contained a hand-written line `after_act = "AUTO_CLOSE" if ev_unblocked["ev_minor"] > 0 else "DEFER"`.
- **Impact:** That stale line forced blind `AUTO_CLOSE` on high-ticket unblocked probes where the shipped policy actually routes to `ESCALATE_CLERK`, producing a spurious `−₹400,094` realized VOI figure—the exact "symptom fixed in one path, stale duplicate expression left in another" trap. Updated `run_subpop_and_voi_eval()` to read `ev_unblocked["branch"]` directly.

### E5 · 4-Check Structural Verifier Missed Field-Level Scalar Corruption
- **What happened:** Checks 1–3 verified artifact existence, kind, and pre-cutoff timestamp, allowing a claim citing a genuine `gateway_capture_log` with an inflated `captured_paise` value to pass unchallenged.
- **Fix:** Added Check 4 (`asserts_field` + exact scalar `asserts_value` comparison) and Check 5 cross-leg conservation (`erp_bill_record.bill_amount_paise == gateway_capture_log.captured_paise`), plus Class-5 scalar corruption in the fault injector. At `0.40` injected fault, 4-check detects `0.159` while 5-check detects `0.374`, with `0.000` zero-fault intercept movement (`0.618` before and after).

### E6 · Python `isinstance(True, int)` Boolean Type Confusion & IEEE-754 `float32` Tree Drift
- **What happened:** In Python, `bool` subclasses `int`, so `isinstance(True, int)` evaluates to `True`, letting `"amount_minor": true` pass naive integer validation as `1` paisa. Separately, `scikit-learn` Cython trees cast inputs to `float32`, causing `1.9e-5` split drift against `float64` JSON inference near thresholds.
- **Fix:** `_valid_positive_int()` explicitly rejects `isinstance(val, bool)`, and `CalibratedReconScorer` casts feature vectors through `struct.pack("<f", ...)` (`max_diff = 5e-7`).
