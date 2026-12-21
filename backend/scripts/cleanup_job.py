"""CLI cleanup job: remove private files for soft-deleted/expired docs, then hard-delete rows."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import load_settings
from app.db import Database
from app.repository import ClearDocRepository
from app.services.cleanup import cleanup_deleted_and_expired
from app.storage import LocalPrivateStorage


def main() -> None:
    settings = load_settings()
    db = Database(settings)
    db.init_schema()
    storage = LocalPrivateStorage(settings.storage_dir)
    repo = ClearDocRepository(db)
    stats = cleanup_deleted_and_expired(repo, storage)
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
