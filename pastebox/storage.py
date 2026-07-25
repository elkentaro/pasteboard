from __future__ import annotations

import json
import mimetypes
import shutil
import zipfile
from pathlib import Path

from flask import current_app

ALLOWED_MIMES = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif"}


def safe_original_name(name: str) -> str:
    clean = Path(name or "image").name.replace("\x00", "")
    return clean[:240] or "image"


def detected_image_type(path: Path) -> str | None:
    with path.open("rb") as handle:
        head = handle.read(16)
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    return None


def temp_path(stored_name: str) -> Path:
    return Path(current_app.config["TEMP_DIR"]) / stored_name


def active_path(paste_id: str) -> Path:
    return Path(current_app.config["ACTIVE_DIR"]) / paste_id


def archive_path(filename: str) -> Path:
    return Path(current_app.config["ARCHIVE_DIR"]) / filename


def active_storage_size() -> int:
    root = Path(current_app.config["ACTIVE_DIR"])
    return sum(path.stat().st_size for path in root.rglob("*") if path.is_file())


def create_archive(paste, images) -> str:
    filename = f"{paste['id']}.zip"
    destination = archive_path(filename)
    temporary = destination.with_suffix(".zip.tmp")
    source = active_path(paste["id"])
    metadata = {
        "id": paste["id"],
        "title": paste["title"],
        "text_content": paste["text_content"],
        "encrypted": bool(paste["encrypted"]),
        "created_at": paste["created_at"],
        "archived_at": paste["archived_at"],
        "images": [dict(image) for image in images],
    }
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))
            if source.exists():
                for file_path in source.iterdir():
                    if file_path.is_file():
                        bundle.write(file_path, f"files/{file_path.name}")
        temporary.replace(destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    shutil.rmtree(source, ignore_errors=True)
    return filename


def restore_archive(paste, images) -> None:
    source = archive_path(paste["archive_filename"])
    destination = active_path(paste["id"])
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(source, "r") as bundle:
        for image in images:
            for name in (image["stored_name"], image["thumbnail_name"]):
                if name:
                    member = f"files/{name}"
                    if member in bundle.namelist():
                        with bundle.open(member) as incoming, (destination / name).open("wb") as outgoing:
                            shutil.copyfileobj(incoming, outgoing)
    source.unlink()
