$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Test-Path .venv)) {
    python -m venv .venv
}

$python = Join-Path (Get-Location) ".venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python data\build_dataset.py
if (-not (Test-Path models\injection_clf.joblib)) {
    & $python scripts\train_classifier.py
}
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
