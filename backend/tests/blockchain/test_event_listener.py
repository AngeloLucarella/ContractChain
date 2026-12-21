from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any

import pytest

from backend.app.infrastructure.blockchain.event_dispatcher import EventDispatcher
from backend.app.infrastructure.blockchain.event_errors import (
    ChainReorgOrResetError,
    EventDecodingError,
)
from backend.app.infrastructure.blockchain.event_handlers import GovernanceEventHandlers
from backend.app.infrastructure.blockchain.event_listener import BlockchainEventListener
from backend.app.infrastructure.blockchain.event_models import (
    DispatchContext,
    EventCheckpoint,
    ListenerConfig,
    ListenerStatus,
    OutboxTaskDraft,
    OutboxTaskType,
)
from backend.app.infrastructure.blockchain.models import (
    BlockInfo,
    ProposalRecord,
    ProposalState,
    RawLogEvent,
)

GOV_ADDR = "0xe7f1725e7734ce288f8367e1bb143e90bb3f0512"
REG_ADDR = "0x5fbdb2315678afecb367f032d93f642f64180aa3"
API_ID = "0x" + "11" * 32
PROVIDER = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"
CONSUMER = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8"


def _make_log(
    *,
    contract_name: str,
    event_name: str,
    block_number: int,
    block_hash: str,
    tx_hash: str,
    tx_index: int,
    log_index: int,
    args: dict[str, Any],
) -> RawLogEvent:
    addr = GOV_ADDR if contract_name == "APIGovernance" else REG_ADDR
    return RawLogEvent(
        chain_id=31337,
        contract_address=addr,
        contract_name=contract_name,
        event_name=event_name,
        block_number=block_number,
        block_hash=block_hash,
        transaction_hash=tx_hash,
        transaction_index=tx_index,
        log_index=log_index,
        args=args,
    )


@dataclass
class FakeAdapter:
    blocks: dict[int, BlockInfo]
    logs_by_range: list[tuple[int, int, tuple[RawLogEvent, ...]]]
    proposals: dict[int, ProposalRecord] = field(default_factory=dict)
    verify_calls: int = 0

    def verify_context(self) -> None:
        self.verify_calls += 1

    def get_chain_id(self) -> int:
        return 31337

    def get_latest_block(self) -> BlockInfo:
        max_num = max(self.blocks.keys())
        return self.blocks[max_num]

    def get_block_by_number(self, block_number: int) -> BlockInfo:
        return self.blocks[block_number]

    def get_proposal(self, proposal_id: int) -> ProposalRecord:
        return self.proposals[proposal_id]

    def get_logs(self, from_block: int, to_block: int) -> tuple[RawLogEvent, ...]:
        out: list[RawLogEvent] = []
        for f, t, evs in self.logs_by_range:
            if not (t < from_block or f > to_block):
                for ev in evs:
                    if from_block <= ev.block_number <= to_block:
                        out.append(ev)
        return tuple(out)


class SqliteEventStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS event_checkpoints (
                deployment_id TEXT PRIMARY KEY,
                last_processed_block INTEGER NOT NULL,
                last_processed_block_hash TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS blockchain_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                deployment_id TEXT NOT NULL,
                contract_address TEXT NOT NULL,
                block_number INTEGER NOT NULL,
                block_hash TEXT NOT NULL,
                transaction_hash TEXT NOT NULL,
                transaction_index INTEGER NOT NULL,
                log_index INTEGER NOT NULL,
                event_name TEXT NOT NULL,
                event_payload TEXT NOT NULL,
                processed_at TEXT NOT NULL,
                UNIQUE (deployment_id, contract_address, block_hash, log_index)
            );
            CREATE TABLE IF NOT EXISTS apis (
                deployment_id TEXT NOT NULL,
                api_id TEXT NOT NULL,
                provider_address TEXT NOT NULL,
                api_name TEXT NOT NULL,
                latest_approved_version INTEGER NOT NULL,
                latest_approved_hash TEXT NOT NULL,
                tx_hash TEXT NOT NULL,
                timestamp INTEGER NOT NULL,
                PRIMARY KEY (deployment_id, api_id)
            );
            CREATE TABLE IF NOT EXISTS authorized_releases (
                deployment_id TEXT NOT NULL,
                api_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                openapi_hash TEXT NOT NULL,
                proposal_id INTEGER,
                tx_hash TEXT NOT NULL,
                PRIMARY KEY (deployment_id, api_id, version)
            );
            CREATE TABLE IF NOT EXISTS consumer_dependencies (
                deployment_id TEXT NOT NULL,
                api_id TEXT NOT NULL,
                consumer_address TEXT NOT NULL,
                tx_hash TEXT NOT NULL,
                timestamp INTEGER NOT NULL,
                PRIMARY KEY (deployment_id, api_id, consumer_address)
            );
            CREATE TABLE IF NOT EXISTS proposals (
                deployment_id TEXT NOT NULL,
                proposal_id INTEGER NOT NULL,
                api_id TEXT NOT NULL,
                state TEXT NOT NULL,
                eligible_consumer_count INTEGER NOT NULL,
                objection_threshold INTEGER NOT NULL,
                deadline INTEGER NOT NULL,
                objection_count INTEGER NOT NULL,
                finalized_at_chain INTEGER,
                tx_hash TEXT NOT NULL,
                PRIMARY KEY (deployment_id, proposal_id)
            );
            CREATE TABLE IF NOT EXISTS proposal_attestations (
                deployment_id TEXT NOT NULL,
                proposal_id INTEGER NOT NULL,
                attestation_digest TEXT NOT NULL,
                linked_at TEXT NOT NULL,
                PRIMARY KEY (deployment_id, proposal_id)
            );
            CREATE TABLE IF NOT EXISTS objections (
                deployment_id TEXT NOT NULL,
                proposal_id INTEGER NOT NULL,
                consumer_address TEXT NOT NULL,
                tx_hash TEXT NOT NULL,
                submitted_at_chain INTEGER NOT NULL,
                PRIMARY KEY (deployment_id, proposal_id, consumer_address)
            );
            CREATE TABLE IF NOT EXISTS outbox_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deployment_id TEXT NOT NULL,
                api_id TEXT NOT NULL,
                proposal_id INTEGER,
                task_type TEXT NOT NULL,
                scheduled_at_chain INTEGER,
                created_at TEXT NOT NULL,
                UNIQUE (deployment_id, api_id, proposal_id, task_type)
            );
            """
        )

    def get_checkpoint(self, deployment_id: str) -> EventCheckpoint | None:
        row = self.conn.execute(
            """
            SELECT deployment_id, last_processed_block, last_processed_block_hash, updated_at
            FROM event_checkpoints WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchone()
        if row is None:
            return None
        return EventCheckpoint(*row)

    def run_in_atomic_batch(
        self,
        *,
        deployment_id: str,
        chain_id: int,
        events: tuple[RawLogEvent, ...],
        processed_at_iso: str,
        checkpoint_block: int,
        checkpoint_block_hash: str,
        operations: Any,
    ) -> None:
        del chain_id
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            for ev in events:
                self.conn.execute(
                    """
                    INSERT OR IGNORE INTO blockchain_events (
                        deployment_id, contract_address, block_number, block_hash,
                        transaction_hash, transaction_index, log_index,
                        event_name, event_payload, processed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        deployment_id,
                        ev.contract_address.lower(),
                        ev.block_number,
                        ev.block_hash.lower(),
                        ev.transaction_hash.lower(),
                        ev.transaction_index,
                        ev.log_index,
                        ev.event_name,
                        json.dumps(ev.args, sort_keys=True),
                        processed_at_iso,
                    ),
                )
            operations()
            self.conn.execute(
                """
                INSERT INTO event_checkpoints (
                    deployment_id, last_processed_block, last_processed_block_hash, updated_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(deployment_id) DO UPDATE SET
                    last_processed_block = excluded.last_processed_block,
                    last_processed_block_hash = excluded.last_processed_block_hash,
                    updated_at = excluded.updated_at
                """,
                (deployment_id, checkpoint_block, checkpoint_block_hash.lower(), processed_at_iso),
            )
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def upsert_api(
        self,
        *,
        deployment_id: str,
        api_id: str,
        provider_address: str,
        api_name: str,
        latest_approved_version: int,
        latest_approved_hash: str,
        tx_hash: str,
        timestamp: int,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO apis (
                deployment_id, api_id, provider_address, api_name,
                latest_approved_version, latest_approved_hash, tx_hash, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(deployment_id, api_id) DO UPDATE SET
                latest_approved_version = excluded.latest_approved_version,
                latest_approved_hash = excluded.latest_approved_hash
            """,
            (
                deployment_id,
                api_id,
                provider_address,
                api_name,
                latest_approved_version,
                latest_approved_hash,
                tx_hash,
                timestamp,
            ),
        )

    def upsert_authorized_release(
        self,
        *,
        deployment_id: str,
        api_id: str,
        version: int,
        openapi_hash: str,
        proposal_id: int | None,
        tx_hash: str,
    ) -> None:
        self.conn.execute(
            """
            INSERT OR IGNORE INTO authorized_releases (
                deployment_id, api_id, version, openapi_hash, proposal_id, tx_hash
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (deployment_id, api_id, version, openapi_hash, proposal_id, tx_hash),
        )

    def upsert_consumer_dependency(
        self,
        *,
        deployment_id: str,
        api_id: str,
        consumer_address: str,
        tx_hash: str,
        timestamp: int,
    ) -> None:
        self.conn.execute(
            """
            INSERT OR IGNORE INTO consumer_dependencies (
                deployment_id, api_id, consumer_address, tx_hash, timestamp
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (deployment_id, api_id, consumer_address, tx_hash, timestamp),
        )

    def remove_consumer_dependency(
        self,
        *,
        deployment_id: str,
        api_id: str,
        consumer_address: str,
    ) -> None:
        self.conn.execute(
            """
            DELETE FROM consumer_dependencies
            WHERE deployment_id = ? AND api_id = ? AND consumer_address = ?
            """,
            (deployment_id, api_id, consumer_address),
        )

    def upsert_proposal_from_chain(
        self,
        *,
        deployment_id: str,
        proposal_data: dict[str, Any],
        tx_hash: str,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO proposals (
                deployment_id, proposal_id, api_id, state,
                eligible_consumer_count, objection_threshold, deadline,
                objection_count, finalized_at_chain, tx_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(deployment_id, proposal_id) DO NOTHING
            """,
            (
                deployment_id,
                proposal_data["proposal_id"],
                proposal_data["api_id"],
                proposal_data["state"],
                proposal_data["eligible_consumer_count"],
                proposal_data["objection_threshold"],
                proposal_data["deadline"],
                proposal_data["objection_count"],
                proposal_data["finalized_at_chain"],
                tx_hash,
            ),
        )

    def try_link_proposal_attestation(
        self,
        *,
        deployment_id: str,
        proposal_id: int,
        attestation_digest: str,
        linked_at_iso: str,
    ) -> None:
        self.conn.execute(
            """
            INSERT OR IGNORE INTO proposal_attestations (
                deployment_id, proposal_id, attestation_digest, linked_at
            ) VALUES (?, ?, ?, ?)
            """,
            (deployment_id, proposal_id, attestation_digest, linked_at_iso),
        )

    def update_proposal_window(
        self,
        *,
        deployment_id: str,
        proposal_id: int,
        eligible_consumer_count: int,
        objection_threshold: int,
        deadline: int,
    ) -> None:
        self.conn.execute(
            """
            UPDATE proposals
            SET eligible_consumer_count = ?, objection_threshold = ?, deadline = ?
            WHERE deployment_id = ? AND proposal_id = ?
            """,
            (eligible_consumer_count, objection_threshold, deadline, deployment_id, proposal_id),
        )

    def upsert_objection(
        self,
        *,
        deployment_id: str,
        proposal_id: int,
        consumer_address: str,
        tx_hash: str,
        block_number: int,
        transaction_index: int,
        log_index: int,
        submitted_at_chain: int,
    ) -> None:
        del block_number, transaction_index, log_index
        self.conn.execute(
            """
            INSERT OR IGNORE INTO objections (
                deployment_id, proposal_id, consumer_address, tx_hash, submitted_at_chain
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (deployment_id, proposal_id, consumer_address, tx_hash, submitted_at_chain),
        )

    def finalize_proposal(
        self,
        *,
        deployment_id: str,
        proposal_id: int,
        final_state: str,
        objection_count: int,
        finalized_at_chain: int,
        tx_hash: str,
    ) -> None:
        del tx_hash
        self.conn.execute(
            """
            UPDATE proposals
            SET state = ?, objection_count = ?, finalized_at_chain = ?
            WHERE deployment_id = ? AND proposal_id = ?
            """,
            (final_state, objection_count, finalized_at_chain, deployment_id, proposal_id),
        )

    def enqueue_outbox_tasks(
        self,
        *,
        deployment_id: str,
        source_event_keys: list[tuple[str, str, int]],
        tasks: list[OutboxTaskDraft],
        created_at_iso: str,
    ) -> None:
        del source_event_keys
        for t in tasks:
            self.conn.execute(
                """
                INSERT OR IGNORE INTO outbox_tasks (
                    deployment_id, api_id, proposal_id, task_type, scheduled_at_chain, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    deployment_id,
                    t.api_id,
                    t.proposal_id if t.proposal_id is not None else 0,
                    t.task_type.value,
                    t.scheduled_at_chain,
                    created_at_iso,
                ),
            )


def _config() -> ListenerConfig:
    return ListenerConfig(
        deployment_id="dep-local",
        chain_id=31337,
        governance_address=GOV_ADDR,
        registry_address=REG_ADDR,
        deployment_block=1,
        batch_size=10,
        reminder_lead_seconds=30,
        objection_window_duration_seconds=120,
    )


def test_bootstrap_and_idempotent_replay() -> None:
    conn = sqlite3.connect(":memory:")
    store = SqliteEventStore(conn)
    h1 = "0x" + "aa" * 32
    tx1 = "0x" + "01" * 32
    ev_api = _make_log(
        contract_name="APIGovernance",
        event_name="ApiRegistered",
        block_number=1,
        block_hash=h1,
        tx_hash=tx1,
        tx_index=0,
        log_index=0,
        args={"apiId": API_ID, "provider": PROVIDER, "apiName": "orders-api"},
    )
    ev_rel = _make_log(
        contract_name="APIGovernance",
        event_name="ReleaseAuthorized",
        block_number=1,
        block_hash=h1,
        tx_hash=tx1,
        tx_index=0,
        log_index=1,
        args={"apiId": API_ID, "version": 1, "openApiHash": "0x" + "bb" * 32},
    )
    adapter = FakeAdapter(
        blocks={1: BlockInfo(number=1, block_hash=h1, timestamp=1000)},
        logs_by_range=[(1, 1, (ev_rel, ev_api))],
    )
    listener = BlockchainEventListener(config=_config(), adapter=adapter, store=store)

    assert listener.poll_once() == 2
    cp = store.get_checkpoint("dep-local")
    assert cp is not None
    assert cp.last_processed_block == 1
    assert cp.last_processed_block_hash == h1

    tasks = conn.execute("SELECT task_type FROM outbox_tasks").fetchall()
    assert [r[0] for r in tasks] == [OutboxTaskType.PUBLISH_BASELINE.value]

    # Replay sullo stesso intervallo non duplica task né proiezioni
    conn.execute("UPDATE event_checkpoints SET last_processed_block = 0, last_processed_block_hash = ?", ("0x" + "00" * 32,))
    conn.commit()
    adapter.blocks[0] = BlockInfo(number=0, block_hash="0x" + "00" * 32, timestamp=900)
    assert listener.poll_once() == 2
    tasks_after = conn.execute("SELECT task_type FROM outbox_tasks").fetchall()
    assert len(tasks_after) == 1


def test_proposal_window_reminder_and_objection() -> None:
    conn = sqlite3.connect(":memory:")
    store = SqliteEventStore(conn)
    h1 = "0x" + "10" * 32
    h2 = "0x" + "20" * 32
    tx1 = "0x" + "a1" * 32
    tx2 = "0x" + "a2" * 32

    proposal = ProposalRecord(
        exists=True,
        proposal_id=7,
        api_id=API_ID,
        provider=PROVIDER,
        baseline_version=1,
        baseline_hash="0x" + "bb" * 32,
        candidate_version=2,
        open_api_hash="0x" + "cc" * 32,
        report_hash="0x" + "dd" * 32,
        has_breaking=True,
        strategy_id="0x" + "ee" * 32,
        policy_version=1,
        attestation_digest="0x" + "ff" * 32,
        notary_signer=CONSUMER,
        state=ProposalState.PENDING,
        created_at=1000,
        deadline=1120,
        finalized_at=0,
        eligible_consumer_count=1,
        objection_threshold=1,
        objection_count=0,
    )
    ev_created = _make_log(
        contract_name="APIGovernance",
        event_name="ProposalCreated",
        block_number=1,
        block_hash=h1,
        tx_hash=tx1,
        tx_index=0,
        log_index=0,
        args={"proposalId": 7},
    )
    ev_opened = _make_log(
        contract_name="APIGovernance",
        event_name="ObjectionWindowOpened",
        block_number=1,
        block_hash=h1,
        tx_hash=tx1,
        tx_index=0,
        log_index=1,
        args={
            "proposalId": 7,
            "apiId": API_ID,
            "eligibleConsumerCount": 1,
            "objectionThreshold": 1,
            "deadline": 1120,
        },
    )
    ev_obj = _make_log(
        contract_name="APIGovernance",
        event_name="ObjectionSubmitted",
        block_number=2,
        block_hash=h2,
        tx_hash=tx2,
        tx_index=0,
        log_index=0,
        args={"proposalId": 7, "consumer": CONSUMER, "objectionCount": 1},
    )
    adapter = FakeAdapter(
        blocks={
            1: BlockInfo(number=1, block_hash=h1, timestamp=1000),
            2: BlockInfo(number=2, block_hash=h2, timestamp=1050),
        },
        logs_by_range=[(1, 2, (ev_created, ev_opened, ev_obj))],
        proposals={7: proposal},
    )
    listener = BlockchainEventListener(config=_config(), adapter=adapter, store=store)
    assert listener.poll_once() == 3

    reminder = conn.execute(
        "SELECT scheduled_at_chain FROM outbox_tasks WHERE task_type = ?",
        (OutboxTaskType.REMINDER_NOTIFICATION.value,),
    ).fetchone()
    assert reminder is not None
    assert reminder[0] == 1090

    obj_row = conn.execute(
        "SELECT consumer_address FROM objections WHERE proposal_id = 7"
    ).fetchone()
    assert obj_row == (CONSUMER,)


def test_checkpoint_hash_mismatch_suspends_listener() -> None:
    conn = sqlite3.connect(":memory:")
    store = SqliteEventStore(conn)
    h1 = "0x" + "11" * 32
    h_reorg = "0x" + "99" * 32
    conn.execute(
        """
        INSERT INTO event_checkpoints (
            deployment_id, last_processed_block, last_processed_block_hash, updated_at
        ) VALUES ('dep-local', 1, ?, '2026-12-19T00:00:00Z')
        """,
        (h1,),
    )
    adapter = FakeAdapter(
        blocks={
            1: BlockInfo(number=1, block_hash=h_reorg, timestamp=1000),
            2: BlockInfo(number=2, block_hash="0x" + "22" * 32, timestamp=1010),
        },
        logs_by_range=[],
    )
    listener = BlockchainEventListener(config=_config(), adapter=adapter, store=store)

    with pytest.raises(ChainReorgOrResetError):
        listener.poll_once()

    listener.status = ListenerStatus.SUSPENDED
    assert listener.poll_once() == 0


def test_atomic_rollback_on_handler_failure() -> None:
    conn = sqlite3.connect(":memory:")
    store = SqliteEventStore(conn)
    h1 = "0x" + "11" * 32
    bad_ev = _make_log(
        contract_name="APIGovernance",
        event_name="UnknownEvent",
        block_number=1,
        block_hash=h1,
        tx_hash="0x" + "aa" * 32,
        tx_index=0,
        log_index=0,
        args={},
    )
    adapter = FakeAdapter(
        blocks={1: BlockInfo(number=1, block_hash=h1, timestamp=1000)},
        logs_by_range=[(1, 1, (bad_ev,))],
    )
    listener = BlockchainEventListener(config=_config(), adapter=adapter, store=store)

    with pytest.raises(EventDecodingError):
        listener.poll_once()

    assert store.get_checkpoint("dep-local") is None
    assert conn.execute("SELECT COUNT(*) FROM blockchain_events").fetchone()[0] == 0



