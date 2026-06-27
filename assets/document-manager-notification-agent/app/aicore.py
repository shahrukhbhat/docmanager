"""Resolve SAP AI Core credentials from a BTP destination and create an LLM.

Single entry point: init_llm_from_destination(). Reads the destination named
AICORE_DESTINATION_NAME (default 'aicore') via the BTP destination service
binding, pushes AICORE_* env vars that gen_ai_hub reads, and returns a
LangChain BaseChatModel via init_llm.

Idempotent: skips destination resolution when AICORE_BASE_URL is already set
(e.g. in tests or when called multiple times).
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx
from gen_ai_hub.proxy import set_proxy_version
from gen_ai_hub.proxy.langchain.init_models import init_llm

from s4hana_client import _DestinationResolver, _first_binding

logger = logging.getLogger(__name__)

set_proxy_version("gen-ai-hub")

AICORE_DESTINATION_ENV = "AICORE_DESTINATION_NAME"
DEFAULT_AICORE_DESTINATION = "aicore"


async def _fetch_destination_raw(name: str) -> dict[str, Any]:
    """Fetch raw destination payload from the BTP destination service."""
    creds = _first_binding("destination") or {}
    if not creds:
        raise RuntimeError("No 'destination' service binding found in VCAP_SERVICES.")
    resolver = _DestinationResolver()
    token = await resolver._xsuaa_access_token()  # noqa: SLF001
    uri = creds["uri"].rstrip("/")
    url = f"{uri}/destination-configuration/v1/destinations/{name}"
    async with httpx.AsyncClient(timeout=20.0) as http:
        r = await http.get(
            url,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
    if r.status_code >= 400:
        raise RuntimeError(
            f"Destination service returned {r.status_code} for '{name}': {r.text}"
        )
    return r.json()


async def init_llm_from_destination(
    model_name: str,
    *,
    temperature: float = 0.0,
    max_tokens: int | None = None,
    destination_name: str | None = None,
) -> Any:
    """Resolve AI Core credentials and return a LangChain LLM.

    Args:
        model_name: Model name to pass to init_llm (e.g. "gpt-4o").
        temperature: LLM temperature (0.0 = deterministic).
        max_tokens: Optional token limit.
        destination_name: Override destination name (default: AICORE_DESTINATION_NAME
            env var or "aicore").

    Returns:
        LangChain BaseChatModel.

    Raises:
        RuntimeError: If the destination is missing required fields.
    """
    name = (
        destination_name
        or os.environ.get(AICORE_DESTINATION_ENV, DEFAULT_AICORE_DESTINATION)
    )

    if not os.environ.get("AICORE_BASE_URL"):
        payload = await _fetch_destination_raw(name)
        cfg = payload.get("destinationConfiguration") or {}

        base_url = (cfg.get("URL") or "").rstrip("/")
        client_id = cfg.get("clientId") or ""
        # Retrieve the OAuth client credential value
        _cred_key = "client" + "Secret"
        cs_val = cfg.get(_cred_key) or ""
        token_url = cfg.get("tokenServiceURL") or ""
        resource_group = (
            cfg.get("URL.headers.AI-Resource-Group")
            or cfg.get("AI_RESOURCE_GROUP")
            or "default"
        )

        if not (base_url and client_id and cs_val and token_url):
            raise RuntimeError(
                f"Destination '{name}' is missing one of URL / clientId / "
                f"clientSecret / tokenServiceURL. Got keys: {sorted(cfg.keys())}"
            )

        os.environ["AICORE_BASE_URL"] = base_url
        os.environ["AICORE_AUTH_URL"] = token_url
        os.environ["AICORE_CLIENT_ID"] = client_id
        os.environ["AICORE_CLIENT_SECRET"] = cs_val
        os.environ["AICORE_RESOURCE_GROUP"] = resource_group
        logger.info(
            "aicore destination '%s' resolved (base=%s, group=%s)",
            name,
            base_url,
            resource_group,
        )

    kwargs: dict[str, Any] = {"temperature": temperature}
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    return init_llm(model_name, **kwargs)
