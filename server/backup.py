"""Nightly backup: uv run python -m server.backup  (run by baszku-backup.timer)

Takes a consistent copy with SQLite's online backup API (safe while the app
is writing), checks it, gzips it into BASZKU_BACKUP_DIR (default: a
backups/ folder next to the database) and deletes backups older than
BASZKU_BACKUP_KEEP_DAYS (default 14).
"""

from __future__ import annotations

import datetime as dt
import gzip
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

from server.db import DEFAULT_DB


def backup(db_path: Path, out_dir: Path, keep_days: int) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = out_dir / f"baszku-{stamp}.db.gz"
    with tempfile.TemporaryDirectory(dir=out_dir) as tmp:
        copy = Path(tmp) / "copy.db"
        src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        dst = sqlite3.connect(copy)
        try:
            src.backup(dst)
            check = dst.execute("PRAGMA integrity_check").fetchone()[0]
            if check != "ok":
                raise RuntimeError(f"integrity check failed: {check}")
        finally:
            src.close()
            dst.close()
        with open(copy, "rb") as f, gzip.open(target, "wb") as g:
            shutil.copyfileobj(f, g)
    cutoff = dt.datetime.now() - dt.timedelta(days=keep_days)
    for old in out_dir.glob("baszku-*.db.gz"):
        if dt.datetime.fromtimestamp(old.stat().st_mtime) < cutoff:
            old.unlink()
    return target


def main():
    db_path = Path(DEFAULT_DB)
    out_dir = Path(os.environ.get("BASZKU_BACKUP_DIR", db_path.parent / "backups"))
    keep = int(os.environ.get("BASZKU_BACKUP_KEEP_DAYS", "14"))
    if not db_path.exists():
        print(f"no database at {db_path}", file=sys.stderr)
        return 1
    print(backup(db_path, out_dir, keep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
