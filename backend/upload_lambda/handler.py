"""
SnapFlow - Upload Lambda (API Gateway HTTP API -> Upload Lambda)
Validates the authenticated user (Cognito JWT claims), creates a PENDING item
in DynamoDB with 7-day TTL, and returns a 5-minute S3 Pre-Signed PUT URL.
"""

import json
import os
import time
import uuid

TTL_DAYS = 7


def lambda_handler(event, context):
    import boto3

    s3 = boto3.client("s3")
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(os.environ["DDB_TABLE_NAME"])
    raw_bucket = os.environ["RAW_BUCKET"]

    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    user_id = claims.get("sub", "demo-user")

    body = json.loads(event.get("body") or "{}")
    filename = os.path.basename(body.get("filename", "image.jpg"))
    content_type = body.get("content_type", "image/jpeg")
    selected_variants = body.get("variants", ["thumb_300", "medium_800", "web_1080"])

    image_id = f"sf_{uuid.uuid4().hex[:10]}"
    raw_key = f"raw/{user_id}/{image_id}/{filename}"
    now = int(time.time())
    expires_at = now + (TTL_DAYS * 86400)

    table.put_item(
        Item={
            "user_id": user_id,
            "image_id": image_id,
            "filename": filename,
            "raw_key": raw_key,
            "status": "PENDING",
            "selected_variants": selected_variants,
            "created_at": now,
            "expires_at": expires_at,
        }
    )

    upload_url = s3.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": raw_bucket,
            "Key": raw_key,
            "ContentType": content_type,
        },
        ExpiresIn=300,
    )

    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(
            {
                "image_id": image_id,
                "upload_url": upload_url,
                "raw_key": raw_key,
                "status": "PENDING",
                "expires_at": expires_at,
            }
        ),
    }
