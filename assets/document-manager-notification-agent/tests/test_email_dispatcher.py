"""Unit tests for email_dispatcher module."""

import pytest
from unittest.mock import MagicMock, patch


SAMPLE_DOC = {
    "DocumentInfoRecord": "000000000001",
    "DocumentType": "DRW",
    "DocumentDescription": "Technical Drawing for Pump Assembly",
    "CreatedByUser": "JSMITH",
    "CreationDate": "/Date(1750000000000)/",
}


@pytest.fixture(autouse=True)
def smtp_env(monkeypatch, add_agent_to_path):
    """Set required SMTP environment variables for each test."""
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "testpassword")
    monkeypatch.setenv("EMAIL_SENDER", "sender@example.com")
    monkeypatch.setenv("EMAIL_RECIPIENT", "shahrukh.bhat@sap.com")
    monkeypatch.setenv("SMTP_USE_TLS", "true")


def test_send_notification_uses_correct_subject(add_agent_to_path):
    """Email subject should follow format: 'New Document Created: {title} ({type})'."""
    from email_dispatcher import send_document_notification

    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_server = MagicMock()
        mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

        send_document_notification(SAMPLE_DOC)

        sent_msg = mock_server.send_message.call_args[0][0]
        assert sent_msg["Subject"] == "New Document Created: Technical Drawing for Pump Assembly (DRW)"


def test_send_notification_correct_recipient(add_agent_to_path):
    """Email To field should match EMAIL_RECIPIENT env var."""
    from email_dispatcher import send_document_notification

    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_server = MagicMock()
        mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

        send_document_notification(SAMPLE_DOC)

        sent_msg = mock_server.send_message.call_args[0][0]
        assert "shahrukh.bhat@sap.com" in sent_msg["To"]


def test_send_notification_body_contains_required_fields(add_agent_to_path):
    """Email body must contain title, type, creator name, and creation date."""
    from email_dispatcher import send_document_notification

    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_server = MagicMock()
        mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

        send_document_notification(SAMPLE_DOC)

        sent_msg = mock_server.send_message.call_args[0][0]
        body = sent_msg.get_body().get_content()

        assert "Technical Drawing for Pump Assembly" in body
        assert "DRW" in body
        assert "JSMITH" in body
        assert "/Date(1750000000000)/" in body


def test_send_notification_uses_starttls(add_agent_to_path):
    """STARTTLS should be called when SMTP_USE_TLS=true."""
    from email_dispatcher import send_document_notification

    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_server = MagicMock()
        mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

        send_document_notification(SAMPLE_DOC)

        mock_server.starttls.assert_called_once()


def test_send_notification_without_tls(monkeypatch, add_agent_to_path):
    """STARTTLS should NOT be called when SMTP_USE_TLS=false."""
    monkeypatch.setenv("SMTP_USE_TLS", "false")

    import importlib
    import email_dispatcher
    importlib.reload(email_dispatcher)
    from email_dispatcher import send_document_notification

    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_server = MagicMock()
        mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

        send_document_notification(SAMPLE_DOC)

        mock_server.starttls.assert_not_called()


def test_send_notification_raises_on_smtp_failure(add_agent_to_path):
    """Should raise exception when SMTP fails — so caller can handle retry."""
    from email_dispatcher import send_document_notification

    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_server = MagicMock()
        mock_server.send_message.side_effect = Exception("Connection refused")
        mock_smtp_cls.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_cls.return_value.__exit__ = MagicMock(return_value=False)

        with pytest.raises(Exception, match="Connection refused"):
            send_document_notification(SAMPLE_DOC)


def test_send_notification_raises_when_smtp_host_missing(monkeypatch, add_agent_to_path):
    """Should raise RuntimeError when SMTP_HOST is not configured."""
    monkeypatch.setenv("SMTP_HOST", "")

    import importlib
    import email_dispatcher
    importlib.reload(email_dispatcher)
    from email_dispatcher import send_document_notification

    with pytest.raises(RuntimeError, match="SMTP_HOST"):
        send_document_notification(SAMPLE_DOC)
