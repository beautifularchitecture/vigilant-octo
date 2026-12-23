"""Weekly SQLite backup (Phase 11).

Copies the DB to a dated backup file. Use sqlite backup API for a consistent snapshot.
"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from src.db import DEFAULT_DB_PATH

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BACKUP_DIR = ROOT / "data" / "backups"


def backup_db(*, db_path: Path = DEFAULT_DB_PATH, backup_dir: Path = DEFAULT_BACKUP_DIR) -> Path:
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    dest = backup_dir / f"vigilant_octo-{stamp}.db"
    src = sqlite3.connect(db_path)
    try:
        dst = sqlite3.connect(dest)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description="Backup the SQLite database (dated copy).")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    args = parser.parse_args()
    dest = backup_db(db_path=args.db, backup_dir=args.backup_dir)
    print(f"Backup created: {dest}")


if __name__ == "__main__":
    main()
