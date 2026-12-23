#!/bin/sh
# Daily update for cron: prices, news, signals and alerts.
cd "$(dirname "$0")/.." || exit 1
PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
mkdir -p data
uv run python -m src.scheduler >> data/cron.log 2>&1
