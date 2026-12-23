from __future__ import annotations

import sqlite3
from pathlib import Path

from src.backup import backup_db
from src.db import get_connection, init_db, seed_etfs


def test_backup_creates_dated_copy(tmp_path: Path) -> None:
    db_path = tmp_path / "vigilant_octo.db"
    conn = get_connection(db_path)
    try:
        init_db(conn)
        seed_etfs(conn, Path(__file__).resolve().parents[1] / "config" / "watchlist.yaml")
    finally:
        conn.close()

    backup_dir = tmp_path / "backups"
    dest = backup_db(db_path=db_path, backup_dir=backup_dir)
    assert dest.exists()
    assert dest.parent == backup_dir
    assert dest.name.startswith("vigilant_octo-")
    assert dest.suffix == ".db"

    bconn = sqlite3.connect(dest)
    try:
        tables = [r[0] for r in bconn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        assert "etf" in tables
        count = bconn.execute("SELECT COUNT(*) FROM etf").fetchone()[0]
        assert count >= 1
    finally:
        bconn.close()
