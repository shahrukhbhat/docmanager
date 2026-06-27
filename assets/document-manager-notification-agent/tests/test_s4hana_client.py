"""Unit tests for s4hana_client.py (BTP destination resolver + S4Client)."""

from __future__ import annotations

import json
import os
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_vcap(dest_url="https://dest-svc.example.com", s4_url="https://my-s4.example.com"):
    return json.dumps({
        "destination": [
            {
                "credentials": {
                    "clientid": "test-cid",
                    "clientsecret": "test-cs",
                    "url": dest_url,
                    "uri": dest_url,
                }
            }
        ]
    })


def make_dest_cfg(base_url="https://my-s4.example.com", auth="BasicAuthentication"):
    return {
        "destinationConfiguration": {
            "URL": base_url,
            "Authentication": auth,
            "User": "S4USER",
            "Password": "S4PASS",
            "ProxyType": "Internet",
        }
    }


# ---------------------------------------------------------------------------
# _first_binding
# ---------------------------------------------------------------------------

def test_first_binding_returns_none_on_empty_vcap(add_agent_to_path, monkeypatch):
    """Should return None when VCAP_SERVICES is not set."""
    monkeypatch.delenv("VCAP_SERVICES", raising=False)
    from s4hana_client import _first_binding
    assert _first_binding("destination") is None


def test_first_binding_returns_none_on_invalid_json(add_agent_to_path, monkeypatch):
    """Should return None when VCAP_SERVICES contains invalid JSON."""
    monkeypatch.setenv("VCAP_SERVICES", "not-json")
    from s4hana_client import _first_binding
    assert _first_binding("destination") is None


def test_first_binding_returns_credentials(add_agent_to_path, monkeypatch):
    """Should return credentials dict from the first binding."""
    monkeypatch.setenv("VCAP_SERVICES", make_vcap())
    from s4hana_client import _first_binding
    creds = _first_binding("destination")
    assert creds is not None
    assert creds["clientid"] == "test-cid"


# ---------------------------------------------------------------------------
# URL building
# ---------------------------------------------------------------------------

def test_build_url_without_leading_slash(add_agent_to_path):
    """Should prepend slash when service_path does not start with /."""
    from s4hana_client import S4Client, Destination
    dest = Destination(url="https://example.com", auth_type="NoAuthentication")
    client = S4Client(destination=dest)
    url = client._build_url("https://example.com", "sap/opu/odata/sap/SRV/Entity")
    assert url == "https://example.com/sap/opu/odata/sap/SRV/Entity"


def test_build_url_with_leading_slash(add_agent_to_path):
    """Should not double the slash when service_path starts with /."""
    from s4hana_client import S4Client, Destination
    dest = Destination(url="https://example.com", auth_type="NoAuthentication")
    client = S4Client(destination=dest)
    url = client._build_url("https://example.com", "/sap/opu/odata/sap/SRV/Entity")
    assert url == "https://example.com/sap/opu/odata/sap/SRV/Entity"


# ---------------------------------------------------------------------------
# _make_auth
# ---------------------------------------------------------------------------

def test_make_auth_basic(add_agent_to_path):
    """Should return httpx.BasicAuth for BasicAuthentication destinations."""
    import httpx
    from s4hana_client import S4Client, Destination
    dest = Destination(url="https://x", auth_type="BasicAuthentication", user="U", pwd="P")
    client = S4Client(destination=dest)
    make_auth_result = client._make_auth(dest)
    assert make_auth_result is not None
    assert isinstance(make_auth_result, httpx.BasicAuth)


def test_make_auth_none_for_no_auth(add_agent_to_path):
    """Should return None for NoAuthentication destinations."""
    from s4hana_client import S4Client, Destination
    dest = Destination(url="https://x", auth_type="NoAuthentication")
    client = S4Client(destination=dest)
    assert client._make_auth(dest) is None


# ---------------------------------------------------------------------------
# get() — response unwrapping
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_unwraps_odata_v2_envelope(add_agent_to_path):
    """S4Client.get() should unwrap {"d": {"results": [...]}} to {"results": [...]}."""
    from s4hana_client import S4Client, Destination

    body = {"d": {"results": [{"ID": "001"}]}}
    dest = Destination(url="https://s4.example.com", auth_type="NoAuthentication")

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = body

    mock_http = AsyncMock()
    mock_http.get = AsyncMock(return_value=mock_response)
    mock_http.__aenter__ = AsyncMock(return_value=mock_http)
    mock_http.__aexit__ = AsyncMock(return_value=False)

    client = S4Client(destination=dest)

    import s4hana_client
    with patch.object(s4hana_client.httpx, "AsyncClient", return_value=mock_http):
        result = await client.get("/sap/opu/odata/sap/SRV/Entity")

    assert result == {"results": [{"ID": "001"}]}


@pytest.mark.asyncio
async def test_get_returns_error_dict_on_4xx(add_agent_to_path):
    """S4Client.get() should return {"error": True, ...} on 4xx responses."""
    from s4hana_client import S4Client, Destination

    dest = Destination(url="https://s4.example.com", auth_type="NoAuthentication")

    mock_response = MagicMock()
    mock_response.status_code = 404
    mock_response.text = "Not Found"

    mock_http = AsyncMock()
    mock_http.get = AsyncMock(return_value=mock_response)
    mock_http.__aenter__ = AsyncMock(return_value=mock_http)
    mock_http.__aexit__ = AsyncMock(return_value=False)

    client = S4Client(destination=dest)

    import s4hana_client
    with patch.object(s4hana_client.httpx, "AsyncClient", return_value=mock_http):
        result = await client.get("/sap/opu/odata/sap/SRV/Entity")

    assert result["error"] is True
    assert result["status_code"] == 404


@pytest.mark.asyncio
async def test_get_handles_non_json_2xx(add_agent_to_path):
    """S4Client.get() should return error dict gracefully on non-JSON 2xx."""
    from s4hana_client import S4Client, Destination

    dest = Destination(url="https://s4.example.com", auth_type="NoAuthentication")

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.side_effect = ValueError("No JSON")
    mock_response.text = "<html>not json</html>"

    mock_http = AsyncMock()
    mock_http.get = AsyncMock(return_value=mock_response)
    mock_http.__aenter__ = AsyncMock(return_value=mock_http)
    mock_http.__aexit__ = AsyncMock(return_value=False)

    client = S4Client(destination=dest)

    import s4hana_client
    with patch.object(s4hana_client.httpx, "AsyncClient", return_value=mock_http):
        result = await client.get("/sap/opu/odata/sap/SRV/Entity")

    assert result.get("error") is True


# ---------------------------------------------------------------------------
# Mandatory params injection
# ---------------------------------------------------------------------------

def test_inject_sap_client_when_present(add_agent_to_path):
    """Should inject sap-client into params when destination has it set."""
    from s4hana_client import S4Client, Destination
    dest = Destination(url="https://x", auth_type="NoAuthentication", sap_client="100")
    client = S4Client(destination=dest)
    params: dict = {}
    client._inject_mandatory_params(dest, params)
    assert params.get("sap-client") == "100"


def test_no_sap_client_injection_when_absent(add_agent_to_path):
    """Should not inject sap-client when destination has none."""
    from s4hana_client import S4Client, Destination
    dest = Destination(url="https://x", auth_type="NoAuthentication", sap_client=None)
    client = S4Client(destination=dest)
    params: dict = {}
    client._inject_mandatory_params(dest, params)
    assert "sap-client" not in params


# ---------------------------------------------------------------------------
# Lazy destination resolution
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_lazy_destination_resolution_called_once(add_agent_to_path):
    """Resolver should be called exactly once across multiple get() calls."""
    from s4hana_client import S4Client, Destination

    dest = Destination(url="https://s4.example.com", auth_type="NoAuthentication")
    resolve_count = 0

    class StubResolver:
        async def resolve(self, name):
            nonlocal resolve_count
            resolve_count += 1
            return dest

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"d": {"results": []}}

    mock_http = AsyncMock()
    mock_http.get = AsyncMock(return_value=mock_response)
    mock_http.__aenter__ = AsyncMock(return_value=mock_http)
    mock_http.__aexit__ = AsyncMock(return_value=False)

    client = S4Client(destination=None, destination_name="S4HANAJS", resolver=StubResolver())

    import s4hana_client
    with patch.object(s4hana_client.httpx, "AsyncClient", return_value=mock_http):
        await client.get("/Entity1")
        await client.get("/Entity2")

    assert resolve_count == 1  # resolved once, cached
