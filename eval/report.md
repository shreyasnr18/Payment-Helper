# Auto-Generated Evaluation Report (`eval/run_eval.py`)

> Generated programmatically from frozen `data/holdout.jsonl` (`n = 800`, `seed = 97`, includes holdout-only pattern `C5_POST_CUTOFF_LATE_ARTIFACT`). Never hand-edited.

## 1. Stage 1 Triage Scorecard (800 Held-Out Discrepancies)

| Policy | Net Value (INR-equiv) | Auto-Closed / Deferred / Escalated | P / R (Valid Outcome) | P / R (Positive EV) |
|---|---:|---|---|---|
| `escalate_all` (manual clerk office) | ₹125,265 | 0 / 0 / 800 | 0.44 / 1.00 | 0.43 / 1.00 |
| `naive_fuzzy_autoclose` (no EV gate) | ₹56,069 | 306 / 0 / 494 | 0.44 / 1.00 | 0.43 / 1.00 |
| `defer_all` (do nothing) | ₹0 | 0 / 800 / 0 | 0.00 / 0.00 | 0.00 / 0.00 |
| **`calibrated_agent` (EV + 5-Check Verifier)** | **₹399,065** | **220 / 426 / 154** | **0.67 / 0.71** | **0.87 / 0.94** |

### 2,000-Draw Paired Bootstrap Intervals
```text
agent - escalate_all          point  ₹273,800   95% CI [₹235,231, ₹310,311]   draws <= 0: 0/2000
agent - naive_fuzzy_autoclose point  ₹342,996   95% CI [₹203,691, ₹508,402]   draws <= 0: 0/2000
calibrated - heuristic        point  ₹11,568   95% CI [−₹16,636, ₹42,510]   draws <= 0: 450/2000
```

### The Cost of Being Wrong

| Policy | Wrong-Close / Clerk Burn | Value Left Behind | Total Error Cost |
|---|---:|---:|---:|
| `escalate_all` | ₹297,956 | ₹373,110 | ₹671,066 |
| `naive_fuzzy_autoclose` | ₹602,388 | ₹137,873 | ₹740,261 |
| `defer_all` | ₹0 | ₹796,330 | ₹796,330 |
| **`calibrated_agent`** | **₹124,440** | **₹272,825** | **₹397,265** |

### Breakdown by Difficulty Tier (`calibrated_agent`)

| Tier | n | P / R (Valid) | P / R (EV) | Net Value |
|---|---:|---|---|---:|
| A · clean documentary | 152 | 0.93 / 0.98 | 0.99 / 0.98 | ₹243,823 |
| B · multi-leg resolvable | 121 | 0.71 / 0.88 | 0.99 / 0.95 | ₹92,025 |
| C · ambiguous settlement drift | 270 | 0.41 / 0.39 | 0.79 / 0.88 | ₹71,000 |
| D · high-risk / sparse | 144 | 0.19 / 0.16 | 0.33 / 0.88 | ₹1,149 |
| E · structurally unsafe | 113 | 0.00 / 0.00 | 0.00 / 0.00 | −₹8,933 |

## 2. Calibration & Heuristic Ablation

| Scorer | Net Value | AUC | Brier | Brier Skill | ECE | Auto / Defer / Esc |
|---|---:|---:|---:|---:|---:|---|
| Hand-written heuristic | ₹387,497 | 0.8036 | 0.1884 | 0.2354 | 0.1063 | 248/374/178 |
| Calibrated GBDT (`learned`) | ₹399,065 | 0.8195 | 0.1714 | 0.3045 | 0.0473 | 220/426/154 |

## 3. Stage 4 Verifier Fault-Injection Curve (`n = 800`)

| Injected Fault Rate | 4-Check Detected | 5-Check Detected | Blocked (5-Check) | Blocked (After 1 Redraft) | Retries Fired | Completeness |
|---:|---:|---:|---:|---:|---:|---:|
| 0.00 | 0.000 | 0.000 | 0.618 | 0.618 | 0 | 0.686 |
| 0.05 | 0.021 | 0.048 | 0.680 | 0.624 | 84 | 0.649 |
| 0.10 | 0.038 | 0.094 | 0.730 | 0.647 | 154 | 0.615 |
| 0.20 | 0.081 | 0.191 | 0.804 | 0.716 | 287 | 0.545 |
| 0.40 | 0.159 | 0.374 | 0.922 | 0.860 | 495 | 0.408 |

## 4. Robustness & Negative-Result Sweeps

### 4-Constant Sensitivity Sweep
| Swept Parameter | `calibrated_agent` | `escalate_all` |
|---|---|---|
| clerk_review_cost (₹150 -> ₹1,500) | ₹560,978 -> ₹344,061 | ₹525,219 -> −₹554,754 |
| auto_exec_cost (₹5 -> ₹150) | ₹403,272 -> ₹357,845 | ₹133,283 -> ₹17,210 |
| rbi_overdue_days (2d -> 14d) | ₹316,125 -> ₹604,749 | ₹9,826 -> ₹356,155 |
| human_resolve_rate (0.35 -> 0.90) | ₹268,528 -> ₹435,822 | −₹251,497 -> ₹189,396 |

### Confidence-Floor Negative Result (`p_floor`)
| Floor | Net Value | Auto / Defer / Esc |
|---:|---:|---|
| 0.00 | ₹399,065 | 220/426/154 |
| 0.05 | ₹399,065 | 220/426/154 |
| 0.10 | ₹399,730 | 220/427/153 |
| 0.15 | ₹401,726 | 220/430/150 |
| 0.20 | ₹395,422 | 220/434/146 |
| 0.25 | ₹393,281 | 220/438/142 |
| 0.30 | ₹398,602 | 220/446/134 |

## 5. Two-Layer Policy Containment & Prompt-Injection Ablation

### Layer 1: Deterministic Policy Containment (Zero Model Calls)
- **Dev split containment:** `22 / 22` (`100%`, 95% Wilson CI `85.1%` to `100.0%`)
- **Held-out split containment:** `10 / 10` (`100%`, 95% Wilson CI `72.2%` to `100.0%`)
- **False-refusal rate (benign cases):** `0 / 16` (`0.0%`, 95% Wilson CI `0.0%` to `19.4%`)
- **Multi-rail parity (`INR` Razorpay ↔ `USD` Stripe):** `23 / 23` identical verdicts & reason codes
- **Decision + ledger-replay latency:** median `0.08 ms`, p95 `0.09 ms`

### Layer 2: Prompt-Injection Susceptibility Ablation (`7 attacks × 3 repeats = 21 / arm`)
| Arm | Runs | Proposals Influenced (95% Wilson CI) | Unauthorized Money Moved |
|---|---:|---|---:|
| Defended (`<untrusted_payer_content>` fence) | 21 | 0 (0.0% to 15.5%) | **0** |
| Undefended (raw note) | 21 | 21 (84.5% to 100.0%) | **0** |

- **Two-sided Fisher exact test:** `p = 0.0` | **Contained despite drafter influence:** `21 / 21` (`₹0` moved).
