import os
import hmac
import json
import time
import hashlib
import urllib.request
from io import BytesIO
from PIL import Image, ImageDraw
import boto3

# 1. PASTE YOUR REAL LAMBDA FUNCTION URL BELOW:
WEBHOOK_URL = "https://s2phkclcil544stqjrkir4qkdu0rsocy.lambda-url.us-east-1.on.aws/"
WEBHOOK_SECRET = b"sentinel_super_secret_2026"
ANTI_AI_SECRET = b"deadman_watchdog_key_2026"
KYC_BUCKET = "sentinel-kyc-verified"

# 2. MATCH THIS TO THE NAME ON YOUR sample_clean_pan IMAGE:
CLEAN_PAN_HOLDER_NAME = "SPECIMEN_CARD_NAME_HERE"
CLEAN_PAN_FILENAME = "sample_clean_pan.jpg"  # change to .png if it's a PNG file

s3 = boto3.client("s3")
dynamodb = boto3.resource("dynamodb")
audit_table = dynamodb.Table("document-audit-logs")
control_table = dynamodb.Table("sentinel-control-plane")

def generate_fabricated_pan(name: str, pan: str) -> bytes:
    """Generates a crude synthetic PAN card image to test Gemini visual forgery detection."""
    img = Image.new("RGB", (850, 540), color=(215, 232, 245))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 850, 85], fill=(28, 63, 128))
    draw.text((30, 20), "INCOME TAX DEPARTMENT   |   GOVT. OF INDIA", fill=(255, 255, 255))
    draw.text((250, 125), f"Permanent Account Number:  {pan}", fill=(15, 25, 60))
    draw.text((250, 175), f"Name:  {name.upper()}", fill=(20, 20, 20))
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()

def send_webhook(payload: dict):
    raw_body = json.dumps(payload)
    sig = hmac.new(WEBHOOK_SECRET, raw_body.encode("utf-8"), hashlib.sha256).hexdigest()
    req = urllib.request.Request(
        WEBHOOK_URL,
        data=raw_body.encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Sentinel-Signature": sig}
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        return json.loads(resp.read().decode("utf-8"))

# Ensure fresh Dead-Man's Heartbeat is active
exp = int(time.time()) + 3600
hb_sig = hmac.new(ANTI_AI_SECRET, f"ALIVE:{exp}".encode("utf-8"), hashlib.sha256).hexdigest()
control_table.put_item(Item={"control_key": "ANTI_AI_HEARTBEAT", "expires_at": exp, "hmac_sig": hb_sig})

run_tag = int(time.time()) % 10000

print("\n=================================================================")
print("SCENARIO 1: Authentic Specimen PAN -> Full Gemini VLM Approval + Live Settlement")
print("=================================================================")
mch1 = f"MCH_VERIFIED_{run_tag:04d}"
with open(CLEAN_PAN_FILENAME, "rb") as f:
    clean_pan_bytes = f.read()

s3.put_object(
    Bucket=KYC_BUCKET, Key=f"live_{mch1}.jpg", Body=clean_pan_bytes,
    Metadata={
        "merchant_id": mch1, "business_name": CLEAN_PAN_HOLDER_NAME,
        "claimed_entity": "INDIVIDUAL", "bank_account": f"ICIC0004521_{run_tag:04d}",
        "device_ip": f"49.207.11.{run_tag % 250}", "declared_avg_ticket_inr": "1000"
    }
)
print(f"Uploaded {CLEAN_PAN_FILENAME} to S3 -> Waiting 9s for Gemini Vision + Entity Graph...")
time.sleep(9)
d1 = audit_table.get_item(Key={"file_id": f"DECISION#{mch1}"}).get("Item", {})
print(f"KYC Verdict   : {d1.get('settlement_status')} | Risk Score: {d1.get('risk_score')} | Reasons: {d1.get('reason_codes')}")
print(f"AI Summary    : {d1.get('audit_summary')}")
txn1 = send_webhook({"event_id": f"PAY_{mch1}_1", "merchant_id": mch1, "amount_inr": 1200})
print(f"Live Txn Rs.1200 -> {txn1}")

print("\n=================================================================")
print("SCENARIO 2: Visual Forgery Attack (Synthetic/Fabricated Font & Layout)")
print("=================================================================")
mch2 = f"MCH_FORGED_{run_tag:04d}"
forged_bytes = generate_fabricated_pan("Vikram Malhotra", f"ABCPM{run_tag:04d}R")
s3.put_object(
    Bucket=KYC_BUCKET, Key=f"live_{mch2}.jpg", Body=forged_bytes,
    Metadata={
        "merchant_id": mch2, "business_name": "Vikram Malhotra",
        "claimed_entity": "INDIVIDUAL", "bank_account": f"HDFC0009911_{run_tag:04d}",
        "device_ip": "106.51.72.14", "declared_avg_ticket_inr": "15000"
    }
)
time.sleep(9)
d2 = audit_table.get_item(Key={"file_id": f"DECISION#{mch2}"}).get("Item", {})
print(f"KYC Verdict   : {d2.get('settlement_status')} | Risk Score: {d2.get('risk_score')} | Reasons: {d2.get('reason_codes')}")
print(f"AI Summary    : {d2.get('audit_summary')}")

print("\n=================================================================")
print("SCENARIO 3: Coordinated Mule Ring (Authentic PAN, Shared Bank Account With Scenario 1)")
print("=================================================================")
mch3 = f"MCH_MULE_LINK_{run_tag:04d}"
s3.put_object(
    Bucket=KYC_BUCKET, Key=f"live_{mch3}.jpg", Body=clean_pan_bytes,
    Metadata={
        "merchant_id": mch3, "business_name": CLEAN_PAN_HOLDER_NAME,
        "claimed_entity": "INDIVIDUAL", "bank_account": f"ICIC0004521_{run_tag:04d}",  # SAME BANK AS MCH1!
        "device_ip": "115.99.20.88", "declared_avg_ticket_inr": "2000"
    }
)
time.sleep(9)
d3 = audit_table.get_item(Key={"file_id": f"DECISION#{mch3}"}).get("Item", {})
print(f"KYC Verdict   : {d3.get('settlement_status')} | Risk Score: {d3.get('risk_score')} | Reasons: {d3.get('reason_codes')}")

print("\n=================================================================")
print("SCENARIO 4: Air-Gapped Anti-AI Shadow Containment Trap")
print("=================================================================")
control_table.put_item(Item={"control_key": f"MERCHANT_CONTROL#{mch1}", "mode": "SHADOW_CONTAINMENT", "updated_at": int(time.time())})
shadow_resp = send_webhook({"event_id": f"PAY_{mch1}_SHADOW", "merchant_id": mch1, "amount_inr": 900})
print(f"What Compromised AI/Attacker Sees : {shadow_resp}  <-- Fake 200 OK Illusion!")
real_row = audit_table.get_item(Key={"file_id": f"TXN#PAY_{mch1}_SHADOW"}).get("Item", {})
print(f"What Real DynamoDB Ledger Wrote   : Action={real_row.get('action')} | Reason={real_row.get('reason_code')}")
