"""Apply backend/migrations/001_initial.sql to the configured DATABASE_URL."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import load_settings
from app.db import Database


def main() -> None:
    settings = load_settings()
    db = Database(settings)
    db.init_schema()
    print(f"Schema initialized successfully using engine: {db.engine}")


if __name__ == "__main__":
    main()
