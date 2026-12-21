"""Safe deletion and retention cleanup job (DB design Section 4).

1. Mark deleted_at (hides document from user queries immediately).
2. Delete source PDF and export files from private storage.
3. ONLY AFTER all storage deletions succeed, hard-delete the documents row (cascades).
"""

from __future__ import annotations

import logging
from typing import Dict

from app.repository import ClearDocRepository
from app.storage import LocalPrivateStorage

logger = logging.getLogger("cleardoc.cleanup")


def cleanup_deleted_and_expired(
    repo: ClearDocRepository, storage: LocalPrivateStorage, limit: int = 100
) -> Dict[str, int]:
    due = repo.list_documents_due_for_cleanup(limit=limit)
    files_deleted = 0
    docs_deleted = 0
    errors = 0

    for item in due:
        doc_id = str(item["id"])
        repo.mark_document_deleted_if_needed(doc_id)
        all_keys = list(item.get("export_storage_keys") or [])
        if item.get("storage_key"):
            all_keys.append(str(item["storage_key"]))

        storage_ok = True
        for key in all_keys:
            try:
                if storage.delete(key):
                    files_deleted += 1
            except Exception as exc:
                logger.error("Failed to remove storage file for doc %s: %s", doc_id, exc)
                storage_ok = False
                errors += 1

        if storage_ok:
            if repo.hard_delete_document(doc_id):
                docs_deleted += 1

    return {
        "scanned": len(due),
        "files_deleted": files_deleted,
        "documents_hard_deleted": docs_deleted,
        "errors": errors,
    }
