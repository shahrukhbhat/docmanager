"""Deduplication store for tracking already-notified document IDs.

Persists a set of document IDs to a JSON file so notifications survive restarts.
"""

import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

# Path to the JSON file storing notified document IDs
DEDUP_STORE_PATH = os.environ.get("DEDUP_STORE_PATH", "/tmp/notified_docs.json")

# In-memory store (set of document ID strings)
_store: set[str] = set()
_loaded: bool = False


def _get_store_path() -> Path:
    """Return current store path, reading env var at call time."""
    return Path(os.environ.get("DEDUP_STORE_PATH", "/tmp/notified_docs.json"))


def load() -> set[str]:
    """Load the deduplication store from disk.

    Returns:
        Set of already-notified document IDs.
        Returns empty set if file doesn't exist or cannot be parsed.
    """
    global _store, _loaded
    path = _get_store_path()
    if not path.exists():
        logger.info("Dedup store file not found at %s — starting with empty store", path)
        _store = set()
        _loaded = True
        return _store

    try:
        data = json.loads(path.read_text())
        if isinstance(data, list):
            _store = set(data)
        else:
            logger.warning("Unexpected dedup store format — starting with empty store")
            _store = set()
        logger.info("Loaded %d notified document IDs from %s", len(_store), path)
    except Exception as e:
        logger.warning("Failed to parse dedup store at %s: %s — starting with empty store", path, e)
        _store = set()

    _loaded = True
    return _store


def save() -> None:
    """Persist the current in-memory store to disk."""
    path = _get_store_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sorted(_store)))
        logger.debug("Dedup store saved with %d entries to %s", len(_store), path)
    except Exception as e:
        logger.error("Failed to save dedup store to %s: %s", path, e)
        raise


def is_notified(doc_id: str) -> bool:
    """Check whether a document ID has already been notified.

    Args:
        doc_id: Unique document identifier (DocumentInfoRecord key).

    Returns:
        True if the document was already notified; False otherwise.
    """
    global _loaded
    if not _loaded:
        load()
    return doc_id in _store


def mark_notified(doc_id: str) -> None:
    """Record a document as notified and persist the store.

    Logs M5 milestone on success or failure.

    Args:
        doc_id: Unique document identifier to mark as notified.
    """
    global _loaded
    if not _loaded:
        load()

    _store.add(doc_id)
    try:
        save()
        logger.info("M5.achieved: deduplication record saved for DocumentNumber=%s", doc_id)
    except Exception as e:
        logger.error(
            "M5.missed: failed to save deduplication record for DocumentNumber=%s – Reason=%s",
            doc_id,
            e,
        )
        raise
