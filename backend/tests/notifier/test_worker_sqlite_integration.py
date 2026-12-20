from __future__ import annotations
from email.message import EmailMessage
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
import pytest
from backend.app.infrastructure.blockchain.models import ProposalState
from backend.app.infrastructure.persistence import (
    Database,
    DeploymentRepository,
    GovernanceRepository,
    BlockchainEventRepository,
    OutboxRepository,
    IdentityRepository,
    compute_api_id,
)
from backend.app.services.notifier.git_publisher import (
    PublicationResult,
)
from backend.app.services.notifier.notification_service import (
    NotificationService,
    NotificationConfig,
)
from backend.app.services.notifier.worker import (
    NotifierWorker,
    WorkerConfig,
)


PROVIDER = "0x" + "12" * 20
CONSUMER = "0x" + "34" * 20
GOVERNANCE = "0x" + "ab" * 20
REGISTRY = "0x" + "cd" * 20

API = compute_api_id(PROVIDER, "payments-api")
COMMIT = "a" * 40


def digest(number: int) -> str:
    return "0x" + f"{number:064x}"


@pytest.fixture
def environment(tmp_path):
    db = Database(tmp_path / "i10-integration.db")
    db.initialize()

    deployment_id = str(uuid4())

    with db.transaction() as conn:
        DeploymentRepository(conn).create(
            deployment_id=deployment_id,
            chain_id=31337,
            governance_address=GOVERNANCE,
            registry_address=REGISTRY,
            governance_deployment_block=2,
            registry_deployment_block=1,
            governance_deployment_tx_hash=digest(1),
            registry_deployment_tx_hash=digest(2),
            governance_deployment_block_hash=digest(3),
            registry_deployment_block_hash=digest(4),
        )

        governance = GovernanceRepository(conn)

        governance.register_api(
            deployment_id=deployment_id,
            api_id=API,
            provider_address=PROVIDER,
            api_name="payments-api",
            latest_approved_version="1",
            latest_approved_hash=digest(10),
            registration_tx_hash=digest(11),
            registered_at="1000",
        )

        governance.create_proposal(
            deployment_id=deployment_id,
            proposal_id="1",
            api_id=API,
            provider_address=PROVIDER,
            baseline_version="1",
            baseline_hash=digest(10),
            candidate_version="2",
            openapi_hash=digest(12),
            report_hash=digest(13),
            strategy_id=digest(14),
            policy_version="1",
            has_breaking=True,
            attestation_digest=digest(15),
            notary_signer=PROVIDER,
            correlation_error_code="ATTESTATION_NOT_FOUND",
            state="Pending",
            eligible_consumer_count="1",
            objection_threshold="1",
            objection_count="0",
            created_at_chain="1000",
            deadline="1120",
            finalized_at_chain=None,
            creation_tx_hash=digest(16),
            finalization_tx_hash=None,
        )

        identities = IdentityRepository(conn)
        identities.create_organization(
            CONSUMER,
            "Test Consumer",
        )
        identities.replace_contact(
            CONSUMER,
            "consumer@example.com",
        )

    return db, deployment_id


def make_worker(
    db: Database,
    deployment_id: str,
):
    chain = Mock()

    chain.get_chain_id.return_value = 31337
    chain.get_latest_block.return_value = SimpleNamespace(
        timestamp=1050
    )

    chain.manifest = SimpleNamespace(
        chain_id=31337,
        governance=SimpleNamespace(address=GOVERNANCE),
        registry=SimpleNamespace(address=REGISTRY),
    )

    chain.get_proposal.return_value = SimpleNamespace(
        exists=True,
        state=ProposalState.PENDING,
        deadline=1120,
        api_id=API,
        baseline_version=1,
        candidate_version=2,
    )

    publisher = Mock()
    publisher.git.config.full_name = "example/specs"

    sources = Mock()
    sources.api_name.return_value = "payments-api"
    sources.verified_pr_url.return_value = (
        "https://github.com/example/specs/pull/1"
    )

    notifications = NotificationService(
        database=db,
        blockchain=chain,
        config=NotificationConfig(
            sender="governance@contractchain.test",
            frontend_base_url="http://localhost:5173",
            reminder_lead_seconds=30,
        ),
    )

    smtp = Mock()

    worker = NotifierWorker(
        database=db,
        chain=chain,
        git=publisher,
        sources=sources,
        notifications=notifications,
        smtp=smtp,
        config=WorkerConfig(
            deployment_id=deployment_id,
        ),
    )

    return worker, publisher, sources, smtp


def test_baseline_task_updates_real_sqlite(environment):
    db, deployment_id = environment

    worker, publisher, sources, smtp = make_worker(
        db, deployment_id
    )

    sources.baseline.return_value = SimpleNamespace(
        openapi_hash=digest(10)
    )

    publisher.publish_baseline.return_value = (
        PublicationResult(
            status="BASELINE_PUBLISHED",
            commit_sha=COMMIT,
        )
    )

    with db.transaction() as conn:
        event, _ = BlockchainEventRepository(conn).record(
            deployment_id=deployment_id,
            chain_id=31337,
            contract_address=GOVERNANCE,
            block_number=3,
            block_hash=digest(30),
            transaction_hash=digest(31),
            transaction_index=0,
            log_index=0,
            event_name="BaselineRegistered",
            event_payload={"apiId": API},
        )

        task, inserted = OutboxRepository(conn).create_task(
            deployment_id=deployment_id,
            api_id=API,
            source_event_id=event["event_id"],
            task_type="PUBLISH_BASELINE",
        )

        assert inserted
        task_id = task["task_id"]

    worker.poll_once()

    with db.connection() as conn:
        task = OutboxRepository(conn).get_task(
            deployment_id,
            task_id,
        )

        publication = conn.execute(
            "SELECT * FROM git_publications "
            "WHERE deployment_id=? AND api_id=?",
            (deployment_id, API),
        ).fetchone()

        assert task["status"] == "COMPLETED"
        assert task["attempt_count"] == 0

        assert publication is not None
        assert publication["status"] == "BASELINE_PUBLISHED"
        assert publication["commit_sha"] == COMMIT

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    publisher.publish_baseline.assert_called_once()
    smtp.send.assert_not_called()


def test_opening_notification_updates_real_sqlite(
    environment,
):
    db, deployment_id = environment

    worker, publisher, sources, smtp = make_worker(
        db, deployment_id
    )

    with db.transaction() as conn:
        notice, inserted = OutboxRepository(
            conn
        ).create_notification(
            deployment_id=deployment_id,
            proposal_id=1,
            consumer_address=CONSUMER,
            notification_type="OPENING_NOTIFICATION",
            recipient_email="consumer@example.com",
            status="PENDING",
        )

        assert inserted
        notification_id = notice["notification_id"]

    worker.poll_once()

    with db.connection() as conn:
        notice = OutboxRepository(conn).get_notification(
            deployment_id,
            notification_id,
        )

        assert notice["status"] == "SENT"
        assert notice["attempt_count"] == 1
        assert notice["sent_at"] is not None

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    smtp.send.assert_called_once()

    message = smtp.send.call_args.args[0]

    assert isinstance(message, EmailMessage)
    assert message["To"] == "consumer@example.com"
    assert "payments-api" in message.get_content()
    assert "https://github.com/example/specs/pull/1" in (
        message.get_content()
    )

    publisher.publish_baseline.assert_not_called()
