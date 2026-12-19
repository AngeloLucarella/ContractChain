"""I-06 block D: SQLite integration tests with the real initial migration."""
import sqlite3
from uuid import uuid4

import pytest

from backend.app.infrastructure.persistence import (
    Database, DeploymentRepository, GovernanceRepository, GovernanceProjectionError,
    BlockchainEventRepository, EventPersistenceError, OutboxRepository,
    OutboxPersistenceError, compute_api_id,
)

PROVIDER = "0x" + "12" * 20
CONSUMER = "0x" + "34" * 20
GOVERNANCE = "0x" + "ab" * 20
REGISTRY = "0x" + "cd" * 20
H = lambda number: "0x" + f"{number:064x}"
API = compute_api_id(PROVIDER, "payments-api")


@pytest.fixture
def env(tmp_path):
    db = Database(tmp_path / "chain.db")
    db.initialize()
    deployment = str(uuid4())
    with db.transaction() as con:
        DeploymentRepository(con).create(
            deployment_id=deployment, chain_id=31337,
            governance_address=GOVERNANCE, registry_address=REGISTRY,
            governance_deployment_block=2, registry_deployment_block=1,
            governance_deployment_tx_hash=H(1),
            registry_deployment_tx_hash=H(2),
            governance_deployment_block_hash=H(3),
            registry_deployment_block_hash=H(4),
        )
    return db, deployment


def api_row():
    return dict(api_id=API, provider_address=PROVIDER, api_name="payments-api",
                latest_approved_version="1", latest_approved_hash=H(10),
                registration_tx_hash=H(11), registered_at="1000")


def proposal_row():
    return dict(
        proposal_id="1", api_id=API, provider_address=PROVIDER,
        baseline_version="1", baseline_hash=H(10), candidate_version="2",
        openapi_hash=H(12), report_hash=H(13), strategy_id=H(14),
        policy_version="1", has_breaking=True,
        attestation_digest=H(15), notary_signer=PROVIDER,
        correlation_error_code="ATTESTATION_NOT_FOUND", state="Pending",
        eligible_consumer_count="1", objection_threshold="1",
        objection_count="0", created_at_chain="1000", deadline="1120",
        finalized_at_chain=None, creation_tx_hash=H(16),
        finalization_tx_hash=None,
    )


def event_row():
    return dict(chain_id=31337, contract_address=GOVERNANCE, block_number=3,
                block_hash=H(30), transaction_hash=H(31),
                transaction_index=0, log_index=0,
                event_name="ProposalCreated", event_payload={"proposalId": "1"})


def prepare_governance(con, dep):
    repo = GovernanceRepository(con)
    repo.register_api(deployment_id=dep, **api_row())
    repo.create_proposal(deployment_id=dep, **proposal_row())
    return repo


def test_governance_projections_and_rollback(env):
    db, dep = env
    with db.transaction() as con:
        repo = prepare_governance(con, dep)
        assert repo.api_overview(dep, API)["pending_proposal_id"] == "1"
        repo.register_consumer(deployment_id=dep, api_id=API,
                               consumer_address=CONSUMER,
                               registration_tx_hash=H(17), registered_at=1001)
        repo.record_objection(
            deployment_id=dep, proposal_id=1, consumer_address=CONSUMER,
            transaction_hash=H(18), block_number=4,
            transaction_index=0, log_index=1, submitted_at_chain=1005,
        )
        repo.update_proposal(deployment_id=dep, proposal_id=1, objection_count="1")
        assert repo.get("proposals", dep, proposal_id=1)["objection_count"] == "1"
        with pytest.raises(GovernanceProjectionError):
            repo.correlate_attestation(
                deployment_id=dep, proposal_id=1,
                attestation_id=str(uuid4()),
            )
        repo.authorize_release(
            deployment_id=dep, api_id=API, version=1, openapi_hash=H(10),
            proposal_id=None, authorization_tx_hash=H(11),
        )
        assert len(repo.list_rows("consumer_dependencies", dep)) == 1
        repo.remove_consumer(deployment_id=dep, api_id=API, consumer_address=CONSUMER)
    with pytest.raises(sqlite3.IntegrityError):
        with db.transaction() as con:
            GovernanceRepository(con).register_api(deployment_id=dep, **api_row())
    with db.connection() as con:
        assert con.execute("SELECT COUNT(*) FROM apis").fetchone()[0] == 1
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []


def test_event_replay_checkpoint_and_order(env):
    db, dep = env
    with db.transaction() as con:
        events = BlockchainEventRepository(con)
        row, inserted = events.record(deployment_id=dep, **event_row())
        assert inserted
        duplicate, inserted = events.record(deployment_id=dep, **event_row())
        assert not inserted and duplicate["event_id"] == row["event_id"]
        with pytest.raises(EventPersistenceError):
            events.record(deployment_id=dep, **(event_row() | {"event_name": "Different"}))
        events.advance_checkpoint(deployment_id=dep, block_number=3, block_hash=H(30))
        assert events.checkpoint(dep)["last_processed_block"] == "3"
        assert len(events.list_events(dep)) == 1
        with pytest.raises(EventPersistenceError):
            events.advance_checkpoint(deployment_id=dep, block_number=3,
                                      block_hash=H(30), expected_block=3,
                                      expected_hash=H(30))
    with pytest.raises(RuntimeError):
        with db.transaction() as con:
            events = BlockchainEventRepository(con)
            events.apply_batch(
                deployment_id=dep,
                expected_block=3, expected_hash=H(30),
                events=[event_row() | {"block_number": 4, "block_hash": H(40),
                                      "transaction_hash": H(41)}],
                last_block=4, last_block_hash=H(40),
                project=lambda row, connection: (_ for _ in ()).throw(RuntimeError("crash")),
            )
    with db.connection() as con:
        assert BlockchainEventRepository(con).checkpoint(dep)["last_processed_block"] == "3"
        assert con.execute("SELECT COUNT(*) FROM blockchain_events").fetchone()[0] == 1


def test_outbox_task_claim_retry_and_notifications(env):
    db, dep = env
    with db.transaction() as con:
        prepare_governance(con, dep)
        event, _ = BlockchainEventRepository(con).record(deployment_id=dep, **event_row())
        repo = OutboxRepository(con)
        task, inserted = repo.create_task(
            deployment_id=dep, api_id=API, proposal_id=1,
            source_event_id=event["event_id"], task_type="REMINDER_NOTIFICATION",
            scheduled_at_chain=1090,
        )
        assert inserted
        same, inserted = repo.create_task(
            deployment_id=dep, api_id=API, proposal_id=1,
            source_event_id=event["event_id"], task_type="REMINDER_NOTIFICATION",
            scheduled_at_chain=1090,
        )
        assert not inserted and same["task_id"] == task["task_id"]
        assert repo.due_tasks(dep, chain_timestamp=1089) == []
        assert repo.claim_task(deployment_id=dep, task_id=task["task_id"],
                               chain_timestamp=1089) is None
        claimed = repo.claim_task(deployment_id=dep, task_id=task["task_id"],
                                  chain_timestamp=1090)
        assert claimed["status"] == "PROCESSING"
        assert repo.claim_task(deployment_id=dep, task_id=task["task_id"],
                               chain_timestamp=1090) is None
        repo.transition_task(deployment_id=dep, task_id=task["task_id"],
                             status="COMPLETED", attempted=False)
        notice, inserted = repo.create_notification(
            deployment_id=dep, proposal_id=1, consumer_address=CONSUMER,
            notification_type="REMINDER_NOTIFICATION", status="WAITING_CONTACT",
        )
        assert inserted
        notice = repo.set_notification_ready(
            deployment_id=dep, notification_id=notice["notification_id"],
            recipient_email="consumer@example.test",
        )
        assert notice["status"] == "PENDING"
        assert repo.claim_notification(deployment_id=dep,
                                       notification_id=notice["notification_id"])
        assert repo.claim_notification(deployment_id=dep,
                                       notification_id=notice["notification_id"]) is None
        notice = repo.transition_notification(
            deployment_id=dep, notification_id=notice["notification_id"],
            status="FAILED", error_code="SMTP_OUTCOME_UNKNOWN", attempted=True,
        )
        assert notice["attempt_count"] == 1
        assert notice["status"] == "FAILED"
        assert len(repo.notification_counts(dep, 1)) == 1
    with db.connection() as con:
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        assert con.execute("SELECT COUNT(*) FROM outbox_tasks").fetchone()[0] == 1


def test_atomic_batch_projection_and_task(env):
    db, dep = env
    with db.transaction() as con:
        prepare_governance(con, dep)
        events = BlockchainEventRepository(con)
        tasks = OutboxRepository(con)
        def project(row, connection):
            tasks.create_task(
                deployment_id=dep, api_id=API, proposal_id=1,
                source_event_id=row["event_id"], task_type="PUBLISH_PROPOSAL",
            )
        events.apply_batch(
            deployment_id=dep, expected_block=None, events=[event_row()],
            last_block=3, last_block_hash=H(30), project=project,
        )
    with db.connection() as con:
        assert con.execute("SELECT COUNT(*) FROM outbox_tasks").fetchone()[0] == 1
        assert BlockchainEventRepository(con).checkpoint(dep)["last_processed_block"] == "3"


def test_publication_baseline_and_replay(env):
    db, dep = env
    with db.transaction() as con:
        prepare_governance(con, dep)
        repo = OutboxRepository(con)
        publication, inserted = repo.create_publication(
            deployment_id=dep, api_id=API, version=1,
            openapi_hash=H(10), repository="consortium/contracts",
        )
        assert inserted
        duplicate, inserted = repo.create_publication(
            deployment_id=dep, api_id=API, version=1,
            openapi_hash=H(10), repository="consortium/contracts",
        )
        assert not inserted and duplicate["publication_id"] == publication["publication_id"]
        with pytest.raises(OutboxPersistenceError):
            repo.create_publication(
                deployment_id=dep, api_id=API, version=1,
                openapi_hash=H(99), repository="consortium/contracts",
            )
        done = repo.update_publication(
            deployment_id=dep, publication_id=publication["publication_id"],
            status="BASELINE_PUBLISHED", commit_sha=H(50),
        )
        assert done["commit_sha"] == H(50)
        with pytest.raises(OutboxPersistenceError):
            repo.update_publication(
                deployment_id=dep, publication_id=publication["publication_id"],
                status="PENDING",
            )


def test_recovery_requires_worker_shutdown(env):
    db, dep = env
    with db.transaction() as con:
        prepare_governance(con, dep)
        event, _ = BlockchainEventRepository(con).record(deployment_id=dep, **event_row())
        repo = OutboxRepository(con)
        task, _ = repo.create_task(
            deployment_id=dep, api_id=API, proposal_id=1,
            source_event_id=event["event_id"], task_type="PUBLISH_PROPOSAL",
        )
        assert repo.claim_task(deployment_id=dep, task_id=task["task_id"],
                               chain_timestamp=1000)
        notice, _ = repo.create_notification(
            deployment_id=dep, proposal_id=1, consumer_address=CONSUMER,
            notification_type="REMINDER_NOTIFICATION",
            recipient_email="consumer@example.test",
        )
        assert repo.claim_notification(deployment_id=dep,
                                       notification_id=notice["notification_id"])
        with pytest.raises(OutboxPersistenceError):
            repo.recover_tasks(deployment_id=dep, previous_worker_stopped=False)
        with pytest.raises(OutboxPersistenceError):
            repo.recover_notifications(deployment_id=dep, previous_worker_stopped=False)
        assert repo.recover_tasks(deployment_id=dep, previous_worker_stopped=True) == 1
        assert repo.recover_notifications(deployment_id=dep, previous_worker_stopped=True) == 1
        assert repo.get_task(dep, task["task_id"])["status"] == "FAILED"
        assert repo.get_notification(dep, notice["notification_id"])["last_error_code"] == "SMTP_OUTCOME_UNKNOWN"


def test_concurrent_claim_is_exclusive(env):
    from concurrent.futures import ThreadPoolExecutor

    db, dep = env
    with db.transaction() as con:
        prepare_governance(con, dep)
        event, _ = BlockchainEventRepository(con).record(deployment_id=dep, **event_row())
        task, _ = OutboxRepository(con).create_task(
            deployment_id=dep, api_id=API, proposal_id=1,
            source_event_id=event["event_id"], task_type="PUBLISH_PROPOSAL",
        )

    def acquire(_):
        with db.transaction() as con:
            return OutboxRepository(con).claim_task(
                deployment_id=dep, task_id=task["task_id"],
                chain_timestamp=1000,
            ) is not None

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(acquire, range(5)))
    assert results.count(True) == 1
    assert results.count(False) == 4
