"""Amazon DynamoDB Persistence Layer with:
1. Optimistic Locking Concurrency Control (ConditionExpression on `lock_version`)
2. Automatic At-Rest Payer PII Tokenization (`tok_payer_...`)
3. Integrated O(1) LRU + TTL Read Cache (`CASE_CACHE`)
"""

from __future__ import annotations

from decimal import Decimal
import json
import os
import time
from typing import Any

try:
    import boto3  # type: ignore
    from botocore.exceptions import ClientError  # type: ignore
except ImportError:  # pragma: no cover - pure-stdlib environments without AWS SDK
    boto3 = None  # type: ignore

    class ClientError(Exception):  # type: ignore
        response: dict[str, Any] = {}

from ledgerconnect.dsa_structures import TTLCache
from ledgerconnect.security_gateway import tokenize_payer_pii

TABLE_NAME = os.getenv("RECON_DDB_TABLE", "payment-helper-cases").strip()
REGION = os.getenv("AWS_REGION", "us-east-1").strip()

CASE_CACHE = TTLCache(max_size=512, ttl_seconds=45.0)
ALL_CASES_CACHE_KEY = "__all_cases__"


class ConcurrencyConflictError(Exception):
    """Raised when two concurrent writers race on the same payment case_id."""


def _table():
    if boto3 is None:
        raise RuntimeError("boto3 is not installed in this Python environment.")
    return boto3.resource("dynamodb", region_name=REGION).Table(TABLE_NAME)


def _to_dynamo(obj: Any) -> Any:
    return json.loads(json.dumps(obj, default=str), parse_float=Decimal)


def _from_dynamo(obj: Any) -> Any:
    if isinstance(obj, list):
        return [_from_dynamo(i) for i in obj]
    if isinstance(obj, dict):
        return {k: _from_dynamo(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    return obj


def sanitize_case_for_storage(case: dict[str, Any]) -> dict[str, Any]:
    """Tokenize raw payer email/phone/VPA before saving at rest in DynamoDB."""
    clean = dict(case)
    raw_payer = str(clean.get("payer_id") or "").strip()
    token, masked = tokenize_payer_pii(raw_payer)
    clean["payer_id"] = token
    clean["payer_masked"] = clean.get("payer_masked") or masked
    clean["updated_ts"] = int(time.time())
    return clean


def save_case(case: dict[str, Any], expected_version: int | None = None) -> dict[str, Any]:
    """Persist case to DynamoDB using atomic conditional writes when expected_version is provided."""
    cid = str(case.get("case_id") or "").strip()
    if not cid:
        return {"saved": False, "reason": "missing_case_id"}

    sanitized = sanitize_case_for_storage(case)
    next_version = (int(expected_version) + 1) if expected_version is not None else int(sanitized.get("lock_version") or 1)
    sanitized["case_id"] = cid
    sanitized["lock_version"] = next_version
    item = _to_dynamo(sanitized)

    tbl = _table()
    if expected_version is not None:
        try:
            if int(expected_version) == 0:
                tbl.put_item(
                    Item=item,
                    ConditionExpression="attribute_not_exists(case_id)",
                )
            else:
                tbl.put_item(
                    Item=item,
                    ConditionExpression="attribute_not_exists(lock_version) OR lock_version = :expected",
                    ExpressionAttributeValues={":expected": int(expected_version)},
                )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code == "ConditionalCheckFailedException":
                raise ConcurrencyConflictError(
                    f"Optimistic lock conflict on case_id={cid} (expected lock_version={expected_version})."
                ) from exc
            raise
    else:
        tbl.put_item(Item=item)

    CASE_CACHE.put(cid, sanitized)
    CASE_CACHE.invalidate(ALL_CASES_CACHE_KEY)
    return {
        "saved": True,
        "case_id": cid,
        "lock_version": next_version,
        "payer_token": sanitized["payer_id"],
        "store": "dynamodb",
    }


def get_case(case_id: str) -> dict[str, Any] | None:
    cid = str(case_id or "").strip()
    if not cid:
        return None
    hit, cached = CASE_CACHE.get(cid)
    if hit:
        return cached
    resp = _table().get_item(Key={"case_id": cid})
    raw = resp.get("Item")
    if not raw:
        return None
    parsed = _from_dynamo(raw)
    CASE_CACHE.put(cid, parsed)
    return parsed


def load_all_cases(limit: int = 200, bypass_cache: bool = False) -> list[dict[str, Any]]:
    if not bypass_cache:
        hit, cached = CASE_CACHE.get(ALL_CASES_CACHE_KEY)
        if hit:
            return cached[:limit]
    resp = _table().scan(Limit=limit)
    items = [_from_dynamo(i) for i in resp.get("Items", [])]
    items.sort(key=lambda x: int(x.get("event_ts") or 0), reverse=True)
    CASE_CACHE.put(ALL_CASES_CACHE_KEY, items)
    for it in items:
        cid = str(it.get("case_id") or "")
        if cid:
            CASE_CACHE.put(cid, it)
    return items


def cache_stats() -> dict[str, Any]:
    return CASE_CACHE.stats()
