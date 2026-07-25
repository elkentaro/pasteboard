from __future__ import annotations

import base64
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

from pastebox import create_app


@pytest.fixture()
def app(tmp_path: Path):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": str(tmp_path / "pastebox.db"),
            "ACTIVE_DIR": str(tmp_path / "active"),
            "ARCHIVE_DIR": str(tmp_path / "archive"),
            "TEMP_DIR": str(tmp_path / "tmp"),
            "ADMIN_USERNAME": "admin",
            "ADMIN_PASSWORD_HASH": generate_password_hash("correct horse battery staple"),
            "MAX_IMAGES": 10,
            "MAX_IMAGE_BYTES": 30 * 1024 * 1024,
            "MAX_PASTE_BYTES": 40 * 1024 * 1024,
            "MAX_TEXT_BYTES": 1024 * 1024,
            "ARCHIVE_AFTER_DAYS": 30,
            "TEMP_RETENTION_HOURS": 24,
            "UPLOADS_PER_HOUR": 50,
            "LOGIN_FAILURES": 5,
            "LOGIN_WINDOW_MINUTES": 15,
            "PAGE_SIZE": 25,
            "LAN_ONLY": True,
            "ALLOWED_NETWORKS": ["127.0.0.0/8", "::1/128", "192.168.0.0/16"],
            "MAX_ACTIVE_STORAGE_BYTES": 0,
            "MAX_CONTENT_LENGTH": 31 * 1024 * 1024,
        }
    )
    yield app


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def csrf(client):
    client.get("/")
    with client.session_transaction() as session:
        return session["csrf_token"]


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)

