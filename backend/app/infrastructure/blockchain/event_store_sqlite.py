"""SQLite persistence adapter bridging I-09 event listener to I-06 repositories."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from app.infrastructure.persistence.database import (
    Database,
    PersistenceError,
    normalize_address,
    normalize_bytes32,
    normalize_uint256,
    normalize_uuid,
)
from app.infrastructure.persistence.repositories.events import (
    BlockchainEventRepository,
    EventPersistenceError as RepoEventPersistenceError,
)
from app.infrastructure.persistence.repositories.governance import GovernanceRepository
from app.infrastructure.persistence.repositories.outbox import OutboxRepository

from .event_errors import (
    CheckpointError,
    EventPersistenceError as ListenerEventPersistenceError,
)
from .event_models import EventCheckpoint, OutboxTaskDraft


@dataclass(frozen=True)
class BatchEventInput:
    """Normalized log payload prepared outside any SQLite write transaction."""

    chain_id: int | str
    contract_address: str
    block_number: int | str
    block_hash: str
    transaction_hash: str
    transaction_index: int
    log_index: int
    event_name: str
    event_payload: dict[str, Any]
    project: Callable[[Any, Any], None] | None = None


class SQLiteEventStore:
    """Concrete EventStoreProtocol backed by I-06 repositories in one transaction."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def get_checkpoint(self, deployment_id: str) -> EventCheckpoint | None:
        normalized_id = normalize_uuid(deployment_id)
        with self._db.connection() as conn:
            row = BlockchainEventRepository(conn).checkpoint(normalized_id)
        if row is None:
            return None
        return EventCheckpoint(
            deployment_id=row["deployment_id"],
            last_processed_block=int(row["last_processed_block"]),
            last_processed_block_hash=row["last_processed_block_hash"],
            updated_at=row["updated_at"],
        )

    def run_in_atomic_batch(
        self,
        *,
        deployment_id: str,
        events: list[BatchEventInput],
        last_block: int | str,
        last_block_hash: str,
        expected_block: int | str | None = None,
        expected_hash: str | None = None,
    ) -> EventCheckpoint:
        normalized_id = normalize_uuid(deployment_id)
        try:
            with self._db.transaction(immediate=True) as conn:
                event_repo = BlockchainEventRepository(conn)
                repo_events: list[dict[str, Any]] = []
                callbacks: dict[tuple[str, str, int], Callable[[Any, Any], None] | None] = {}

                for item in events:
                    addr = normalize_address(item.contract_address)
                    bhash = normalize_bytes32(item.block_hash)
                    key = (addr, bhash, item.log_index)
                    callbacks[key] = item.project
                    repo_events.append(
                        {
                            "chain_id": normalize_uint256(item.chain_id),
                            "contract_address": addr,
                            "block_number": normalize_uint256(item.block_number),
                            "block_hash": bhash,
                            "transaction_hash": normalize_bytes32(item.transaction_hash),
                            "transaction_index": item.transaction_index,
                            "log_index": item.log_index,
                            "event_name": item.event_name,
                            "event_payload": item.event_payload,
                        }
                    )

                def _project(row: Any, connection: Any) -> None:
                    key = (
                        normalize_address(row["contract_address"]),
                        normalize_bytes32(row["block_hash"]),
                        int(row["log_index"]),
                    )
                    callback = callbacks.get(key)
                    if callback is not None:
                        repos = {
                            "events": BlockchainEventRepository(connection),
                            "governance": GovernanceRepository(connection),
                            "outbox": OutboxRepository(connection),
                        }
                        callback(row, repos)

                row = event_repo.apply_batch(
                    deployment_id=normalized_id,
                    events=repo_events,
                    last_block=normalize_uint256(last_block),
                    last_block_hash=normalize_bytes32(last_block_hash),
                    expected_block=(
                        None if expected_block is None else normalize_uint256(expected_block)
                    ),
                    expected_hash=(
                        None if expected_hash is None else normalize_bytes32(expected_hash)
                    ),
                    project=_project,
                )
        except RepoEventPersistenceError as exc:
            msg = str(exc)
            if "checkpoint" in msg.lower():
                raise CheckpointError(msg) from exc
            raise ListenerEventPersistenceError(msg) from exc
        except PersistenceError as exc:
            raise ListenerEventPersistenceError(str(exc)) from exc

        return EventCheckpoint(
            deployment_id=row["deployment_id"],
            last_processed_block=int(row["last_processed_block"]),
            last_processed_block_hash=row["last_processed_block_hash"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def enqueue_outbox_task(
        outbox_repo: OutboxRepository,
        *,
        deployment_id: str,
        draft: OutboxTaskDraft,
        source_event_id: int,
    ) -> tuple[Any, bool]:
        return outbox_repo.create_task(
            deployment_id=deployment_id,
            api_id=draft.api_id,
            proposal_id=draft.proposal_id,
            source_event_id=source_event_id,
            task_type=draft.task_type.value,
            scheduled_at_chain=draft.scheduled_at_chain,
        )
