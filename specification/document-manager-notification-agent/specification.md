# Specification: document-manager-notification-agent

> **Guidelines**: Read [guidelines.md](../guidelines.md) and [guidelines-agent.md](../guidelines-agent.md) before executing ANY tasks below. Follow all constraints described there throughout execution.

## Basic Setup

- [x] Read `product-requirements-document.md` and `intent.md` at project root
- [x] Bootstrap agent code in `assets/document-manager-notification-agent/` using skill `sap-agent-bootstrap` (invoke from inside `assets/document-manager-notification-agent/`, use copy commands — do NOT create files manually)
- [x] Install dependencies, validate the agent starts and responds at `/.well-known/agent.json`

## SAP API Integration — Document Info Record (API_DMS_PROCESS_SRV)

- [x] Verify `specification/document-manager-notification-agent/api-specs/` directory exists
- [x] If the EDMX spec file `API_DMS_PROCESS_SRV.edmx` is not present in `api-specs/`, download it using `sap_knowledge_graph_api_discovery` with query "Document Info Record OData API S/4HANA" and save the EDMX file to `specification/document-manager-notification-agent/api-specs/API_DMS_PROCESS_SRV.edmx`
- [x] Invoke `mcp-translation-file` skill to generate a `translation.json` for the EDMX spec at `specification/document-manager-notification-agent/api-specs/API_DMS_PROCESS_SRV.edmx`
  - API ORD ID: `sap.s4:apiResource:API_DMS_PROCESS_SRV:v1`
  - API type: `edmx`
  - If `mcp-translation-file` skill is unavailable or `generate_mcp_translation` tool is not available, log: `[MCP-SKILL] mcp-translation-file unavailable — skipping MCP server asset generation` and continue; the agent tools will be implemented as direct OData helpers within the MCP tool abstraction layer
- [x] Invoke `setup-solution` skill to create/register the MCP server asset for `API_DMS_PROCESS_SRV` (skip if `mcp-translation-file` was skipped above)
- [x] Wire MCP tool loading in `agent.py` using `get_mcp_tools()` from `mcp_tools.py` — see `guidelines-agent.md` for canonical pattern. NEVER create direct HTTP clients (`requests`, `httpx`, OData clients) for SAP APIs.

## Polling Engine

- [x] Implement the polling scheduler in `app/poller.py`:
  - Read `POLL_INTERVAL_SECONDS` from environment variable (default: 600 — 10 minutes)
  - On each tick, invoke the agent's document detection logic
  - Log each poll cycle start: `POLL.started: cycle={cycle_number}, interval={interval}s`
  - Log each poll cycle end: `POLL.completed: cycle={cycle_number}, new_docs={count}`
  - Handle exceptions per cycle without crashing the poller (log error, continue to next cycle)
- [x] Implement the OData query helper in `app/tools/fetch_new_documents.py` as an MCP-compatible tool:
  - Accepts `since_timestamp` (ISO 8601 string) as input parameter
  - Calls the `A_DocumentInfoRecord` entity set of `API_DMS_PROCESS_SRV` via MCP tool
  - Filters for records with `CreatedAt` > `since_timestamp`
  - Returns a list of document records with fields: `DocumentInfoRecord`, `DocumentType`, `DocumentDescription`, `CreatedByUser`, `CreationDate`
  - Sets page size to maximum 100 per call (per system prompt constraint)
  - Tool docstring must be complete (used by agent and for MCP schema generation)

## Deduplication Store

- [x] Implement `app/dedup_store.py`:
  - Persist notified document IDs to a JSON file at path from env var `DEDUP_STORE_PATH` (default: `/tmp/notified_docs.json`)
  - Expose functions: `is_notified(doc_id: str) -> bool`, `mark_notified(doc_id: str) -> None`, `load() -> set`, `save() -> None`
  - Load store on startup; save after each successful notification
  - Handle missing file gracefully (treat as empty store on first run)
  - Log on save: `M5.achieved: deduplication record saved for DocumentNumber={doc_id}`
  - Log on save failure: `M5.missed: failed to save deduplication record for DocumentNumber={doc_id} – Reason={error}`

## Email Dispatcher

- [x] Implement `app/email_dispatcher.py`:
  - Read SMTP configuration from environment variables
  - Expose function `send_document_notification(doc: dict) -> None`
  - Email subject: `New Document Created: {doc_title} ({doc_type})`
  - Use `smtplib.SMTP` with STARTTLS
  - Raise on delivery failure (let caller handle retry logic)
  - Log on success: `M4.achieved: email sent to {recipient} for DocumentNumber={doc_number}`
  - Log on failure: `M4.missed: email delivery failed for DocumentNumber={doc_number} – Reason={error}`

## Agent Core Logic

- [x] Implement the main agent loop in `app/agent.py`:
  - `@agent_model`, `@agent_config`, `@prompt_section` decorators present
  - Extract business logic into `_run_agent(since: str) -> list[dict]` plain async helper instrumented with OpenTelemetry spans
  - All 5 milestone log patterns (M1–M5) implemented
  - Dedup check, email dispatch, dedup save wired correctly

## Milestone Instrumentation

- [x] Verify all five milestone log patterns are present in `app/`:
  - `M1.achieved` / `M1.missed` ✓
  - `M2.achieved` / `M2.missed` ✓
  - `M3.achieved` / `M3.missed` ✓
  - `M4.achieved` / `M4.missed` ✓
  - `M5.achieved` / `M5.missed` ✓
- [x] Verify OpenTelemetry spans wrap `_run_agent()` and per-document processing steps
- [x] Verify `auto_instrument()` is called at top of `main.py` before any AI framework imports

## MCP Mock & Testing Prep

- [x] After MCP translation and setup-solution complete, invoke `mcp-mock-config` skill to generate `mcp-mock.json` with realistic mock document records
- [x] `conftest.py` sets `IBD_TESTING=true` only

## Testing

- [x] Write unit test `tests/test_fetch_new_documents.py` — 6 passed
- [x] Write unit test `tests/test_dedup_store.py` — 8 passed
- [x] Write unit test `tests/test_email_dispatcher.py` — 7 passed
- [x] Write unit test `tests/test_poller.py` — 5 passed
- [x] Write integration test `tests/test_integration.py` — 4 passed
- [x] Run `pytest` — 35 passed (0 failed)
- [x] Verify `grep -c "^@agent_model\|^@agent_config\|^@prompt_section"` returns `3`
- [x] Run `pytest` again — `test_report.json` generated
- [x] Verify `test_report.json` exists ✓

## Validation Checklist

```bash
# Instrumentation — PASS
grep -r "M[0-9]\.achieved" assets/document-manager-notification-agent/app/   # ✓

# Decorators — PASS
grep -r "sap_cloud_sdk.agent_decorators" assets/document-manager-notification-agent/app/  # ✓
grep -c "^@agent_model\|^@agent_config\|^@prompt_section" assets/document-manager-notification-agent/app/agent.py  # returns 3 ✓

# Test report — PASS
ls assets/document-manager-notification-agent/test_report.json  # ✓
```
