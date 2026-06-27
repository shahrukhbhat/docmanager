# Migration summary

_For full detail, read `state.json`._

- Agent: `assets/document-manager-notification-agent`
- Last code run: 2026-06-27-020756
- Runtime mode: dual-mode (CF + Joule coexistence)
- Systems: s4hana_pc (destination: S4HANAJS)
- AI Core destination: aicore
- LLM model: gpt-4o
- Client strategy: per-system (`app/s4hana_client.py`)
- Deployment: not yet (run the deploy runbook)

## Files changed

### Created
- `app/s4hana_client.py` — BTP destination-backed OData v2 client
- `app/aicore.py` — AI Core credential resolver + LLM builder
- `requirements-joule.txt` — Joule/Kyma requirements (keeps litellm)
- `manifest.yml` — CF deployment manifest
- `Procfile` — gunicorn start command
- `runtime.txt` — Python 3.12
- `.cfignore` — excludes Joule artefacts from CF upload
- `tests/test_s4hana_client.py` — 13 new client tests

### Edited
- `app/agent.py` — lazy LLM init, S4Client field, no `tools=` param
- `app/agent_executor.py` — JOULE_RUNTIME gate, CF path without MCP
- `app/main.py` — JOULE_RUNTIME guard for Joule telemetry, `application` object for gunicorn
- `app/tools/fetch_new_documents.py` — S4Client instead of MCP tool
- `requirements.txt` — CF deps (sap-ai-sdk-gen, gunicorn, uvicorn[standard])
- `.coveragerc` — removed references to absent files
- `conftest.py` — gen_ai_hub stubs for test environment
- `tests/test_fetch_new_documents.py` — FakeS4Client instead of MCP mocks
- `tests/test_integration.py` — FakeS4Client, no `tools=` param

### Kept (dual-mode coexistence)
- `app/mcp_tools.py` — gated behind `JOULE_RUNTIME=1` import
- `asset.yaml` — kept, listed in `.cfignore`
- `solution.yaml` — kept, listed in `.cfignore`
- `assets/api-dms-process-srv-mcp-server/` — kept, listed in `.cfignore`
- `mcp-mock.json` — kept (test fixture, harmless on CF)

## Test results
- 43 passed, 0 failed
- Coverage: 59%
