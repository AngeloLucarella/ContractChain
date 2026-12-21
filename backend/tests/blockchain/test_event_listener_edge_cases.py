from __future__ import annotations

import sqlite3
import pytest

from backend.app.infrastructure.blockchain.event_dispatcher import EventDispatcher
from backend.app.infrastructure.blockchain.event_errors import (
    ChainReorgOrResetError,
    EventDecodingError,
)
from backend.app.infrastructure.blockchain.event_listener import BlockchainEventListener
from backend.app.infrastructure.blockchain.event_models import (
    DispatchContext,
    ListenerConfig,
    OutboxTaskType,
)
from backend.app.infrastructure.blockchain.models import (
    BlockInfo,
    ProposalRecord,
    ProposalState,
)
from backend.tests.blockchain.test_event_listener import (
    API_ID,
    CONSUMER,
    GOV_ADDR,
    PROVIDER,
    REG_ADDR,
    FakeAdapter,
    SqliteEventStore,
    _make_log,
)


def _cfg(*, batch_size: int = 10) -> ListenerConfig:
    return ListenerConfig(
        deployment_id="dep-local",
        chain_id=31337,
        governance_address=GOV_ADDR,
        registry_address=REG_ADDR,
        deployment_block=1,
        batch_size=batch_size,
        reminder_lead_seconds=30,
        objection_window_duration_seconds=120,
    )


def test_deterministic_sorting_across_contracts_and_txs() -> None:
    h1 = "0x" + "11" * 32
    tx_a = "0x" + "a1" * 32
    tx_b = "0x" + "b2" * 32

    e1 = _make_log(
        contract_name="APIGovernance",
        event_name="ProposalCreated",
        block_number=2,
        block_hash=h1,
        tx_hash=tx_b,
        tx_index=1,
        log_index=0,
        args={"proposalId": 1},
    )
    e2 = _make_log(
        contract_name="ConsumerDependencyRegistry",
        event_name="ConsumerRegistered",
        block_number=1,
        block_hash=h1,
        tx_hash=tx_a,
        tx_index=0,
        log_index=2,
        args={"apiId": API_ID, "consumer": CONSUMER},
    )
    e3 = _make_log(
        contract_name="APIGovernance",
        event_name="ApiRegistered",
        block_number=1,
        block_hash=h1,
        tx_hash=tx_a,
        tx_index=0,
        log_index=0,
        args={"apiId": API_ID, "provider": PROVIDER, "apiName": "orders-api"},
    )

    ordered = EventDispatcher.sort_logs([e1, e2, e3])
    assert [(x.block_number, x.transaction_index, x.log_index) for x in ordered] == [
        (1, 0, 0),
        (1, 0, 2),
        (2, 1, 0),
    ]


def test_fast_track_receipt_and_consumer_registry_events() -> None:
    conn = sqlite3.connect(":memory:")
    store = SqliteEventStore(conn)
    h1 = "0x" + "21" * 32
    h2 = "0x" + "22" * 32
    tx1 = "0x" + "c1" * 32
    tx2 = "0x" + "c2" * 32

    ev_reg = _make_log(
        contract_name="ConsumerDependencyRegistry",
        event_name="ConsumerRegistered",
        block_number=1,
        block_hash=h1,
        tx_hash=tx1,
        tx_index=0,
        log_index=0,
        args={"apiId": API_ID, "consumer": CONSUMER},
    )
    ev_rem = _make_log(
        contract_name="ConsumerDependencyRegistry",
        event_name="ConsumerRemoved",
        block_number=1,
        block_hash=h1,
        tx_hash=tx1,
        tx_index=0,
        log_index=1,
        args={"apiId": API_ID, "consumer": CONSUMER},
    )

    proposal_v2 = ProposalRecord(
        exists=True,
        proposal_id=2,
        api_id=API_ID,
        provider=PROVIDER,
        baseline_version=1,
        baseline_hash="0x" + "bb" * 32,
        candidate_version=2,
        open_api_hash="0x" + "cc" * 32,
        report_hash="0x" + "dd" * 32,
        has_breaking=False,
        strategy_id="0x" + "ee" * 32,
        policy_version=1,
        attestation_digest="0x" + "ff" * 32,
        notary_signer=CONSUMER,
        state=ProposalState.APPROVED,
        created_at=1000,
        deadline=0,
        finalized_at=1000,
        eligible_consumer_count=0,
        objection_threshold=0,
        objection_count=0,
    )

    ev_created = _make_log(
        contract_name="APIGovernance",
        event_name="ProposalCreated",
        block_number=2,
        block_hash=h2,
        tx_hash=tx2,
        tx_index=0,
        log_index=0,
        args={"proposalId": 2},
    )
    ev_rel = _make_log(
        contract_name="APIGovernance",
        event_name="ReleaseAuthorized",
        block_number=2,
        block_hash=h2,
        tx_hash=tx2,
        tx_index=0,
        log_index=1,
        args={"apiId": API_ID, "version": 2, "openApiHash": "0x" + "cc" * 32},
    )
    ev_fin = _make_log(
        contract_name="APIGovernance",
        event_name="ProposalFinalized",
        block_number=2,
        block_hash=h2,
        tx_hash=tx2,
        tx_index=0,
        log_index=2,
        args={"proposalId": 2, "apiId": API_ID, "finalState": 1, "objectionCount": 0},
    )

    adapter = FakeAdapter(
        blocks={
            1: BlockInfo(number=1, block_hash=h1, timestamp=950),
            2: BlockInfo(number=2, block_hash=h2, timestamp=1000),
        },
        logs_by_range=[(1, 2, (ev_reg, ev_rem, ev_created, ev_rel, ev_fin))],
        proposals={2: proposal_v2},
    )
    listener = BlockchainEventListener(config=_cfg(), adapter=adapter, store=store)
    assert listener.poll_once() == 5

    # Consumer rimosso non deve più risultare in consumer_dependencies
    assert conn.execute("SELECT COUNT(*) FROM consumer_dependencies").fetchone()[0] == 0

    # Fast-Track: PUBLISH_PROPOSAL + SYNC_FINALIZATION, nessuna notifica
    task_types = {
        r[0]
        for r in conn.execute(
            "SELECT task_type FROM outbox_tasks WHERE proposal_id = 2"
        ).fetchall()
    }
    assert task_types == {
        OutboxTaskType.PUBLISH_PROPOSAL.value,
        OutboxTaskType.SYNC_FINALIZATION.value,
    }


def test_multi_batch_and_empty_range_advances_checkpoint() -> None:
    conn = sqlite3.connect(":memory:")
    store = SqliteEventStore(conn)
    h1 = "0x" + "31" * 32
    h2 = "0x" + "32" * 32
    h3 = "0x" + "33" * 32
    ev = _make_log(
        contract_name="APIGovernance",
        event_name="ApiRegistered",
        block_number=1,
        block_hash=h1,
        tx_hash="0x" + "d1" * 32,
        tx_index=0,
        log_index=0,
        args={"apiId": API_ID, "provider": PROVIDER, "apiName": "orders-api"},
    )
    release_ev = _make_log(
        contract_name="APIGovernance",
        event_name="ReleaseAuthorized",
        block_number=1,
        block_hash=h1,
        tx_hash="0x" + "d1" * 32,
        tx_index=0,
        log_index=1,
        args={
            "apiId": API_ID,
            "version": 1,
            "openApiHash": "0x" + "aa" * 32,
        },
    )
    adapter = FakeAdapter(
        blocks={
            1: BlockInfo(number=1, block_hash=h1, timestamp=1000),
            2: BlockInfo(number=2, block_hash=h2, timestamp=1010),
            3: BlockInfo(number=3, block_hash=h3, timestamp=1020),
        },
        logs_by_range=[(1, 1, (ev, release_ev))],
    )
    listener = BlockchainEventListener(config=_cfg(batch_size=1), adapter=adapter, store=store)
    assert listener.poll_once() == 2

    cp = store.get_checkpoint("dep-local")
    assert cp is not None
    assert cp.last_processed_block == 3
    assert cp.last_processed_block_hash == h3


def test_checkpoint_ahead_of_head_raises() -> None:
    conn = sqlite3.connect(":memory:")
    store = SqliteEventStore(conn)
    conn.execute(
        """
        INSERT INTO event_checkpoints (
            deployment_id, last_processed_block, last_processed_block_hash, updated_at
        ) VALUES ('dep-local', 10, ?, '2026-12-19T00:00:00Z')
        """,
        ("0x" + "44" * 32,),
    )
    conn.commit()
    adapter = FakeAdapter(
        blocks={2: BlockInfo(number=2, block_hash="0x" + "02" * 32, timestamp=1000)},
        logs_by_range=[],
    )
    listener = BlockchainEventListener(config=_cfg(), adapter=adapter, store=store)

    with pytest.raises(ChainReorgOrResetError):
        listener.poll_once()


def test_mid_batch_error_rolls_back_events_and_outbox() -> None:
    conn = sqlite3.connect(":memory:")
    store = SqliteEventStore(conn)
    h1 = "0x" + "51" * 32
    tx1 = "0x" + "e1" * 32
    good_ev = _make_log(
        contract_name="APIGovernance",
        event_name="ApiRegistered",
        block_number=1,
        block_hash=h1,
        tx_hash=tx1,
        tx_index=0,
        log_index=0,
        args={"apiId": API_ID, "provider": PROVIDER, "apiName": "orders-api"},
    )
    release_ev = _make_log(
        contract_name="APIGovernance",
        event_name="ReleaseAuthorized",
        block_number=1,
        block_hash=h1,
        tx_hash=tx1,
        tx_index=0,
        log_index=1,
        args={
            "apiId": API_ID,
            "version": 1,
            "openApiHash": "0x" + "aa" * 32,
        },
    )
    bad_ev = _make_log(
        contract_name="APIGovernance",
        event_name="NotARealEvent",
        block_number=1,
        block_hash=h1,
        tx_hash=tx1,
        tx_index=0,
        log_index=2,
        args={},
    )
    adapter = FakeAdapter(
        blocks={1: BlockInfo(number=1, block_hash=h1, timestamp=1000)},
        logs_by_range=[(1, 1, (good_ev, release_ev, bad_ev))],
    )
    listener = BlockchainEventListener(config=_cfg(), adapter=adapter, store=store)

    with pytest.raises(EventDecodingError):
        listener.poll_once()

    assert store.get_checkpoint("dep-local") is None
    assert conn.execute("SELECT COUNT(*) FROM blockchain_events").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM apis").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM outbox_tasks").fetchone()[0] == 0


def test_known_policy_and_notary_events_are_accepted() -> None:
    dispatcher = EventDispatcher()
    h1 = "0x" + "61" * 32
    events = [
        _make_log(
            contract_name="APIGovernance",
            event_name=name,
            block_number=1,
            block_hash=h1,
            tx_hash="0x" + "f1" * 32,
            tx_index=0,
            log_index=i,
            args={},
        )
        for i, name in enumerate(
            [
                "CompatibilityPolicyUpdated",
                "NotaryKeyRegistered",
                "NotaryKeyActivated",
                "NotaryKeyRetired",
                "NotaryRotated",
                "NotaryRevoked",
            ]
        )
    ]
    ctx = DispatchContext(deployment_id="dep-local", chain_id=31337, processed_at_iso="2026-12-19T00:00:00Z")
    dispatcher.dispatch_batch(events, ctx)
