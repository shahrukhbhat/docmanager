# Product Requirements Document (PRD)

**Title:** Document Manager New Document Email Notification Agent
**Date:** 2026-06-26
**Owner:** Document Administrator / BTP Operations
**Solution Category:** AI Agent

---

## Product Purpose & Value Proposition

**Elevator Pitch:**
When a document is created in the S/4HANA Document Manager Fiori app, nobody is automatically notified. This agent watches for new documents on S/4HANA system B7A and instantly sends a concise email summary — title, type, creator, and date — to a designated mailbox, eliminating the need for manual monitoring.

**Business Need:**
There is no native notification mechanism in S/4HANA Document Manager that alerts stakeholders when a new document is created. Teams rely on manual checks or informal communication, which is slow and error-prone. Automated notification ensures timely awareness without any manual effort.

**Expected Value:**
- Zero manual effort to monitor document creation activity
- Instant awareness for the mailbox owner upon each new document creation
- Audit trail of all detected and notified documents

**Product Objectives:**
1. Reliably detect every new document created in S/4HANA B7A Document Manager
2. Send a structured email summary to shahrukh.bhat@sap.com within 15 minutes of document creation
3. Avoid duplicate notifications for the same document

---

## User Profiles & Personas

### Primary Persona: Shahrukh — Mailbox Owner / Document Administrator

Shahrukh is a document administrator responsible for overseeing document creation activity across the organisation using S/4HANA Document Manager. He currently has no automated way to know when a new document is created — he must log in to S/4HANA periodically and check manually. This is time-consuming and means he often finds out about new documents hours or days after creation. He wants a simple, reliable email in his inbox each time a document is created, with just enough information to act if needed.

### Secondary Persona: BTP Operations Engineer

The BTP operations engineer is responsible for deploying, configuring, and maintaining the agent on SAP BTP. They need clear configuration inputs (S/4HANA endpoint, credentials, SMTP settings, target email address) and reliable logging to monitor agent health.

---

## Goals and Non-Goals

### Goals (In Scope)

- Poll the S/4HANA B7A Document Info Record OData API at a configurable interval to detect new documents
- Extract document metadata: title, document type, creator name, and creation date
- Compose and send a structured email summary to shahrukh.bhat@sap.com for each new document detected
- Maintain a deduplication store to avoid sending duplicate notifications
- Log each detection, composition, and delivery event for observability

### Non-Goals (Out of Scope)

- Sending notifications for document updates or deletions (creation only)
- Support for multiple recipient mailboxes (single mailbox only in this release)
- Integration with SAP Alert Notification Service or BTP Workflow
- Document content extraction or AI-based summarisation (metadata only)
- User interface or dashboard for notification history

---

## Requirements

### Must-Have Requirements

**REQ-01: Poll for New Documents**

- **Problem to Solve:** There is no push event for document creation in S/4HANA Document Manager. The agent must proactively discover new documents.
- **User Story:** As the mailbox owner, I need the agent to check for new documents regularly so that I am notified without any manual action.
- **Acceptance Criteria:**
  - Given the agent is running, when the polling interval elapses, then the agent queries `API_DMS_PROCESS_SRV` on B7A for documents created since the last successful poll.
  - Given a new document is found, when metadata is retrieved, then the agent proceeds to notification.
  - Given no new documents are found, when the poll completes, then no email is sent and the agent waits for the next interval.
- **Maps to Objective:** Objective 1
- **Priority Rank:** 1

**REQ-02: Deduplicate Notifications**

- **Problem to Solve:** Without deduplication, the agent may send multiple emails for the same document if it appears in successive polls.
- **User Story:** As the mailbox owner, I need to receive exactly one email per new document so that my inbox is not flooded with duplicates.
- **Acceptance Criteria:**
  - Given a document has already triggered a notification, when the same document appears in a subsequent poll, then no email is sent for it.
  - Given the agent restarts, when it resumes polling, then previously notified documents are not re-notified.
- **Maps to Objective:** Objectives 1 and 3
- **Priority Rank:** 2

**REQ-03: Compose and Send Email Summary**

- **Problem to Solve:** The mailbox owner has no automated visibility into new document creation.
- **User Story:** As the mailbox owner, I need to receive a clear email summary with the document's key metadata so that I can quickly understand what was created.
- **Acceptance Criteria:**
  - Given a new document is detected, when the email is composed, then it contains: document title, document type, creator name, and creation date.
  - Given the email is composed, when it is sent, then it is delivered to shahrukh.bhat@sap.com.
  - Given an SMTP or mail service error, when delivery fails, then the failure is logged and retried at the next poll cycle.
- **Maps to Objective:** Objective 2
- **Priority Rank:** 3

**REQ-04: Configurable Polling Interval**

- **Problem to Solve:** Different environments and business requirements may need different polling frequencies.
- **User Story:** As the BTP operations engineer, I need to set the polling interval at deployment so that API load on S/4HANA B7A is controlled.
- **Acceptance Criteria:**
  - Given an environment variable is set for polling interval, when the agent starts, then it uses that interval (default: 10 minutes).
- **Maps to Objective:** Objective 1
- **Priority Rank:** 4

---

## Solution Architecture

**Architecture Overview:**
A Python-based AI agent deployed on SAP BTP (Cloud Foundry or Kyma) runs a scheduled polling loop. It connects to S/4HANA B7A via the Document Info Record OData API (`API_DMS_PROCESS_SRV`), maintains a local deduplication store (file or in-memory with persistence), and dispatches email notifications via SMTP or SAP BTP Mail service.

**Key Components:**

- **Polling Engine:** Scheduled loop that triggers document detection at a configurable interval
- **S/4HANA Connector:** OData client for `API_DMS_PROCESS_SRV` on B7A (authenticated via Basic Auth or OAuth)
- **Deduplication Store:** Persistent record of notified document IDs (JSON file or lightweight DB)
- **Email Dispatcher:** Composes and sends structured email summaries via SMTP
- **Observability Logger:** Structured logging for each milestone, error, and retry

**Integration Points:**

- **S/4HANA B7A — Document Info Record API** (`sap.s4:apiResource:API_DMS_PROCESS_SRV:v1`): Read-only polling for newly created documents; outbound from agent to S/4HANA
- **SMTP / BTP Mail Service:** Outbound email delivery to shahrukh.bhat@sap.com

**Deployment Environments:**

- **Development:** BTP trial or dev subaccount; connects to B7A sandbox or test client
- **Production:** BTP production subaccount; connects to B7A production client

### Agent Extensibility & Instrumentation

**Agent Extensibility:**
- The polling interval, target S/4HANA endpoint, recipient email address, and credentials must all be externally configurable via environment variables to support deployment to different systems without code changes.
- The email composition step is isolated as a separate function to allow future extension (e.g., adding more metadata fields, switching to HTML templates, or routing to multiple recipients).
- The deduplication store interface is abstracted to allow swapping from file-based to database-backed persistence without changing the polling or notification logic.

**Business Step Instrumentation:**
All agent milestones emit structured log statements following the pattern `[MILESTONE_ID].[achieved|missed]: [description]`.

### Automation & Agent Behaviour

**Automation Level:** Rule-based autonomous agent (no LLM required — deterministic polling, filtering, and email dispatch)

**Actions performed without human approval:**
- Polling `API_DMS_PROCESS_SRV` for new documents
- Composing email summaries from document metadata
- Sending email to shahrukh.bhat@sap.com
- Writing to the deduplication store

**Actions requiring human review:**
- None in normal operation; configuration changes require manual deployment

**Model or engine used:** No LLM — deterministic Python logic

**Knowledge & data sources accessed:**
- S/4HANA B7A: Document Info Record OData API (read-only)

**Tools or connectors invoked:**
- `API_DMS_PROCESS_SRV` OData service: fetches document metadata (read-only)
- SMTP server / BTP Mail service: sends notification emails (write — outbound only)

**Guardrails & fail-safes:**
- Never modifies any document or data in S/4HANA (strictly read-only)
- On SMTP failure, log and retry at next poll cycle — do not crash the agent
- On OData connection failure, log the error, skip the poll cycle, and retry at the next interval
- Deduplication prevents any document from triggering more than one email notification

---

## Milestones

### M1: Document Detected

- **Description:** The agent successfully queries the Document Info Record API and identifies at least one new document not previously seen.
- **Achieved when:** One or more document records are returned by the API with a creation timestamp after the last successful poll, and none are present in the deduplication store.
- **Log on achievement:** `M1.achieved: new document detected – DocumentNumber={doc_number}, CreatedAt={created_at}`
- **Log on miss:** `M1.missed: no new documents found in this poll cycle`

### M2: Metadata Extracted

- **Description:** The agent successfully extracts all required metadata fields from the detected document record.
- **Achieved when:** Document title, document type, creator name, and creation date are all present and non-empty.
- **Log on achievement:** `M2.achieved: metadata extracted – Title={title}, Type={type}, Creator={creator}, Date={date}`
- **Log on miss:** `M2.missed: one or more required metadata fields missing for DocumentNumber={doc_number}`

### M3: Email Composed

- **Description:** The agent constructs a well-formed email message containing the extracted document metadata.
- **Achieved when:** Email subject and body are constructed with all four metadata fields included.
- **Log on achievement:** `M3.achieved: email composed for DocumentNumber={doc_number}`
- **Log on miss:** `M3.missed: email composition failed for DocumentNumber={doc_number}`

### M4: Email Sent

- **Description:** The composed email is successfully delivered to shahrukh.bhat@sap.com via the configured mail service.
- **Achieved when:** SMTP or mail service confirms delivery without error.
- **Log on achievement:** `M4.achieved: email sent to shahrukh.bhat@sap.com for DocumentNumber={doc_number}`
- **Log on miss:** `M4.missed: email delivery failed for DocumentNumber={doc_number} – Reason={error}`

### M5: Deduplication Record Saved

- **Description:** The notified document ID is persisted to the deduplication store to prevent re-notification.
- **Achieved when:** Document ID is written to the deduplication store after successful email delivery.
- **Log on achievement:** `M5.achieved: deduplication record saved for DocumentNumber={doc_number}`
- **Log on miss:** `M5.missed: failed to save deduplication record for DocumentNumber={doc_number} – Reason={error}`

---

## Risks, Assumptions, and Dependencies

### Risks

- **API polling load:** Polling every 10 minutes adds a baseline load to S/4HANA B7A. Interval must be validated with the S/4HANA team to avoid performance impact.
- **Connectivity:** Network or firewall restrictions between BTP and S/4HANA B7A could silently block polling. Must be validated before go-live.
- **Credential expiry:** If Basic Auth credentials or OAuth tokens expire, polling will fail silently unless monitored.

### Assumptions

- S/4HANA B7A exposes `API_DMS_PROCESS_SRV` and is reachable from BTP via a configured destination or direct endpoint.
- The recipient mailbox (shahrukh.bhat@sap.com) is active and able to receive external emails.
- An SMTP server or BTP Mail service instance is available and configured in the deployment environment.
- Document creation timestamps returned by the OData API are reliable and in UTC.

### Dependencies

- S/4HANA B7A system availability and `API_DMS_PROCESS_SRV` access
- BTP subaccount with Cloud Foundry or Kyma runtime
- SMTP server or BTP Mail service subscription

---

## Appendix

### References

- SAP Document Info Record API: `sap.s4:apiResource:API_DMS_PROCESS_SRV:v1`
- SAP Help – Document Management System (DMS): https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE
- SAP BTP Mail Service documentation: https://help.sap.com/docs/btp
