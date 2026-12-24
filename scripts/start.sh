#!/bin/sh
# Start the dashboard on this computer. Stop it with Ctrl+C.
#   scripts/start.sh           open the app
#   scripts/start.sh --update  fetch new prices and news first (may send phone alerts)
cd "$(dirname "$0")/.." || exit 1
PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
    echo "uv is not installed. See https://docs.astral.sh/uv/getting-started/installation/"
    exit 1
fi

case "${1:-}" in
    "") ;;
    --update) uv run python -m src.scheduler || echo "Some updates failed (see above). Starting the app anyway." ;;
    *) echo "Usage: scripts/start.sh [--update]"; exit 2 ;;
esac

exec uv run streamlit run src/dashboard.py --server.showEmailPrompt false
