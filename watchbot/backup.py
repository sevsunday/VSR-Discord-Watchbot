"""Nightly backup: python -m watchbot.backup

Copies the live database into data/backups/watchbot-YYYY-MM-DD.db using SQLite's
online backup, so it's safe while the bot is running, and keeps the newest 7.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import date
from pathlib import Path

from watchbot.config import load_dotenv

KEEP = 7


def backup(db_path: Path, backup_dir: Path, keep: int = KEEP, today: date | None = None) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"watchbot-{(today or date.today()).isoformat()}.db"
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    for old in sorted(backup_dir.glob("watchbot-*.db"))[:-keep]:
        old.unlink()
    return target


def main() -> int:
    import os

    load_dotenv()
    db_path = Path(os.environ.get("DB_PATH", "data/watchbot.db"))
    if not db_path.exists():
        print(f"No database at {db_path}", file=sys.stderr)
        return 1
    print(backup(db_path, db_path.parent / "backups"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
