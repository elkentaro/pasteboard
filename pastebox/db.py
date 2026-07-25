from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from flask import current_app, g

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS pastes (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    text_content TEXT,
    text_preview TEXT,
    encrypted INTEGER NOT NULL DEFAULT 0,
    image_count INTEGER NOT NULL DEFAULT 0,
    total_bytes INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    archive_due_at TEXT NOT NULL,
    archived_at TEXT,
    restored_at TEXT,
    status TEXT NOT NULL CHECK(status IN ('active','archived','creator_hidden')),
    delete_token_hash TEXT NOT NULL,
    archive_reason TEXT,
    archive_filename TEXT
);

CREATE TABLE IF NOT EXISTS images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paste_id TEXT NOT NULL REFERENCES pastes(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    stored_name TEXT NOT NULL,
    original_name TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    thumbnail_name TEXT,
    encrypted INTEGER NOT NULL DEFAULT 0,
    UNIQUE(paste_id, position)
);

CREATE TABLE IF NOT EXISTS temp_uploads (
    id TEXT PRIMARY KEY,
    batch_token_hash TEXT NOT NULL,
    stored_name TEXT NOT NULL,
    original_name TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    encrypted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rate_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    client_ip TEXT NOT NULL,
    occurred_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pastes_status_created ON pastes(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_pastes_archived ON pastes(archived_at DESC);
CREATE INDEX IF NOT EXISTS idx_rate_events ON rate_events(category, client_ip, occurred_at);
"""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def isoformat(value: datetime | None = None) -> str:
    return (value or utcnow()).replace(microsecond=0).isoformat()


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        connection = sqlite3.connect(current_app.config["DATABASE"])
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        g.db = connection
    return g.db


def close_db(_error=None) -> None:
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def init_db() -> None:
    get_db().executescript(SCHEMA)

