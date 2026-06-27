"""Unit tests for fetch_new_documents tool (CF/direct S4Client version)."""

from __future__ import annotations

import pytest
from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# FakeClient helpers (shared across test modules)
# ---------------------------------------------------------------------------

@dataclass
class FakeCall:
    method: str
    path: str
    params: dict
    user_identity: str | None
    body: dict | None = None


@dataclass
class FakeS4Client:
    """In-memory fake for S4Client -- no HTTP, no destination resolution."""
    responses: dict[str, Any] = field(default_factory=dict)
    calls: list[FakeCall] = field(default_factory=list)

    def _resolve(self, call: FakeCall) -> dict:
        for needle, payload in self.responses.items():
            if needle in call.path:
                if callable(payload):
                    return payload(call)
                return dict(payload) if isinstance(payload, dict) else payload
        return {"results": []}

    async def get(self, service_path, params=None, user_identity=None):
        call = FakeCall("GET", service_path, dict(params or {}), user_identity)
        self.calls.append(call)
        return self._resolve(call)

    async def post(self, service_path, body, service_root, user_identity=None):
        call = FakeCall("POST", service_path, {}, user_identity, body)
        self.calls.append(call)
        return self._resolve(call)


def make_fake(responses: dict[str, Any] | None = None) -> FakeS4Client:
    return FakeS4Client(responses=dict(responses or {}))


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fetch_returns_documents_on_success(add_agent_to_path):
    """Should return parsed document list when S4Client returns records."""
    from tools.fetch_new_documents import fetch_new_documents

    fake = make_fake({
        "A_DocumentInfoRecord": {
            "results": [
                {
                    "DocumentInfoRecord": "000000000001",
                    "DocumentType": "DRW",
                    "DocumentVersion": "00",
                    "DocumentPart": "000",
                    "DocumentDescription": "Test Drawing",
                    "CreatedByUser": "JSMITH",
                    "CreationDate": "/Date(1750000000000)/",
                }
            ]
        }
    })

    docs = await fetch_new_documents(since_timestamp="2024-01-01T00:00:00", s4=fake)

    assert len(docs) == 1
    assert docs[0]["DocumentInfoRecord"] == "000000000001"
    assert docs[0]["DocumentType"] == "DRW"
    assert docs[0]["DocumentDescription"] == "Test Drawing"
    assert docs[0]["CreatedByUser"] == "JSMITH"
    assert "_key" in docs[0]


@pytest.mark.asyncio
async def test_fetch_returns_empty_on_error_response(add_agent_to_path):
    """Should return empty list when S4Client returns an error dict."""
    from tools.fetch_new_documents import fetch_new_documents

    fake = make_fake({
        "A_DocumentInfoRecord": {"error": True, "status_code": 401, "message": "Unauthorized"}
    })

    docs = await fetch_new_documents(since_timestamp="2024-01-01T00:00:00", s4=fake)
    assert docs == []


@pytest.mark.asyncio
async def test_fetch_returns_empty_on_exception(add_agent_to_path):
    """Should return empty list when S4Client.get raises an exception."""
    from tools.fetch_new_documents import fetch_new_documents

    class BrokenClient:
        async def get(self, *a, **kw):
            raise RuntimeError("Network error")

    docs = await fetch_new_documents(since_timestamp="2024-01-01T00:00:00", s4=BrokenClient())
    assert docs == []


@pytest.mark.asyncio
async def test_fetch_calls_client_with_correct_filter(add_agent_to_path):
    """Should pass OData filter with CreationDate gt and $top=100."""
    from tools.fetch_new_documents import fetch_new_documents

    fake = make_fake({"A_DocumentInfoRecord": {"results": []}})

    await fetch_new_documents(since_timestamp="2024-06-01T12:00:00", s4=fake)

    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert "A_DocumentInfoRecord" in call.path
    assert "CreationDate" in call.params.get("$filter", "")
    assert "gt" in call.params.get("$filter", "")
    assert call.params.get("$top") == 100


@pytest.mark.asyncio
async def test_fetch_handles_empty_results(add_agent_to_path):
    """Should return empty list when entity set returns no records."""
    from tools.fetch_new_documents import fetch_new_documents

    fake = make_fake({"A_DocumentInfoRecord": {"results": []}})
    docs = await fetch_new_documents(since_timestamp="2024-01-01T00:00:00", s4=fake)
    assert docs == []


@pytest.mark.asyncio
async def test_fetch_builds_composite_key(add_agent_to_path):
    """Each returned doc should have a _key field of form DocumentInfoRecord|DocumentType."""
    from tools.fetch_new_documents import fetch_new_documents

    fake = make_fake({
        "A_DocumentInfoRecord": {
            "results": [
                {
                    "DocumentInfoRecord": "DOC001",
                    "DocumentType": "SPE",
                    "DocumentDescription": "A spec",
                    "CreatedByUser": "USER1",
                    "CreationDate": "/Date(1750000000000)/",
                }
            ]
        }
    })

    docs = await fetch_new_documents(since_timestamp="2024-01-01T00:00:00", s4=fake)
    assert docs[0]["_key"] == "DOC001|SPE"
