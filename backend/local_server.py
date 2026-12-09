"""
SnapFlow - Local Development Server (Zero AWS Credentials Needed)
Simulates the complete SnapFlow AWS architecture locally on Windows/macOS/Linux:
  - Amazon Cognito User Pool (local_storage/cognito_users.json with PBKDF2-SHA256 password hashing)
  - API Gateway HTTP API (/api/auth/signup, /api/auth/login, /api/upload-url, /api/images)
  - Private S3 Raw Bucket (Direct PUT to /local-s3-raw/{image_id}/{filename})
  - Amazon SQS Standard Queue + Background Worker Thread
  - Worker Lambda (real Pillow image resizing from worker_lambda/handler.py)
  - DynamoDB (local_storage/dynamodb_table.json with 7-day TTL + shared PUBLIC_DEFAULT showcase items)
  - CloudFront OAC (serves processed WebP assets from /cdn/processed/...)

Run from project root:
    python backend/local_server.py
"""

import hashlib
import hmac
import json
import os
import queue
import secrets
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, Any, List, Optional

from fastapi import FastAPI, HTTPException, Request, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
SAMPLE_IMAGES_DIR = ROOT_DIR / "sample_images"
STORAGE_DIR = ROOT_DIR / "local_storage"
RAW_DIR = STORAGE_DIR / "raw"
PROCESSED_DIR = STORAGE_DIR / "processed"
DB_FILE = STORAGE_DIR / "dynamodb_table.json"
USERS_FILE = STORAGE_DIR / "cognito_users.json"

for d in (RAW_DIR, PROCESSED_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Import the real Worker Lambda Pillow processor
sys.path.insert(0, str(ROOT_DIR / "backend" / "worker_lambda"))
from handler import process_local_file  # noqa: E402

TTL_DAYS = 7
PUBLIC_DEFAULT_USER = "PUBLIC_DEFAULT"
DEFAULT_SEED_FILES = [
    "01_earth_from_orbit.jpg",
    "02_milky_way_mountains.jpg",
    "03_aurora_borealis_fjord.jpg",
    "04_deep_space_nebula.jpg",
    "05_saturn_rings_cosmos.jpg",
    "06_himalayan_sunrise.jpg",
]

DB_LOCK = threading.Lock()
USERS_LOCK = threading.Lock()
SQS_QUEUE: "queue.Queue[Dict[str, Any]]" = queue.Queue()


# ---- Local Cognito User Pool (PBKDF2-SHA256 Password Storage) ----
def _hash_password(password: str, salt: Optional[str] = None) -> tuple[str, str]:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 100_000)
    return dk.hex(), salt_hex


def _verify_password(password: str, expected_hash: str, salt_hex: str) -> bool:
    computed, _ = _hash_password(password, salt_hex)
    return hmac.compare_digest(computed, expected_hash)


def _load_users() -> Dict[str, Any]:
    if not USERS_FILE.exists():
        return {"users": {}}
    try:
        return json.loads(USERS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"users": {}}


def _save_users(data: Dict[str, Any]) -> None:
    USERS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _seed_demo_user() -> None:
    """Seeds one default demo account (dhivakar@snapflow.io / demo1234) on first run."""
    with USERS_LOCK:
        data = _load_users()
        if "dhivakar@snapflow.io" not in data["users"]:
            pw_hash, salt = _hash_password("demo1234")
            data["users"]["dhivakar@snapflow.io"] = {
                "email": "dhivakar@snapflow.io",
                "name": "Dhivakar",
                "password_hash": pw_hash,
                "salt": salt,
                "created_at": int(time.time()),
            }
            _save_users(data)


# ---- Local DynamoDB Table ----
def _load_db() -> Dict[str, Any]:
    if not DB_FILE.exists():
        return {"items": {}}
    try:
        return json.loads(DB_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"items": {}}


def _save_db(data: Dict[str, Any]) -> None:
    DB_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _upsert_item(image_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
    with DB_LOCK:
        db = _load_db()
        item = db["items"].get(image_id, {})
        item.update(updates)
        db["items"][image_id] = item
        _save_db(db)
        return item


def _get_item(image_id: str) -> Optional[Dict[str, Any]]:
    with DB_LOCK:
        db = _load_db()
        return db["items"].get(image_id)


def _list_items(user_id: str) -> List[Dict[str, Any]]:
    with DB_LOCK:
        db = _load_db()
        now = int(time.time())
        user_items = [
            item
            for item in db["items"].values()
            if item.get("user_id") == user_id and item.get("expires_at", now + 1) > now
        ]
        user_items.sort(key=lambda x: x.get("created_at", 0), reverse=True)

        default_items = [
            item
            for item in db["items"].values()
            if item.get("user_id") == PUBLIC_DEFAULT_USER
        ]
        default_items.sort(key=lambda x: x.get("filename", ""))
        return user_items + default_items


def _delete_item(image_id: str) -> bool:
    with DB_LOCK:
        db = _load_db()
        if image_id in db["items"]:
            del db["items"][image_id]
            _save_db(db)
            return True
        return False


def seed_default_gallery() -> None:
    """
    Pre-processes 6 curated Earth & Space images from sample_images/ into
    PUBLIC_DEFAULT showcase records so every user sees a populated Gallery on login.
    """
    if not SAMPLE_IMAGES_DIR.exists():
        return

    now = int(time.time())
    for idx, fname in enumerate(DEFAULT_SEED_FILES, start=1):
        src_path = SAMPLE_IMAGES_DIR / fname
        if not src_path.exists():
            continue
        image_id = f"sf_default_{idx:02d}"
        existing = _get_item(image_id)
        if existing and (PROCESSED_DIR / image_id / "web_1080.webp").exists():
            continue

        result = process_local_file(
            raw_path=src_path,
            processed_dir=PROCESSED_DIR,
            image_id=image_id,
            selected_variants=["thumb_300", "medium_800", "web_1080"],
        )
        _upsert_item(
            image_id,
            {
                "user_id": PUBLIC_DEFAULT_USER,
                "image_id": image_id,
                "filename": fname,
                "content_type": "image/jpeg",
                "status": "READY",
                "stage": 4,
                "is_default": True,
                "created_at": now - (100 - idx),
                "orig_width": result["orig_width"],
                "orig_height": result["orig_height"],
                "orig_size_bytes": result["orig_size_bytes"],
                "variants": result["variants"],
                "processed_at": result["processed_at"],
            },
        )


def _sqs_worker_loop():
    """Simulates Amazon SQS polling -> ZIP-based Python Worker Lambda."""
    while True:
        job = SQS_QUEUE.get()
        image_id = job["image_id"]
        raw_path = Path(job["raw_path"])
        selected_variants = job.get("selected_variants")

        try:
            _upsert_item(image_id, {"status": "QUEUED", "stage": 2})
            time.sleep(0.7)

            _upsert_item(image_id, {"status": "PROCESSING", "stage": 3})
            time.sleep(0.8)

            result = process_local_file(
                raw_path=raw_path,
                processed_dir=PROCESSED_DIR,
                image_id=image_id,
                selected_variants=selected_variants,
            )

            _upsert_item(
                image_id,
                {
                    "status": "READY",
                    "stage": 4,
                    "orig_width": result["orig_width"],
                    "orig_height": result["orig_height"],
                    "orig_size_bytes": result["orig_size_bytes"],
                    "variants": result["variants"],
                    "processed_at": result["processed_at"],
                },
            )
        except Exception as exc:
            _upsert_item(
                image_id,
                {
                    "status": "FAILED_DLQ",
                    "stage": 3,
                    "error": str(exc),
                },
            )
        finally:
            SQS_QUEUE.task_done()


_seed_demo_user()
seed_default_gallery()
worker_thread = threading.Thread(target=_sqs_worker_loop, daemon=True)
worker_thread.start()

app = FastAPI(title="SnapFlow Local Dev Server")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LoginRequest(BaseModel):
    email: str
    password: str


class SignupRequest(BaseModel):
    name: str = ""
    email: str
    password: str


class UploadUrlRequest(BaseModel):
    filename: str
    content_type: str = "image/jpeg"
    variants: List[str] = ["thumb_300", "medium_800", "web_1080"]


def _extract_user(authorization: Optional[str]) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Cognito JWT token")
    token = authorization.replace("Bearer ", "").strip().lower()
    if not token:
        raise HTTPException(status_code=401, detail="Invalid token")
    with USERS_LOCK:
        users = _load_users().get("users", {})
        if token not in users:
            raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    return token


@app.post("/api/auth/signup")
def cognito_signup(payload: SignupRequest):
    email = payload.email.strip().lower()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    if len(payload.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    display_name = payload.name.strip() or email.split("@")[0].replace(".", " ").title()

    with USERS_LOCK:
        data = _load_users()
        if email in data["users"]:
            raise HTTPException(status_code=409, detail="An account with this email already exists. Please sign in.")
        pw_hash, salt = _hash_password(payload.password)
        data["users"][email] = {
            "email": email,
            "name": display_name,
            "password_hash": pw_hash,
            "salt": salt,
            "created_at": int(time.time()),
        }
        _save_users(data)

    return {
        "token": email,
        "user": {
            "email": email,
            "name": display_name,
            "provider": "Amazon Cognito (Local User DB)",
        },
    }


@app.post("/api/auth/login")
def cognito_login(payload: LoginRequest):
    email = payload.email.strip().lower()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Enter a valid email address.")

    with USERS_LOCK:
        data = _load_users()
        user = data["users"].get(email)

    if not user:
        raise HTTPException(status_code=401, detail="No account found for this email. Click 'Sign up' to create one.")
    if not _verify_password(payload.password, user["password_hash"], user["salt"]):
        raise HTTPException(status_code=401, detail="Incorrect password. Please try again.")

    return {
        "token": email,
        "user": {
            "email": user["email"],
            "name": user["name"],
            "provider": "Amazon Cognito (Local User DB)",
        },
    }


@app.post("/api/upload-url")
def create_presigned_upload_url(
    payload: UploadUrlRequest,
    authorization: Optional[str] = Header(default=None),
):
    user_id = _extract_user(authorization)
    safe_name = os.path.basename(payload.filename) or "image.jpg"
    image_id = f"sf_{uuid.uuid4().hex[:10]}"
    now = int(time.time())
    expires_at = now + (TTL_DAYS * 86400)

    item = {
        "user_id": user_id,
        "image_id": image_id,
        "filename": safe_name,
        "content_type": payload.content_type,
        "status": "PENDING",
        "stage": 1,
        "is_default": False,
        "selected_variants": payload.variants or ["thumb_300", "medium_800", "web_1080"],
        "created_at": now,
        "expires_at": expires_at,
        "variants": [],
    }
    _upsert_item(image_id, item)

    return {
        "image_id": image_id,
        "upload_url": f"/local-s3-raw/{image_id}/{safe_name}",
        "status": "PENDING",
        "expires_at": expires_at,
    }


@app.put("/local-s3-raw/{image_id}/{filename}")
async def receive_direct_s3_upload(image_id: str, filename: str, request: Request):
    """Simulates direct browser PUT to Private S3 Raw Bucket + S3->SQS Event Notification."""
    item = _get_item(image_id)
    if not item:
        raise HTTPException(status_code=404, detail="Pre-signed upload target not found")

    raw_bytes = await request.body()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty file payload")

    dest_dir = RAW_DIR / image_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    raw_path = dest_dir / os.path.basename(filename)
    raw_path.write_bytes(raw_bytes)

    _upsert_item(
        image_id,
        {
            "status": "UPLOADED",
            "stage": 1,
            "orig_size_bytes": len(raw_bytes),
        },
    )

    SQS_QUEUE.put(
        {
            "image_id": image_id,
            "raw_path": str(raw_path),
            "selected_variants": item.get("selected_variants"),
        }
    )

    return JSONResponse({"uploaded": True, "image_id": image_id, "bytes": len(raw_bytes)})


@app.get("/api/images")
def list_user_images(authorization: Optional[str] = Header(default=None)):
    user_id = _extract_user(authorization)
    return {"items": _list_items(user_id)}


@app.get("/api/images/{image_id}")
def get_image_status(image_id: str, authorization: Optional[str] = Header(default=None)):
    user_id = _extract_user(authorization)
    item = _get_item(image_id)
    if not item or item.get("user_id") not in (user_id, PUBLIC_DEFAULT_USER):
        raise HTTPException(status_code=404, detail="Image not found")
    return item


@app.delete("/api/images/{image_id}")
def delete_image(image_id: str, authorization: Optional[str] = Header(default=None)):
    user_id = _extract_user(authorization)
    item = _get_item(image_id)
    if not item or item.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Default showcase images cannot be deleted")
    _delete_item(image_id)
    return {"deleted": True, "image_id": image_id}


@app.get("/api/sample-images")
def list_sample_images():
    if not SAMPLE_IMAGES_DIR.exists():
        return {"files": []}
    files = sorted(
        f.name for f in SAMPLE_IMAGES_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    )
    return {"files": files}


app.mount("/cdn/processed", StaticFiles(directory=str(PROCESSED_DIR)), name="cdn_processed")
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="frontend_static")


@app.get("/")
def serve_index():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


if __name__ == "__main__":
    import uvicorn

    print("\n" + "=" * 60)
    print("  SnapFlow Local Dev Server Running!")
    print("  Open in browser: http://127.0.0.1:8000")
    print(f"  User DB:         {USERS_FILE}")
    print(f"  Media DB:        {DB_FILE}")
    print("=" * 60 + "\n")
    uvicorn.run(app, host="127.0.0.1", port=8000)
