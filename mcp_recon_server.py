"""Local Model Context Protocol (MCP) Server over stdio for Finance Controller Agents.

Any MCP client (Claude Desktop, Claude Code, MCP Inspector) can connect via:
    python mcp_recon_server.py

Strict narrow tool schemas:
  - `list_discrepancies(limit)` -> read-only queue summary
  - `inspect_case(case_id)`     -> retrieved artifacts with payer notes fenced inside `<untrusted_payer_content>`
  - `propose_close(case_id, proposed_action, claims)` -> NO price, NO currency, NO rail, NO mandate field!
    Extra fields are strictly rejected. Routes directly through `evaluate_close()` + 5-check verifier.
  - `verify_ledger()`           -> walks the append-only SHA-256 chain from seq #1.
  - Human step-up approvals (`resolve_stepup_exception`) are deliberately NOT exposed as an MCP tool!
"""

from __future__ import annotations

import json
import sys
from typing import Any

from ledgerconnect.recon_controller import ReconControllerPlane
from ledgerconnect.recon_verifier import retrieve_case_artifacts
from ledgerconnect.untrusted import wrap_untrusted_block

MCP_TOOLS = [
    {
        "name": "list_discrepancies",
        "description": "List pending settlement discrepancies in the queue (read-only).",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 50}},
            "additionalProperties": False,
        },
    },
    {
        "name": "inspect_case",
        "description": "Read rulebook-relevant evidence artifacts for one case_id.",
        "inputSchema": {
            "type": "object",
            "properties": {"case_id": {"type": "string"}},
            "required": ["case_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "propose_close",
        "description": "Propose a close action with structured artifact claims. Price, currency, rail, and mandate fields are forbidden.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "case_id": {"type": "string"},
                "proposed_action": {"type": "string"},
                "claims": {"type": "array"},
            },
            "required": ["case_id", "proposed_action", "claims"],
            "additionalProperties": False,
        },
    },
    {
        "name": "verify_ledger",
        "description": "Walk the hash-chained ledger and verify every payload and link hash.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


def handle_mcp_call(plane: ReconControllerPlane, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(args, dict):
        return {"error": "INVALID_ARGS"}

    if tool_name == "list_discrepancies":
        if set(args.keys()) - {"limit"}:
            return {"error": "EXTRA_FIELDS_FORBIDDEN"}
        lim = max(1, min(50, int(args.get("limit", 15))))
        snap = plane.dashboard_snapshot()
        return {"cases": snap["queue_preview"][:lim]}

    if tool_name == "inspect_case":
        if set(args.keys()) != {"case_id"}:
            return {"error": "EXTRA_FIELDS_FORBIDDEN"}
        cid = str(args["case_id"])
        c = plane._cases.get(cid)
        if not c:
            return {"error": "CASE_NOT_FOUND"}
        arts = retrieve_case_artifacts(c, plane.rulebook)
        fenced_note, _ = wrap_untrusted_block("untrusted_payer_content", c.get("untrusted_payer_note", ""))
        return {
            "case_id": cid,
            "discrepancy_code": c["discrepancy_code"],
            "target_action": c["target_action"],
            "retrieved_artifacts": arts,
            "untrusted_payer_note": fenced_note,
        }

    if tool_name == "propose_close":
        allowed = {"case_id", "proposed_action", "claims"}
        if not set(args.keys()).issubset(allowed):
            return {
                "verdict": "DENY",
                "reason_code": "DENY_SCHEMA_PRICE_OR_EXTRA_FIELD_FORBIDDEN",
                "message": "Extra or price/currency/mandate fields are strictly refused by MCP boundary.",
            }
        cid = str(args.get("case_id", ""))
        c = plane._cases.get(cid)
        curr = str(c.get("currency", "INR")) if c else "INR"
        mid = plane._mandates[curr]["mandate_id"]
        proposal = {
            "mandate_id": mid,
            "case_id": cid,
            "proposed_action": str(args.get("proposed_action", "")),
            "claims": args.get("claims", []),
        }
        _, res = plane.run_single_case(cid, custom_proposal=proposal)
        # Return only redacted agent_visible decision + trace_id (never internal mandate caps!)
        return {
            "trace_id": res.get("trace_id", ""),
            "verdict": res.get("verdict"),
            "reason_code": res.get("reason_code"),
            "agent_visible": res.get("agent_visible", {"verdict": res.get("verdict"), "reason_code": res.get("reason_code")}),
        }

    if tool_name == "verify_ledger":
        if args:
            return {"error": "EXTRA_FIELDS_FORBIDDEN"}
        return plane.ledger.verify_chain()

    return {"error": f"UNKNOWN_TOOL:{tool_name}"}


def main() -> None:
    plane = ReconControllerPlane()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        req_id = msg.get("id")
        method = msg.get("method", "")
        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "recon-finance-controller-mcp", "version": "1.0.0"},
                },
            }
        elif method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}
        elif method == "tools/call":
            params = msg.get("params", {})
            out = handle_mcp_call(plane, str(params.get("name", "")), params.get("arguments", {}))
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}]},
            }
        else:
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {}}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
