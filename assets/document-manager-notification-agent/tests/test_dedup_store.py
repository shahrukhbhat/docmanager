"""Unit tests for dedup_store module."""

import json
import os
import pytest
from pathlib import Path


@pytest.fixture(autouse=True)
def reset_dedup_store(tmp_path, add_agent_to_path, monkeypatch):
    """Reset the dedup store state and use a temp file path for each test."""
    import dedup_store

    test_store_path = str(tmp_path / "test_notified_docs.json")
    monkeypatch.setenv("DEDUP_STORE_PATH", test_store_path)

    # Reset module-level state
    dedup_store._store = set()
    dedup_store._loaded = False

    yield test_store_path

    # Reset after test
    dedup_store._store = set()
    dedup_store._loaded = False


def test_is_notified_returns_false_for_unknown_doc(add_agent_to_path):
    """Should return False for a document ID that hasn't been notified."""
    import dedup_store
    assert dedup_store.is_notified("DOC-9999") is False


def test_mark_notified_stores_doc_id(add_agent_to_path, tmp_path):
    """Should store the document ID and persist it to disk."""
    import dedup_store

    dedup_store.mark_notified("DOC-001")

    assert dedup_store.is_notified("DOC-001") is True
    store_path = os.environ.get("DEDUP_STORE_PATH", "/tmp/notified_docs.json")
    saved = json.loads(Path(store_path).read_text())
    assert "DOC-001" in saved


def test_load_empty_when_file_missing(add_agent_to_path, tmp_path):
    """Should return empty set when the store file doesn't exist."""
    import dedup_store

    result = dedup_store.load()
    assert result == set()
    assert dedup_store._loaded is True


def test_load_from_existing_file(add_agent_to_path, tmp_path):
    """Should load existing IDs from disk on first access."""
    import dedup_store

    store_path = os.environ.get("DEDUP_STORE_PATH", "/tmp/notified_docs.json")
    Path(store_path).write_text(json.dumps(["DOC-100", "DOC-200"]))

    result = dedup_store.load()
    assert "DOC-100" in result
    assert "DOC-200" in result


def test_save_and_load_roundtrip(add_agent_to_path):
    """Should persist and restore the full store correctly."""
    import dedup_store

    dedup_store._store = {"DOC-A", "DOC-B", "DOC-C"}
    dedup_store._loaded = True
    dedup_store.save()

    # Reset in-memory state to simulate restart
    dedup_store._store = set()
    dedup_store._loaded = False

    loaded = dedup_store.load()
    assert "DOC-A" in loaded
    assert "DOC-B" in loaded
    assert "DOC-C" in loaded


def test_load_handles_corrupt_file_gracefully(add_agent_to_path):
    """Should return empty set when the store file is corrupt."""
    import dedup_store

    store_path = os.environ.get("DEDUP_STORE_PATH", "/tmp/notified_docs.json")
    Path(store_path).write_text("NOT VALID JSON {{{{")

    result = dedup_store.load()
    assert result == set()


def test_mark_notified_raises_on_save_failure(add_agent_to_path, monkeypatch):
    """Should raise if save fails (so caller can handle retry)."""
    import dedup_store

    def bad_save():
        raise OSError("disk full")

    monkeypatch.setattr(dedup_store, "save", bad_save)
    dedup_store._loaded = True

    with pytest.raises(OSError):
        dedup_store.mark_notified("DOC-FAIL")


def test_dedup_prevents_duplicate_entries(add_agent_to_path):
    """Marking the same doc ID twice should keep only one entry."""
    import dedup_store

    dedup_store.mark_notified("DOC-DUP")
    dedup_store.mark_notified("DOC-DUP")

    assert dedup_store.is_notified("DOC-DUP") is True
    store_path = os.environ.get("DEDUP_STORE_PATH", "/tmp/notified_docs.json")
    saved = json.loads(Path(store_path).read_text())
    assert saved.count("DOC-DUP") == 1
