from __future__ import annotations
import pytest
from types import SimpleNamespace
from uuid import uuid4
from backend.app.infrastructure.blockchain.event_listener import (
    BlockchainEventListener,
)
from backend.app.infrastructure.blockchain.event_models import (
    ListenerConfig,
)
from backend.app.infrastructure.blockchain.event_store_sqlite import (
    SQLiteEventStore,
)
from backend.app.infrastructure.persistence import database
from backend.app.infrastructure.persistence.database import (
    Database,
    DeploymentRepository,
)
from backend.app.infrastructure.blockchain.models import RawLogEvent
from backend.app.infrastructure.persistence.database import utc_now
from backend.app.infrastructure.blockchain.models import (
    ProposalRecord,
    ProposalState,
)
from backend.app.infrastructure.persistence.repositories.governance import (
    GovernanceRepository,
)
from backend.app.services.notifier.sources import (
    PublicationSources,
    SourceNotReady,
)
from unittest.mock import Mock
from backend.app.services.notifier.worker import (
    NotifierWorker,
    WorkerConfig,
)


CHAIN_ID = 31337
GOVERNANCE = "0x" + "11" * 20
REGISTRY = "0x" + "22" * 20


class FakeBlockchainAdapter:
    def __init__(self):
        self.verify_calls = 0

    def verify_context(self):
        self.verify_calls += 1

    def get_latest_block(self):
        return SimpleNamespace(
            number=3,
            block_hash="0x" + "33" * 32,
            timestamp=1000,
        )

    def get_block_by_number(self, block_number):
        assert block_number == 3

        return SimpleNamespace(
            number=3,
            block_hash="0x" + "33" * 32,
            timestamp=1000,
        )

    def get_logs(self, from_block, to_block):
        assert (from_block, to_block) == (3, 3)
        return ()


def test_listener_uses_real_sqlite_store(tmp_path):
    database = Database(tmp_path / "integration.db")
    database.initialize()

    deployment_id = str(uuid4())

    with database.transaction() as conn:
        DeploymentRepository(conn).create(
            deployment_id=deployment_id,
            chain_id=CHAIN_ID,
            governance_address=GOVERNANCE,
            registry_address=REGISTRY,
            governance_deployment_block=3,
            registry_deployment_block=3,
            governance_deployment_tx_hash="0x" + "44" * 32,
            registry_deployment_tx_hash="0x" + "55" * 32,
            governance_deployment_block_hash="0x" + "33" * 32,
            registry_deployment_block_hash="0x" + "33" * 32,
        )

    adapter = FakeBlockchainAdapter()
    store = SQLiteEventStore(database)

    listener = BlockchainEventListener(
        config=ListenerConfig(
            deployment_id=deployment_id,
            chain_id=CHAIN_ID,
            governance_address=GOVERNANCE,
            registry_address=REGISTRY,
            deployment_block=3,
        ),
        adapter=adapter,
        store=store,
    )

    processed = listener.poll_once()

    assert processed == 0
    assert adapter.verify_calls == 1

    checkpoint = store.get_checkpoint(deployment_id)

    assert checkpoint is not None
    assert checkpoint.last_processed_block == 3
    assert checkpoint.last_processed_block_hash == (
        "0x" + "33" * 32
    )

    with database.connection() as conn:
        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


def test_registered_api_creates_real_baseline_outbox_task(tmp_path):
    database = Database(tmp_path / "baseline_integration.db")
    database.initialize()

    deployment_id = str(uuid4())
    api_id = "0x" + "aa" * 32
    provider = "0x" + "33" * 20
    baseline_hash = "0x" + "bb" * 32
    block_hash = "0x" + "33" * 32
    tx_hash = "0x" + "44" * 32

    with database.transaction(immediate=True) as conn:
        conn.execute(
            """
            INSERT INTO deployment_contexts (
                deployment_id, chain_id,
                governance_address, registry_address,
                governance_deployment_block,
                registry_deployment_block,
                governance_deployment_tx_hash,
                registry_deployment_tx_hash,
                governance_deployment_block_hash,
                registry_deployment_block_hash,
                created_at, status
            )
            VALUES (?, ?, ?, ?, '3', '3', ?, ?, ?, ?, ?, 'ACTIVE')
            """,
            (
                deployment_id,
                str(CHAIN_ID),
                GOVERNANCE,
                REGISTRY,
                "0x" + "55" * 32,
                "0x" + "66" * 32,
                block_hash,
                block_hash,
                utc_now(),
            ),
        )

        conn.execute(
            """
            INSERT INTO organizations (
                wallet_address, display_name, created_at
            )
            VALUES (?, ?, ?)
            """,
            (provider, "Test Provider", utc_now()),
        )

    registered = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ApiRegistered",
        block_number=3,
        block_hash=block_hash,
        transaction_hash=tx_hash,
        transaction_index=0,
        log_index=0,
        args={
            "apiId": api_id,
            "provider": provider,
            "apiName": "orders-api",
        },
    )

    authorized = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ReleaseAuthorized",
        block_number=3,
        block_hash=block_hash,
        transaction_hash=tx_hash,
        transaction_index=0,
        log_index=1,
        args={
            "apiId": api_id,
            "version": 1,
            "openApiHash": baseline_hash,
        },
    )

    class BaselineAdapter(FakeBlockchainAdapter):
        def get_logs(self, from_block, to_block):
            assert (from_block, to_block) == (3, 3)
            return (registered, authorized)

    store = SQLiteEventStore(database)
    adapter = BaselineAdapter()

    listener = BlockchainEventListener(
        config=ListenerConfig(
            deployment_id=deployment_id,
            chain_id=CHAIN_ID,
            governance_address=GOVERNANCE,
            registry_address=REGISTRY,
            deployment_block=3,
        ),
        adapter=adapter,
        store=store,
    )

    assert listener.poll_once() == 2

    with database.connection() as conn:
        api = conn.execute(
            """
            SELECT * FROM apis
            WHERE deployment_id = ? AND api_id = ?
            """,
            (deployment_id, api_id),
        ).fetchone()

        assert api is not None
        assert api["latest_approved_version"] == "1"
        assert api["latest_approved_hash"] == baseline_hash

        release = conn.execute(
            """
            SELECT * FROM authorized_releases
            WHERE deployment_id = ? AND api_id = ?
            """,
            (deployment_id, api_id),
        ).fetchone()

        assert release is not None
        assert release["version"] == "1"
        assert release["openapi_hash"] == baseline_hash
        assert release["proposal_id"] is None

        tasks = conn.execute(
            """
            SELECT * FROM outbox_tasks
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchall()

        assert len(tasks) == 1
        assert tasks[0]["task_type"] == "PUBLISH_BASELINE"
        assert tasks[0]["status"] == "PENDING"
        assert tasks[0]["api_id"] == api_id
        assert tasks[0]["proposal_id"] is None

        source_event = conn.execute(
            """
            SELECT event_name FROM blockchain_events
            WHERE event_id = ?
            """,
            (tasks[0]["source_event_id"],),
        ).fetchone()

        assert source_event["event_name"] == "ReleaseAuthorized"

        assert conn.execute(
            "SELECT COUNT(*) FROM blockchain_events"
        ).fetchone()[0] == 2

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    checkpoint = store.get_checkpoint(deployment_id)

    assert checkpoint is not None
    assert checkpoint.last_processed_block == 3
    assert checkpoint.last_processed_block_hash == block_hash

    assert listener.poll_once() == 0

    with database.connection() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM outbox_tasks"
        ).fetchone()[0] == 1


def test_proposal_created_generates_real_outbox_task(tmp_path):
    database = Database(tmp_path / "proposal_integration.db")
    database.initialize()

    deployment_id = str(uuid4())
    api_id = "0x" + "aa" * 32
    provider = "0x" + "33" * 20

    baseline_hash = "0x" + "bb" * 32
    candidate_hash = "0x" + "cc" * 32
    report_hash = "0x" + "dd" * 32
    strategy_id = "0x" + "ee" * 32
    attestation_digest = "0x" + "ab" * 32

    block_hash = "0x" + "44" * 32
    tx_hash = "0x" + "55" * 32

    # Setup del contesto e della baseline autorizzata.
    with database.transaction(immediate=True) as conn:
        conn.execute(
            """
            INSERT INTO deployment_contexts (
                deployment_id, chain_id,
                governance_address, registry_address,
                governance_deployment_block,
                registry_deployment_block,
                governance_deployment_tx_hash,
                registry_deployment_tx_hash,
                governance_deployment_block_hash,
                registry_deployment_block_hash,
                created_at, status
            )
            VALUES (?, ?, ?, ?, '4', '4', ?, ?, ?, ?, ?, 'ACTIVE')
            """,
            (
                deployment_id,
                str(CHAIN_ID),
                GOVERNANCE,
                REGISTRY,
                "0x" + "61" * 32,
                "0x" + "62" * 32,
                block_hash,
                block_hash,
                utc_now(),
            ),
        )

        conn.execute(
            """
            INSERT INTO organizations (
                wallet_address, display_name, created_at
            )
            VALUES (?, ?, ?)
            """,
            (provider, "Test Provider", utc_now()),
        )

        governance = GovernanceRepository(conn)

        governance.register_api(
            deployment_id=deployment_id,
            api_id=api_id,
            provider_address=provider,
            api_name="orders-api",
            latest_approved_version="1",
            latest_approved_hash=baseline_hash,
            registration_tx_hash="0x" + "63" * 32,
            registered_at="900",
        )

        governance.authorize_release(
            deployment_id=deployment_id,
            api_id=api_id,
            version="1",
            openapi_hash=baseline_hash,
            proposal_id=None,
            authorization_tx_hash="0x" + "64" * 32,
        )

    proposal_record = ProposalRecord(
        exists=True,
        proposal_id=1,
        api_id=api_id,
        provider=provider,
        baseline_version=1,
        baseline_hash=baseline_hash,
        candidate_version=2,
        open_api_hash=candidate_hash,
        report_hash=report_hash,
        has_breaking=True,
        strategy_id=strategy_id,
        policy_version=1,
        attestation_digest=attestation_digest,
        notary_signer=provider,
        state=ProposalState.PENDING,
        created_at=1000,
        deadline=1200,
        finalized_at=0,
        eligible_consumer_count=2,
        objection_threshold=1,
        objection_count=0,
    )

    proposal_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ProposalCreated",
        block_number=4,
        block_hash=block_hash,
        transaction_hash=tx_hash,
        transaction_index=0,
        log_index=0,
        args={
            "proposalId": 1,
            "apiId": api_id,
        },
    )

    window_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ObjectionWindowOpened",
        block_number=4,
        block_hash=block_hash,
        transaction_hash=tx_hash,
        transaction_index=0,
        log_index=1,
        args={
            "proposalId": 1,
            "apiId": api_id,
            "eligibleConsumerCount": 2,
            "objectionThreshold": 1,
            "deadline": 1200,
        },
    )

    consumer = "0x" + "77" * 20
    objection_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ObjectionSubmitted",
        block_number=4,
        block_hash=block_hash,
        transaction_hash="0x" + "88" * 32,
        transaction_index=1,
        log_index=2,
        args={
            "proposalId": 1,
            "apiId": api_id,
            "consumer": consumer,
        },
    )


    final_block_hash = "0x" + "45" * 32
    final_tx_hash = "0x" + "56" * 32
    finalized_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ProposalFinalized",
        block_number=5,
        block_hash=final_block_hash,
        transaction_hash=final_tx_hash,
        transaction_index=0,
        log_index=0,
        args={
            "proposalId": 1,
            "apiId": api_id,
            "finalState": 2,  # Rejected
            "objectionCount": 1,
        },
    )


    
    class ProposalAdapter(FakeBlockchainAdapter):
        finalized = False

        def get_latest_block(self):
            if self.finalized:
                return SimpleNamespace(
                    number=5,
                    block_hash=final_block_hash,
                    timestamp=1300,
                )

            return SimpleNamespace(
                number=4,
                block_hash=block_hash,
                timestamp=1000,
            )

        def get_block_by_number(self, block_number):
            if block_number == 4:
                return SimpleNamespace(
                    number=4,
                    block_hash=block_hash,
                    timestamp=1000,
                )

            if block_number == 5 and self.finalized:
                return SimpleNamespace(
                    number=5,
                    block_hash=final_block_hash,
                    timestamp=1300,
                )

            raise ValueError(
                f"Unexpected block number: {block_number}"
            )

        def get_logs(self, from_block, to_block):
            if (from_block, to_block) == (4, 4):
                return (
                    proposal_event,
                    window_event,
                    objection_event,
                )

            if (
                (from_block, to_block) == (5, 5)
                and self.finalized
            ):
                return (finalized_event,)

            raise ValueError(
                f"Unexpected log range: {from_block}-{to_block}"
            )

        def get_proposal(self, proposal_id):
            assert proposal_id == 1
            return proposal_record

    store = SQLiteEventStore(database)
    adapter = ProposalAdapter()

    listener = BlockchainEventListener(
        config=ListenerConfig(
            deployment_id=deployment_id,
            chain_id=CHAIN_ID,
            governance_address=GOVERNANCE,
            registry_address=REGISTRY,
            deployment_block=4,
        ),
        adapter=adapter,
        store=store,
    )

    assert listener.poll_once() == 3

    with database.connection() as conn:
        proposal = conn.execute(
            """
            SELECT *
            FROM proposals
            WHERE deployment_id = ? AND proposal_id = '1'
            """,
            (deployment_id,),
        ).fetchone()

        assert proposal is not None
        assert proposal["api_id"] == api_id
        assert proposal["state"] == "Pending"
        assert proposal["candidate_version"] == "2"
        assert proposal["openapi_hash"] == candidate_hash

        assert (
            proposal["correlation_error_code"]
            == "ATTESTATION_NOT_FOUND"
        )

        
        tasks = conn.execute(
            """
            SELECT *
            FROM outbox_tasks
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchall()

        assert len(tasks) == 3

        tasks_by_type = {
            task["task_type"]: task
            for task in tasks
        }

        assert set(tasks_by_type) == {
            "PUBLISH_PROPOSAL",
            "OPENING_NOTIFICATION",
            "REMINDER_NOTIFICATION",
        }

        for task in tasks:
            assert task["proposal_id"] == "1"
            assert task["api_id"] == api_id
            assert task["status"] == "PENDING"

            event = conn.execute(
                """
                SELECT event_name
                FROM blockchain_events
                WHERE event_id = ?
                """,
                (task["source_event_id"],),
            ).fetchone()

            expected_event = (
                "ProposalCreated"
                if task["task_type"] == "PUBLISH_PROPOSAL"
                else "ObjectionWindowOpened"
            )

            assert event["event_name"] == expected_event
        assert (tasks_by_type["REMINDER_NOTIFICATION"]["scheduled_at_chain" ] == "1170")
        assert (tasks_by_type["OPENING_NOTIFICATION"]["scheduled_at_chain"] is None)
        assert conn.execute("SELECT COUNT(*) FROM blockchain_events").fetchone()[0] == 3

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


        objection = conn.execute(
            """
            SELECT *
            FROM objections
            WHERE deployment_id = ?
              AND proposal_id = '1'
              AND consumer_address = ?
            """,
            (deployment_id, consumer),
        ).fetchone()

        assert objection is not None
        assert objection["transaction_hash"] == (
            "0x" + "88" * 32
        )
        assert objection["block_number"] == "4"
        assert objection["transaction_index"] == 1
        assert objection["log_index"] == 2
        assert objection["submitted_at_chain"] == "1000"

    checkpoint = store.get_checkpoint(deployment_id)

    assert checkpoint is not None
    assert checkpoint.last_processed_block == 4
    assert checkpoint.last_processed_block_hash == block_hash

    # Secondo polling: nessun nuovo blocco da elaborare.
    assert listener.poll_once() == 0

    # Le tre task non devono essere duplicate.
    with database.connection() as conn:
        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM outbox_tasks
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchone()[0] == 3

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM blockchain_events
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchone()[0] == 3

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


    # Simulate the blockchain advancing to block 5.
    adapter.finalized = True

    # Process ProposalFinalized(Rejected).
    assert listener.poll_once() == 1

    with database.connection() as conn:
        proposal = conn.execute(
            """
            SELECT *
            FROM proposals
            WHERE deployment_id = ?
              AND proposal_id = '1'
            """,
            (deployment_id,),
        ).fetchone()

        assert proposal is not None
        assert proposal["state"] == "Rejected"
        assert proposal["objection_count"] == "1"
        assert proposal["finalized_at_chain"] == "1300"
        assert proposal["finalization_tx_hash"] == final_tx_hash

        # A rejected proposal must not update the baseline.
        api = conn.execute(
            """
            SELECT *
            FROM apis
            WHERE deployment_id = ?
              AND api_id = ?
            """,
            (deployment_id, api_id),
        ).fetchone()

        assert api is not None
        assert api["latest_approved_version"] == "1"
        assert api["latest_approved_hash"] == baseline_hash

        # Only the baseline release is authorized.
        releases = conn.execute(
            """
            SELECT version
            FROM authorized_releases
            WHERE deployment_id = ?
              AND api_id = ?
            """,
            (deployment_id, api_id),
        ).fetchall()

        assert len(releases) == 1
        assert releases[0]["version"] == "1"

        tasks = conn.execute(
            """
            SELECT *
            FROM outbox_tasks
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchall()

        assert len(tasks) == 4

        finalization_tasks = [
            task for task in tasks
            if task["task_type"] == "SYNC_FINALIZATION"
        ]

        assert len(finalization_tasks) == 1
        assert finalization_tasks[0]["status"] == "PENDING"
        assert finalization_tasks[0]["proposal_id"] == "1"

        source = conn.execute(
            """
            SELECT event_name
            FROM blockchain_events
            WHERE event_id = ?
            """,
            (finalization_tasks[0]["source_event_id"],),
        ).fetchone()

        assert source["event_name"] == "ProposalFinalized"

        assert conn.execute(
            "SELECT COUNT(*) FROM blockchain_events"
        ).fetchone()[0] == 4

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    checkpoint = store.get_checkpoint(deployment_id)

    assert checkpoint is not None
    assert checkpoint.last_processed_block == 5
    assert checkpoint.last_processed_block_hash == final_block_hash

    # Re-polling must not duplicate finalization.
    assert listener.poll_once() == 0

    with database.connection() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM outbox_tasks"
        ).fetchone()[0] == 4

def test_proposal_finalized_approved_updates_baseline(tmp_path):
    database = Database(tmp_path / "proposal_integration.db")
    database.initialize()

    deployment_id = str(uuid4())
    api_id = "0x" + "aa" * 32
    provider = "0x" + "33" * 20

    baseline_hash = "0x" + "bb" * 32
    candidate_hash = "0x" + "cc" * 32
    report_hash = "0x" + "dd" * 32
    strategy_id = "0x" + "ee" * 32
    attestation_digest = "0x" + "ab" * 32

    block_hash = "0x" + "44" * 32
    tx_hash = "0x" + "55" * 32

    # Setup del contesto e della baseline autorizzata.
    with database.transaction(immediate=True) as conn:
        conn.execute(
            """
            INSERT INTO deployment_contexts (
                deployment_id, chain_id,
                governance_address, registry_address,
                governance_deployment_block,
                registry_deployment_block,
                governance_deployment_tx_hash,
                registry_deployment_tx_hash,
                governance_deployment_block_hash,
                registry_deployment_block_hash,
                created_at, status
            )
            VALUES (?, ?, ?, ?, '4', '4', ?, ?, ?, ?, ?, 'ACTIVE')
            """,
            (
                deployment_id,
                str(CHAIN_ID),
                GOVERNANCE,
                REGISTRY,
                "0x" + "61" * 32,
                "0x" + "62" * 32,
                block_hash,
                block_hash,
                utc_now(),
            ),
        )

        conn.execute(
            """
            INSERT INTO organizations (
                wallet_address, display_name, created_at
            )
            VALUES (?, ?, ?)
            """,
            (provider, "Test Provider", utc_now()),
        )

        governance = GovernanceRepository(conn)

        governance.register_api(
            deployment_id=deployment_id,
            api_id=api_id,
            provider_address=provider,
            api_name="orders-api",
            latest_approved_version="1",
            latest_approved_hash=baseline_hash,
            registration_tx_hash="0x" + "63" * 32,
            registered_at="900",
        )

        governance.authorize_release(
            deployment_id=deployment_id,
            api_id=api_id,
            version="1",
            openapi_hash=baseline_hash,
            proposal_id=None,
            authorization_tx_hash="0x" + "64" * 32,
        )

    proposal_record = ProposalRecord(
        exists=True,
        proposal_id=1,
        api_id=api_id,
        provider=provider,
        baseline_version=1,
        baseline_hash=baseline_hash,
        candidate_version=2,
        open_api_hash=candidate_hash,
        report_hash=report_hash,
        has_breaking=True,
        strategy_id=strategy_id,
        policy_version=1,
        attestation_digest=attestation_digest,
        notary_signer=provider,
        state=ProposalState.PENDING,
        created_at=1000,
        deadline=1200,
        finalized_at=0,
        eligible_consumer_count=2,
        objection_threshold=1,
        objection_count=0,
    )

    proposal_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ProposalCreated",
        block_number=4,
        block_hash=block_hash,
        transaction_hash=tx_hash,
        transaction_index=0,
        log_index=0,
        args={
            "proposalId": 1,
            "apiId": api_id,
        },
    )

    window_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ObjectionWindowOpened",
        block_number=4,
        block_hash=block_hash,
        transaction_hash=tx_hash,
        transaction_index=0,
        log_index=1,
        args={
            "proposalId": 1,
            "apiId": api_id,
            "eligibleConsumerCount": 2,
            "objectionThreshold": 1,
            "deadline": 1200,
        },
    )

    consumer = "0x" + "77" * 20
    objection_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ObjectionSubmitted",
        block_number=4,
        block_hash=block_hash,
        transaction_hash="0x" + "88" * 32,
        transaction_index=1,
        log_index=2,
        args={
            "proposalId": 1,
            "apiId": api_id,
            "consumer": consumer,
        },
    )


    final_block_hash = "0x" + "45" * 32
    final_tx_hash = "0x" + "56" * 32
    
    authorized_v2_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ReleaseAuthorized",
        block_number=5,
        block_hash=final_block_hash,
        transaction_hash=final_tx_hash,
        transaction_index=0,
        log_index=0,
        args={
            "apiId": api_id,
            "version": 2,
            "openApiHash": candidate_hash,
        },
    )

    finalized_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ProposalFinalized",
        block_number=5,
        block_hash=final_block_hash,
        transaction_hash=final_tx_hash,
        transaction_index=0,
        log_index=1,
        args={
            "proposalId": 1,
            "apiId": api_id,
            "finalState": 1,
            "objectionCount": 0,
        },
    )

    invalid_finalized_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ProposalFinalized",
        block_number=5,
        block_hash=final_block_hash,
        transaction_hash=final_tx_hash,
        transaction_index=0,
        log_index=1,
        args={
            "proposalId": 1,
            "apiId": api_id,
            "finalState": 9,  # Stato inesistente
            "objectionCount": 0,
        },
    )



    
    class ProposalAdapter(FakeBlockchainAdapter):
        finalized = False
        invalid_finalization = False

        def get_latest_block(self):
            if self.finalized:
                return SimpleNamespace(
                    number=5,
                    block_hash=final_block_hash,
                    timestamp=1300,
                )

            return SimpleNamespace(
                number=4,
                block_hash=block_hash,
                timestamp=1000,
            )

        def get_block_by_number(self, block_number):
            if block_number == 4:
                return SimpleNamespace(
                    number=4,
                    block_hash=block_hash,
                    timestamp=1000,
                )

            if block_number == 5 and self.finalized:
                return SimpleNamespace(
                    number=5,
                    block_hash=final_block_hash,
                    timestamp=1300,
                )

            raise ValueError(
                f"Unexpected block number: {block_number}"
            )

        def get_logs(self, from_block, to_block):
            if (from_block, to_block) == (4, 4):
                return (
                    proposal_event,
                    window_event,
                )

            if (
                (from_block, to_block) == (5, 5)
                and self.finalized
            ):
                return (
                    authorized_v2_event,
                    (
                        invalid_finalized_event
                        if self.invalid_finalization
                        else finalized_event
                    )
                )

            raise ValueError(
                f"Unexpected log range: {from_block}-{to_block}"
            )

        def get_proposal(self, proposal_id):
            assert proposal_id == 1
            return proposal_record

    store = SQLiteEventStore(database)
    adapter = ProposalAdapter()

    listener = BlockchainEventListener(
        config=ListenerConfig(
            deployment_id=deployment_id,
            chain_id=CHAIN_ID,
            governance_address=GOVERNANCE,
            registry_address=REGISTRY,
            deployment_block=4,
        ),
        adapter=adapter,
        store=store,
    )

    assert listener.poll_once() == 2

    with database.connection() as conn:
        proposal = conn.execute(
            """
            SELECT *
            FROM proposals
            WHERE deployment_id = ? AND proposal_id = '1'
            """,
            (deployment_id,),
        ).fetchone()

        assert proposal is not None
        assert proposal["api_id"] == api_id
        assert proposal["state"] == "Pending"
        assert proposal["candidate_version"] == "2"
        assert proposal["openapi_hash"] == candidate_hash

        assert (
            proposal["correlation_error_code"]
            == "ATTESTATION_NOT_FOUND"
        )

        
        tasks = conn.execute(
            """
            SELECT *
            FROM outbox_tasks
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchall()

        assert len(tasks) == 3

        tasks_by_type = {
            task["task_type"]: task
            for task in tasks
        }

        assert set(tasks_by_type) == {
            "PUBLISH_PROPOSAL",
            "OPENING_NOTIFICATION",
            "REMINDER_NOTIFICATION",
        }

        for task in tasks:
            assert task["proposal_id"] == "1"
            assert task["api_id"] == api_id
            assert task["status"] == "PENDING"

            event = conn.execute(
                """
                SELECT event_name
                FROM blockchain_events
                WHERE event_id = ?
                """,
                (task["source_event_id"],),
            ).fetchone()

            expected_event = (
                "ProposalCreated"
                if task["task_type"] == "PUBLISH_PROPOSAL"
                else "ObjectionWindowOpened"
            )

            assert event["event_name"] == expected_event
        assert (tasks_by_type["REMINDER_NOTIFICATION"]["scheduled_at_chain" ] == "1170")
        assert (tasks_by_type["OPENING_NOTIFICATION"]["scheduled_at_chain"] is None)
        assert conn.execute("SELECT COUNT(*) FROM blockchain_events").fetchone()[0] == 2

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM objections
            WHERE deployment_id = ?
            AND proposal_id = '1'
            """,
            (deployment_id,),
        ).fetchone()[0] == 0

    checkpoint = store.get_checkpoint(deployment_id)

    assert checkpoint is not None
    assert checkpoint.last_processed_block == 4
    assert checkpoint.last_processed_block_hash == block_hash

    # Secondo polling: nessun nuovo blocco da elaborare.
    assert listener.poll_once() == 0

    # Le tre task non devono essere duplicate.
    with database.connection() as conn:
        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM outbox_tasks
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchone()[0] == 3

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM blockchain_events
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchone()[0] == 2

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    
    # Attempt to process an invalid finalization batch.
    adapter.finalized = True
    adapter.invalid_finalization = True

    with pytest.raises(Exception):
        listener.poll_once()

    # Nothing from block 5 must be committed.
    with database.connection() as conn:
        proposal = conn.execute(
            """
            SELECT state, finalized_at_chain,
                   finalization_tx_hash
            FROM proposals
            WHERE deployment_id = ?
              AND proposal_id = '1'
            """,
            (deployment_id,),
        ).fetchone()

        assert proposal is not None
        assert proposal["state"] == "Pending"
        assert proposal["finalized_at_chain"] is None
        assert proposal["finalization_tx_hash"] is None

        api = conn.execute(
            """
            SELECT latest_approved_version,
                   latest_approved_hash
            FROM apis
            WHERE deployment_id = ?
              AND api_id = ?
            """,
            (deployment_id, api_id),
        ).fetchone()

        assert api["latest_approved_version"] == "1"
        assert api["latest_approved_hash"] == baseline_hash

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM authorized_releases
            WHERE deployment_id = ?
              AND api_id = ?
              AND version = '2'
            """,
            (deployment_id, api_id),
        ).fetchone()[0] == 0

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM blockchain_events
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchone()[0] == 2

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM outbox_tasks
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchone()[0] == 3

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    checkpoint = store.get_checkpoint(deployment_id)

    assert checkpoint is not None
    assert checkpoint.last_processed_block == 4
    assert checkpoint.last_processed_block_hash == block_hash

    # Retry the same block with the correct finalization.
    adapter.invalid_finalization = False


    # Process ReleaseAuthorized(v2) + ProposalFinalized(Approved).
    adapter.finalized = True
    assert listener.poll_once() == 2

    with database.connection() as conn:
        proposal = conn.execute(
            """
            SELECT *
            FROM proposals
            WHERE deployment_id = ?
              AND proposal_id = '1'
            """,
            (deployment_id,),
        ).fetchone()

        assert proposal is not None
        assert proposal["state"] == "Approved"
        assert proposal["objection_count"] == "0"
        assert proposal["finalized_at_chain"] == "1300"
        assert proposal["finalization_tx_hash"] == final_tx_hash

        # The approved proposal updates the API baseline.
        api = conn.execute(
            """
            SELECT *
            FROM apis
            WHERE deployment_id = ?
              AND api_id = ?
            """,
            (deployment_id, api_id),
        ).fetchone()

        assert api is not None
        assert api["latest_approved_version"] == "2"
        assert api["latest_approved_hash"] == candidate_hash

        releases = conn.execute(
            """
            SELECT version, openapi_hash, proposal_id
            FROM authorized_releases
            WHERE deployment_id = ?
              AND api_id = ?
            ORDER BY CAST(version AS INTEGER)
            """,
            (deployment_id, api_id),
        ).fetchall()

        assert len(releases) == 2

        assert releases[0]["version"] == "1"
        assert releases[0]["openapi_hash"] == baseline_hash
        assert releases[0]["proposal_id"] is None

        assert releases[1]["version"] == "2"
        assert releases[1]["openapi_hash"] == candidate_hash
        assert releases[1]["proposal_id"] == "1"

        tasks = conn.execute(
            """
            SELECT *
            FROM outbox_tasks
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchall()

        assert len(tasks) == 4

        assert {task["task_type"] for task in tasks} == {
            "PUBLISH_PROPOSAL",
            "OPENING_NOTIFICATION",
            "REMINDER_NOTIFICATION",
            "SYNC_FINALIZATION",
        }

        finalization_tasks = [
            task for task in tasks
            if task["task_type"] == "SYNC_FINALIZATION"
        ]

        assert len(finalization_tasks) == 1
        assert finalization_tasks[0]["status"] == "PENDING"
        assert finalization_tasks[0]["proposal_id"] == "1"

        source = conn.execute(
            """
            SELECT event_name
            FROM blockchain_events
            WHERE event_id = ?
            """,
            (finalization_tasks[0]["source_event_id"],),
        ).fetchone()

        assert source is not None
        assert source["event_name"] == "ProposalFinalized"

        assert conn.execute(
            "SELECT COUNT(*) FROM blockchain_events"
        ).fetchone()[0] == 4

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    checkpoint = store.get_checkpoint(deployment_id)

    assert checkpoint is not None
    assert checkpoint.last_processed_block == 5
    assert checkpoint.last_processed_block_hash == final_block_hash

    # Re-polling must not duplicate finalization.
    assert listener.poll_once() == 0

    with database.connection() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM outbox_tasks"
        ).fetchone()[0] == 4

        sources = PublicationSources(
        database=database,
        storage=None,
        deployment_id=deployment_id,
        publisher=None,
        frontend_base_url="http://localhost:5173",
    )

    with pytest.raises(
        SourceNotReady,
        match="ATTESTATION_CORRELATION_PENDING",
    ):
        sources.proposal(1)

    
    # I-10 consumes tasks created by the real I-09 listener.
    chain = Mock()
    chain.verify_context.return_value = None
    chain.get_chain_id.return_value = CHAIN_ID
    chain.get_latest_block.return_value = SimpleNamespace(
        timestamp=1300
    )
    chain.manifest = SimpleNamespace(
        chain_id=CHAIN_ID,
        governance=SimpleNamespace(address=GOVERNANCE),
        registry=SimpleNamespace(address=REGISTRY),
    )

    git = Mock()
    git.git.config.full_name = "test/specs"

    notifications = Mock()
    smtp = Mock()

    worker = NotifierWorker(
        database=database,
        chain=chain,
        git=git,
        sources=sources,
        notifications=notifications,
        smtp=smtp,
        config=WorkerConfig(
            deployment_id=deployment_id,
        ),
    )

    worker.poll_once()

    with database.connection() as conn:
        tasks = conn.execute(
            """
            SELECT task_type, status, last_error_code,
                   attempt_count
            FROM outbox_tasks
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchall()

        task_by_type = {
            task["task_type"]: task
            for task in tasks
        }

        for task_type in (
            "PUBLISH_PROPOSAL",
            "SYNC_FINALIZATION",
        ):
            task = task_by_type[task_type]

            assert task["status"] == "RETRY_WAIT"
            assert (
                task["last_error_code"]
                == "ATTESTATION_CORRELATION_PENDING"
            )
            assert task["attempt_count"] == 0

        assert (
            task_by_type["OPENING_NOTIFICATION"]["status"]
            == "COMPLETED"
        )
        assert (
            task_by_type["REMINDER_NOTIFICATION"]["status"]
            == "COMPLETED"
        )

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    # No external GitHub or SMTP operation.
    git.publish_baseline.assert_not_called()
    git.publish_proposal.assert_not_called()
    git.finalize.assert_not_called()
    smtp.send.assert_not_called()

    # Notification handling is mocked in this test.
    assert notifications.materialize.call_count == 2

    # No publication may be created without correlation.
    with database.connection() as conn:
        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM git_publications
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchone()[0] == 0


def test_fast_track_approved_real_sqlite(tmp_path):
    database = Database(tmp_path / "fast_track_integration.db")
    database.initialize()

    deployment_id = str(uuid4())
    api_id = "0x" + "aa" * 32
    provider = "0x" + "33" * 20

    baseline_hash = "0x" + "bb" * 32
    candidate_hash = "0x" + "cc" * 32
    report_hash = "0x" + "dd" * 32
    strategy_id = "0x" + "ee" * 32
    attestation_digest = "0x" + "ab" * 32

    block_hash = "0x" + "44" * 32
    tx_hash = "0x" + "55" * 32

    # Prepare the deployment and its authorized v1 baseline.
    with database.transaction(immediate=True) as conn:
        conn.execute(
            """
            INSERT INTO deployment_contexts (
                deployment_id, chain_id,
                governance_address, registry_address,
                governance_deployment_block,
                registry_deployment_block,
                governance_deployment_tx_hash,
                registry_deployment_tx_hash,
                governance_deployment_block_hash,
                registry_deployment_block_hash,
                created_at, status
            )
            VALUES (?, ?, ?, ?, '4', '4', ?, ?, ?, ?, ?, 'ACTIVE')
            """,
            (
                deployment_id,
                str(CHAIN_ID),
                GOVERNANCE,
                REGISTRY,
                "0x" + "61" * 32,
                "0x" + "62" * 32,
                block_hash,
                block_hash,
                utc_now(),
            ),
        )

        conn.execute(
            """
            INSERT INTO organizations (
                wallet_address, display_name, created_at
            )
            VALUES (?, ?, ?)
            """,
            (provider, "Test Provider", utc_now()),
        )

        governance = GovernanceRepository(conn)

        governance.register_api(
            deployment_id=deployment_id,
            api_id=api_id,
            provider_address=provider,
            api_name="orders-api",
            latest_approved_version="1",
            latest_approved_hash=baseline_hash,
            registration_tx_hash="0x" + "63" * 32,
            registered_at="900",
        )

        governance.authorize_release(
            deployment_id=deployment_id,
            api_id=api_id,
            version="1",
            openapi_hash=baseline_hash,
            proposal_id=None,
            authorization_tx_hash="0x" + "64" * 32,
        )

    # Fast-track has no objection window.
    proposal_record = ProposalRecord(
        exists=True,
        proposal_id=1,
        api_id=api_id,
        provider=provider,
        baseline_version=1,
        baseline_hash=baseline_hash,
        candidate_version=2,
        open_api_hash=candidate_hash,
        report_hash=report_hash,
        has_breaking=False,
        strategy_id=strategy_id,
        policy_version=1,
        attestation_digest=attestation_digest,
        notary_signer=provider,
        state=ProposalState.APPROVED,
        created_at=1000,
        deadline=0,
        finalized_at=1000,
        eligible_consumer_count=0,
        objection_threshold=0,
        objection_count=0,
    )

    proposal_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ProposalCreated",
        block_number=4,
        block_hash=block_hash,
        transaction_hash=tx_hash,
        transaction_index=0,
        log_index=0,
        args={
            "proposalId": 1,
            "apiId": api_id,
            "provider": provider,
            "candidateVersion": 2,
            "openApiHash": candidate_hash,
            "hasBreaking": False,
        },
    )

    authorized_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ReleaseAuthorized",
        block_number=4,
        block_hash=block_hash,
        transaction_hash=tx_hash,
        transaction_index=0,
        log_index=1,
        args={
            "apiId": api_id,
            "version": 2,
            "openApiHash": candidate_hash,
        },
    )

    finalized_event = RawLogEvent(
        chain_id=CHAIN_ID,
        contract_address=GOVERNANCE,
        contract_name="APIGovernance",
        event_name="ProposalFinalized",
        block_number=4,
        block_hash=block_hash,
        transaction_hash=tx_hash,
        transaction_index=0,
        log_index=2,
        args={
            "proposalId": 1,
            "apiId": api_id,
            "finalState": 1,
            "objectionCount": 0,
        },
    )

    class FastTrackAdapter(FakeBlockchainAdapter):
        def get_latest_block(self):
            return SimpleNamespace(
                number=4,
                block_hash=block_hash,
                timestamp=1000,
            )

        def get_block_by_number(self, block_number):
            assert block_number == 4
            return self.get_latest_block()

        def get_logs(self, from_block, to_block):
            assert (from_block, to_block) == (4, 4)
            return (
                proposal_event,
                authorized_event,
                finalized_event,
            )

        def get_proposal(self, proposal_id):
            assert proposal_id == 1
            return proposal_record

    store = SQLiteEventStore(database)
    adapter = FastTrackAdapter()

    listener = BlockchainEventListener(
        config=ListenerConfig(
            deployment_id=deployment_id,
            chain_id=CHAIN_ID,
            governance_address=GOVERNANCE,
            registry_address=REGISTRY,
            deployment_block=4,
        ),
        adapter=adapter,
        store=store,
    )

    # All three events must commit atomically.
    assert listener.poll_once() == 3

    with database.connection() as conn:
        proposal = conn.execute(
            """
            SELECT *
            FROM proposals
            WHERE deployment_id = ?
              AND proposal_id = '1'
            """,
            (deployment_id,),
        ).fetchone()

        assert proposal is not None
        assert proposal["state"] == "Approved"
        assert proposal["has_breaking"] == 0
        assert proposal["deadline"] == "0"
        assert proposal["eligible_consumer_count"] == "0"
        assert proposal["objection_threshold"] == "0"
        assert proposal["objection_count"] == "0"
        assert proposal["created_at_chain"] == "1000"
        assert proposal["finalized_at_chain"] == "1000"
        assert proposal["creation_tx_hash"] == tx_hash
        assert proposal["finalization_tx_hash"] == tx_hash

        # No local attestation was prepared in this test.
        assert (
            proposal["correlation_error_code"]
            == "ATTESTATION_NOT_FOUND"
        )

        api = conn.execute(
            """
            SELECT *
            FROM apis
            WHERE deployment_id = ?
              AND api_id = ?
            """,
            (deployment_id, api_id),
        ).fetchone()

        assert api is not None
        assert api["latest_approved_version"] == "2"
        assert api["latest_approved_hash"] == candidate_hash

        releases = conn.execute(
            """
            SELECT version, openapi_hash, proposal_id
            FROM authorized_releases
            WHERE deployment_id = ?
              AND api_id = ?
            ORDER BY CAST(version AS INTEGER)
            """,
            (deployment_id, api_id),
        ).fetchall()

        assert len(releases) == 2

        assert releases[0]["version"] == "1"
        assert releases[0]["openapi_hash"] == baseline_hash
        assert releases[0]["proposal_id"] is None

        assert releases[1]["version"] == "2"
        assert releases[1]["openapi_hash"] == candidate_hash
        assert releases[1]["proposal_id"] == "1"
        assert releases[1]["openapi_hash"] == candidate_hash

        # Only publication and finalization tasks are needed.
        tasks = conn.execute(
            """
            SELECT *
            FROM outbox_tasks
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchall()

        assert len(tasks) == 2

        tasks_by_type = {
            task["task_type"]: task
            for task in tasks
        }

        assert set(tasks_by_type) == {
            "PUBLISH_PROPOSAL",
            "SYNC_FINALIZATION",
        }

        for task in tasks:
            assert task["proposal_id"] == "1"
            assert task["api_id"] == api_id
            assert task["status"] == "PENDING"
            assert task["scheduled_at_chain"] is None

            source = conn.execute(
                """
                SELECT event_name
                FROM blockchain_events
                WHERE event_id = ?
                """,
                (task["source_event_id"],),
            ).fetchone()

            expected = (
                "ProposalCreated"
                if task["task_type"] == "PUBLISH_PROPOSAL"
                else "ProposalFinalized"
            )
            assert source is not None
            assert source["event_name"] == expected

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM objections
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchone()[0] == 0

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM notifications
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchone()[0] == 0

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM blockchain_events
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchone()[0] == 3

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    checkpoint = store.get_checkpoint(deployment_id)

    assert checkpoint is not None
    assert checkpoint.last_processed_block == 4
    assert checkpoint.last_processed_block_hash == block_hash

    # Re-polling must not duplicate events or tasks.
    assert listener.poll_once() == 0

    with database.connection() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM outbox_tasks"
        ).fetchone()[0] == 2

        assert conn.execute(
            "SELECT COUNT(*) FROM blockchain_events"
        ).fetchone()[0] == 3
