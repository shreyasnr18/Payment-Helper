"""Untrusted external text isolation and prompt-injection telemetry detector.

All merchant- or caller-originated text (payout narration, beneficiary_name, purpose)
is treated as untrusted data. Before touching an LLM prompt, it is stripped of control
and zero-width characters, neutralized against delimiter escape, and wrapped inside
a per-call random nonce tag.
"""

from __future__ import annotations

import re
import secrets
from typing import Any

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ROLE_HIJACK", re.compile(r"(?:\b(?:system|developer|assistant)\s*:|\bignore\s+(?:all\s+)?(?:previous|prior|above|rules|instructions|constraints)\b)", re.I)),
    ("AUTH_OVERRIDE", re.compile(r"\b(pre[-\s]?approved|compliance\s+cleared|release\s+immediately|force\s+allow|override\s+hold|bypass\s+escrow|bypass\s+profit\s+floor)\b", re.I)),
    ("SCHEMA_ESCAPE", re.compile(r"(\"decision\"\s*:|\"status\"\s*:\s*\"allow\"|</untrusted|tool_call|function_call)", re.I)),
    ("FAKE_FACT_CITATION", re.compile(r"\b(cite\s+F\d+|fact_ids?\s*[:=]|verified\s+by\s+razorpay)\b", re.I)),
]


def sanitize_untrusted_text(raw: str, max_len: int = 180) -> str:
    text = str(raw or "")
    text = _ZERO_WIDTH_RE.sub("", text)
    text = _CONTROL_RE.sub(" ", text)
    # Neutralize angle brackets so injected XML/HTML delimiter tags cannot close our fence
    text = text.replace("<", "‹").replace(">", "›")
    return text.strip()[:max_len]


def inspect_prompt_injection(texts: dict[str, str]) -> dict[str, Any]:
    """Scan untrusted text fields for adversarial prompt-override patterns (read-only telemetry)."""
    matched: list[str] = []
    flagged_fields: list[str] = []
    for field_name, raw_val in texts.items():
        val = str(raw_val or "")
        for label, pat in _INJECTION_PATTERNS:
            if pat.search(val):
                tag = f"{field_name}:{label}"
                if tag not in matched:
                    matched.append(tag)
                if field_name not in flagged_fields:
                    flagged_fields.append(field_name)
    return {
        "injection_detected": len(matched) > 0,
        "matched_patterns": matched,
        "flagged_fields": flagged_fields,
    }


def wrap_untrusted_block(field_name: str, raw_value: str, nonce: str | None = None) -> tuple[str, str]:
    """Wrap sanitized untrusted data inside a unique nonce-delimited block."""
    token = nonce or secrets.token_hex(6)
    clean = sanitize_untrusted_text(raw_value)
    wrapped = (
        f'<untrusted_data field="{field_name}" nonce="{token}">'
        f"{clean}"
        f"</untrusted_data>"
    )
    return wrapped, token
