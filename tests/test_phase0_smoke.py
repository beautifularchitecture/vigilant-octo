from pathlib import Path

from main import CONFIG_DIR, load_yaml, main


def test_load_thresholds_yaml() -> None:
    data = load_yaml(CONFIG_DIR / "thresholds.yaml")
    assert data["score"]["start"] == 50
    assert data["verdict"]["invest_now_min"] == 65
    assert data["signals"]["rsi_14"]["overbought"] == 75


def test_load_watchlist_yaml() -> None:
    data = load_yaml(CONFIG_DIR / "watchlist.yaml")
    etfs = data["etfs"]
    tickers = {e["ticker"] for e in etfs}
    assert "CBA.AX" in tickers
    assert "IVV.AX" in tickers
    assert "VAS.AX" in tickers
    assert "VOO" in tickers
    assert all(e["etf_type"] in {"broad", "narrow"} for e in etfs)


def test_main_prints_hello_and_loads_configs(capsys) -> None:
    main()
    out = capsys.readouterr().out
    assert "Hello from vigilant-octo" in out
    assert "Loaded thresholds.yaml" in out
    assert "Loaded watchlist.yaml" in out
    assert "IVV.AX" in out
