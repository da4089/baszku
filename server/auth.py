"""Passwords (scrypt), sessions and a simple login rate limit."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
import threading
import time

SESSION_DAYS = 60
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}
MIN_PASSWORD = 8


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    candidate = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), dklen=32,
                               n=int(n), r=int(r), p=int(p))
    return hmac.compare_digest(candidate.hex(), digest)


def create_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    expires = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=SESSION_DAYS)).isoformat()
    conn.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
                 (token, user_id, expires))
    return token


def session_user(conn, token: str | None):
    if not token:
        return None
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    return conn.execute("SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
                        "WHERE s.token = ? AND s.expires_at > ?", (token, now)).fetchone()


def delete_session(conn, token: str):
    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def purge_sessions(conn):
    conn.execute("DELETE FROM sessions WHERE expires_at <= ?",
                 (dt.datetime.now(dt.timezone.utc).isoformat(),))


def random_password() -> str:
    return secrets.token_urlsafe(9)


def new_invite_code() -> str:
    return "-".join(secrets.token_hex(2) for _ in range(3))


class LoginLimiter:
    """At most `limit` failed logins per username per `window` seconds."""

    def __init__(self, limit: int = 8, window: int = 600):
        self.limit, self.window = limit, window
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def blocked(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            fails = [t for t in self._fails.get(key, []) if now - t < self.window]
            self._fails[key] = fails
            return len(fails) >= self.limit

    def fail(self, key: str):
        with self._lock:
            self._fails.setdefault(key, []).append(time.monotonic())

    def clear(self, key: str):
        with self._lock:
            self._fails.pop(key, None)
