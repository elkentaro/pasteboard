from __future__ import annotations

import shutil
from datetime import timedelta
from pathlib import Path

from flask import current_app

from .db import get_db, isoformat, utcnow
from .storage import active_path, archive_path, create_archive, restore_archive, temp_path


def archive_paste(paste_id: str, reason: str = "expired", hidden: bool = False) -> bool:
    db = get_db()
    paste = db.execute("SELECT * FROM pastes WHERE id=? AND status='active'", (paste_id,)).fetchone()
    if not paste:
        return False
    archived_at = isoformat()
    db.execute(
        "UPDATE pastes SET archived_at=?, status=?, archive_reason=? WHERE id=?",
        (archived_at, "creator_hidden" if hidden else "archived", reason, paste_id),
    )
    db.commit()
    paste = db.execute("SELECT * FROM pastes WHERE id=?", (paste_id,)).fetchone()
    images = db.execute("SELECT * FROM images WHERE paste_id=? ORDER BY position", (paste_id,)).fetchall()
    try:
        filename = create_archive(paste, images)
    except Exception:
        db.execute(
            "UPDATE pastes SET archived_at=NULL, status='active', archive_reason=NULL WHERE id=?",
            (paste_id,),
        )
        db.commit()
        raise
    db.execute("UPDATE pastes SET archive_filename=? WHERE id=?", (filename, paste_id))
    db.commit()
    return True


def archive_due_pastes() -> int:
    db = get_db()
    due = db.execute(
        "SELECT id FROM pastes WHERE status='active' AND archive_due_at<=?", (isoformat(),)
    ).fetchall()
    for row in due:
        archive_paste(row["id"])
    return len(due)


def cleanup_temp_uploads() -> int:
    db = get_db()
    cutoff = isoformat(utcnow() - timedelta(hours=current_app.config["TEMP_RETENTION_HOURS"]))
    rows = db.execute("SELECT * FROM temp_uploads WHERE created_at<=?", (cutoff,)).fetchall()
    for row in rows:
        temp_path(row["stored_name"]).unlink(missing_ok=True)
    db.executemany("DELETE FROM temp_uploads WHERE id=?", [(row["id"],) for row in rows])
    db.commit()
    return len(rows)


def restore_paste(paste_id: str) -> bool:
    db = get_db()
    paste = db.execute(
        "SELECT * FROM pastes WHERE id=? AND status IN ('archived','creator_hidden')", (paste_id,)
    ).fetchone()
    if not paste or not paste["archive_filename"]:
        return False
    images = db.execute("SELECT * FROM images WHERE paste_id=? ORDER BY position", (paste_id,)).fetchall()
    restore_archive(paste, images)
    now = utcnow()
    db.execute(
        """UPDATE pastes SET status='active', archived_at=NULL, archive_reason=NULL,
           archive_filename=NULL, restored_at=?, archive_due_at=? WHERE id=?""",
        (
            isoformat(now),
            isoformat(now + timedelta(days=current_app.config["ARCHIVE_AFTER_DAYS"])),
            paste_id,
        ),
    )
    db.commit()
    return True


def permanently_delete(paste_id: str) -> bool:
    db = get_db()
    paste = db.execute("SELECT * FROM pastes WHERE id=?", (paste_id,)).fetchone()
    if not paste:
        return False
    shutil.rmtree(active_path(paste_id), ignore_errors=True)
    if paste["archive_filename"]:
        archive_path(paste["archive_filename"]).unlink(missing_ok=True)
    db.execute("DELETE FROM pastes WHERE id=?", (paste_id,))
    db.commit()
    return True
