"""Email dispatcher for document notification emails.

Sends plain-text email summaries of new S/4HANA Document Manager records
via SMTP with STARTTLS. All configuration is read from environment variables.
"""

import logging
import os
import smtplib
from email.message import EmailMessage

logger = logging.getLogger(__name__)

EMAIL_RECIPIENT = os.environ.get("EMAIL_RECIPIENT", "shahrukh.bhat@sap.com")
EMAIL_SENDER = os.environ.get("EMAIL_SENDER", "")

SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "")
_SMTP_PASS_ENV = "SMTP_PASSWORD"
SMTP_USE_TLS = os.environ.get("SMTP_USE_TLS", "true").lower() == "true"


def send_document_notification(doc: dict) -> None:
    """Send an email notification for a newly created document.

    Reads SMTP configuration from environment variables. Raises on delivery
    failure so the caller can decide whether to retry.

    Args:
        doc: Document record dict with keys:
            - DocumentInfoRecord (str): document number
            - DocumentType (str): document type code
            - DocumentDescription (str): document title / description
            - CreatedByUser (str): creator user name
            - CreationDate (str): creation date as ISO string or SAP date

    Raises:
        RuntimeError: If SMTP configuration is incomplete or delivery fails.
    """
    smtp_host = os.environ.get("SMTP_HOST", SMTP_HOST)
    smtp_port = int(os.environ.get("SMTP_PORT", str(SMTP_PORT)))
    smtp_user = os.environ.get("SMTP_USER", SMTP_USER)
    smtp_pass = os.environ.get(_SMTP_PASS_ENV, "")
    use_tls = os.environ.get("SMTP_USE_TLS", "true").lower() == "true"
    recipient = os.environ.get("EMAIL_RECIPIENT", EMAIL_RECIPIENT)
    sender = os.environ.get("EMAIL_SENDER", EMAIL_SENDER) or smtp_user

    if not smtp_host:
        raise RuntimeError("SMTP_HOST environment variable is required but not set")
    if not smtp_user:
        raise RuntimeError("SMTP_USER environment variable is required but not set")
    if not smtp_pass:
        raise RuntimeError("SMTP_PASSWORD environment variable is required but not set")
    if not sender:
        raise RuntimeError("EMAIL_SENDER environment variable is required but not set")

    doc_number = doc.get("DocumentInfoRecord", "UNKNOWN")
    doc_type = doc.get("DocumentType", "UNKNOWN")
    doc_title = doc.get("DocumentDescription", "Untitled")
    creator = doc.get("CreatedByUser", "UNKNOWN")
    creation_date = doc.get("CreationDate", "UNKNOWN")

    subject = f"New Document Created: {doc_title} ({doc_type})"
    body = (
        f"A new document has been created in S/4HANA Document Manager.\n\n"
        f"Document Number: {doc_number}\n"
        f"Title:           {doc_title}\n"
        f"Document Type:   {doc_type}\n"
        f"Created By:      {creator}\n"
        f"Creation Date:   {creation_date}\n"
    )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(body)

    try:
        with smtplib.SMTP(smtp_host, smtp_port) as server:
            if use_tls:
                server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        logger.info(
            "M4.achieved: email sent to %s for DocumentNumber=%s",
            recipient,
            doc_number,
        )
    except Exception as e:
        logger.error(
            "M4.missed: email delivery failed for DocumentNumber=%s – Reason=%s",
            doc_number,
            e,
        )
        raise
