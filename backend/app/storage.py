"""Private local file storage backend.

Uploaded PDFs and exported artifacts are kept outside the database and outside
any public static directory. Database rows hold only relative storage keys
(e.g., private/<document_id>/source.pdf).
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

_KEY_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._/\-]*$")


class StorageError(RuntimeError):
    """Raised when a storage operation fails or a key is invalid."""


class LocalPrivateStorage:
    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir.resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_key(self, storage_key: str) -> Path:
        if (
            not storage_key
            or storage_key.startswith("/")
            or "\\" in storage_key
            or ".." in storage_key.split("/")
            or not _KEY_RE.match(storage_key)
        ):
            raise StorageError("Invalid storage key")
        target = (self.root_dir / storage_key).resolve()
        try:
            target.relative_to(self.root_dir)
        except ValueError as exc:
            raise StorageError("Storage path escapes private root") from exc
        return target

    def put_bytes(self, storage_key: str, data: bytes) -> Path:
        target = self._resolve_key(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".tmp_")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
            raise
        return target

    def get_bytes(self, storage_key: str) -> bytes:
        target = self._resolve_key(storage_key)
        if not target.is_file():
            raise FileNotFoundError(f"Stored file missing for key")
        return target.read_bytes()

    def get_path(self, storage_key: str) -> Path:
        target = self._resolve_key(storage_key)
        if not target.is_file():
            raise FileNotFoundError(f"Stored file missing for key")
        return target

    def exists(self, storage_key: str) -> bool:
        target = self._resolve_key(storage_key)
        return target.is_file()

    def delete(self, storage_key: str) -> bool:
        target = self._resolve_key(storage_key)
        if not target.exists():
            return False
        target.unlink()
        # Clean empty parent directory up to root_dir
        parent = target.parent
        while parent != self.root_dir:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent
        return True
