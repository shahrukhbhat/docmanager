"""Integration test: end-to-end poll cycle with all external dependencies mocked.

Tests the full flow:
  S4Client (fake) -> fetch_new_documents -> dedup check -> email dispatch -> dedup save
"""

from __future__ import annotations

import json
import os
import pytest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch


# ---------------------------------------------------------------------------
# FakeS4Client (same shape as in test_fetch_new_documents.py)
# ---------------------------------------------------------------------------

@dataclass
class FakeCall:
    method: str
    path: str
    params: dict
    user_identity: str | None


@dataclass
class FakeS4Client:
    responses: dict[str, Any] = field(default_factory=dict)
    calls: list[FakeCall] = field(default_factory=list)

    def _resolve(self, call: FakeCall) -> dict:
        for needle, payload in self.responses.items():
            if needle in call.path:
                return dict(payload) if isinstance(payload, dict) else payload
        return {"results": []}

    async def get(self, service_path, params=None, user_identity=None):
        call = FakeCall("GET", service_path, dict(params or {}), user_identity)
        self.calls.append(call)
        return self._resolve(call)

    async def post(self, service_path, body, service_root, user_identity=None):
        call = FakeCall("POST", service_path, {}, user_identity)
        self.calls.append(call)
        return self._resolve(call)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def setup_smtp_env(monkeypatch):
    """Provide SMTP environment variables."""
    monkeypatch.setenv("SMTP_HOST", "smtp.test.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "agent@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "testpassword")
    monkeypatch.setenv("EMAIL_SENDER", "agent@example.com")
    monkeypatch.setenv("EMAIL_RECIPIENT", "shahrukh.bhat@sap.com")
    monkeypatch.setenv("SMTP_USE_TLS", "true")


@pytest.fixture()
def reset_dedup(tmp_path, monkeypatch):
    """Use temp file and reset in-memory state."""
    import dedup_store
    monkeypatch.setenv("DEDUP_STORE_PATH", str(tmp_path / "notified.json"))
    dedup_store._store = set()
    dedup_store._loaded = False
    yield
    dedup_store._store = set()
    dedup_store._loaded = False


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_full_poll_cycle_sends_email_and_saves_dedup(
    add_agent_to_path, setup_smtp_env, reset_dedup
):
    """Full cycle: FakeS4Client returns 1 doc -> email sent -> dedup saved."""
    import dedup_store
    from agent import SampleAgent

    fake = FakeS4Client(responses={
        "A_DocumentInfoRecord": {
            "results": [
                {
                    "DocumentInfoRecord": "000000000042",
                    "DocumentType": "DRW",
                    "DocumentVersion": "00",
                    "DocumentPart": "000",
                    "DocumentDescription": "Integration Test Drawing",
                    "CreatedByUser": "TESTUSER",
                    "CreationDate": "/Date(1750000000000)/",
                }
            ]
        }
    })

    agent = SampleAgent(s4_client=fake)

    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_server = MagicMock()
        mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

        result = await agent._run_agent(since="2024-01-01T00:00:00")

    assert len(result) == 1
    assert result[0]["DocumentInfoRecord"] == "000000000042"

    # Email should have been sent
    assert mock_server.send_message.called
    sent_msg = mock_server.send_message.call_args[0][0]
    assert "Integration Test Drawing" in sent_msg["Subject"]
    assert "shahrukh.bhat@sap.com" in sent_msg["To"]

    # Dedup should be saved
    doc_key = "000000000042|DRW"
    assert dedup_store.is_notified(doc_key)


@pytest.mark.asyncio
async def test_full_cycle_skips_already_notified_doc(
    add_agent_to_path, setup_smtp_env, reset_dedup
):
    """Already-notified documents should be skipped (no email sent)."""
    import json as _json
    import dedup_store
    from agent import SampleAgent

    store_path = os.environ.get("DEDUP_STORE_PATH", "/tmp/notified_docs.json")
    Path(store_path).write_text(_json.dumps(["000000000042|DRW"]))
    dedup_store._store = set()
    dedup_store._loaded = False

    fake = FakeS4Client(responses={
        "A_DocumentInfoRecord": {
            "results": [
                {
                    "DocumentInfoRecord": "000000000042",
                    "DocumentType": "DRW",
                    "DocumentVersion": "00",
                    "DocumentPart": "000",
                    "DocumentDescription": "Already Notified",
                    "CreatedByUser": "TESTUSER",
                    "CreationDate": "/Date(1750000000000)/",
                }
            ]
        }
    })

    agent = SampleAgent(s4_client=fake)

    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_server = MagicMock()
        mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

        result = await agent._run_agent(since="2024-01-01T00:00:00")

    assert result == []
    mock_server.send_message.assert_not_called()


@pytest.mark.asyncio
async def test_full_cycle_returns_empty_when_no_docs(
    add_agent_to_path, setup_smtp_env, reset_dedup
):
    """Should return empty list and not send email when no new docs found."""
    from agent import SampleAgent

    fake = FakeS4Client(responses={"A_DocumentInfoRecord": {"results": []}})
    agent = SampleAgent(s4_client=fake)

    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_server = MagicMock()
        mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

        result = await agent._run_agent(since="2024-01-01T00:00:00")

    assert result == []
    mock_server.send_message.assert_not_called()


@pytest.mark.asyncio
async def test_full_cycle_does_not_dedup_on_email_failure(
    add_agent_to_path, setup_smtp_env, reset_dedup
):
    """If email send fails, document should NOT be added to dedup store (retry next cycle)."""
    import dedup_store
    from agent import SampleAgent

    fake = FakeS4Client(responses={
        "A_DocumentInfoRecord": {
            "results": [
                {
                    "DocumentInfoRecord": "000000000099",
                    "DocumentType": "SPE",
                    "DocumentVersion": "00",
                    "DocumentPart": "000",
                    "DocumentDescription": "Retry Test Doc",
                    "CreatedByUser": "RETRY",
                    "CreationDate": "/Date(1750000000000)/",
                }
            ]
        }
    })

    agent = SampleAgent(s4_client=fake)

    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_server = MagicMock()
        mock_server.send_message.side_effect = Exception("SMTP failure")
        mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

        result = await agent._run_agent(since="2024-01-01T00:00:00")

    assert result == []
    assert not dedup_store.is_notified("000000000099|SPE")
