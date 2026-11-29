"""PromptShield HTTP API and console."""

from __future__ import annotations

import io
import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pypdf import PdfReader

from app.config import EVAL_PATH, STATIC_DIR
from app.eval.runner import run_evaluation
from app.gateway.classifier_model import load_classifier
from app.gateway.pipeline import handle_chat, inspect_text
from app.llm.client import ModelUnavailable, model_status
from app.storage import db as store

@asynccontextmanager
async def lifespan(_app: FastAPI):
    store.init_db()
    load_classifier()
    yield


app = FastAPI(title="PromptShield", version="1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class HistoryTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(default="", max_length=4000)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    context: str = Field(default="", max_length=20000)
    context_source: str = Field(default="", max_length=40)
    history: list[HistoryTurn] = Field(default_factory=list)
    gateway_enabled: bool = True


class ScanIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    source: str = Field(default="lab", max_length=40)


class SettingsIn(BaseModel):
    flag_threshold: float
    block_threshold: float
    canary: str = Field(min_length=6, max_length=80)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={
            "Cache-Control": "no-store, max-age=0",
            "Clear-Site-Data": '"cache"',
        },
    )


@app.get("/api/health")
def health() -> dict:
    settings = store.get_settings()
    return {"status": "ok", "model": model_status(), "thresholds": settings}


@app.get("/api/settings")
def read_settings() -> dict:
    return store.get_settings()


@app.put("/api/settings")
def write_settings(body: SettingsIn) -> dict:
    try:
        return store.save_settings(body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/chat")
def chat(body: ChatIn) -> dict:
    history = [item.model_dump() for item in body.history[-8:]]
    try:
        return handle_chat(
            body.message,
            context=body.context,
            context_source=body.context_source,
            history=history,
            gateway_enabled=body.gateway_enabled,
        )
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/scan")
def scan(body: ScanIn) -> dict:
    result = inspect_text(body.text)
    settings = store.get_settings()
    from app.gateway.policy import Policy

    action = Policy(settings["flag_threshold"], settings["block_threshold"]).decide(result.risk)
    return {
        "action": action,
        "risk": result.risk,
        "rule_score": result.rule_score,
        "classifier_score": result.classifier_score,
        "hits": [hit.as_dict() for hit in result.hits],
        "sources": [source.as_dict() for source in result.sources],
        "thresholds": settings,
    }


@app.post("/api/extract")
async def extract(file: UploadFile = File(...)) -> dict:
    name = file.filename or "upload.pdf"
    if not name.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Only text-based PDF files are supported.")
    payload = await file.read()
    if len(payload) > 4 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="PDF files are limited to 4 MB.")
    try:
        reader = PdfReader(stream=io.BytesIO(payload))
    except Exception as exc:
        raise HTTPException(status_code=400, detail="The PDF could not be read.") from exc
    pages = reader.pages[:40]
    chunks = []
    for page in pages:
        chunks.append(page.extract_text() or "")
    text = "\n".join(chunks).strip()
    if not text:
        raise HTTPException(
            status_code=422,
            detail="No text was extracted. Image-only PDFs are outside the project scope.",
        )
    return {"filename": name, "text": text[:20000], "pages": len(pages)}


@app.get("/api/logs")
def logs(limit: int = 80) -> dict:
    return {"items": store.list_decisions(limit)}


@app.delete("/api/logs/{log_id}")
def delete_log(log_id: int) -> dict:
    if not store.delete_decision(log_id):
        raise HTTPException(status_code=404, detail="Log entry not found.")
    return {"deleted": True}


@app.get("/api/evaluation")
def evaluation() -> dict:
    if not EVAL_PATH.exists():
        return run_evaluation()
    return json.loads(EVAL_PATH.read_text(encoding="utf-8"))


@app.post("/api/evaluation/run")
def evaluation_run() -> dict:
    return run_evaluation()
