import json
import boto3
from decimal import Decimal

dynamodb = boto3.resource("dynamodb")
audit_table = dynamodb.Table("document-audit-logs")

class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)

items = audit_table.scan(Limit=50).get("Items", [])
decisions = [i for i in items if i["file_id"].startswith("DECISION#")][:6]
txns = sorted([i for i in items if i["file_id"].startswith("TXN#")], key=lambda x: int(x.get("timestamp", 0)))[-8:]

with open("live_trace.json", "w") as f:
    json.dump({"decisions": decisions, "transactions": txns}, f, indent=2, cls=DecimalEncoder)

print(f"Exported {len(decisions)} real KYC decisions & {len(txns)} hash-chained webhooks to live_trace.json!")
