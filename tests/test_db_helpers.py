from __future__ import annotations

from pathlib import Path

from src.db import deactivate_etf, get_connection, get_setting, init_db, set_setting, upsert_etf


def test_settings_round_trip(tmp_path: Path) -> None:
    conn = get_connection(tmp_path / "t.db")
    try:
        init_db(conn)
        assert get_setting(conn, "missing", "default") == "default"
        set_setting(conn, "monthly_amount", "500")
        assert get_setting(conn, "monthly_amount") == "500"
        set_setting(conn, "monthly_amount", "700")
        assert get_setting(conn, "monthly_amount") == "700"
    finally:
        conn.close()


def test_upsert_and_deactivate_etf(tmp_path: Path) -> None:
    conn = get_connection(tmp_path / "t.db")
    try:
        init_db(conn)
        upsert_etf(conn, ticker="VOO", name="Vanguard S&P 500 ETF", market="US", currency="USD", etf_type="broad")
        upsert_etf(conn, ticker="VOO", name="VOO renamed", market="US", currency="USD", etf_type="broad")
        row = conn.execute("SELECT name, active FROM etf WHERE ticker='VOO'").fetchone()
        assert row["name"] == "VOO renamed"
        assert row["active"] == 1

        deactivate_etf(conn, "VOO", delete_history=False)
        row = conn.execute("SELECT active FROM etf WHERE ticker='VOO'").fetchone()
        assert row["active"] == 0
    finally:
        conn.close()
