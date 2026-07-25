from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
from datetime import timedelta

from flask import current_app, request
from werkzeug.security import check_password_hash

from .db import get_db, isoformat, utcnow


def random_token(bytes_count: int = 24) -> str:
    return secrets.token_urlsafe(bytes_count)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_matches(token: str, expected_hash: str) -> bool:
    return hmac.compare_digest(token_hash(token), expected_hash)


def client_ip() -> str:
    return request.remote_addr or "0.0.0.0"


def ip_allowed() -> bool:
    if not current_app.config["LAN_ONLY"]:
        return True
    try:
        address = ipaddress.ip_address(client_ip())
        return any(
            address in ipaddress.ip_network(network, strict=False)
            for network in current_app.config["ALLOWED_NETWORKS"]
        )
    except ValueError:
        return False


def rate_limited(category: str, limit: int, minutes: int) -> bool:
    db = get_db()
    cutoff = isoformat(utcnow() - timedelta(minutes=minutes))
    db.execute("DELETE FROM rate_events WHERE occurred_at < ?", (cutoff,))
    count = db.execute(
        "SELECT COUNT(*) FROM rate_events WHERE category=? AND client_ip=? AND occurred_at>=?",
        (category, client_ip(), cutoff),
    ).fetchone()[0]
    db.commit()
    return count >= limit


def record_event(category: str) -> None:
    db = get_db()
    db.execute(
        "INSERT INTO rate_events(category, client_ip, occurred_at) VALUES(?,?,?)",
        (category, client_ip(), isoformat()),
    )
    db.commit()


def admin_password_valid(username: str, password: str) -> bool:
    return (
        hmac.compare_digest(username, current_app.config["ADMIN_USERNAME"])
        and check_password_hash(current_app.config["ADMIN_PASSWORD_HASH"], password)
    )

