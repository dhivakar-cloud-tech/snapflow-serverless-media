"""
SnapFlow - Worker Lambda (ZIP-based Python 3.12 + Pillow)
Triggered by Amazon SQS (from S3 ObjectCreated events) in AWS,
or invoked directly by local_server.py during local testing.
Supports SQS partial batch failure reporting (ReportBatchItemFailures).
"""

import io
import json
import os
import time
from pathlib import Path
from typing import Dict, Any, Tuple
from urllib.parse import unquote_plus
from PIL import Image, ImageOps

VARIANTS = [
    ("thumb_300", "Thumbnail 300px", 300),
    ("medium_800", "Medium 800px", 800),
    ("web_1080", "Web HD 1080px", 1080),
]


def resize_image_bytes(raw_bytes: bytes, selected_variants=None) -> Tuple[Dict[str, Any], Tuple[int, int]]:
    with Image.open(io.BytesIO(raw_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        orig_w, orig_h = img.size

        results = {}
        active = set(selected_variants) if selected_variants else {v[0] for v in VARIANTS}

        for key, label, max_width in VARIANTS:
            if key not in active:
                continue
            copy_img = img.copy()
            if orig_w > max_width:
                ratio = max_width / float(orig_w)
                new_h = max(1, int(orig_h * ratio))
                copy_img = copy_img.resize((max_width, new_h), Image.Resampling.LANCZOS)
            w, h = copy_img.size

            buf = io.BytesIO()
            copy_img.save(buf, format="WEBP", quality=84, method=4)
            out_bytes = buf.getvalue()
            results[key] = {
                "key": key,
                "label": label,
                "width": w,
                "height": h,
                "size_bytes": len(out_bytes),
                "format": "WEBP",
                "bytes": out_bytes,
            }

    return results, (orig_w, orig_h)


def process_local_file(
    raw_path: Path,
    processed_dir: Path,
    image_id: str,
    selected_variants=None,
) -> Dict[str, Any]:
    raw_bytes = raw_path.read_bytes()
    variants_data, (orig_w, orig_h) = resize_image_bytes(raw_bytes, selected_variants)

    out_dir = processed_dir / image_id
    out_dir.mkdir(parents=True, exist_ok=True)

    saved_variants = []
    for key, info in variants_data.items():
        filename = f"{key}.webp"
        dest = out_dir / filename
        dest.write_bytes(info["bytes"])
        saved_variants.append({
            "key": key,
            "label": info["label"],
            "width": info["width"],
            "height": info["height"],
            "size_bytes": info["size_bytes"],
            "format": info["format"],
            "cdn_path": f"/cdn/processed/{image_id}/{filename}",
        })

    return {
        "orig_width": orig_w,
        "orig_height": orig_h,
        "orig_size_bytes": len(raw_bytes),
        "variants": saved_variants,
        "processed_at": int(time.time()),
    }


def lambda_handler(event, context):
    import boto3

    s3 = boto3.client("s3")
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(os.environ["DDB_TABLE_NAME"])
    processed_bucket = os.environ["PROCESSED_BUCKET"]
    cdn_domain = os.environ.get("CLOUDFRONT_DOMAIN", "").rstrip("/")

    batch_item_failures = []

    for record in event.get("Records", []):
        msg_id = record.get("messageId")
        try:
            body = json.loads(record["body"])
            for s3_rec in body.get("Records", []):
                raw_bucket = s3_rec["s3"]["bucket"]["name"]
                raw_key = unquote_plus(s3_rec["s3"]["object"]["key"])

                parts = raw_key.split("/")
                if len(parts) < 4:
                    continue
                user_id, image_id = parts[1], parts[2]

                obj = s3.get_object(Bucket=raw_bucket, Key=raw_key)
                raw_bytes = obj["Body"].read()

                variants_data, (orig_w, orig_h) = resize_image_bytes(raw_bytes)
                saved_variants = []

                for key, info in variants_data.items():
                    out_key = f"processed/{user_id}/{image_id}/{key}.webp"
                    s3.put_object(
                        Bucket=processed_bucket,
                        Key=out_key,
                        Body=info["bytes"],
                        ContentType="image/webp",
                        CacheControl="public, max-age=31536000, immutable",
                    )
                    cdn_path = f"/{out_key}"
                    saved_variants.append({
                        "key": key,
                        "label": info["label"],
                        "width": info["width"],
                        "height": info["height"],
                        "size_bytes": info["size_bytes"],
                        "format": "WEBP",
                        "cdn_path": cdn_path,
                        "cdn_url": f"https://{cdn_domain}{cdn_path}" if cdn_domain else cdn_path,
                    })

                table.update_item(
                    Key={"user_id": user_id, "image_id": image_id},
                    UpdateExpression=(
                        "SET #st = :ready, stage = :stage, orig_width = :ow, orig_height = :oh, "
                        "orig_size_bytes = :os, variants = :v, processed_at = :pa"
                    ),
                    ExpressionAttributeNames={"#st": "status"},
                    ExpressionAttributeValues={
                        ":ready": "READY",
                        ":stage": 4,
                        ":ow": orig_w,
                        ":oh": orig_h,
                        ":os": len(raw_bytes),
                        ":v": saved_variants,
                        ":pa": int(time.time()),
                    },
                )
        except Exception as exc:
            print(f"Failed processing SQS record {msg_id}: {exc}")
            if msg_id:
                batch_item_failures.append({"itemIdentifier": msg_id})

    return {"batchItemFailures": batch_item_failures}
