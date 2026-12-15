import hmac
import json
import time
import hashlib
import urllib.request
import boto3

# PASTE YOUR REAL LAMBDA FUNCTION URL BELOW:
WEBHOOK_URL = "https://s2phkclcil544stqjrkir4qkdu0rsocy.lambda-url.us-east-1.on.aws/"
WEBHOOK_SECRET = b"sentinel_super_secret_2026"
RAG_READY_BUCKET = "sentinel-kyc-verified"

s3 = boto3.client("s3")
dynamodb = boto3.resource("dynamodb")
audit_table = dynamodb.Table("document-audit-logs")

def send_signed_webhook(payload: dict):
    raw_body = json.dumps(payload)
    sig = hmac.new(WEBHOOK_SECRET, raw_body.encode("utf-8"), hashlib.sha256).hexdigest()
    req = urllib.request.Request(
        WEBHOOK_URL,
        data=raw_body.encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Sentinel-Signature": sig}
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))

print("\n=== TEST 1: Pre-Flight Binary Tamper Catch ($0.00 AI Cost) ===")
fake_photoshop_bytes = b"\xff\xd8\xff\xe0" + b"Adobe Photoshop CS6" + (b"\x00" * 3000)
s3.put_object(
    Bucket=RAG_READY_BUCKET,
    Key="test_tampered_pan.jpg",
    Body=fake_photoshop_bytes,
    Metadata={"merchant_id": "MCH_FAKE_01", "business_name": "Fake Traders", "claimed_entity": "INDIVIDUAL"}
)
time.sleep(7)
res1 = audit_table.get_item(Key={"file_id": "DECISION#MCH_FAKE_01"}).get("Item", {})
print("DynamoDB Verdict:", res1.get("settlement_status"), "| Reasons:", res1.get("reason_codes"), "| Tokens Saved:", res1.get("llm_tokens_saved"))

print("\n=== TEST 2: Live Settlement Webhook & Sleeper Bust-Out Catch ===")
audit_table.put_item(Item={
    "file_id": "DECISION#MCH_BAKERY_99",
    "timestamp": int(time.time()),
    "merchant_id": "MCH_BAKERY_99",
    "declared_avg_ticket_inr": 1000,
    "settlement_status": "SETTLEMENT_ACTIVE",
    "risk_score": 12
})

normal_txn = send_signed_webhook({"event_id": f"EVT_NORM_{int(time.time())}", "merchant_id": "MCH_BAKERY_99", "amount_inr": 1200})
print("Normal Rs. 1,200 Transaction ->", normal_txn)

bustout_txn = send_signed_webhook({"event_id": f"EVT_BUST_{int(time.time())}", "merchant_id": "MCH_BAKERY_99", "amount_inr": 49500})
print("Bust-Out Rs. 49,500 Spike ->", bustout_txn)
