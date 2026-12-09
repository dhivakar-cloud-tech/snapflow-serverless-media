"""
SnapFlow - List / Status / Delete Lambda (API Gateway HTTP API -> Read Lambda -> DynamoDB)
Handles:
  - GET /api/images          (User uploads + shared PUBLIC_DEFAULT showcase items)
  - GET /api/images/{id}     (Single image status polling)
  - DELETE /api/images/{id}  (Deletes user's own upload; blocks deleting PUBLIC_DEFAULT)
"""

import json
import os
from decimal import Decimal

PUBLIC_DEFAULT_USER = "PUBLIC_DEFAULT"


def _json_default(obj):
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    raise TypeError(f"Type {type(obj)} not serializable")


def _resp(status_code: int, body: dict):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, default=_json_default),
    }


def lambda_handler(event, context):
    import boto3
    from boto3.dynamodb.conditions import Key

    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(os.environ["DDB_TABLE_NAME"])

    req_ctx = event.get("requestContext", {})
    method = req_ctx.get("http", {}).get("method", "GET").upper()
    claims = req_ctx.get("authorizer", {}).get("jwt", {}).get("claims", {})
    user_id = claims.get("sub") or claims.get("email") or "demo-user"

    path_params = event.get("pathParameters") or {}
    image_id = path_params.get("image_id")

    if method == "DELETE" and image_id:
        existing = table.get_item(Key={"user_id": user_id, "image_id": image_id}).get("Item")
        if not existing:
            return _resp(403, {"detail": "Default showcase images cannot be deleted"})
        table.delete_item(Key={"user_id": user_id, "image_id": image_id})
        return _resp(200, {"deleted": True, "image_id": image_id})

    if image_id:
        item = table.get_item(Key={"user_id": user_id, "image_id": image_id}).get("Item")
        if not item:
            item = table.get_item(Key={"user_id": PUBLIC_DEFAULT_USER, "image_id": image_id}).get("Item")
        if not item:
            return _resp(404, {"detail": "Image not found"})
        return _resp(200, item)

    user_resp = table.query(KeyConditionExpression=Key("user_id").eq(user_id))
    user_items = sorted(
        user_resp.get("Items", []),
        key=lambda x: x.get("created_at", 0),
        reverse=True,
    )

    default_resp = table.query(KeyConditionExpression=Key("user_id").eq(PUBLIC_DEFAULT_USER))
    default_items = sorted(
        default_resp.get("Items", []),
        key=lambda x: x.get("filename", ""),
    )

    return _resp(200, {"items": user_items + default_items})
