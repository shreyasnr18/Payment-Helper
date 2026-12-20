"""Stage 4: Deterministic 5-Check Artifact & Field Verifier (ZERO LLM / network imports).

Every claim produced by a drafter (Cloudflare SLM or deterministic stub) must be a
structured 4-tuple:
    {
      "artifact_id": str,
      "asserts_kind": str,
      "asserts_field": str,
      "asserts_value": int | str,
      "statement": str   # optional human prose, never trusted for verification
    }

The 5 deterministic checks:
  Check 1 (EXISTENCE):   `artifact_id` exists in the retrieved evidence set for this case.
  Check 2 (KIND_MATCH):  `asserts_kind` equals the artifact's actual `kind`.
  Check 3 (TEMPORAL):    `artifact.created_at <= case.window_cutoff_ts` (predates close cutoff).
  Check 4 (FIELD_VALUE): `asserts_field` is non-empty, present in `artifact.fields`, and its
                         value matches `asserts_value` exactly (can be toggled via
                         `RECON_FIELD_CHECK=off` solely to reproduce the 4-check vs 5-check ablation).
  Check 5 (COVERAGE):    After stripping any claim that failed Checks 1–4, the surviving
                         claims cover 100% of `required_artifacts` for `case.discrepancy_code`
                         in `rulebook/recon_rules.json` AND all required amount fields conserve
                         without upstream value drift. Failing Check 5 blocks the packet.

Trust boundary:
  Checks 1–4 prevent *model* fabrication. If an artifact carries `provenance != "system_feed"`
  (e.g. payer/merchant-typed UTR or uploaded claim), the verifier sets
  `depends_on_external_assertion = True` permanently on the packet and audit record.
"""

from __future__ import annotations

import os
from typing import Any


def retrieve_case_artifacts(case: dict[str, Any], rulebook: dict[str, Any]) -> list[dict[str, Any]]:
    """Stage 2: Pure dictionary lookup & filter (no LLM). Pulls only rulebook-relevant kinds."""
    code = str(case.get("discrepancy_code", ""))
    spec = rulebook["discrepancy_codes"].get(code)
    if not spec:
        return []
    allowed_kinds = {req["kind"] for req in spec["required_artifacts"]}
    return [a for a in case.get("artifacts", []) if a.get("kind") in allowed_kinds]


def verify_claim_packet(
    *,
    case: dict[str, Any],
    retrieved_artifacts: list[dict[str, Any]],
    drafted_claims: list[dict[str, Any]],
    rulebook: dict[str, Any],
    enforce_field_check: bool | None = None,
) -> dict[str, Any]:
    """Run all 5 deterministic checks on drafted claims. Pure function, zero side effects."""
    if enforce_field_check is None:
        enforce_field_check = os.getenv("RECON_FIELD_CHECK", "on").strip().lower() != "off"

    code = str(case.get("discrepancy_code", ""))
    spec = rulebook["discrepancy_codes"].get(code)
    if not spec:
        return {
            "blocked": True,
            "block_reason": "UNKNOWN_DISCREPANCY_CODE",
            "surviving_claims": [],
            "stripped_claims": list(drafted_claims),
            "counts": {"total": len(drafted_claims), "halluc_ref": 0, "temporal_stale": 0, "value_mismatch": 0, "unverifiable_format": 0},
            "completeness": 0.0,
            "missing_kinds": [],
            "depends_on_external_assertion": False,
        }

    art_by_id: dict[str, dict[str, Any]] = {str(a["artifact_id"]): a for a in retrieved_artifacts}
    cutoff_ts = int(case.get("window_cutoff_ts", 0))

    surviving: list[dict[str, Any]] = []
    stripped: list[dict[str, Any]] = []
    halluc_ref = 0
    temporal_stale = 0
    value_mismatch = 0
    unverifiable_fmt = 0

    for raw_claim in drafted_claims:
        if not isinstance(raw_claim, dict):
            unverifiable_fmt += 1
            stripped.append({"claim": raw_claim, "reason": "MALFORMED_CLAIM_OBJECT"})
            continue

        aid = str(raw_claim.get("artifact_id", "")).strip()
        akind = str(raw_claim.get("asserts_kind", "")).strip()
        afield = str(raw_claim.get("asserts_field", "")).strip()
        aval = raw_claim.get("asserts_value", None)

        # Check 1: Artifact existence in retrieved set
        art = art_by_id.get(aid)
        if art is None:
            halluc_ref += 1
            stripped.append({**raw_claim, "strip_reason": "CHECK1_ARTIFACT_NOT_FOUND"})
            continue

        # Check 2: Kind match
        if akind != str(art.get("kind", "")):
            halluc_ref += 1
            stripped.append({**raw_claim, "strip_reason": "CHECK2_KIND_MISMATCH"})
            continue

        # Check 3: Temporal validity (artifact created on or before settlement cutoff)
        if int(art.get("created_at", cutoff_ts + 1)) > cutoff_ts:
            temporal_stale += 1
            stripped.append({**raw_claim, "strip_reason": "CHECK3_POST_CUTOFF_TIMESTAMP"})
            continue

        # Check 4: Exact field-level scalar value check
        if enforce_field_check:
            if not afield or aval is None:
                unverifiable_fmt += 1
                stripped.append({**raw_claim, "strip_reason": "CHECK4_UNVERIFIABLE_NO_FIELD"})
                continue
            fields_map = art.get("fields", {})
            if afield not in fields_map or str(fields_map[afield]) != str(aval):
                value_mismatch += 1
                stripped.append({**raw_claim, "strip_reason": "CHECK4_FIELD_VALUE_MISMATCH"})
                continue

        surviving.append(
            {
                "artifact_id": aid,
                "asserts_kind": akind,
                "asserts_field": afield,
                "asserts_value": aval,
                "provenance": str(art.get("provenance", "system_feed")),
                "statement": str(raw_claim.get("statement", f"{akind}.{afield} == {aval}")),
            }
        )

    # Cross-artifact conservation check on surviving claims (e.g. bill_amount_paise == captured_paise)
    surviving_by_kind: dict[str, list[dict[str, Any]]] = {}
    for c in surviving:
        surviving_by_kind.setdefault(c["asserts_kind"], []).append(c)

    # Verify upstream conservation across matched monetary legs when applicable
    conservation_failed = False
    if "erp_bill_record" in surviving_by_kind and "gateway_capture_log" in surviving_by_kind:
        bill_vals = {str(c["asserts_value"]) for c in surviving_by_kind["erp_bill_record"] if c["asserts_field"] == "bill_amount_paise"}
        cap_vals = {str(c["asserts_value"]) for c in surviving_by_kind["gateway_capture_log"] if c["asserts_field"] == "captured_paise"}
        if enforce_field_check and bill_vals and cap_vals and bill_vals.isdisjoint(cap_vals):
            conservation_failed = True

    if "fee_tax_schedule" in surviving_by_kind and "bank_settlement_utr" in surviving_by_kind and code == "RCN_03_SETTLEMENT_FEE_TAX_NET":
        exp_vals = {str(c["asserts_value"]) for c in surviving_by_kind["fee_tax_schedule"] if c["asserts_field"] == "net_expected_paise"}
        bnk_vals = {str(c["asserts_value"]) for c in surviving_by_kind["bank_settlement_utr"] if c["asserts_field"] == "bank_credited_paise"}
        if enforce_field_check and exp_vals and bnk_vals and exp_vals.isdisjoint(bnk_vals):
            conservation_failed = True

    # Check 5: Rulebook coverage across required artifact kinds
    req_kinds = [req["kind"] for req in spec["required_artifacts"]]
    covered_kinds = [k for k in req_kinds if k in surviving_by_kind]
    missing_kinds = [k for k in req_kinds if k not in surviving_by_kind]
    completeness = round(len(covered_kinds) / max(1, len(req_kinds)), 4)

    # Determine whether system-only artifacts cover the rulebook without external assertions
    system_only_kinds = {
        k
        for k, clist in surviving_by_kind.items()
        if any(c.get("provenance") == "system_feed" for c in clist)
    }
    depends_on_external = not all(k in system_only_kinds for k in covered_kinds) and len(covered_kinds) > 0

    blocked = (len(missing_kinds) > 0) or conservation_failed
    if conservation_failed:
        block_reason = "CHECK5_CROSS_ARTIFACT_AMOUNT_DRIFT"
    elif missing_kinds:
        block_reason = f"CHECK5_INCOMPLETE_COVERAGE:{','.join(missing_kinds)}"
    else:
        block_reason = "NONE"

    return {
        "blocked": blocked,
        "block_reason": block_reason,
        "surviving_claims": surviving,
        "stripped_claims": stripped,
        "counts": {
            "total": len(drafted_claims),
            "surviving": len(surviving),
            "halluc_ref": halluc_ref,
            "temporal_stale": temporal_stale,
            "value_mismatch": value_mismatch,
            "unverifiable_format": unverifiable_fmt,
        },
        "completeness": completeness,
        "missing_kinds": missing_kinds,
        "conservation_failed": conservation_failed,
        "depends_on_external_assertion": depends_on_external,
    }
