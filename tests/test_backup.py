import sqlite3
from datetime import date

from watchbot.backup import backup


def test_backup_copies_and_prunes(tmp_path):
    db = tmp_path / "watchbot.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE t (x)")
        conn.execute("INSERT INTO t VALUES (1)")
    out = tmp_path / "backups"
    for day in range(1, 10):
        backup(db, out, keep=7, today=date(2026, 12, day))
    files = sorted(p.name for p in out.iterdir())
    assert files[0] == "watchbot-2026-12-03.db" and len(files) == 7
    with sqlite3.connect(out / files[-1]) as conn:
        assert conn.execute("SELECT x FROM t").fetchone() == (1,)
