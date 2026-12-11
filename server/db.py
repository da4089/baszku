"""SQLite access and schema migrations.

The schema version lives in PRAGMA user_version; migrate() applies any
newer entries of MIGRATIONS at startup. Append to MIGRATIONS, never edit
an entry that has been deployed.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = Path(os.environ.get("BASZKU_DB", ROOT / "data" / "baszku.db"))

MIGRATIONS = [
    # 1: initial schema
    """
    CREATE TABLE users (
        id              INTEGER PRIMARY KEY,
        username        TEXT NOT NULL UNIQUE COLLATE NOCASE,
        display_name    TEXT NOT NULL,
        pw_hash         TEXT NOT NULL,
        is_admin        INTEGER NOT NULL DEFAULT 0,
        unlock_all      INTEGER NOT NULL DEFAULT 0,
        must_change_pw  INTEGER NOT NULL DEFAULT 0,
        daily_goal      INTEGER NOT NULL DEFAULT 20,
        xp_total        INTEGER NOT NULL DEFAULT 0,
        streak          INTEGER NOT NULL DEFAULT 0,
        streak_best     INTEGER NOT NULL DEFAULT 0,
        last_active_day TEXT,
        last_freeze_day TEXT,
        rank            INTEGER NOT NULL DEFAULT 0,
        created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE sessions (
        token       TEXT PRIMARY KEY,
        user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        expires_at  TEXT NOT NULL
    );
    CREATE TABLE daily_xp (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        day     TEXT NOT NULL,
        xp      INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, day)
    );
    CREATE TABLE lesson_progress (
        user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        lesson_id       TEXT NOT NULL,
        completions     INTEGER NOT NULL DEFAULT 0,
        best_score      REAL NOT NULL DEFAULT 0,
        first_completed TEXT,
        last_completed  TEXT,
        PRIMARY KEY (user_id, lesson_id)
    );
    CREATE TABLE word_progress (
        user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        word_id   TEXT NOT NULL,
        strength  INTEGER NOT NULL DEFAULT 0,
        correct   INTEGER NOT NULL DEFAULT 0,
        wrong     INTEGER NOT NULL DEFAULT 0,
        last_seen TEXT,
        due       TEXT,
        PRIMARY KEY (user_id, word_id)
    );
    CREATE INDEX word_progress_due ON word_progress (user_id, due);
    CREATE TABLE lesson_sessions (
        id          TEXT PRIMARY KEY,
        user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        kind        TEXT NOT NULL,
        lesson_id   TEXT,
        exercises   TEXT NOT NULL,
        results     TEXT NOT NULL DEFAULT '{}',
        created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        finished_at TEXT
    );
    CREATE TABLE league_results (
        week_start TEXT NOT NULL,
        user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        xp         INTEGER NOT NULL,
        position   INTEGER,
        old_rank   INTEGER NOT NULL,
        new_rank   INTEGER NOT NULL,
        PRIMARY KEY (week_start, user_id)
    );
    CREATE TABLE settings (
        key   TEXT PRIMARY KEY,
        value TEXT
    );
    """,
]


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(path or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def migrate(path: str | Path | None = None) -> int:
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for i, sql in enumerate(MIGRATIONS[version:], start=version + 1):
            with conn:
                conn.executescript("BEGIN;" + sql + f";PRAGMA user_version = {i};COMMIT;")
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def get_setting(conn, key: str, default=None):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def set_setting(conn, key: str, value):
    conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def apply_renames(path, renames: dict[str, str]):
    """Move word progress from renamed lexicon ids to their new ids."""
    if not renames:
        return
    conn = connect(path)
    try:
        with conn:
            for old, new in renames.items():
                conn.execute("UPDATE OR IGNORE word_progress SET word_id = ? WHERE word_id = ?",
                             (new, old))
                conn.execute("DELETE FROM word_progress WHERE word_id = ?", (old,))
    finally:
        conn.close()
