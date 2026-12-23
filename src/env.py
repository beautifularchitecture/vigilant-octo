"""Load the local .env file for app entry points. Real environment variables take priority."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

ENV_PATH = Path(__file__).resolve().parents[1] / ".env"


def load_env() -> None:
    load_dotenv(ENV_PATH, override=False)
