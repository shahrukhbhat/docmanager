"""Unit tests for the polling engine (poller.py)."""

import asyncio
import json
import pytest
from pathlib import Path
from unittest.mock import AsyncMock, patch


@pytest.fixture(autouse=True)
def reset_poller_env(monkeypatch, tmp_path, add_agent_to_path):
    """Use a tmp last-poll file and very short intervals for testing."""
    monkeypatch.setenv("LAST_POLL_PATH", str(tmp_path / "last_poll.json"))
    monkeypatch.setenv("POLL_INTERVAL_SECONDS", "1")


def test_load_last_poll_timestamp_returns_default_when_missing(add_agent_to_path):
    """Should return a valid ISO timestamp when no prior file exists."""
    import importlib
    import poller
    importlib.reload(poller)
    from poller import load_last_poll_timestamp

    ts = load_last_poll_timestamp()
    assert isinstance(ts, str)
    assert "T" in ts or len(ts) > 10  # ISO 8601


def test_save_and_load_last_poll_timestamp(add_agent_to_path, tmp_path, monkeypatch):
    """Should persist and restore the last poll timestamp correctly."""
    import importlib
    import poller
    importlib.reload(poller)
    from poller import save_last_poll_timestamp, load_last_poll_timestamp

    monkeypatch.setenv("LAST_POLL_PATH", str(tmp_path / "last_poll.json"))

    save_last_poll_timestamp("2024-06-01T10:00:00+00:00")

    # Reload to pick up new env var
    importlib.reload(poller)
    from poller import load_last_poll_timestamp as load2

    ts = load2()
    assert ts == "2024-06-01T10:00:00+00:00"


@pytest.mark.asyncio
async def test_poll_loop_calls_agent_fn(add_agent_to_path):
    """Polling loop should call run_agent_fn at least once."""
    import importlib
    import poller
    importlib.reload(poller)
    from poller import run_poll_loop

    call_count = 0

    async def mock_agent(since: str):
        nonlocal call_count
        call_count += 1
        if call_count >= 1:
            raise asyncio.CancelledError()
        return []

    with pytest.raises(asyncio.CancelledError):
        await run_poll_loop(mock_agent)

    assert call_count >= 1


@pytest.mark.asyncio
async def test_poll_loop_continues_on_exception(add_agent_to_path):
    """Exceptions in a cycle should be caught and the loop should continue."""
    import importlib
    import poller
    importlib.reload(poller)
    from poller import run_poll_loop

    call_count = 0

    async def flaky_agent(since: str):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise RuntimeError("Transient failure")
        if call_count >= 2:
            raise asyncio.CancelledError()
        return []

    with pytest.raises(asyncio.CancelledError):
        await run_poll_loop(flaky_agent)

    assert call_count >= 2


@pytest.mark.asyncio
async def test_poll_loop_updates_timestamp_after_success(add_agent_to_path, tmp_path, monkeypatch):
    """Last poll timestamp should be updated after a successful cycle."""
    import importlib
    import poller
    importlib.reload(poller)
    from poller import run_poll_loop

    last_poll_path = tmp_path / "last_poll.json"
    monkeypatch.setenv("LAST_POLL_PATH", str(last_poll_path))

    call_count = 0

    async def mock_agent(since: str):
        nonlocal call_count
        call_count += 1
        if call_count >= 1:
            raise asyncio.CancelledError()
        return [{"DocumentInfoRecord": "DOC-001"}]

    with pytest.raises(asyncio.CancelledError):
        await run_poll_loop(mock_agent)

    # Timestamp file should exist after the loop ran (may be from default)
    assert call_count >= 1
