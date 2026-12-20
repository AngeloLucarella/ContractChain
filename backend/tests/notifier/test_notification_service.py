from __future__ import annotations
from uuid import uuid4
from unittest.mock import patch
import pytest
from backend.app.infrastructure.smtp.client import (
    SMTPClient,
    SMTPConfig,
    SMTPNotAccepted,
    SMTPOutcomeUnknown,
)
from backend.app.services.notifier.notification_service import (
    NotificationConfig,
    NotificationNotDue,
    NotificationService,
    validate_email_address,
)


DEPLOYMENT_ID = str(uuid4())
NOTIFICATION_ID = str(uuid4())


def make_service() -> NotificationService:
    return NotificationService(
        database=None,
        blockchain=None,
        config=NotificationConfig(
            sender="governance@contractchain.test",
            frontend_base_url="http://localhost:5173",
            reminder_lead_seconds=30,
        ),
    )


def message_kwargs() -> dict:
    return {
        "notification_id": NOTIFICATION_ID,
        "deployment_id": DEPLOYMENT_ID,
        "proposal_id": 12,
        "recipient_email": "consumer@example.com",
        "api_name": "orders-api",
        "baseline_version": 1,
        "candidate_version": 2,
        "deadline": 1120,
        "chain_timestamp": 1010,
    }


def test_opening_contains_verified_links() -> None:
    service = make_service()

    message = service.build_message(
        **message_kwargs(),
        notification_type="OPENING_NOTIFICATION",
        pull_request_url=(
            "https://github.com/example/api-specs/pull/12"
        ),
    )

    assert message["To"] == "consumer@example.com"
    assert message["From"] == "governance@contractchain.test"
    assert "Proposal #12" in message["Subject"]

    body = message.get_content()
    assert "orders-api" in body
    assert "http://localhost:5173/proposals/12" in body
    assert "https://github.com/example/api-specs/pull/12" in body
    assert "silenzio" not in body.lower() or "non" in body.lower()


def test_opening_requires_pull_request() -> None:
    with pytest.raises(NotificationNotDue):
        make_service().build_message(
            **message_kwargs(),
            notification_type="OPENING_NOTIFICATION",
        )


def test_reminder_requires_blockchain_threshold() -> None:
    with pytest.raises(NotificationNotDue):
        make_service().build_message(
            **message_kwargs(),
            notification_type="REMINDER_NOTIFICATION",
        )


def test_reminder_without_pull_request() -> None:
    data = message_kwargs()
    data["chain_timestamp"] = 1090

    message = make_service().build_message(
        **data,
        notification_type="REMINDER_NOTIFICATION",
    )

    assert "non ancora disponibile" in message.get_content()
    assert "30 secondi" in message.get_content()


def test_no_message_at_deadline() -> None:
    data = message_kwargs()
    data["chain_timestamp"] = 1120

    with pytest.raises(NotificationNotDue):
        make_service().build_message(
            **data,
            notification_type="REMINDER_NOTIFICATION",
        )


def test_message_id_is_deterministic() -> None:
    service = make_service()
    data = message_kwargs()

    first = service.build_message(
        **data,
        notification_type="OPENING_NOTIFICATION",
        pull_request_url="https://github.com/a/b/pull/1",
    )

    second = service.build_message(
        **data,
        notification_type="OPENING_NOTIFICATION",
        pull_request_url="https://github.com/a/b/pull/1",
    )

    assert first["Message-ID"] == second["Message-ID"]


@pytest.mark.parametrize(
    "address",
    [
        "bad\nBcc: victim@example.com",
        "not-an-email",
        "a@example.com, b@example.com",
        "Alice <alice@example.com>",
    ],
)
def test_invalid_email_rejected(address: str) -> None:
    with pytest.raises(ValueError):
        validate_email_address(address)


def test_authenticated_smtp_requires_tls() -> None:
    with pytest.raises(ValueError):
        SMTPConfig(
            host="smtp.example.com",
            username="user",
            password="secret",
            use_starttls=False,
        )


def test_smtp_connection_failure_is_known_non_acceptance() -> None:
    message = make_service().build_message(
        **message_kwargs(),
        notification_type="OPENING_NOTIFICATION",
        pull_request_url="https://github.com/a/b/pull/1",
    )

    with patch(
        "backend.app.infrastructure.smtp.client.smtplib.SMTP",
        side_effect=ConnectionRefusedError(),
    ):
        with pytest.raises(SMTPNotAccepted) as exc_info:
            SMTPClient(
                SMTPConfig(host="localhost")
            ).send(message)

    assert exc_info.value.temporary is True


def test_smtp_timeout_during_send_is_ambiguous() -> None:
    message = make_service().build_message(
        **message_kwargs(),
        notification_type="OPENING_NOTIFICATION",
        pull_request_url="https://github.com/a/b/pull/1",
    )

    class FakeSMTP:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def send_message(self, message):
            raise TimeoutError("connection lost")

    with patch(
        "backend.app.infrastructure.smtp.client.smtplib.SMTP",
        return_value=FakeSMTP(),
    ):
        with pytest.raises(SMTPOutcomeUnknown):
            SMTPClient(
                SMTPConfig(host="localhost")
            ).send(message)
