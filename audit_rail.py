"""Read-only terminal auditor comparing one ledger trace against external payment rail record.

Usage:
    python audit_rail.py <trace_id> [--narrate]

Exit codes:
    0 -> 7 of 7 fields MATCH
    1 -> Field MISMATCH detected
    2 -> NOT_COMPARED (trace has no settled external rail record)

The verdict and exit code are computed by pure deterministic code BEFORE `--narrate` runs.
"""

from __future__ import annotations

import argparse
import sys

from ledgerconnect.recon_controller import ReconControllerPlane


def main() -> int:
    p = argparse.ArgumentParser(description="7-field read-only payment rail trace auditor.")
    p.add_argument("trace_id", help="Ledger trace_id to audit")
    p.add_argument("--narrate", action="store_true", help="Append non-evidentiary SLM summary after verdict")
    p.add_argument("--db", default="recon_controller.db", help="Ledger SQLite path")
    args = p.parse_args()

    plane = ReconControllerPlane(db_path=args.db)
    res = plane.audit_trace(args.trace_id, narrate=args.narrate)

    print(f"Rail audit of trace {args.trace_id}")
    print("Read-only check across 7 canonical fields. Nothing written to ledger or payment rail.\n")
    if res["fields"]:
        print(f"  {'field':<22} {'ledger':<26} {'rail':<26} result")
        for f in res["fields"]:
            print(f"  {f['field']:<22} {f['ledger']:<26} {f['rail']:<26} {f['result']}")
        print(f"\nOverall: {res['overall']}. {res['matched_count']} of {res['total_fields']} fields agree.")
    else:
        print("Overall: NOT_COMPARED (no settled external rail execution on this trace).")

    if args.narrate and "narration_not_evidence" in res:
        print("\nNarration, not evidence")
        print("  Written by a model from the values above. Not part of the verdict and cannot change exit code.")
        print(f"  | {res['narration_not_evidence']}")

    return int(res["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
