# CF Deploy Runbook — document-manager-notification-agent
> Phase 6 of the CF migration. Run all commands from `assets/document-manager-notification-agent/`.

---

## Prerequisites
- CF CLI v8 installed locally (`cf --version`)
- BTP destination `S4HANAJS` configured to point at your B7A system
- BTP destination `aicore` configured for AI Core
- Service instance `proj-vector-destination-service` (destination service) exists or will be created
- Email env vars ready (SMTP credentials)

---

## Phase 6.0 — Preflight check (local machine)

```bash
# 1. Confirm CF CLI v8
cf --version
# Expected: cf version 8.x.x...

# 2. Confirm you're in the right directory
cd /path/to/project/assets/document-manager-notification-agent
ls manifest.yml requirements.txt app/main.py
```

---

## Phase 6.1 — CF Login

### Step 1: Get SSO Passcode
Open this URL in your browser:
```
[REDACTED] the one-time passcode.

### Step 2: Login
```bash
cf login \
  -a [REDACTED] \
  --sso-passcode <YOUR_PASSCODE>
```
Select your BTP org and space when prompted.

### Step 3: Confirm target
```bash
cf target
# Should show: org=... space=...
```

---

## Phase 6.2 — Marketplace / Service Check

```bash
# Check destination service is available
cf marketplace | grep destination

# List existing service instances
cf services | grep destination

# If proj-vector-destination-service does NOT exist, create it:
cf create-service destination lite proj-vector-destination-service
# Wait for it to be ready:
cf service proj-vector-destination-service
```

---

## Phase 6.3 — Push the Application

```bash
# From assets/document-manager-notification-agent/
cf push
```

This reads `manifest.yml` which:
- Names the app `document-manager-notification-agent`
- Allocates 512 MB RAM, 1 GB disk
- Uses `python_buildpack`
- Binds `proj-vector-destination-service`
- Sets base env vars: `S4HANA_DESTINATION_NAME=S4HANAJS`, `AICORE_DESTINATION_NAME=aicore`, `LOG_LEVEL=INFO`

> ⚠️ The push may take 3–5 minutes (buildpack downloads Python 3.12, installs packages).

---

## Phase 6.4 — Set Runtime Environment Variables

After a successful push, set secrets via CF env (not in manifest):

```bash
APP=document-manager-notification-agent

# Email settings
cf set-env $APP SMTP_HOST        "your.smtp.host"
cf set-env $APP SMTP_PORT        "587"
cf set-env $APP SMTP_USER        "your-smtp-user@domain.com"
cf set-env $APP SMTP_PASSWORD    "your-smtp-password"
cf set-env $APP SMTP_USE_TLS     "true"
cf set-env $APP EMAIL_SENDER     "agent@your-domain.com"
cf set-env $APP EMAIL_RECIPIENT  "shahrukh.bhat@sap.com"

# Polling interval (default 600 = 10 minutes)
cf set-env $APP POLL_INTERVAL_SECONDS "600"

# Agent public URL (replace with the actual CF route)
cf set-env $APP AGENT_PUBLIC_URL "https://document-manager-notification-agent.<cf-domain>"

# Dedup store path (writable ephemeral disk on CF)
cf set-env $APP DEDUP_STORE_PATH "/home/vcap/data/dedup_store.json"

# Restart to apply env vars
cf restart $APP
```

> **Note:** BTP Destination credentials (S4HANAJS, aicore) are NOT set as env vars — they come from the `proj-vector-destination-service` binding in `VCAP_SERVICES` automatically.

---

## Phase 6.5 — Smoke Tests

```bash
APP=document-manager-notification-agent

# Get the app URL
cf app $APP | grep routes

APP_URL="https://<route-from-above>"

# 1. Health check — agent card
curl -s "$APP_URL/.well-known/agent.json" | python3 -m json.tool

# Expected: JSON with name="document-manager-notification-agent"

# 2. Liveness (root path)
curl -s -o /dev/null -w "%{http_code}" "$APP_URL/"
# Expected: 200 or 404 (agent.json is the canonical health endpoint)

# 3. Recent logs
cf logs $APP --recent | tail -30
```

---

## Phase 6.6 — Send a Test A2A Message

```bash
APP_URL="https://<route>"

curl -s -X POST "$APP_URL/" \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc":"2.0",
    "id":"test-1",
    "method":"message/send",
    "params":{
      "message":{
        "messageId":"test-msg-1",
        "role":"user",
        "parts":[{"kind":"text","text":"Check for new documents now"}]
      }
    }
  }' | python3 -m json.tool
```

A successful response looks like:
```json
{
  "jsonrpc": "2.0",
  "id": "test-1",
  "result": {
    "id": "...",
    "status": {"state": "completed"},
    ...
  }
}
```

---

## Phase 6.7 — Verify Email Delivery

After the agent runs its first polling cycle, check `shahrukh.bhat@sap.com` for an email with subject:
```
New Document Created: <title> (<type>)
```

If no email arrives:
```bash
# Check logs for MILESTONE events and errors
cf logs document-manager-notification-agent --recent | grep -E 'MILESTONE|ERROR|email'
```

---

## Phase 7 — Post-Deploy Audit

After successful deployment, update `migration-audit/state.json` deployment block:

```bash
# Check the app GUID for audit trail
cf app document-manager-notification-agent --guid
```

Then record in `state.json` under `"deployment"`:
```json
{
  "cf_app_name": "document-manager-notification-agent",
  "deployed_at": "<ISO-8601 timestamp>",
  "cf_org": "<your-org>",
  "cf_space": "<your-space>",
  "route": "https://document-manager-notification-agent.<cf-domain>",
  "health_check_passed": true
}
```

---

## Troubleshooting

### Build fails — package install error
```bash
# Check build logs
cf logs document-manager-notification-agent --recent | grep -i 'error\|fail'

# Common fixes:
# - sap-ai-sdk-gen requires PyPI access — check if BTP CF space has internet egress
# - If a package is not found, pin the version in requirements.txt
```

### App crashes on start (exit code 1)
```bash
cf logs document-manager-notification-agent --recent | grep -A5 'Error\|Traceback'

# Frequent causes:
# - VCAP_SERVICES missing destination binding → re-bind: cf bind-service $APP proj-vector-destination-service
# - Missing env var → cf set-env and cf restart
```

### Destination 401/403 error at runtime
```bash
# Confirm the destination service binding
cf env document-manager-notification-agent | grep VCAP_SERVICES

# The JSON should contain a "destination" key with clientid/clientsecret/url
# If missing: cf bind-service $APP proj-vector-destination-service && cf restart $APP
```

### Email not delivered
```bash
cf logs document-manager-notification-agent --recent | grep -i smtp

# Verify env vars are set
cf env document-manager-notification-agent | grep -E 'SMTP|EMAIL'
```