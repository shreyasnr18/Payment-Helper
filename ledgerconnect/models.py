"""Core domain models, integer minor-unit currency formatting (INR/USD), and SHA-256 ledger hashing."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
import hashlib
import json
from typing import Any

GENESIS_HASH = "0" * 64
SUPPORTED_CURRENCIES = {"INR", "USD"}
SUPPORTED_REGIONS = {"IN", "US"}
VALID_PAYOUT_MODES = {"IMPS", "UPI", "NEFT", "RTGS", "ACH", "WIRE"}


class Decision(str, Enum):
    ALLOW = "ALLOW"
    HOLD = "HOLD"
    BLOCK = "BLOCK"


class ExecutionState(str, Enum):
    IN_FLIGHT = "IN_FLIGHT"
    EXECUTED = "EXECUTED"
    ESCROW_HELD = "ESCROW_HELD"
    BLOCKED = "BLOCKED"
    HOLD_RELEASED = "HOLD_RELEASED"
    HOLD_REVERSED = "HOLD_REVERSED"
    GATEWAY_TIMEOUT_PENDING_RECON = "GATEWAY_TIMEOUT_PENDING_RECON"


def require_int_minor(value: Any, field_name: str = "amount_minor", allow_zero: bool = False) -> int:
    """Validate exact integer minor units (paise for INR, cents for USD). Rejects floats & booleans."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_name} must be an exact integer in minor units (paise/cents).")
    if allow_zero and value < 0:
        raise ValueError(f"{field_name} must be >= 0.")
    if not allow_zero and value <= 0:
        raise ValueError(f"{field_name} must be > 0.")
    return value


def require_positive_int_paise(value: Any, field_name: str = "amount_paise") -> int:
    return require_int_minor(value, field_name=field_name, allow_zero=False)


def format_money(minor_units: int, currency: str = "INR") -> str:
    """Format integer minor units as ₹1,23,456.78 (INR) or $1,234.56 (USD)."""
    curr = currency.upper()
    sign = "-" if minor_units < 0 else ""
    abs_val = abs(int(minor_units))
    major, rem = divmod(abs_val, 100)

    if curr == "USD":
        return f"{sign}${major:,}.{rem:02d}"

    s = str(major)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        s = ",".join(reversed(groups)) + "," + last3
    return f"{sign}₹{s}.{rem:02d}"


def format_inr(paise: int) -> str:
    return format_money(paise, "INR")


def sha256_hex(data: bytes | str) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


@dataclass(frozen=True)
class BrandWorkspace:
    """User-created universal company configuration (starts empty; populated strictly by end user)."""

    brand_id: str
    company_name: str
    industry: str
    region: str               # "IN" or "US"
    currency: str             # "INR" or "USD"
    brand_tone: str           # "formal_b2b" | "friendly_retail" | "direct_value" | "premium_editorial"
    target_audience: str
    marketing_budget_minor: int
    min_margin_pct: float
    max_discount_pct: float
    delivery_base_minor: int
    delivery_per_unit_minor: int
    gateway_fee_pct: float
    bulk_approval_threshold_minor: int
    available_balance_minor: int
    escrow_held_minor: int
    subscription_plan: str    # "STARTER" | "GROWTH_PRO" | "ENTERPRISE"
    created_at_ms: int

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["marketing_budget_fmt"] = format_money(self.marketing_budget_minor, self.currency)
        d["available_balance_fmt"] = format_money(self.available_balance_minor, self.currency)
        d["escrow_held_fmt"] = format_money(self.escrow_held_minor, self.currency)
        d["bulk_threshold_fmt"] = format_money(self.bulk_approval_threshold_minor, self.currency)
        return d


@dataclass(frozen=True)
class CatalogItem:
    """Universal product or raw material SKU entered by the merchant."""

    sku_id: str
    brand_id: str
    name: str
    unit_label: str
    cost_minor: int
    price_minor: int
    competitor_price_minor: int
    stock_qty: int
    units_sold_7d: int
    checkout_attempts_7d: int
    failed_payments_7d: int
    days_in_stock: int
    tags: str
    storefront_section: str = "STANDARD"
    recommended_price_minor: int = 0
    is_archived: bool = False  # Soft-delete flag (PDF 1 #38)

    def to_dict(self, currency: str = "INR") -> dict[str, Any]:
        d = asdict(self)
        rec = self.recommended_price_minor or self.price_minor
        d["cost_fmt"] = format_money(self.cost_minor, currency)
        d["price_fmt"] = format_money(self.price_minor, currency)
        d["recommended_price_fmt"] = format_money(rec, currency)
        d["competitor_price_fmt"] = (
            format_money(self.competitor_price_minor, currency) if self.competitor_price_minor > 0 else "—"
        )
        return d


@dataclass(frozen=True)
class PolicyDoc:
    """Merchant-authored support/delivery/warranty rule indexed by TF-IDF."""

    doc_id: str
    brand_id: str
    title: str
    content: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class MerchantProfile:
    """Projection used by Crew 6 (Pre-Settlement Payout & Transaction Risk Guard)."""

    merchant_id: str
    business_name: str
    category: str
    available_balance_paise: int
    escrow_held_paise: int
    ewma_ticket_paise: int
    std_ticket_paise: int
    baseline_txns_per_10m: float
    daily_payout_cap_paise: int
    currency: str = "INR"
    kyc_tier: str = "VERIFIED_TIER_1"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["available_balance_inr"] = format_money(self.available_balance_paise, self.currency)
        d["escrow_held_inr"] = format_money(self.escrow_held_paise, self.currency)
        d["ewma_ticket_inr"] = format_money(self.ewma_ticket_paise, self.currency)
        return d


@dataclass(frozen=True)
class FundAccount:
    fund_account_id: str
    merchant_id: str
    beneficiary_name: str
    account_type: str
    account_fingerprint: str
    masked_destination: str
    ifsc_or_handle: str
    created_at_ms: int
    verified_penny_drop: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PayoutIntent:
    idempotency_key: str
    merchant_id: str
    fund_account_id: str
    amount_paise: int
    mode: str
    purpose: str
    narration: str

    def validate(self) -> None:
        if not self.idempotency_key or len(self.idempotency_key.strip()) < 4:
            raise ValueError("idempotency_key must be at least 4 characters.")
        if not self.merchant_id:
            raise ValueError("merchant_id is required.")
        if not self.fund_account_id:
            raise ValueError("fund_account_id is required.")
        require_int_minor(self.amount_paise, "amount_paise")
        if self.mode not in VALID_PAYOUT_MODES:
            raise ValueError(f"mode must be one of {sorted(VALID_PAYOUT_MODES)}.")


@dataclass(frozen=True)
class LedgerEntry:
    seq: int
    prev_hash: str
    entry_hash: str
    event_type: str
    payout_id: str
    idempotency_key: str
    merchant_id: str
    fund_account_id: str
    amount_paise: int
    fee_paise: int
    gst_paise: int
    mode: str
    decision: str
    execution_state: str
    p_fraud_bps: int
    expected_loss_allow_paise: int
    expected_cost_hold_paise: int
    payload_sha256: str
    created_at_ms: int
    reason_codes: list[str] = field(default_factory=list)
    gateway_ref: str = ""
    approval_id: str = ""
    currency: str = "INR"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["amount_inr"] = format_money(self.amount_paise, self.currency)
        d["expected_loss_allow_inr"] = format_money(self.expected_loss_allow_paise, self.currency)
        d["expected_cost_hold_inr"] = format_money(self.expected_cost_hold_paise, self.currency)
        d["p_fraud"] = round(self.p_fraud_bps / 10000.0, 4)
        return d


def compute_ledger_hash(
    *,
    seq: int,
    prev_hash: str,
    event_type: str,
    payout_id: str,
    idempotency_key: str,
    merchant_id: str,
    fund_account_id: str,
    amount_paise: int,
    fee_paise: int,
    gst_paise: int,
    mode: str,
    decision: str,
    execution_state: str,
    p_fraud_bps: int,
    expected_loss_allow_paise: int,
    expected_cost_hold_paise: int,
    payload_sha256: str,
    created_at_ms: int,
) -> str:
    """Full-row canonical SHA-256 hash using exact integers (zero float/Decimal drift)."""
    canonical_tuple = (
        f"v3|seq={int(seq)}|prev={prev_hash}|type={event_type}|payout={payout_id}|"
        f"idemp={idempotency_key}|merch={merchant_id}|fa={fund_account_id}|"
        f"amt={int(amount_paise)}|fee={int(fee_paise)}|gst={int(gst_paise)}|"
        f"mode={mode}|dec={decision}|state={execution_state}|pbps={int(p_fraud_bps)}|"
        f"eloss={int(expected_loss_allow_paise)}|ecost={int(expected_cost_hold_paise)}|"
        f"psha={payload_sha256}|ts={int(created_at_ms)}"
    )
    return sha256_hex(canonical_tuple)
