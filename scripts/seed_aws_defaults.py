"""
SnapFlow - Seed 6 Shared Default Earth & Space Showcase Images on AWS
Run automatically by GitHub Actions after terraform apply (or manually via CLI).
"""

import os
import sys
import time
from pathlib import Path
import boto3

ROOT_DIR = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT_DIR / "sample_images"
sys.path.insert(0, str(ROOT_DIR / "backend" / "worker_lambda"))
from handler import resize_image_bytes  # noqa: E402

PUBLIC_DEFAULT_USER = "PUBLIC_DEFAULT"
DEFAULT_SEED_FILES = [
    "01_earth_from_orbit.jpg",
    "02_milky_way_mountains.jpg",
    "03_aurora_borealis_fjord.jpg",
    "04_deep_space_nebula.jpg",
    "05_saturn_rings_cosmos.jpg",
    "06_himalayan_sunrise.jpg",
]


def main():
    region = os.environ.get("AWS_REGION", "ap-southeast-2")
    processed_bucket = os.environ["PROCESSED_BUCKET"]
    ddb_table_name = os.environ["DDB_TABLE_NAME"]
    cdn_domain = os.environ.get("CLOUDFRONT_DOMAIN", "").rstrip("/")

    s3 = boto3.client("s3", region_name=region)
    ddb = boto3.resource("dynamodb", region_name=region)
    table = ddb.Table(ddb_table_name)

    now = int(time.time())
    for idx, fname in enumerate(DEFAULT_SEED_FILES, start=1):
        src = SAMPLE_DIR / fname
        if not src.exists():
            print(f"Skipping missing sample image: {fname}")
            continue

        image_id = f"sf_default_{idx:02d}"
        raw_bytes = src.read_bytes()
        variants_data, (orig_w, orig_h) = resize_image_bytes(raw_bytes)
        saved_variants = []

        for key, info in variants_data.items():
            out_key = f"processed/{PUBLIC_DEFAULT_USER}/{image_id}/{key}.webp"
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

        table.put_item(
            Item={
                "user_id": PUBLIC_DEFAULT_USER,
                "image_id": image_id,
                "filename": fname,
                "status": "READY",
                "stage": 4,
                "is_default": True,
                "created_at": now - (100 - idx),
                "orig_width": orig_w,
                "orig_height": orig_h,
                "orig_size_bytes": len(raw_bytes),
                "variants": saved_variants,
                "processed_at": now,
            }
        )
        print(f"Seeded default showcase image: {fname} ({image_id})")


if __name__ == "__main__":
    main()
