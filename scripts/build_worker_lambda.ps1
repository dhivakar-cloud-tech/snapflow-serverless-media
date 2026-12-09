# Builds the Linux-compatible Pillow ZIP staging folder for AWS Lambda (Python 3.12)
# Run from your project-2 root on Windows PowerShell BEFORE terraform apply (No Docker needed!)

$ErrorActionPreference = "Stop"
$BuildDir = "build\worker_lambda"

if (Test-Path $BuildDir) {
    Remove-Item -Recurse -Force $BuildDir
}
New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null

Write-Host "Installing Amazon Linux x86_64 Pillow wheel for Python 3.12..." -ForegroundColor Cyan
pip install `
  --platform manylinux2014_x86_64 `
  --implementation cp `
  --python-version 3.12 `
  --only-binary=:all: `
  --target $BuildDir `
  pillow

Copy-Item "backend\worker_lambda\handler.py" -Destination "$BuildDir\handler.py"
Write-Host "Worker Lambda build ready at $BuildDir" -ForegroundColor Green
