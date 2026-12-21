from __future__ import annotations
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
import pytest
from backend.app.infrastructure.blockchain.models import ProposalState
from backend.app.services.notifier.worker import (
    NotifierWorker,
    WorkerConfig,
    next_retry,
)
from backend.app.services.notifier.sources import SourceNotReady


DEPLOYMENT_ID = str(uuid4())


def config() -> WorkerConfig:
    return WorkerConfig(
        deployment_id=DEPLOYMENT_ID,
        poll_seconds=2,
        initial_backoff_seconds=5,
        max_backoff_seconds=300,
        max_attempts=5,
    )


def worker() -> NotifierWorker:
    chain = Mock()
    chain.get_latest_block.return_value = SimpleNamespace(
        timestamp=1000
    )

    return NotifierWorker(
        database=Mock(),
        chain=chain,
        git=Mock(),
        sources=Mock(),
        notifications=Mock(),
        smtp=Mock(),
        config=config(),
    )


def test_configuration_rejects_invalid_values():
    with pytest.raises(ValueError):
        WorkerConfig(
            deployment_id=DEPLOYMENT_ID,
            poll_seconds=0,
        )

    with pytest.raises(ValueError):
        WorkerConfig(
            deployment_id=DEPLOYMENT_ID,
            initial_backoff_seconds=10,
            max_backoff_seconds=5,
        )

    with pytest.raises(ValueError):
        WorkerConfig(
            deployment_id=DEPLOYMENT_ID,
            max_attempts=0,
        )


def test_exponential_backoff():
    from datetime import datetime, timezone

    delays = []

    for attempt in (1, 2, 3, 4, 5, 10):
        before = datetime.now(timezone.utc)

        value = datetime.strptime(
            next_retry(attempt, config()),
            "%Y-%m-%dT%H:%M:%S.%fZ",
        ).replace(tzinfo=timezone.utc)

        delays.append(round((value - before).total_seconds()))

    assert delays == [5, 10, 20, 40, 80, 300]


def test_retry_after_overrides_local_cap():
    from datetime import datetime, timezone

    before = datetime.now(timezone.utc)

    value = datetime.strptime(
        next_retry(1, config(), minimum=600),
        "%Y-%m-%dT%H:%M:%S.%fZ",
    ).replace(tzinfo=timezone.utc)

    assert (value - before).total_seconds() >= 599


def test_source_pending_does_not_consume_attempt():
    w = worker()

    w.sources.baseline.side_effect = SourceNotReady(
        "BASELINE_PROJECTION_PENDING"
    )

    w._task_result = Mock()

    w._run_task(
        {
            "task_id": str(uuid4()),
            "task_type": "PUBLISH_BASELINE",
            "api_id": "0x" + "11" * 32,
            "proposal_id": None,
        },
        chain_time=1000,
    )

    kwargs = w._task_result.call_args.kwargs

    assert kwargs["status"] == "RETRY_WAIT"
    assert kwargs.get("attempted", False) is False


def test_expired_proposal_never_sends_smtp():
    w = worker()
    w._active = Mock()
    w._notice_result = Mock()

    w.chain.get_proposal.return_value = SimpleNamespace(
        exists=True,
        state=ProposalState.PENDING,
        deadline=900,
    )

    notification_id = str(uuid4())

    w._send_notification(
        {
            "notification_id": notification_id,
            "proposal_id": "12",
            "consumer_address": "0x" + "22" * 20,
            "notification_type": "REMINDER_NOTIFICATION",
            "recipient_email": "consumer@example.com",
        }
    )

    w.smtp.send.assert_not_called()

    w._notice_result.assert_called_once_with(
        notification_id,
        status="CANCELLED",
        code="WINDOW_NOT_ACTIVE",
    )


def test_terminal_proposal_never_sends_smtp():
    w = worker()
    w._active = Mock()
    w._notice_result = Mock()

    w.chain.get_proposal.return_value = SimpleNamespace(
        exists=True,
        state=ProposalState.APPROVED,
        deadline=1200,
    )

    w._send_notification(
        {
            "notification_id": str(uuid4()),
            "proposal_id": "12",
            "consumer_address": "0x" + "22" * 20,
            "notification_type": "OPENING_NOTIFICATION",
            "recipient_email": "consumer@example.com",
        }
    )

    w.smtp.send.assert_not_called()

    assert (
        w._notice_result.call_args.kwargs["status"]
        == "CANCELLED"
    )
