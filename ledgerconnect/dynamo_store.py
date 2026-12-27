import json
import os
from decimal import Decimal
import boto3

TABLE_NAME = os.getenv("RECON_DDB_TABLE", "payment-helper-cases").strip()
REGION = os.getenv("AWS_REGION", "us-east-1").strip()


def _table():
    return boto3.resource("dynamodb", region_name=REGION).Table(TABLE_NAME)


def _to_dynamo(obj):
    return json.loads(json.dumps(obj, default=str), parse_float=Decimal)


def _from_dynamo(obj):
    if isinstance(obj, list):
        return [_from_dynamo(i) for i in obj]
    if isinstance(obj, dict):
        return {k: _from_dynamo(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    return obj


def save_case(case: dict) -> dict:
    cid = str(case.get("case_id") or "").strip()
    if not cid:
        return {"saved": False, "reason": "missing_case_id"}
    item = _to_dynamo(case)
    item["case_id"] = cid
    _table().put_item(Item=item)
    return {"saved": True, "case_id": cid, "store": "dynamodb"}


def load_all_cases(limit: int = 200) -> list[dict]:
    resp = _table().scan(Limit=limit)
    items = resp.get("Items", [])
    return [_from_dynamo(i) for i in items]
