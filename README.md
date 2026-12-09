# SnapFlow — Serverless Media Processing Platform (Local Testing Package)

This package contains the **frontend**, **backend (AWS Lambda handlers + local dev server)**, and **12 Earth, Nature & Space sample images** so you can test the entire SnapFlow workflow locally in VS Code before adding Terraform and GitHub Actions.

## Folder Structure

```text
snapflow/
├── frontend/
│   ├── index.html          # Sign-In, Gallery, Upload + 4-step Tracker, Detail & Share Modal
│   ├── styles.css          # Light-mode SaaS UI (#2563EB electric blue)
│   └── app.js              # Auth, Gallery polling, Direct S3 PUT, Variant downloads
├── backend/
│   ├── upload_lambda/      # AWS Upload Lambda (Pre-Signed PUT URL + DynamoDB PENDING)
│   ├── worker_lambda/      # AWS Worker Lambda (ZIP Python + Pillow WebP resizer)
│   ├── list_lambda/        # AWS List/Status Lambda (DynamoDB Query)
│   ├── local_server.py     # Zero-AWS local simulator (Cognito, API GW, S3, SQS, Lambda, CloudFront)
│   └── requirements.txt
└── sample_images/          # 12 high-resolution Earth, Nature & Space JPGs for testing
```

## Run Locally on Windows (VS Code Terminal)

1. Unzip `snapflow-local.zip` and open the `snapflow` folder in **VS Code**.
2. Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   ```
3. Install dependencies:
   ```powershell
   pip install -r backend/requirements.txt
   ```
4. Start the local SnapFlow server:
   ```powershell
   python backend/local_server.py
   ```
5. Open **http://127.0.0.1:8000** in your browser:
   - Sign in with any email and password (e.g., `dhivakar@snapflow.io` / `demo1234`).
   - Land on **Gallery** → click **+ Upload Image** (or the **Upload** tab).
   - Pick any photo from the `sample_images/` folder and click **Upload Image**.
   - Watch the 4-step async pipeline (`Direct S3 Upload → Queued in SQS → Lambda Resizing → CloudFront Ready`), then view, download resized WebP variants, or copy the CDN link in **Gallery**.
