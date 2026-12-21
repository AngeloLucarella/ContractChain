"""Integration tests for SQLiteEventStore against real I-06 schema and repositories."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest

from backend.app.infrastructure.blockchain.event_errors import (
    CheckpointError,
    EventPersistenceError,
)
from backend.app.infrastructure.blockchain.event_store_sqlite import (
    BatchEventInput,
    SQLiteEventStore,
)
from backend.app.infrastructure.persistence.database import (
    Database,
    normalize_address,
    utc_now,
)
from backend.app.infrastructure.persistence.repositories.governance import GovernanceRepository
from backend.app.infrastructure.persistence.repositories.outbox import OutboxRepository

CHAIN_ID = "31337"
GOV_ADDR = "0x" + "11" * 20
REG_ADDR = "0x" + "22" * 20
API_ID = "0x" + "aa" * 32
TX_HASH_1 = "0x" + "b1" * 32
BLOCK_HASH_0 = "0x" + "00" * 32
BLOCK_HASH_1 = "0x" + "01" * 32
BLOCK_HASH_2 = "0x" + "02" * 32


def _seed_deployment(db: Database) -> str:
    deployment_id = str(uuid4())
    now = utc_now()
    with db.transaction(immediate=True) as conn:
        conn.execute(
            """
            INSERT INTO deployment_contexts (
                deployment_id, chain_id, governance_address, registry_address,
                governance_deployment_block, registry_deployment_block,
                governance_deployment_tx_hash, registry_deployment_tx_hash,
                governance_deployment_block_hash, registry_deployment_block_hash,
                created_at, status
            ) VALUES (?, ?, ?, ?, '0', '0', ?, ?, ?, ?, ?, 'ACTIVE')
            """,
            (
                deployment_id,
                CHAIN_ID,
                GOV_ADDR,
                REG_ADDR,
                "0x" + "d1" * 32,
                "0x" + "d2" * 32,
                BLOCK_HASH_0,
                BLOCK_HASH_0,
                now,
            ),
        )
    return deployment_id


def _event(
    *,
    log_index: int = 0,
    event_name: str = "ApiRegistered",
    payload: dict | None = None,
    project=None,
) -> BatchEventInput:
    return BatchEventInput(
        chain_id=CHAIN_ID,
        contract_address=REG_ADDR,
        block_number=1,
        block_hash=BLOCK_HASH_1,
        transaction_hash=TX_HASH_1,
        transaction_index=0,
        log_index=log_index,
        event_name=event_name,
        event_payload=payload if payload is not None else {"api_id": API_ID},
        project=project,
    )


def _register_api_from_schema(gov: GovernanceRepository, deployment_id: str, provider: str, now: str) -> None:
    cols = [
        r[1]
        for r in gov.connection.execute("PRAGMA table_info(apis)").fetchall()
        if r[1] != "deployment_id"
    ]
    defaults = {
        "api_id": API_ID,
        "provider_address": provider,
        "api_name": "orders-api",
        "latest_approved_version": 1,
        "latest_approved_hash": "0x" + "00" * 32,
        "registration_tx_hash": TX_HASH_1,
        "registered_at": 1,
        "updated_at": now,
        "created_at": now,
    }
    data = {col: defaults[col] for col in cols if col in defaults}
    gov.register_api(deployment_id=deployment_id, **data)


def test_real_schema_initializes_all_tables(tmp_path: Path) -> None:
    db = Database(tmp_path / "contractchain.sqlite")
    db.initialize()
    with db.connection() as conn:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
    assert "blockchain_events" in tables
    assert "event_checkpoints" in tables
    assert "outbox_tasks" in tables
    assert len(tables) >= 21


def test_replay_idempotent_and_conflicting_replay_rejected(tmp_path: Path) -> None:
    db = Database(tmp_path / "contractchain.sqlite")
    db.initialize()
    deployment_id = _seed_deployment(db)
    store = SQLiteEventStore(db)

    projected_calls: list[int] = []

    def _project(row: sqlite3.Row, repos: dict) -> None:
        projected_calls.append(int(row["event_id"]))
        conn = repos["outbox"].connection
        provider = normalize_address("0x" + "33" * 20)
        now = utc_now()
        conn.execute(
            "INSERT OR IGNORE INTO organizations (wallet_address, display_name, created_at) "
            "VALUES (?, ?, ?)",
            (provider, "Provider Org", now),
        )
        gov: GovernanceRepository = repos["governance"]
        _register_api_from_schema(gov, deployment_id, provider, now)
        outbox: OutboxRepository = repos["outbox"]
        outbox.create_task(
            deployment_id=deployment_id,
            api_id=API_ID,
            source_event_id=int(row["event_id"]),
            task_type="PUBLISH_BASELINE",
        )

    ev = _event(project=_project)
    cp = store.run_in_atomic_batch(
        deployment_id=deployment_id,
        events=[ev],
        last_block=1,
        last_block_hash=BLOCK_HASH_1,
    )
    assert cp.last_processed_block == 1
    assert len(projected_calls) == 1

    ev_replay = BatchEventInput(
        chain_id=ev.chain_id,
        contract_address=ev.contract_address,
        block_number=ev.block_number,
        block_hash=ev.block_hash,
        transaction_hash=ev.transaction_hash,
        transaction_index=ev.transaction_index,
        log_index=ev.log_index,
        event_name=ev.event_name,
        event_payload=ev.event_payload,
        project=lambda row, repos: projected_calls.append(-1),
    )
    cp2 = store.run_in_atomic_batch(
        deployment_id=deployment_id,
        events=[ev_replay],
        last_block=2,
        last_block_hash=BLOCK_HASH_2,
        expected_block=1,
        expected_hash=BLOCK_HASH_1,
    )
    assert cp2.last_processed_block == 2
    assert projected_calls == [1]

    ev_conflict = _event(payload={"api_id": API_ID, "tampered": True})
    with pytest.raises(EventPersistenceError):
        store.run_in_atomic_batch(
            deployment_id=deployment_id,
            events=[ev_conflict],
            last_block=3,
            last_block_hash="0x" + "03" * 32,
            expected_block=2,
            expected_hash=BLOCK_HASH_2,
        )


def test_atomic_rollback_on_projection_failure(tmp_path: Path) -> None:
    db = Database(tmp_path / "contractchain.sqlite")
    db.initialize()
    deployment_id = _seed_deployment(db)
    store = SQLiteEventStore(db)

    def _failing_project(row: sqlite3.Row, repos: dict) -> None:
        gov: GovernanceRepository = repos["governance"]
        gov.update_api_baseline(
            deployment_id=deployment_id,
            api_id=API_ID,
            version=1,
            openapi_hash="0x" + "ff" * 32,
        )

    with pytest.raises(EventPersistenceError):
        store.run_in_atomic_batch(
            deployment_id=deployment_id,
            events=[_event(project=_failing_project)],
            last_block=1,
            last_block_hash=BLOCK_HASH_1,
        )

    assert store.get_checkpoint(deployment_id) is None
    with db.connection() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM blockchain_events WHERE deployment_id=?",
            (deployment_id,),
        ).fetchone()[0]
    assert count == 0


def test_stale_expected_checkpoint_rejected(tmp_path: Path) -> None:
    db = Database(tmp_path / "contractchain.sqlite")
    db.initialize()
    deployment_id = _seed_deployment(db)
    store = SQLiteEventStore(db)

    store.run_in_atomic_batch(
        deployment_id=deployment_id,
        events=[_event()],
        last_block=1,
        last_block_hash=BLOCK_HASH_1,
    )

    with pytest.raises(CheckpointError):
        store.run_in_atomic_batch(
            deployment_id=deployment_id,
            events=[_event(log_index=1)],
            last_block=2,
            last_block_hash=BLOCK_HASH_2,
            expected_block=0,
            expected_hash=BLOCK_HASH_0,
        )
