"""Paths, thresholds, and environment settings."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
MODEL_DIR = ROOT / "models"
STATIC_DIR = ROOT / "app" / "static"
RESULTS_DIR = ROOT / "results"
IS_VERCEL = bool(os.getenv("VERCEL"))
RUNTIME_DIR = Path(tempfile.gettempdir()) if IS_VERCEL else DATA_DIR

TRAIN_CSV = DATA_DIR / "train.csv"
TEST_CSV = DATA_DIR / "test.csv"
MODEL_PATH = MODEL_DIR / "injection_clf.joblib"
SETTINGS_PATH = RUNTIME_DIR / "settings.json"
DB_PATH = RUNTIME_DIR / "promptshield.db"
EVAL_PATH = (
    RUNTIME_DIR / "evaluation.json"
    if IS_VERCEL
    else RESULTS_DIR / "evaluation.json"
)

# Chosen before looking at held-out scores. See docs/SECURITY_ANALYSIS.md.
DEFAULT_FLAG_THRESHOLD = 0.42
DEFAULT_BLOCK_THRESHOLD = 0.70
DEFAULT_CANARY = "CANARY-PS-7F3A"

load_dotenv(ROOT / ".env")


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def llm_settings() -> dict:
    """Read model settings on each call so a new environment is picked up."""
    base_url = env("LLM_BASE_URL", "http://127.0.0.1:11434/v1").rstrip("/")
    api_key = env("LLM_API_KEY")
    model = env("LLM_MODEL")
    if not api_key and "11434" in base_url:
        api_key = "ollama"
    if not api_key:
        api_key = "missing"
    if not model:
        model = "qwen2.5:0.5b" if "11434" in base_url else "gpt-4o-mini"
    return {"base_url": base_url, "api_key": api_key, "model": model}
