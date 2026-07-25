from __future__ import annotations

import getpass
import grp
import os
import pwd
import secrets
from pathlib import Path

from werkzeug.security import generate_password_hash


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    config_path = root / "pastebox.cfg"
    if config_path.exists():
        answer = input(f"{config_path} already exists. Replace it? [y/N] ").strip().lower()
        if answer != "y":
            print("Configuration unchanged.")
            return
    while True:
        password = getpass.getpass("Admin password: ")
        confirmation = getpass.getpass("Confirm admin password: ")
        if len(password) < 6:
            print("Use at least 6 characters.")
        elif password != confirmation:
            print("Passwords do not match.")
        else:
            break

    username = getpass.getuser()
    groupname = grp.getgrgid(pwd.getpwnam(username).pw_gid).gr_name
    password_hash = generate_password_hash(password, method="scrypt")
    secret = secrets.token_hex(32)
    content = f"""[pastebox]
host = 0.0.0.0
port = 9911
database = data/pastebox.db
active_dir = data/active
archive_dir = data/archive
temp_dir = data/tmp

admin_username = admin
admin_password_hash = {password_hash}
session_secret = {secret}

max_images = 10
max_image_mb = 30
max_paste_mb = 40
max_text_mb = 1
archive_after_days = 30
temp_retention_hours = 24
uploads_per_hour = 50
login_failures = 5
login_window_minutes = 15
page_size = 25
max_active_storage_mb = 0

lan_only = true
allowed_networks = 127.0.0.0/8, ::1/128, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16
"""
    config_path.write_text(content, encoding="utf-8")
    os.chmod(config_path, 0o600)

    service = f"""[Unit]
Description=PasteBox local paste and image sharing
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User={username}
Group={groupname}
WorkingDirectory={root}
Environment=PASTEBOX_CONFIG={config_path}
ExecStart={root}/.venv/bin/python -m pastebox.serve
Restart=on-failure
RestartSec=5
PrivateTmp=true
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths={root}/data

[Install]
WantedBy=multi-user.target
"""
    archive_service = f"""[Unit]
Description=Archive expired PasteBox content and remove abandoned uploads

[Service]
Type=oneshot
User={username}
Group={groupname}
WorkingDirectory={root}
Environment=PASTEBOX_CONFIG={config_path}
ExecStart={root}/.venv/bin/python -m pastebox.cli maintain
PrivateTmp=true
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths={root}/data
"""
    timer = """[Unit]
Description=Run PasteBox maintenance daily

[Timer]
OnCalendar=daily
Persistent=true
RandomizedDelaySec=15m
Unit=pastebox-archive.service

[Install]
WantedBy=timers.target
"""
    systemd = root / "systemd"
    systemd.mkdir(exist_ok=True)
    (systemd / "pastebox.service.generated").write_text(service, encoding="utf-8")
    (systemd / "pastebox-archive.service.generated").write_text(archive_service, encoding="utf-8")
    (systemd / "pastebox-archive.timer.generated").write_text(timer, encoding="utf-8")
    print(f"Wrote {config_path}")
    print(f"Generated local systemd units in {systemd}")


if __name__ == "__main__":
    main()
