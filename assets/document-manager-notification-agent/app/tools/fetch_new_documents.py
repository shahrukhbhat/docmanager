"""Tool for fetching new Document Info Records from S/4HANA via BTP destination.

Calls the A_DocumentInfoRecord OData v2 entity set of API_DMS_PROCESS_SRV
through the S4Client (BTP destination service).  All HTTP goes through the
destination service binding -- no MCP gateway, no direct httpx OData client.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from s4hana_client import S4Client

logger = logging.getLogger(__name__)

# OData v2 service root path for the Document Management Service
DMS_ROOT = "/sap/opu/odata/sap/API_DMS_PROCESS_SRV"
DMS_ENTITY = f"{DMS_ROOT}/A_DocumentInfoRecord"

# Maximum records per request to prevent context overflow
MAX_PAGE_SIZE = 100

SELECT_FIELDS = (
    "DocumentInfoRecord,DocumentInfoRecordDocType,DocumentInfoRecordDocVersion,"
    "DocumentInfoRecordDocPart,CreatedByUser,CreationDateTime"
)


def _ensure_format(params: dict[str, Any]) -> dict[str, Any]:
    """Ensure OData v2 JSON response format."""
    params.setdefault("$format", "json")
    return params


def _enforce_page_size(params: dict[str, Any], key: str = "$top") -> dict[str, Any]:
    """Cap $top at MAX_PAGE_SIZE."""
    try:
        if int(params.get(key, MAX_PAGE_SIZE)) > MAX_PAGE_SIZE:
            params[key] = MAX_PAGE_SIZE
    except (TypeError, ValueError):
        params[key] = MAX_PAGE_SIZE
    return params


async def fetch_new_documents(
    since_timestamp: str,
    s4: "S4Client",
    user_identity: str | None = None,
) -> list[dict]:
    """Fetch Document Info Records created after a given timestamp.

    Calls A_DocumentInfoRecord with an OData CreationDate filter.
    Returns up to MAX_PAGE_SIZE records per call.

    Args:
        since_timestamp: ISO 8601 date string (e.g. "2024-01-01T00:00:00").
                         Only documents with CreationDate > this value are returned.
        s4: S4Client instance backed by the S4HANA BTP destination.
        user_identity: Optional user identity string for audit headers.

    Returns:
        List of document record dicts with keys:
            DocumentInfoRecord, DocumentType, DocumentVersion, DocumentPart,
            DocumentDescription, CreatedByUser, CreationDate, _key.
        Returns empty list if no new documents found or on any error.
    """
    # CreationDateTime is Edm.DateTimeOffset — requires datetimeoffset'...' literal
    odata_date = since_timestamp.replace("Z", "").split(".")[0]  # strip millis/tz
    odata_filter = f"CreationDateTime gt datetimeoffset'{odata_date}Z'"

    params: dict[str, Any] = {
        "$filter": odata_filter,
        "$select": SELECT_FIELDS,
        "$top": MAX_PAGE_SIZE,
        "$orderby": "CreationDateTime desc",
    }
    _ensure_format(params)
    _enforce_page_size(params)

    try:
        logger.debug(
            "Querying %s with filter=%s top=%d",
            DMS_ENTITY,
            odata_filter,
            MAX_PAGE_SIZE,
        )
        data = await s4.get(DMS_ENTITY, params=params, user_identity=user_identity)

        if isinstance(data, dict) and data.get("error"):
            logger.error(
                "fetch_new_documents: OData error %s — %s",
                data.get("status_code"),
                data.get("message"),
            )
            return []

        # S4Client unwraps the {"d": {...}} envelope so data is now {"results": [...]}
        if isinstance(data, dict):
            records = data.get("results", data.get("value", []))
        elif isinstance(data, list):
            records = data
        else:
            records = []

        documents = []
        for rec in records:
            doc = {
                "DocumentInfoRecord": rec.get("DocumentInfoRecord", ""),
                "DocumentType": rec.get("DocumentInfoRecordDocType", ""),
                "DocumentVersion": rec.get("DocumentInfoRecordDocVersion", ""),
                "DocumentPart": rec.get("DocumentInfoRecordDocPart", ""),
                "DocumentDescription": rec.get("DocumentInfoRecordDocType", ""),
                "CreatedByUser": rec.get("CreatedByUser", ""),
                "CreationDate": rec.get("CreationDateTime", ""),
            }
            # Composite unique key for deduplication
            doc["_key"] = (
                f"{doc['DocumentInfoRecord']}|{doc['DocumentType']}"
            )
            documents.append(doc)

        logger.debug("Fetched %d document(s) since %s", len(documents), since_timestamp)
        return documents

    except Exception as e:
        logger.error(
            "fetch_new_documents failed for since_timestamp=%s: %s",
            since_timestamp,
            e,
        )
        return []
