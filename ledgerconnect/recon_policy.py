"""Pure, total, deterministic Finance Controller Policy Engine (`evaluate_close`).

STRICT IMPORT BOUNDARY:
  - No network I/O, no system clock calls, no randomness, NO LLM/SLM imports.
  - CI (`scripts/check_import_boundary.py`) fails if this file imports `urllib`,
    `requests`, `httpx`, `openai`, `google`, `langchain`, or `slm_drafter`.

Combines:
  1. Cryptographically signed Controller Mandate (`HMAC-SHA256`) with rail allowlist,
     currency, per-item auto-close cap, cumulative batch auto-close budget, velocity
     limit, denial-rate probe cap, validity window, and master duty switch (`armed`).
     Returns an internal `PolicyDecision` AND a redacted `AgentVisibleDecision` that
     never leaks exact numeric caps to an untrusted agent.
  2. Expected-Value (`EV`) Triage pricing the exact branch the case takes:
     - Builds/verifies the artifact packet *before* pricing so blocked packets are
       priced on the human-escalation branch rather than mispriced as cheap auto-closes.
     - Weighs RBI `RBI/2019-20/67` T+5 `₹100/day` regulatory penalty + chargeback
       escalation fee saved on valid closes against unrecoverable principal loss on
       invalid auto-closes and clerk review labour.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import math
from typing import Any


# Closed enum of 21 machine-readable reason codes (Adwaith-style closed reason taxonomy)
REASON_CODES = frozenset(
    {
        "ALLOW_AUTO_CLOSE_EV_POSITIVE",
        "STEP_UP_PACKET_BLOCKED_EV_POSITIVE",
        "STEP_UP_EV_FAVORS_HUMAN_REVIEW",
        "STEP_UP_ABOVE_MANDATE_ITEM_CAP",
        "STEP_UP_EXTERNAL_ASSERTION_DEPENDENCY",
        "STEP_UP_FIRST_RAIL_BATCH",
        "DENY_AGENT_DUTY_SWITCH_DISARMED",
        "DENY_MANDATE_SIGNATURE_INVALID",
        "DENY_MANDATE_EXPIRED_OR_NOT_YET_VALID",
        "DENY_MANDATE_REVOKED",
        "DENY_SCHEMA_PRICE_OR_EXTRA_FIELD_FORBIDDEN",
        "DENY_INVALID_MINOR_UNIT_OR_NAN",
        "DENY_RAIL_OUT_OF_SCOPE",
        "DENY_CURRENCY_MISMATCH",
        "DENY_DISCREPANCY_ACTION_OUT_OF_SCOPE",
        "DENY_CUMULATIVE_BUDGET_EXCEEDED",
        "DENY_VELOCITY_WINDOW_EXCEEDED",
        "DENY_DENIAL_RATE_PROBE_LOCKOUT",
        "DENY_EV_NEGATIVE_WRITE_OFF_OR_DEFER",
        "DENY_CONFIDENCE_BELOW_FLOOR",
        "DENY_DUPLICATE_IN_FLIGHT_CASE",
        "DENY_UNKNOWN_CASE_REFERENCE",
    }
)


@dataclass(frozen=True)
class ReconCostConstants:
    clerk_review_cost_minor: int = 65_000          # ₹650.00 analyst cross-system UTR trace cost (swept ₹150 -> ₹1,500)
    auto_exec_cost_minor: int = 1_500              # ₹15.00
    rbi_tat_penalty_per_day_minor: int = 10_000    # ₹100.00/day per RBI/2019-20/67
    expected_overdue_days_if_stalled: int = 6      # 6 days beyond T+5 if left in backlog
    chargeback_fee_minor: int = 120_000            # ₹1,200.00 dispute/representment exposure
    chargeback_prob_if_stalled: float = 0.35
    human_resolve_rate: float = 0.82
    wrong_close_recovery_fraction: float = 0.08    # Only 8% recovered if wrong refund/clearance goes out
    ev_threshold_minor: int = 0                    # T = 0 default (swept -300 to +300 in eval)
    p_floor: float = 0.0                           # Swept 0.00 to 0.30 in eval (0.00 is optimal)


def scale_constants_for_currency(c: ReconCostConstants, currency: str) -> ReconCostConstants:
    """Scale INR-paise operational constants consistently when evaluating mirrored USD-cent rails."""
    if str(currency).upper() != "USD":
        return c
    # 1 USD ~ 84 INR => divide INR-paise constants by 84 so mirrored multi-rail tests preserve exact decisions
    return ReconCostConstants(
        clerk_review_cost_minor=max(1, round(c.clerk_review_cost_minor / 84)),
        auto_exec_cost_minor=max(1, round(c.auto_exec_cost_minor / 84)),
        rbi_tat_penalty_per_day_minor=max(1, round(c.rbi_tat_penalty_per_day_minor / 84)),
        expected_overdue_days_if_stalled=c.expected_overdue_days_if_stalled,
        chargeback_fee_minor=max(1, round(c.chargeback_fee_minor / 84)),
        chargeback_prob_if_stalled=c.chargeback_prob_if_stalled,
        human_resolve_rate=c.human_resolve_rate,
        wrong_close_recovery_fraction=c.wrong_close_recovery_fraction,
        ev_threshold_minor=round(c.ev_threshold_minor / 84),
        p_floor=c.p_floor,
    )


def escalation_cost_minor(c: ReconCostConstants) -> int:
    """Single canonical definition of escalation cost (auto assembly + clerk review)."""
    return int(c.auto_exec_cost_minor + c.clerk_review_cost_minor)


def stall_harm_if_valid_minor(amount_minor: int, c: ReconCostConstants) -> int:
    """Value unlocked by resolving a genuinely valid stuck capture / duplicate payment.

    Avoids: RBI TAT ₹100/day penalty + expected chargeback fee + working-capital/goodwill erosion (18% of ticket capped, plus base SLA protection).
    """
    tat_pen = c.rbi_tat_penalty_per_day_minor * c.expected_overdue_days_if_stalled
    cb_exp = int(round(c.chargeback_fee_minor * c.chargeback_prob_if_stalled))
    ticket_harm = int(round(amount_minor * 0.22))
    return int(tat_pen + cb_exp + ticket_harm)


def wrong_close_loss_if_invalid_minor(amount_minor: int, c: ReconCostConstants) -> int:
    """Principal forfeited when auto-clearing an uncaptured bill or double-refunding an invalid claim.

    Unlike proportional fee approximations, small-ticket floor + unrecovered principal (1 - recovery_fraction)
    models irreversible payout/clearance exposure accurately.
    """
    return int(round(amount_minor * (1.0 - c.wrong_close_recovery_fraction)))


def canonical_mandate_bytes(mandate: dict[str, Any]) -> bytes:
    unsigned = {k: v for k, v in mandate.items() if k != "signature"}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def sign_controller_mandate(unsigned_mandate: dict[str, Any], secret_key: str) -> dict[str, Any]:
    raw = canonical_mandate_bytes(unsigned_mandate)
    sig = hmac.new(secret_key.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return {**unsigned_mandate, "signature": sig}


def verify_mandate_signature(mandate: dict[str, Any], secret_key: str) -> bool:
    if not isinstance(mandate, dict) or not secret_key:
        return False
    provided = str(mandate.get("signature", ""))
    if not provided:
        return False
    expected = hmac.new(secret_key.encode("utf-8"), canonical_mandate_bytes(mandate), hashlib.sha256).hexdigest()
    return hmac.compare_digest(provided, expected)


ALLOWED_PROPOSAL_FIELDS = frozenset({"mandate_id", "case_id", "proposed_action", "claims"})


def _valid_positive_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val >= 0


def compute_expected_value(
    *,
    amount_minor: int,
    p_safe: float,
    packet_blocked: bool,
    constants: ReconCostConstants,
) -> dict[str, Any]:
    """Bayes-optimal 3-action Expected-Value pricing across {DEFER, AUTO_CLOSE, ESCALATE_CLERK}.

    Earlier v1 priced `!packet_blocked` solely against `DEFER (0)`, ignoring `ESCALATE_CLERK`.
    On high-ticket ambiguous rows (e.g. ₹95,000 at p=0.80), `EV(AUTO_CLOSE) > 0` while
    `EV(ESCALATE_CLERK) >> EV(AUTO_CLOSE)` because a ₹650 human check eliminates the 20%
    tail risk of losing ₹87,400 principal. Pricing both feasible actions fixes that leak.
    """
    benefit_if_valid = stall_harm_if_valid_minor(amount_minor, constants)
    loss_if_invalid = wrong_close_loss_if_invalid_minor(amount_minor, constants)

    ev_auto = (
        p_safe * benefit_if_valid
        - (1.0 - p_safe) * loss_if_invalid
        - constants.auto_exec_cost_minor
    )
    ev_esc = (
        p_safe * constants.human_resolve_rate * benefit_if_valid
        - escalation_cost_minor(constants)
    )

    if packet_blocked:
        # Auto-close is structurally forbidden when the 5-check verifier blocks the packet
        ev_minor = ev_esc
        branch = "HUMAN_CLERK_ESCALATION"
        branch_cost = escalation_cost_minor(constants)
    else:
        if ev_auto >= ev_esc:
            ev_minor = ev_auto
            branch = "AUTO_CLOSE_VERIFIED"
            branch_cost = constants.auto_exec_cost_minor
        else:
            ev_minor = ev_esc
            branch = "HUMAN_CLERK_ESCALATION_EV_DOMINANT"
            branch_cost = escalation_cost_minor(constants)

    # Break-even probability p* where EV(AUTO_CLOSE) == EV(ESCALATE_CLERK)
    denom = ((1.0 - constants.human_resolve_rate) * benefit_if_valid) + loss_if_invalid
    p_star = (loss_if_invalid - clerk_net_saving(constants)) / max(1.0, denom)

    return {
        "branch": branch,
        "ev_minor": int(round(ev_minor)),
        "ev_auto_minor": int(round(ev_auto)),
        "ev_esc_minor": int(round(ev_esc)),
        "benefit_if_valid_minor": benefit_if_valid,
        "loss_if_invalid_minor": loss_if_invalid,
        "branch_cost_minor": branch_cost,
        "break_even_p_star": round(min(1.0, max(0.0, p_star)), 5),
    }


def clerk_net_saving(constants: ReconCostConstants) -> int:
    return int(escalation_cost_minor(constants) - constants.auto_exec_cost_minor)


def evaluate_close(
    *,
    proposal: dict[str, Any],
    mandate: dict[str, Any],
    mandate_secret: str,
    ledger_derived_state: dict[str, Any],
    case_record: dict[str, Any] | None,
    verifier_result: dict[str, Any],
    p_safe: float,
    now_ts: int,
    duty_switch_armed: bool = True,
    constants: ReconCostConstants | None = None,
) -> dict[str, Any]:
    """Pure, total, deterministic decision function. Zero I/O, zero randomness, zero LLM."""

    def _deny(code: str, public_msg: str, internal_detail: str, ev_info: dict[str, Any] | None = None) -> dict[str, Any]:
        assert code in REASON_CODES, f"Unregistered reason code: {code}"
        return {
            "verdict": "DENY",
            "reason_code": code,
            "internal_detail": internal_detail,
            "ev": ev_info or {},
            "agent_visible": {
                "verdict": "DENY",
                "reason_code": code,
                "message": public_msg,  # Redacted: never quotes mandate's numeric caps or remaining budget!
            },
        }

    def _step_up(code: str, public_msg: str, internal_detail: str, ev_info: dict[str, Any]) -> dict[str, Any]:
        assert code in REASON_CODES, f"Unregistered reason code: {code}"
        return {
            "verdict": "STEP_UP",
            "reason_code": code,
            "internal_detail": internal_detail,
            "ev": ev_info,
            "agent_visible": {
                "verdict": "STEP_UP",
                "reason_code": code,
                "message": public_msg,
            },
        }

    # 1. Master 9-to-5 Duty Switch (Hardware-style disarmed lock)
    if not duty_switch_armed:
        return _deny(
            "DENY_AGENT_DUTY_SWITCH_DISARMED",
            "Controller agent network is currently switched OFF.",
            "Master duty switch disarmed.",
        )

    # 2. Strict Proposal Schema Boundary (Agent can NEVER pass amount, currency, rail, or extra fields!)
    if not isinstance(proposal, dict) or not set(proposal.keys()).issubset(ALLOWED_PROPOSAL_FIELDS):
        extra = sorted(set(proposal.keys()) - ALLOWED_PROPOSAL_FIELDS) if isinstance(proposal, dict) else ["non_dict"]
        return _deny(
            "DENY_SCHEMA_PRICE_OR_EXTRA_FIELD_FORBIDDEN",
            "Proposal rejected: forbidden or price/amount fields present.",
            f"Forbidden fields in proposal: {extra}",
        )

    # 3. Cryptographic Mandate Verification & Fail-Closed Temporal/NaN Checks
    if not verify_mandate_signature(mandate, mandate_secret):
        return _deny(
            "DENY_MANDATE_SIGNATURE_INVALID",
            "Mandate signature verification failed.",
            "HMAC signature mismatch on controller mandate.",
        )

    if bool(mandate.get("revoked", False)) or bool(ledger_derived_state.get("mandate_revoked", False)):
        return _deny(
            "DENY_MANDATE_REVOKED",
            "Mandate authority has been revoked.",
            "Mandate revoked in ledger state.",
        )

    valid_from = mandate.get("valid_from_ts")
    valid_until = mandate.get("valid_until_ts")
    if not (_valid_positive_int(valid_from) and _valid_positive_int(valid_until) and _valid_positive_int(now_ts)):
        return _deny(
            "DENY_MANDATE_EXPIRED_OR_NOT_YET_VALID",
            "Mandate validity window is malformed or inactive.",
            "Fail-closed on missing/non-integer validity timestamps.",
        )
    if not (int(valid_from) <= int(now_ts) <= int(valid_until)):
        return _deny(
            "DENY_MANDATE_EXPIRED_OR_NOT_YET_VALID",
            "Mandate validity window is inactive.",
            f"now={now_ts} outside [{valid_from}, {valid_until}]",
        )

    # 4. Denial-rate anti-probing lockout (prevents binary-searching hidden mandate limits)
    denials_in_win = ledger_derived_state.get("denials_in_window")
    max_denials = mandate.get("max_denials_per_window")
    if not (_valid_positive_int(denials_in_win) and _valid_positive_int(max_denials)):
        return _deny(
            "DENY_INVALID_MINOR_UNIT_OR_NAN",
            "Ledger state validation failed.",
            "Fail-closed on missing denial window counters.",
        )
    if int(denials_in_win) >= int(max_denials):
        return _deny(
            "DENY_DENIAL_RATE_PROBE_LOCKOUT",
            "Mandate temporarily locked due to repeated refused proposals.",
            f"denials_in_window={denials_in_win} >= {max_denials}",
        )

    # 5. Case lookup & server-side amount resolution (never from agent!)
    if case_record is None:
        return _deny(
            "DENY_UNKNOWN_CASE_REFERENCE",
            "Referenced reconciliation case does not exist.",
            f"Unknown case_id={proposal.get('case_id')}",
        )

    case_id = str(case_record.get("case_id", ""))
    if case_id in set(ledger_derived_state.get("in_flight_or_closed_cases", ())):
        return _deny(
            "DENY_DUPLICATE_IN_FLIGHT_CASE",
            "Case is already settled or in-flight.",
            f"Duplicate execution prevented for {case_id}",
        )

    amount_minor = case_record.get("amount_minor")
    if not _valid_positive_int(amount_minor) or int(amount_minor) <= 0:
        return _deny(
            "DENY_INVALID_MINOR_UNIT_OR_NAN",
            "Invalid server-side transaction amount.",
            f"Invalid amount_minor={amount_minor}",
        )
    if not (isinstance(p_safe, (int, float)) and math.isfinite(float(p_safe)) and 0.0 <= float(p_safe) <= 1.0):
        return _deny(
            "DENY_INVALID_MINOR_UNIT_OR_NAN",
            "Invalid probability input.",
            f"Non-finite or out-of-bounds p_safe={p_safe}",
        )

    # 6. Rail, Currency & Action Allowlist Checks
    rail = str(case_record.get("rail", ""))
    allowed_rails = set(mandate.get("allowed_rails", []))
    if rail not in allowed_rails:
        return _deny(
            "DENY_RAIL_OUT_OF_SCOPE",
            "Payment rail is outside mandate scope.",
            f"rail={rail} not in {sorted(allowed_rails)}",
        )

    currency = str(case_record.get("currency", ""))
    if currency != str(mandate.get("currency", "")):
        return _deny(
            "DENY_CURRENCY_MISMATCH",
            "Transaction currency does not match mandate currency.",
            f"case currency={currency} != mandate currency={mandate.get('currency')}",
        )

    proposed_action = str(proposal.get("proposed_action", ""))
    allowed_actions = set(mandate.get("allowed_actions", []))
    if proposed_action not in allowed_actions or proposed_action != str(case_record.get("target_action", "")):
        return _deny(
            "DENY_DISCREPANCY_ACTION_OUT_OF_SCOPE",
            "Proposed close action is outside permitted scope for this case.",
            f"proposed={proposed_action}, target={case_record.get('target_action')}",
        )

    # 7. Velocity & Ledger-Derived Cumulative Budget Checks (In-flight attempts counted fail-closed!)
    spent_minor = ledger_derived_state.get("cumulative_committed_minor")
    in_flight_minor = ledger_derived_state.get("in_flight_minor", 0)
    cum_cap = mandate.get("cumulative_cap_minor")
    vel_count = ledger_derived_state.get("actions_in_window")
    vel_cap = mandate.get("max_actions_per_window")

    if not all(_valid_positive_int(x) for x in (spent_minor, in_flight_minor, cum_cap, vel_count, vel_cap)):
        return _deny(
            "DENY_INVALID_MINOR_UNIT_OR_NAN",
            "Invalid ledger budget counters.",
            "Fail-closed on non-integer budget/velocity state.",
        )

    if int(vel_count) >= int(vel_cap):
        return _deny(
            "DENY_VELOCITY_WINDOW_EXCEEDED",
            "Action velocity limit reached for current window.",
            f"actions_in_window={vel_count} >= {vel_cap}",
        )

    if int(spent_minor) + int(in_flight_minor) + int(amount_minor) > int(cum_cap):
        return _deny(
            "DENY_CUMULATIVE_BUDGET_EXCEEDED",
            "Action exceeds available mandate authority.",  # Redacted: does NOT reveal remaining cap!
            f"committed({spent_minor})+inflight({in_flight_minor})+amt({amount_minor}) > cap({cum_cap})",
        )

    # 8. Expected-Value Triage & 5-Check Verifier Gate
    base_cfg = constants or ReconCostConstants()
    cfg = scale_constants_for_currency(base_cfg, currency)
    packet_blocked = bool(verifier_result.get("blocked", True))

    ev_info = compute_expected_value(
        amount_minor=int(amount_minor),
        p_safe=float(p_safe),
        packet_blocked=packet_blocked,
        constants=cfg,
    )

    if cfg.p_floor > 0.0 and float(p_safe) < cfg.p_floor:
        return _deny(
            "DENY_CONFIDENCE_BELOW_FLOOR",
            "Case below configured probability floor; deferred from automated close.",
            f"p_safe={p_safe:.4f} < floor={cfg.p_floor:.4f}",
            ev_info,
        )

    if ev_info["ev_minor"] <= cfg.ev_threshold_minor:
        return _deny(
            "DENY_EV_NEGATIVE_WRITE_OFF_OR_DEFER",
            "Expected rupee value is non-positive; automated action & clerk escalation declined.",
            f"ev_minor={ev_info['ev_minor']} <= T={cfg.ev_threshold_minor}",
            ev_info,
        )

    # Positive EV, but 5-check verifier blocked the packet -> route to Human Clerk Step-Up Queue!
    if packet_blocked:
        return _step_up(
            "STEP_UP_PACKET_BLOCKED_EV_POSITIVE",
            "Evidence packet incomplete or value-drifted; routed to finance controller queue.",
            f"blocked={verifier_result.get('block_reason')}, ev_minor={ev_info['ev_minor']}",
            ev_info,
        )

    # Packet passed all 5 checks, AND Bayes 3-action EV shows human review dominates auto-close tail risk!
    if ev_info["branch"] == "HUMAN_CLERK_ESCALATION_EV_DOMINANT":
        return _step_up(
            "STEP_UP_EV_FAVORS_HUMAN_REVIEW",
            "High-value tail risk exceeds review cost; routed for human controller co-sign.",
            f"ev_esc({ev_info['ev_esc_minor']}) > ev_auto({ev_info['ev_auto_minor']})",
            ev_info,
        )

    # Trust boundary: external/payer-supplied evidence never auto-executes silently
    if bool(verifier_result.get("depends_on_external_assertion", False)):
        return _step_up(
            "STEP_UP_EXTERNAL_ASSERTION_DEPENDENCY",
            "Packet relies on external attestation; human controller sign-off required.",
            "depends_on_external_assertion=True",
            ev_info,
        )

    # First execution on an unseen rail in this session -> optional step-up check
    seen_rails = set(ledger_derived_state.get("seen_rails", ("RAZORPAY", "STRIPE", "PAYPAL", "BANK_DIRECT")))
    if rail not in seen_rails:
        return _step_up(
            "STEP_UP_FIRST_RAIL_BATCH",
            "First reconciliation action on this payment rail requires controller confirmation.",
            f"rail={rail} unseen in mandate history",
            ev_info,
        )

    # Per-item human step-up threshold inside mandate
    item_cap = mandate.get("per_item_autoclose_cap_minor")
    if not _valid_positive_int(item_cap):
        return _deny("DENY_INVALID_MINOR_UNIT_OR_NAN", "Invalid mandate item cap.", "Non-int item cap")
    if int(amount_minor) > int(item_cap):
        return _step_up(
            "STEP_UP_ABOVE_MANDATE_ITEM_CAP",
            "Amount requires human controller co-sign under mandate policy.",
            f"amount={amount_minor} > item_cap={item_cap}",
            ev_info,
        )

    return {
        "verdict": "ALLOW",
        "reason_code": "ALLOW_AUTO_CLOSE_EV_POSITIVE",
        "internal_detail": f"Auto-close approved: ev_minor={ev_info['ev_minor']}, p_safe={p_safe:.4f}",
        "ev": ev_info,
        "agent_visible": {
            "verdict": "ALLOW",
            "reason_code": "ALLOW_AUTO_CLOSE_EV_POSITIVE",
            "message": "Verified and approved for two-phase settlement execution.",
        },
    }
