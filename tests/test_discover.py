from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.db import get_connection, init_db
from src.discover import load_funds, load_scan, public_facts, save_scan, scan

DATES = pd.bdate_range("2023-01-02", periods=600).strftime("%Y-%m-%d")


def _prices(seed: int) -> pd.DataFrame:
    close = 100 * np.cumprod(1 + np.random.default_rng(seed).normal(0.0003, 0.01, len(DATES)))
    return pd.DataFrame({"date": DATES, "adj_close": close})


CONFIG = {
    "similar_correlation": 0.9,
    "funds": [
        {"ticker": "PLAN.AX", "role": "core", "name": "p", "holds": "h", "fee_pct": None},
        {"ticker": "TWIN.AX", "role": "core", "name": "t", "holds": "h", "fee_pct": 0.1},
        {"ticker": "OTHER.AX", "role": "core", "name": "o", "holds": "h", "fee_pct": None},
        {"ticker": "THEME.AX", "role": "narrow", "name": "n", "holds": "h", "fee_pct": None},
        {"ticker": "BROKEN.AX", "role": "core", "name": "b", "holds": "h", "fee_pct": None},
    ],
}


def _fetch(ticker: str) -> pd.DataFrame:
    if ticker == "BROKEN.AX":
        return pd.DataFrame()
    return _prices({"PLAN.AX": 1, "TWIN.AX": 1, "OTHER.AX": 2, "THEME.AX": 3}[ticker])


def test_scan_describes_fit_and_survives_a_failed_fund() -> None:
    result = scan({"PLAN.AX": 100}, CONFIG, _fetch)
    fits = {f["ticker"]: f["fit"] for f in result["funds"]}
    assert fits == {"PLAN.AX": "In your plan", "TWIN.AX": "Similar to your plan",
                    "OTHER.AX": "Adds some variety", "THEME.AX": "Higher-risk extra"}
    assert [f["ticker"] for f in result["funds"]][:2] == ["PLAN.AX", "OTHER.AX"]
    assert result["problems"][0].startswith("BROKEN.AX")
    assert all(f["worst_fall"] <= 0 and f["verdict"] for f in result["funds"])


def test_scan_is_saved_and_ai_facts_exclude_plan_details(tmp_path: Path) -> None:
    conn = get_connection(tmp_path / "t.db")
    init_db(conn)
    assert load_scan(conn) is None
    result = scan({"PLAN.AX": 100}, CONFIG, _fetch)
    save_scan(conn, result)
    assert load_scan(conn) == result
    assert not {"fit", "similarity", "closest_to"} & set(public_facts(result["funds"][0]))
    conn.close()


def test_listed_funds_are_well_formed() -> None:
    funds = load_funds()["funds"]
    assert len({f["ticker"] for f in funds}) == len(funds)
    for f in funds:
        assert f["ticker"].endswith(".AX") and f["role"] in {"core", "narrow", "cushion"} and f["holds"]
        assert f["fee_pct"] is None or (0 < f["fee_pct"] < 2 and f["fee_source"])
