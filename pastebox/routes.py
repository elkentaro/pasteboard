from __future__ import annotations

import io
import json
import math
import secrets
import shutil
import sqlite3
import uuid
import zipfile
import base64
from datetime import timedelta
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from .db import get_db, isoformat, utcnow
from .security import (
    admin_password_valid,
    ip_allowed,
    random_token,
    rate_limited,
    record_event,
    token_hash,
    token_matches,
)
from .services import archive_paste, permanently_delete, restore_paste
from .storage import (
    ALLOWED_MIMES,
    active_path,
    active_storage_size,
    archive_path,
    detected_image_type,
    safe_original_name,
    temp_path,
)

bp = Blueprint("main", __name__)


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("main.admin_login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def csrf_token() -> str:
    if "csrf_token" not in session:
        session["csrf_token"] = random_token(24)
    return session["csrf_token"]


def require_csrf() -> None:
    supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
    if not secrets.compare_digest(supplied, session.get("csrf_token", "")):
        abort(400, "Invalid CSRF token")


@bp.app_context_processor
def template_context():
    return {"csrf_token": csrf_token, "is_admin": bool(session.get("is_admin"))}


@bp.before_app_request
def restrict_network():
    if not ip_allowed():
        abort(403, "PasteBox is restricted to configured local networks.")


@bp.after_app_request
def security_headers(response):
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' blob: data:; connect-src 'self'; object-src 'none'; "
        "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
    return response


@bp.app_template_filter("filesize")
def filesize(value: int) -> str:
    size = float(value or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def page_number() -> int:
    try:
        return max(1, int(request.args.get("page", 1)))
    except ValueError:
        return 1


def paginated_query(where: str, params: list, order: str):
    db = get_db()
    page = page_number()
    page_size = current_app.config["PAGE_SIZE"]
    count = db.execute(f"SELECT COUNT(*) FROM pastes WHERE {where}", params).fetchone()[0]
    rows = db.execute(
        f"""SELECT pastes.*,
            (SELECT id FROM images WHERE images.paste_id=pastes.id ORDER BY position LIMIT 1)
                AS first_image_id,
            (SELECT thumbnail_name FROM images WHERE images.paste_id=pastes.id ORDER BY position LIMIT 1)
                AS first_thumbnail_name
            FROM pastes WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?""",
        [*params, page_size, (page - 1) * page_size],
    ).fetchall()
    return rows, page, max(1, math.ceil(count / page_size))


@bp.get("/")
def index():
    rows, page, pages = paginated_query("status='active'", [], "created_at DESC")
    return render_template("index.html", pastes=rows, page=page, pages=pages)


@bp.get("/new")
def new_paste():
    batch_token = random_token()
    return render_template(
        "new.html",
        batch_token=batch_token,
        limits={
            "images": current_app.config["MAX_IMAGES"],
            "image_bytes": current_app.config["MAX_IMAGE_BYTES"],
            "paste_bytes": current_app.config["MAX_PASTE_BYTES"],
            "text_bytes": current_app.config["MAX_TEXT_BYTES"],
        },
    )


@bp.post("/api/uploads")
def upload_image():
    require_csrf()
    if rate_limited("paste-create", current_app.config["UPLOADS_PER_HOUR"], 60):
        return jsonify(error="Upload rate limit reached. Try again later."), 429

    batch_token = request.form.get("batch_token", "")
    encrypted = request.form.get("encrypted") == "1"
    incoming = request.files.get("image")
    thumbnail = request.files.get("thumbnail")
    if not batch_token or incoming is None:
        return jsonify(error="Missing upload data."), 400

    db = get_db()
    batch_hash = token_hash(batch_token)
    count = db.execute(
        "SELECT COUNT(*) FROM temp_uploads WHERE batch_token_hash=?", (batch_hash,)
    ).fetchone()[0]
    if count >= current_app.config["MAX_IMAGES"]:
        return jsonify(error="Maximum image count reached."), 400

    upload_id = random_token(18)
    suffix = ".bin" if encrypted else ".img"
    stored_name = f"{upload_id}{suffix}"
    destination = temp_path(stored_name)
    incoming.save(destination)
    size = destination.stat().st_size
    if size <= 0 or size > current_app.config["MAX_IMAGE_BYTES"] + (1024 if encrypted else 0):
        destination.unlink(missing_ok=True)
        return jsonify(error="Image is empty or exceeds the per-image limit."), 413

    declared_mime = request.form.get("original_mime", incoming.mimetype or "")
    if declared_mime not in ALLOWED_MIMES:
        destination.unlink(missing_ok=True)
        return jsonify(error="Only JPEG, PNG, and GIF images are accepted."), 415
    if not encrypted and detected_image_type(destination) != declared_mime:
        destination.unlink(missing_ok=True)
        return jsonify(error="Image content does not match its declared type."), 415

    thumb_name = None
    if thumbnail is not None:
        thumb_name = f"{upload_id}.thumb"
        thumbnail.save(temp_path(thumb_name))
        if temp_path(thumb_name).stat().st_size > 2 * 1024 * 1024:
            destination.unlink(missing_ok=True)
            temp_path(thumb_name).unlink(missing_ok=True)
            return jsonify(error="Thumbnail is too large."), 413

    original_name = request.form.get("original_name", incoming.filename or "image")
    if len(original_name) > 2048:
        destination.unlink(missing_ok=True)
        temp_path(thumb_name).unlink(missing_ok=True) if thumb_name else None
        return jsonify(error="Image filename metadata is too large."), 400
    original_size = request.form.get("original_size", type=int)
    if encrypted:
        if original_size is None or original_size <= 0 or size != original_size + 40:
            destination.unlink(missing_ok=True)
            temp_path(thumb_name).unlink(missing_ok=True) if thumb_name else None
            return jsonify(error="Encrypted upload size is invalid."), 400
        accounted_size = original_size
    else:
        accounted_size = size
    db.execute(
        """INSERT INTO temp_uploads
           (id,batch_token_hash,stored_name,original_name,mime_type,size_bytes,encrypted,created_at)
           VALUES(?,?,?,?,?,?,?,?)""",
        (
            upload_id,
            batch_hash,
            stored_name,
            original_name if encrypted else safe_original_name(original_name),
            declared_mime,
            accounted_size,
            int(encrypted),
            isoformat(),
        ),
    )
    db.commit()
    return jsonify(id=upload_id, size=size, thumbnail_name=thumb_name)


@bp.delete("/api/uploads/<upload_id>")
def remove_upload(upload_id: str):
    require_csrf()
    token = request.headers.get("X-Batch-Token", "")
    db = get_db()
    row = db.execute("SELECT * FROM temp_uploads WHERE id=?", (upload_id,)).fetchone()
    if not row or not token_matches(token, row["batch_token_hash"]):
        abort(404)
    temp_path(row["stored_name"]).unlink(missing_ok=True)
    temp_path(f"{upload_id}.thumb").unlink(missing_ok=True)
    db.execute("DELETE FROM temp_uploads WHERE id=?", (upload_id,))
    db.commit()
    return "", 204


@bp.post("/api/pastes")
def create_paste():
    require_csrf()
    if rate_limited("paste-create", current_app.config["UPLOADS_PER_HOUR"], 60):
        return jsonify(error="Paste creation rate limit reached. Try again later."), 429

    payload = request.get_json(silent=True) or {}
    encrypted = bool(payload.get("encrypted"))
    title = str(payload.get("title") or "Untitled paste").strip()[:200] or "Untitled paste"
    text = str(payload.get("text") or "")
    if encrypted and text:
        try:
            raw_length = len(base64.urlsafe_b64decode(text + "=" * ((4 - len(text) % 4) % 4)))
        except (ValueError, TypeError):
            return jsonify(error="Encrypted text payload is invalid."), 400
        if raw_length < 40:
            return jsonify(error="Encrypted text payload is invalid."), 400
        text_size = raw_length - 40
    else:
        text_size = len(text.encode("utf-8"))
    if text_size > current_app.config["MAX_TEXT_BYTES"]:
        return jsonify(error="Text exceeds the configured limit."), 413

    batch_token = str(payload.get("batch_token") or "")
    upload_ids = payload.get("upload_ids") or []
    if not isinstance(upload_ids, list) or len(upload_ids) > current_app.config["MAX_IMAGES"]:
        return jsonify(error="Invalid image selection."), 400

    db = get_db()
    uploads = []
    if upload_ids:
        placeholders = ",".join("?" for _ in upload_ids)
        uploads = db.execute(
            f"SELECT * FROM temp_uploads WHERE id IN ({placeholders})", upload_ids
        ).fetchall()
        by_id = {row["id"]: row for row in uploads}
        if len(by_id) != len(upload_ids):
            return jsonify(error="One or more uploads are missing or expired."), 400
        uploads = [by_id[item] for item in upload_ids]
        expected_batch = token_hash(batch_token)
        if any(row["batch_token_hash"] != expected_batch for row in uploads):
            return jsonify(error="Upload batch mismatch."), 403
        if any(bool(row["encrypted"]) != encrypted for row in uploads):
            return jsonify(error="Encryption selection changed after upload."), 400

    image_bytes = sum(row["size_bytes"] for row in uploads)
    if text_size + image_bytes > current_app.config["MAX_PASTE_BYTES"]:
        return jsonify(error="Paste exceeds the 40 MB total limit."), 413
    if not text.strip() and not uploads:
        return jsonify(error="Add text or at least one image."), 400

    quota = current_app.config["MAX_ACTIVE_STORAGE_BYTES"]
    if quota and active_storage_size() + image_bytes > quota:
        return jsonify(error="Active storage quota has been reached."), 507

    paste_id = random_token(12)
    delete_token = random_token(24)
    now = utcnow()
    preview = None if encrypted else "\n".join(text.splitlines()[:5])
    paste_dir = active_path(paste_id)
    paste_dir.mkdir(parents=True, exist_ok=False)
    moved = []
    try:
        for position, row in enumerate(uploads):
            source = temp_path(row["stored_name"])
            target = paste_dir / row["stored_name"]
            shutil.move(source, target)
            thumb_name = f"{row['id']}.thumb"
            if temp_path(thumb_name).exists():
                shutil.move(temp_path(thumb_name), paste_dir / thumb_name)
            else:
                thumb_name = None
            moved.append((row, position, thumb_name))

        db.execute(
            """INSERT INTO pastes
               (id,title,text_content,text_preview,encrypted,image_count,total_bytes,created_at,
                archive_due_at,status,delete_token_hash)
               VALUES(?,?,?,?,?,?,?,?,?,'active',?)""",
            (
                paste_id,
                title,
                text,
                preview,
                int(encrypted),
                len(uploads),
                text_size + image_bytes,
                isoformat(now),
                isoformat(now + timedelta(days=current_app.config["ARCHIVE_AFTER_DAYS"])),
                token_hash(delete_token),
            ),
        )
        db.executemany(
            """INSERT INTO images
               (paste_id,position,stored_name,original_name,mime_type,size_bytes,thumbnail_name,encrypted)
               VALUES(?,?,?,?,?,?,?,?)""",
            [
                (
                    paste_id,
                    position,
                    row["stored_name"],
                    row["original_name"],
                    row["mime_type"],
                    row["size_bytes"],
                    thumb_name,
                    row["encrypted"],
                )
                for row, position, thumb_name in moved
            ],
        )
        db.executemany("DELETE FROM temp_uploads WHERE id=?", [(row["id"],) for row in uploads])
        db.commit()
    except Exception:
        db.rollback()
        shutil.rmtree(paste_dir, ignore_errors=True)
        raise

    record_event("paste-create")
    return jsonify(
        id=paste_id,
        share_url=url_for("main.view_paste", paste_id=paste_id, _external=True),
        delete_url=url_for(
            "main.creator_delete", paste_id=paste_id, delete_token=delete_token, _external=True
        ),
    )


def get_paste_or_404(paste_id: str, active_only: bool = True):
    db = get_db()
    query = "SELECT * FROM pastes WHERE id=?"
    params = [paste_id]
    if active_only:
        query += " AND status='active'"
    paste = db.execute(query, params).fetchone()
    if not paste:
        abort(404)
    return paste


@bp.get("/p/<paste_id>")
def view_paste(paste_id: str):
    paste = get_paste_or_404(paste_id, active_only=False)
    if paste["status"] != "active":
        return render_template("archived_notice.html", paste=paste), 410
    images = get_db().execute(
        "SELECT * FROM images WHERE paste_id=? ORDER BY position", (paste_id,)
    ).fetchall()
    return render_template("paste.html", paste=paste, images=images)


@bp.get("/p/<paste_id>/text")
def paste_text(paste_id: str):
    paste = get_paste_or_404(paste_id)
    return jsonify(content=paste["text_content"] or "", encrypted=bool(paste["encrypted"]))


@bp.get("/p/<paste_id>/image/<int:image_id>")
def paste_image(paste_id: str, image_id: int):
    get_paste_or_404(paste_id)
    image = get_db().execute(
        "SELECT * FROM images WHERE id=? AND paste_id=?", (image_id, paste_id)
    ).fetchone()
    if not image:
        abort(404)
    return send_file(
        active_path(paste_id) / image["stored_name"],
        mimetype="application/octet-stream" if image["encrypted"] else image["mime_type"],
        as_attachment=request.args.get("download") == "1",
        download_name="encrypted-image.bin" if image["encrypted"] else image["original_name"],
        conditional=True,
    )


@bp.get("/p/<paste_id>/thumbnail/<int:image_id>")
def paste_thumbnail(paste_id: str, image_id: int):
    get_paste_or_404(paste_id)
    image = get_db().execute(
        "SELECT * FROM images WHERE id=? AND paste_id=?", (image_id, paste_id)
    ).fetchone()
    if not image or not image["thumbnail_name"]:
        abort(404)
    return send_file(
        active_path(paste_id) / image["thumbnail_name"],
        mimetype="application/octet-stream" if image["encrypted"] else "image/jpeg",
        conditional=True,
    )


@bp.get("/p/<paste_id>/download")
def download_all(paste_id: str):
    paste = get_paste_or_404(paste_id)
    images = get_db().execute(
        "SELECT * FROM images WHERE paste_id=? ORDER BY position", (paste_id,)
    ).fetchall()
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w", zipfile.ZIP_DEFLATED) as bundle:
        if paste["text_content"]:
            bundle.writestr("paste.txt" if not paste["encrypted"] else "paste.encrypted", paste["text_content"])
        for image in images:
            name = image["original_name"] if not image["encrypted"] else f"image-{image['position'] + 1}.encrypted"
            bundle.write(active_path(paste_id) / image["stored_name"], name)
    memory.seek(0)
    return send_file(memory, as_attachment=True, download_name=f"{paste_id}.zip")


@bp.route("/delete/<paste_id>/<delete_token>", methods=["GET", "POST"])
def creator_delete(paste_id: str, delete_token: str):
    paste = get_paste_or_404(paste_id, active_only=False)
    if not token_matches(delete_token, paste["delete_token_hash"]):
        abort(404)
    if request.method == "POST":
        require_csrf()
        if paste["status"] == "active":
            archive_paste(paste_id, reason="creator_deleted", hidden=True)
        elif paste["status"] == "archived":
            get_db().execute(
                "UPDATE pastes SET status='creator_hidden', archive_reason='creator_deleted' WHERE id=?",
                (paste_id,),
            )
            get_db().commit()
        flash("Paste removed from public view and retained in the admin archive.", "success")
        return redirect(url_for("main.index"))
    return render_template("creator_delete.html", paste=paste)


@bp.get("/past")
def past_pastes():
    search = request.args.get("q", "").strip()
    where = "status='archived'"
    params: list = []
    if search:
        where += " AND (title LIKE ? OR text_preview LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])
    date_from = request.args.get("from", "")
    date_to = request.args.get("to", "")
    if date_from:
        where += " AND archived_at>=?"
        params.append(date_from)
    if date_to:
        where += " AND archived_at<?"
        params.append(date_to + "T23:59:59+00:00")
    rows, page, pages = paginated_query(where, params, "archived_at DESC")
    return render_template(
        "past.html",
        pastes=rows,
        page=page,
        pages=pages,
        search=search,
        date_from=date_from,
        date_to=date_to,
    )


@bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        require_csrf()
        if rate_limited(
            "admin-login-failure",
            current_app.config["LOGIN_FAILURES"],
            current_app.config["LOGIN_WINDOW_MINUTES"],
        ):
            flash("Too many failed login attempts. Try again later.", "error")
            return render_template("admin_login.html"), 429
        if admin_password_valid(request.form.get("username", ""), request.form.get("password", "")):
            session.clear()
            session["is_admin"] = True
            session["csrf_token"] = random_token(24)
            session.permanent = True
            return redirect(url_for("main.admin_dashboard"))
        record_event("admin-login-failure")
        flash("Invalid credentials.", "error")
    return render_template("admin_login.html")


@bp.post("/admin/logout")
@admin_required
def admin_logout():
    require_csrf()
    session.clear()
    return redirect(url_for("main.index"))


@bp.get("/admin")
@admin_required
def admin_dashboard():
    search = request.args.get("q", "").strip()
    db = get_db()
    if search:
        rows = db.execute(
            """SELECT * FROM pastes WHERE id LIKE ? OR title LIKE ? OR text_preview LIKE ?
               ORDER BY created_at DESC LIMIT 200""",
            (f"%{search}%", f"%{search}%", f"%{search}%"),
        ).fetchall()
    else:
        rows = db.execute("SELECT * FROM pastes ORDER BY created_at DESC LIMIT 200").fetchall()
    counts = {
        row["status"]: row["count"]
        for row in db.execute("SELECT status, COUNT(*) count FROM pastes GROUP BY status")
    }
    return render_template("admin_dashboard.html", pastes=rows, counts=counts, search=search)


@bp.get("/admin/p/<paste_id>")
@admin_required
def admin_paste(paste_id: str):
    paste = get_paste_or_404(paste_id, active_only=False)
    images = get_db().execute(
        "SELECT * FROM images WHERE paste_id=? ORDER BY position", (paste_id,)
    ).fetchall()
    return render_template("admin_paste.html", paste=paste, images=images)


@bp.post("/admin/p/<paste_id>/restore")
@admin_required
def admin_restore(paste_id: str):
    require_csrf()
    if not restore_paste(paste_id):
        abort(400, "Paste cannot be restored.")
    flash("Paste restored for a fresh 30 days.", "success")
    return redirect(url_for("main.admin_paste", paste_id=paste_id))


@bp.post("/admin/p/<paste_id>/delete")
@admin_required
def admin_delete(paste_id: str):
    require_csrf()
    if not permanently_delete(paste_id):
        abort(404)
    flash("Paste permanently deleted.", "success")
    return redirect(url_for("main.admin_dashboard"))


@bp.post("/admin/pastes/delete")
@admin_required
def admin_batch_delete():
    require_csrf()
    paste_ids = list(dict.fromkeys(request.form.getlist("paste_ids")))
    if not paste_ids:
        flash("Select at least one paste to delete.", "error")
        return redirect(url_for("main.admin_dashboard"))
    if len(paste_ids) > 200:
        abort(400, "Too many pastes selected.")

    deleted = sum(1 for paste_id in paste_ids if permanently_delete(paste_id))
    if deleted:
        flash(
            f"{deleted} paste{'s' if deleted != 1 else ''} permanently deleted.",
            "success",
        )
    else:
        flash("None of the selected pastes still existed.", "error")
    return redirect(url_for("main.admin_dashboard"))


@bp.get("/admin/p/<paste_id>/archive")
@admin_required
def admin_download_archive(paste_id: str):
    paste = get_paste_or_404(paste_id, active_only=False)
    if not paste["archive_filename"]:
        abort(404)
    return send_file(
        archive_path(paste["archive_filename"]),
        as_attachment=True,
        download_name=paste["archive_filename"],
    )


@bp.app_errorhandler(400)
@bp.app_errorhandler(403)
@bp.app_errorhandler(404)
@bp.app_errorhandler(413)
@bp.app_errorhandler(429)
def friendly_error(error):
    return render_template("error.html", error=error), error.code
