"""Payment Helper Operations CLI: reset ledger, verify hash chain, and package Lambda zip."""

from __future__ import annotations

import argparse
import json
import os
import zipfile

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))


def cmd_reset(_args: argparse.Namespace) -> None:
    from lambda_handler import get_controller

    ctrl = get_controller()
    ctrl.ledger.reset_for_clean_session()
    print(json.dumps({"status": "reset_to_genesis", "chain_entries": 0}, indent=2))


def cmd_verify_chain(_args: argparse.Namespace) -> None:
    from lambda_handler import get_controller

    ctrl = get_controller()
    res = ctrl.ledger.verify_chain()
    print(json.dumps(res, indent=2))
    if not res["valid"]:
        raise SystemExit(1)


def cmd_package_lambda(args: argparse.Namespace) -> None:
    out_zip = os.path.join(ROOT_DIR, args.out)
    include_files = [
        "lambda_handler.py",
        "server.py",
        "recovery_model_app.py",
        "mcp_server.py",
        "ledgerconnect/__init__.py",
        "ledgerconnect/models.py",
        "ledgerconnect/inhouse_ai.py",
        "ledgerconnect/resilience.py",
        "ledgerconnect/untrusted.py",
        "ledgerconnect/recon_classifier.py",
        "ledgerconnect/recon_verifier.py",
        "ledgerconnect/recon_policy.py",
        "ledgerconnect/rail_adapters.py",
        "ledgerconnect/recon_ledger.py",
        "ledgerconnect/slm_drafter.py",
        "ledgerconnect/recon_controller.py",
        "ledgerconnect/voice_rag.py",
        "ledgerconnect/camera_rag.py",
        "ledgerconnect/live_telemetry.py",
        "ledgerconnect/security_gateway.py",
        "ledgerconnect/dsa_structures.py",
        "ledgerconnect/dynamo_store.py",
        "ledgerconnect/webhook_guard.py",
        "ledgerconnect/payment_recovery.py",
        "ledgerconnect/api_key_manager.py",
        "ledgerconnect/rail_bridge.py",
        "ledgerconnect/sql_analytics.py",
        "ledgerconnect/distributed_orchestrator.py",
        "rulebook/recon_rules.json",
        "rulebook/voice_commands.json",
        "ml_brain/recon_model.json",
        "ml_brain/recon_calibration_report.json",
        "data/live_queue.jsonl",
        "data/eval_results.json",
    ]
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in include_files:
            abs_p = os.path.join(ROOT_DIR, rel)
            if not os.path.isfile(abs_p):
                raise FileNotFoundError(f"Missing required file: {rel}")
            zf.write(abs_p, arcname=rel)
        web_dir = os.path.join(ROOT_DIR, "web")
        for r, _dirs, files in os.walk(web_dir):
            for fn in files:
                fp = os.path.join(r, fn)
                zf.write(fp, arcname=os.path.relpath(fp, ROOT_DIR))

    kb = round(os.path.getsize(out_zip) / 1024.0, 2)
    print(f"Packaged clean AWS Lambda zip -> {out_zip} ({kb} KB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Payment Helper CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("reset", help="Reset ledger back to empty GENESIS").set_defaults(func=cmd_reset)
    sub.add_parser("verify-chain", help="Verify SHA-256 ledger chain").set_defaults(func=cmd_verify_chain)
    p_pkg = sub.add_parser("package-lambda", help="Build zip to upload in AWS Lambda Console")
    p_pkg.add_argument("--out", default="payment_helper_lambda.zip")
    p_pkg.set_defaults(func=cmd_package_lambda)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
