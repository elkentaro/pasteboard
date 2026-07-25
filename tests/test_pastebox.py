from __future__ import annotations

import base64
import io
import zipfile
from datetime import timedelta
from pathlib import Path

from pastebox.db import get_db, isoformat, utcnow
from pastebox.services import archive_due_pastes

from .conftest import PNG


def upload(client, csrf, batch="batch", encrypted=False):
    payload = PNG if not encrypted else b"x" * (len(PNG) + 40)
    response = client.post(
        "/api/uploads",
        headers={"X-CSRF-Token": csrf},
        data={
            "batch_token": batch,
            "encrypted": "1" if encrypted else "0",
            "original_name": "encrypted-name" if encrypted else "shot.png",
            "original_mime": "image/png",
            "original_size": str(len(PNG)),
            "image": (io.BytesIO(payload), "payload.bin" if encrypted else "shot.png"),
            "thumbnail": (io.BytesIO(b"thumbnail"), "thumbnail.bin"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()["id"]


def create(client, csrf, upload_ids=None, encrypted=False, text="hello\nhttps://example.com"):
    stored_text = text
    if encrypted and text:
        stored_text = base64.urlsafe_b64encode(b"x" * 24 + b"y" * (len(text.encode()) + 16)).decode().rstrip("=")
    response = client.post(
        "/api/pastes",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Screenshot",
            "text": stored_text,
            "plaintext_text_bytes": len(text.encode()),
            "encrypted": encrypted,
            "batch_token": "batch",
            "upload_ids": upload_ids or [],
        },
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()


def test_text_only_paste_is_publicly_listed(client, csrf):
    result = create(client, csrf)
    page = client.get("/")
    assert b"Screenshot" in page.data
    view = client.get(f"/p/{result['id']}")
    assert b"https://example.com" in view.data
    assert client.get(f"/p/{result['id']}/text").get_json()["content"].startswith("hello")


def test_image_upload_finalize_download_and_creator_hide(app, client, csrf):
    upload_id = upload(client, csrf)
    result = create(client, csrf, [upload_id], text="")
    image_url = f"/p/{result['id']}/image/1"
    assert client.get(image_url).data == PNG
    bundle = client.get(f"/p/{result['id']}/download")
    with zipfile.ZipFile(io.BytesIO(bundle.data)) as archive:
        assert archive.read("shot.png") == PNG

    delete_path = result["delete_url"].split("http://localhost", 1)[1]
    confirmation = client.get(delete_path)
    assert confirmation.status_code == 200
    response = client.post(delete_path, data={"csrf_token": csrf})
    assert response.status_code == 302
    assert client.get(f"/p/{result['id']}").status_code == 410
    assert result["id"] not in client.get("/past").get_data(as_text=True)
    with app.app_context():
        row = get_db().execute("SELECT * FROM pastes WHERE id=?", (result["id"],)).fetchone()
        assert row["status"] == "creator_hidden"
        assert (Path(app.config["ARCHIVE_DIR"]) / f"{result['id']}.zip").is_file()


def test_encrypted_payload_is_accepted_without_server_decryption(client, csrf):
    upload_id = upload(client, csrf, encrypted=True)
    result = create(client, csrf, [upload_id], encrypted=True)
    view = client.get(f"/p/{result['id']}")
    assert b"Decryption key required" in view.data
    assert b"hello" not in view.data
    assert client.get(f"/p/{result['id']}/image/1").mimetype == "application/octet-stream"


def test_automatic_archive_restore_and_admin_permanent_delete(app, client, csrf):
    result = create(client, csrf)
    with app.app_context():
        db = get_db()
        db.execute(
            "UPDATE pastes SET archive_due_at=? WHERE id=?",
            (isoformat(utcnow() - timedelta(seconds=1)), result["id"]),
        )
        db.commit()
        assert archive_due_pastes() == 1
        assert db.execute("SELECT status FROM pastes WHERE id=?", (result["id"],)).fetchone()[0] == "archived"

    login = client.post(
        "/admin/login",
        data={"csrf_token": csrf, "username": "admin", "password": "correct horse battery staple"},
    )
    assert login.status_code == 302
    with client.session_transaction() as session:
        admin_csrf = session["csrf_token"]
    restored = client.post(
        f"/admin/p/{result['id']}/restore", data={"csrf_token": admin_csrf}
    )
    assert restored.status_code == 302
    assert client.get(f"/p/{result['id']}").status_code == 200
    deleted = client.post(
        f"/admin/p/{result['id']}/delete", data={"csrf_token": admin_csrf}
    )
    assert deleted.status_code == 302
    assert client.get(f"/p/{result['id']}").status_code == 404


def test_admin_can_select_all_and_batch_delete(client, csrf):
    first = create(client, csrf, text="first")
    second = create(client, csrf, text="second")
    login = client.post(
        "/admin/login",
        data={"csrf_token": csrf, "username": "admin", "password": "correct horse battery staple"},
    )
    assert login.status_code == 302
    with client.session_transaction() as session:
        admin_csrf = session["csrf_token"]

    dashboard = client.get("/admin")
    assert b'id="select-all-pastes"' in dashboard.data
    assert dashboard.data.count(b'class="paste-select"') == 2
    response = client.post(
        "/admin/pastes/delete",
        data={
            "csrf_token": admin_csrf,
            "paste_ids": [first["id"], second["id"]],
        },
    )
    assert response.status_code == 302
    assert client.get(f"/p/{first['id']}").status_code == 404
    assert client.get(f"/p/{second['id']}").status_code == 404


def test_lan_restriction_and_csrf(client):
    denied = client.get("/", environ_base={"REMOTE_ADDR": "8.8.8.8"})
    assert denied.status_code == 403
    response = client.post("/api/pastes", json={})
    assert response.status_code == 400
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def test_empty_paste_rejected(client, csrf):
    response = client.post(
        "/api/pastes",
        headers={"X-CSRF-Token": csrf},
        json={"title": "", "text": "", "encrypted": False, "batch_token": "batch", "upload_ids": []},
    )
    assert response.status_code == 400
