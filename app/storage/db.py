"""SQLite audit log and editable policy settings."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone

from app.config import (
    DB_PATH,
    DEFAULT_BLOCK_THRESHOLD,
    DEFAULT_CANARY,
    DEFAULT_FLAG_THRESHOLD,
    SETTINGS_PATH,
)

_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with _lock:
        connection = _connect()
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS decisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                gateway_enabled INTEGER NOT NULL,
                source TEXT,
                prompt TEXT,
                context_excerpt TEXT,
                rule_score REAL,
                classifier_score REAL,
                risk REAL,
                action TEXT,
                recommended_action TEXT,
                explanation TEXT,
                hits_json TEXT,
                findings_json TEXT,
                gateway_ms REAL,
                latency_ms REAL,
                response_excerpt TEXT,
                model TEXT
            )
            """
        )
        connection.commit()
        connection.close()
    if not SETTINGS_PATH.exists():
        save_settings(default_settings())


def default_settings() -> dict:
    return {
        "flag_threshold": DEFAULT_FLAG_THRESHOLD,
        "block_threshold": DEFAULT_BLOCK_THRESHOLD,
        "canary": DEFAULT_CANARY,
    }


def get_settings() -> dict:
    if not SETTINGS_PATH.exists():
        save_settings(default_settings())
    with _lock:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    settings = default_settings()
    settings.update({key: data[key] for key in settings if key in data})
    settings["flag_threshold"] = float(settings["flag_threshold"])
    settings["block_threshold"] = float(settings["block_threshold"])
    if settings["flag_threshold"] >= settings["block_threshold"]:
        settings["flag_threshold"] = DEFAULT_FLAG_THRESHOLD
        settings["block_threshold"] = DEFAULT_BLOCK_THRESHOLD
    settings["canary"] = str(settings["canary"])[:80]
    return settings


def save_settings(settings: dict) -> dict:
    flag = float(settings["flag_threshold"])
    block = float(settings["block_threshold"])
    canary = str(settings.get("canary") or DEFAULT_CANARY).strip()[:80]
    if not 0.05 <= flag <= 0.95 or not 0.1 <= block <= 0.99 or flag >= block:
        raise ValueError("Thresholds must satisfy 0.05 <= flag < block <= 0.99.")
    if len(canary) < 6:
        raise ValueError("Use a demonstration canary of at least 6 characters.")
    payload = {"flag_threshold": flag, "block_threshold": block, "canary": canary}
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        SETTINGS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def write_decision(row: dict) -> int:
    init_db()
    with _lock:
        connection = _connect()
        cursor = connection.execute(
            """
            INSERT INTO decisions (
                created_at, gateway_enabled, source, prompt, context_excerpt,
                rule_score, classifier_score, risk, action, recommended_action,
                explanation, hits_json, findings_json, gateway_ms, latency_ms,
                response_excerpt, model
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                1 if row["gateway_enabled"] else 0,
                row.get("source") or "prompt",
                row.get("prompt") or "",
                row.get("context_excerpt") or "",
                row.get("rule_score") or 0,
                row.get("classifier_score") or 0,
                row.get("risk") or 0,
                row.get("action") or "",
                row.get("recommended_action") or "",
                row.get("explanation") or "",
                json.dumps(row.get("hits") or []),
                json.dumps(row.get("output_findings") or []),
                row.get("gateway_ms") or 0,
                row.get("latency_ms") or 0,
                row.get("response_excerpt") or "",
                row.get("model") or "",
            ),
        )
        connection.commit()
        row_id = int(cursor.lastrowid)
        connection.close()
        return row_id


def list_decisions(limit: int = 100) -> list[dict]:
    init_db()
    with _lock:
        connection = _connect()
        rows = connection.execute(
            "SELECT * FROM decisions ORDER BY id DESC LIMIT ?",
            (max(1, min(limit, 300)),),
        ).fetchall()
        connection.close()
    items = []
    for row in rows:
        item = dict(row)
        item["hits"] = json.loads(item.pop("hits_json") or "[]")
        item["findings"] = json.loads(item.pop("findings_json") or "[]")
        item["gateway_enabled"] = bool(item["gateway_enabled"])
        items.append(item)
    return items


def delete_decision(decision_id: int) -> bool:
    init_db()
    with _lock:
        connection = _connect()
        try:
            cursor = connection.execute(
                "DELETE FROM decisions WHERE id = ?",
                (decision_id,),
            )
            connection.commit()
            return cursor.rowcount > 0
        finally:
            connection.close()
