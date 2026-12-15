import os
import sys
import hmac
import json
import time
import hashlib
import boto3

dynamodb = boto3.resource("dynamodb")
control_table = dynamodb.Table("sentinel-control-plane")
audit_table = dynamodb.Table("document-audit-logs")

ANTI_AI_SECRET = b"deadman_watchdog_key_2026"

def pulse_heartbeat(ttl_seconds=3600):
    expires_at = int(time.time()) + ttl_seconds
    sig = hmac.new(ANTI_AI_SECRET, f"ALIVE:{expires_at}".encode("utf-8"), hashlib.sha256).hexdigest()
    control_table.put_item(Item={
        "control_key": "ANTI_AI_HEARTBEAT",
        "expires_at": expires_at,
        "hmac_sig": sig
    })
    print(f"[ANTI-AI HEARTBEAT] Active lease issued for {ttl_seconds}s (expires_at={expires_at})")

def set_mode(merchant_id, mode):
    control_table.put_item(Item={
        "control_key": f"MERCHANT_CONTROL#{merchant_id}",
        "mode": mode,
        "updated_at": int(time.time())
    })
    print(f"[OPERATOR SWITCH] Merchant {merchant_id} set to -> {mode}")

def verify_chain():
    items = audit_table.scan().get("Items", [])
    chained = sorted([i for i in items if "prev_hash" in i and "entry_hash" in i], key=lambda x: int(x["timestamp"]))
    if not chained:
        print("[AUDIT CHAIN] No chained webhook transactions yet.")
        return

    for idx, item in enumerate(chained):
        payload = json.dumps({
            "event_id": item["file_id"].replace("TXN#", ""),
            "merchant_id": item["merchant_id"],
            "amount_inr": float(item["amount_inr"]),
            "action": item["action"],
            "reason_code": item["reason_code"]
        }, sort_keys=True)
        expected = hashlib.sha256(f"{item['prev_hash']}:{payload}".encode("utf-8")).hexdigest()
        if expected != item["entry_hash"]:
            print(f"[BREACH ALERT] Tampered row detected at {item['file_id']}!")
            return
        if idx > 0 and item["prev_hash"] != chained[idx - 1]["entry_hash"]:
            print(f"[BREACH ALERT] Deleted row detected before {item['file_id']}!")
            return

    print(f"[AUDIT CHAIN VERIFIED] All {len(chained)} live transactions cryptographically intact.")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "--heartbeat":
        pulse_heartbeat(int(sys.argv[2]) if len(sys.argv) > 2 else 3600)
    elif cmd == "--lockdown":
        set_mode(sys.argv[2], "LOCKDOWN")
    elif cmd == "--shadow":
        set_mode(sys.argv[2], "SHADOW_CONTAINMENT")
    elif cmd == "--normal":
        set_mode(sys.argv[2], "NORMAL")
    elif cmd == "--verify-chain":
        verify_chain()
    else:
        print("Usage: python control_switch.py [--heartbeat | --lockdown <MCH> | --shadow <MCH> | --normal <MCH> | --verify-chain]")
