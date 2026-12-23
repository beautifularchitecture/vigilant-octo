"""Phase 0 entrypoint: verifies the skeleton runs and loads config files."""

from __future__ import annotations

from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parent
CONFIG_DIR = ROOT / "config"


def load_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Expected a YAML mapping in {path}")
    return data


def main() -> None:
    thresholds = load_yaml(CONFIG_DIR / "thresholds.yaml")
    watchlist = load_yaml(CONFIG_DIR / "watchlist.yaml")

    etfs = watchlist.get("etfs", [])
    print("Hello from vigilant-octo (ETF decision-aid skeleton).")
    print(f"Loaded thresholds.yaml: {len(thresholds)} top-level keys")
    print(f"Loaded watchlist.yaml: {len(etfs)} ETF(s)")
    for etf in etfs:
        print(f" - {etf.get('ticker')}: {etf.get('name')}")


if __name__ == "__main__":
    main()
