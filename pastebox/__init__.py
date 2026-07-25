from __future__ import annotations

import configparser
import os
from pathlib import Path

from flask import Flask

from .db import close_db, init_db
from .routes import bp


def load_settings(config_path: str | None = None) -> dict:
    root = Path(__file__).resolve().parent.parent
    path = Path(config_path or os.environ.get("PASTEBOX_CONFIG", root / "pastebox.cfg"))
    parser = configparser.ConfigParser(interpolation=None)
    if not path.exists():
        sample = root / "pastebox.cfg.example"
        raise RuntimeError(f"Configuration not found: {path}. Run ./setup.sh or copy {sample}.")
    parser.read(path)
    section = parser["pastebox"]

    def resolved(name: str) -> str:
        value = Path(section[name]).expanduser()
        return str(value if value.is_absolute() else (root / value).resolve())

    return {
        "APP_ROOT": str(root),
        "CONFIG_PATH": str(path.resolve()),
        "HOST": section.get("host", "0.0.0.0"),
        "PORT": section.getint("port", 9911),
        "DATABASE": resolved("database"),
        "ACTIVE_DIR": resolved("active_dir"),
        "ARCHIVE_DIR": resolved("archive_dir"),
        "TEMP_DIR": resolved("temp_dir"),
        "ADMIN_USERNAME": section.get("admin_username", "admin"),
        "ADMIN_PASSWORD_HASH": section["admin_password_hash"],
        "SECRET_KEY": section["session_secret"],
        "MAX_IMAGES": section.getint("max_images", 10),
        "MAX_IMAGE_BYTES": section.getint("max_image_mb", 30) * 1024 * 1024,
        "MAX_PASTE_BYTES": section.getint("max_paste_mb", 40) * 1024 * 1024,
        "MAX_TEXT_BYTES": section.getint("max_text_mb", 1) * 1024 * 1024,
        "ARCHIVE_AFTER_DAYS": section.getint("archive_after_days", 30),
        "TEMP_RETENTION_HOURS": section.getint("temp_retention_hours", 24),
        "UPLOADS_PER_HOUR": section.getint("uploads_per_hour", 50),
        "LOGIN_FAILURES": section.getint("login_failures", 5),
        "LOGIN_WINDOW_MINUTES": section.getint("login_window_minutes", 15),
        "PAGE_SIZE": section.getint("page_size", 25),
        "LAN_ONLY": section.getboolean("lan_only", True),
        "ALLOWED_NETWORKS": [
            item.strip()
            for item in section.get(
                "allowed_networks",
                "127.0.0.0/8,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16",
            ).split(",")
            if item.strip()
        ],
        "MAX_ACTIVE_STORAGE_BYTES": section.getint("max_active_storage_mb", 0) * 1024 * 1024,
        "MAX_CONTENT_LENGTH": section.getint("max_image_mb", 30) * 1024 * 1024 + 1024 * 1024,
    }


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    if test_config is None:
        app.config.update(load_settings())
    else:
        app.config.update(test_config)

    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=False,
        PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 365 * 20,
    )
    for key in ("ACTIVE_DIR", "ARCHIVE_DIR", "TEMP_DIR"):
        Path(app.config[key]).mkdir(parents=True, exist_ok=True)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    app.teardown_appcontext(close_db)
    app.register_blueprint(bp)
    with app.app_context():
        init_db()
    return app

