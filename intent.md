# Document Manager New Document Email Notification Agent

Document Manager New Document Email Notification Agent

## Business challenge

When a new document is created via the 'Document Manager' standard Fiori app in S/4HANA system B7A, automatically send an email summary to a designated generic mailbox (shahrukh.bhat@sap.com). The email should include: document title, document type, creator name, and creation date.

## Key Milestones

1. **Document Created** — A new document is successfully saved in S/4HANA Document Manager (B7A).
2. **Document Detected** — The agent polls the Document Info Record API and detects the newly created document.
3. **Summary Composed** — The agent extracts key metadata (title, type, creator, creation date) and composes the email body.
4. **Email Sent** — The summary email is delivered to shahrukh.bhat@sap.com.
5. **Notification Confirmed** — Email delivery is confirmed and logged.

## Business Architecture (RBA)

### End-to-End Process

Governance (E2E)

### Process Hierarchy

```
Governance (Level 1)
└── Manage Governance, Risk and Compliance (Level 2)
    └── Manage Cybersecurity, Data Protection and Privacy (BPS-400)
        └── Document lifecycle event monitoring
        └── Automated notification and communication
```

### Summary

The user's challenge maps to the Governance E2E process — specifically the document management and communication sub-process within GRC. The requirement is to automate outbound notification on document creation events from S/4HANA.

## Fit Gap Analysis

| Requirement (business) | Standard asset(s) found | API ORD ID | MCP Server ORD ID | Gap? | Notes / assumptions |
| ---------------------- | ----------------------- | ---------- | ----------------- | ---- | ------------------- |
| Detect new document creation in S/4HANA Document Manager | Document Info Record OData API | `sap.s4:apiResource:API_DMS_PROCESS_SRV:v1` | — | No | API available; polling or event-based detection needed |
| Extract document metadata (title, type, creator, date) | Document Info Record OData API | `sap.s4:apiResource:API_DMS_PROCESS_SRV:v1` | — | No | All required fields available in the API |
| Send email summary to mailbox | No standard SAP product covers this | — | — | Yes | Custom email dispatch required (SMTP / BTP Mail) |
| Trigger notification on every new document creation | No standard event trigger exposed via API | — | — | Yes | Polling-based detection required as no push event is available |

### Key findings

- The **Document Info Record API** (`API_DMS_PROCESS_SRV`) on S/4HANA B7A exposes all required metadata fields (document type, title, creator, creation date).
- No MCP server currently exists for this API — direct OData calls from the agent are required.
- No standard SAP product provides out-of-the-box email notifications on document creation in Document Manager.
- A polling mechanism is needed to detect newly created documents (no outbound event/webhook available for this Fiori app scenario).
- Email dispatch will be handled via BTP Mail service or SMTP integration within the agent.
- System B7A is the target S/4HANA instance; credentials and connectivity must be configured at deployment.

## Recommendations

### Document Creation Email Notification Agent

#### Executive Summary

AI agent polls S/4HANA B7A for new documents and sends email summaries.

#### Recommended Solution

A Python-based AI agent that periodically polls the S/4HANA B7A Document Info Record OData API (`API_DMS_PROCESS_SRV`) to detect newly created documents. Upon detection, the agent composes a structured email summary containing the document title, document type, creator name, and creation date, then dispatches it to shahrukh.bhat@sap.com via SMTP or SAP BTP Mail service.

#### Problem Statement

Users and administrators have no automated visibility when new documents are created in the S/4HANA Document Manager Fiori app. Manual monitoring is inefficient and error-prone.

#### Affected User Roles

- Document administrators
- Mailbox owners / notification recipients
- IT/BTP operations team (for deployment and connectivity setup)

#### Important factors

##### Event-driven awareness without native push support
S/4HANA Document Manager does not expose native outbound events for document creation. A polling-based approach with deduplication (tracking last-seen document IDs or timestamps) provides a reliable alternative.

##### Low-friction email delivery
Using SMTP or BTP Mail service keeps the solution simple and avoids dependency on additional SAP services like SAP Alert Notification Service.

#### Potential risks

##### API rate limits and polling frequency
Frequent polling of the OData API may hit rate limits or impact S/4HANA performance. Polling interval must be tuned appropriately (e.g., every 5–15 minutes).

##### Connectivity to S/4HANA B7A
The agent must be configured with valid credentials and network connectivity to S/4HANA B7A. Any firewall or authentication issues will block document detection.

#### Recommended solution category

AI Agent

#### Intent fit
88%
