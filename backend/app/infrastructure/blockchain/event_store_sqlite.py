"""SQLite persistence adapter bridging I-09 event listener to I-06 repositories."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from backend.app.infrastructure.persistence.database import (
    Database,
    PersistenceError,
    normalize_address,
    normalize_bytes32,
    normalize_uint256,
    normalize_uuid,
)
from backend.app.infrastructure.persistence.repositories.events import (
    BlockchainEventRepository,
    EventPersistenceError as RepoEventPersistenceError,
)
from backend.app.infrastructure.persistence.repositories.governance import GovernanceRepository
from backend.app.infrastructure.persistence.repositories.outbox import OutboxRepository

from .event_errors import (
    CheckpointError,
    EventPersistenceError as ListenerEventPersistenceError,
)
from .event_models import EventCheckpoint, OutboxTaskDraft
from backend.app.infrastructure.blockchain.models import RawLogEvent
from contextvars import ContextVar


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
        self._listener_connection: ContextVar = ContextVar(
            "sqlite_listener_connection",
            default=None,
        )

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

    def try_link_proposal_attestation(
        self,
        *,
        deployment_id: str,
        proposal_id: int,
        attestation_digest: str,
        linked_at_iso: str,
    ) -> None:
        conn = self._require_listener_connection()
        repo = GovernanceRepository(conn)

        digest = normalize_bytes32(attestation_digest)
        normalized_id = normalize_uint256(
            proposal_id, positive=True
        )

        attestation = conn.execute(
            """
            SELECT attestation_id
            FROM attestations
            WHERE deployment_id = ?
              AND attestation_digest = ?
            """,
            (normalize_uuid(deployment_id), digest),
        ).fetchone()

        if attestation is None:
            repo.set_correlation_error(
                deployment_id=deployment_id,
                proposal_id=normalized_id,
                error_code="ATTESTATION_NOT_FOUND",
            )
            return

        repo.correlate_attestation(
            deployment_id=deployment_id,
            proposal_id=normalized_id,
            attestation_id=attestation["attestation_id"],
        )

    def upsert_proposal_from_chain(
        self,
        *,
        deployment_id: str,
        proposal_data: dict[str, Any],
        tx_hash: str,
    ) -> None:
        conn = self._require_listener_connection()
        repo = GovernanceRepository(conn)

        proposal_id = normalize_uint256(
            proposal_data["proposal_id"], positive=True
        )

        existing = repo.get(
            "proposals",
            deployment_id,
            proposal_id=proposal_id,
        )

        if existing is not None:
            raise ValueError(
                f"Proposal {proposal_id} already projected"
            )

        has_breaking = bool(proposal_data["has_breaking"])
        if has_breaking:
            if proposal_data["state"] != "Pending":
                raise ValueError(
                    "Breaking proposal must initially be Pending"
                )
        else:
            if proposal_data["state"] != "Approved":
                raise ValueError(
                    "Fast-track proposal must be Approved"
                )

            if any(
                int(proposal_data[field]) != 0
                for field in (
                    "deadline",
                    "eligible_consumer_count",
                    "objection_threshold",
                    "objection_count",
                )
            ):
                raise ValueError(
                    "Fast-track must not have an objection window"
                )

        repo.create_proposal(
            deployment_id=deployment_id,
            proposal_id=proposal_id,
            api_id=proposal_data["api_id"],
            provider_address=proposal_data["provider_address"],
            baseline_version=proposal_data["baseline_version"],
            baseline_hash=proposal_data["baseline_hash"],
            candidate_version=proposal_data["candidate_version"],
            openapi_hash=proposal_data["openapi_hash"],
            report_hash=proposal_data["report_hash"],
            strategy_id=proposal_data["strategy_id"],
            policy_version=proposal_data["policy_version"],
            has_breaking=has_breaking,
            attestation_digest=proposal_data["attestation_digest"],
            notary_signer=proposal_data["notary_signer"],
            correlation_error_code=None,
            state=proposal_data["state"],
            eligible_consumer_count=proposal_data[
                "eligible_consumer_count"
            ],
            objection_threshold=proposal_data[
                "objection_threshold"
            ],
            objection_count=proposal_data[
                "objection_count"
            ],
            created_at_chain=proposal_data["created_at_chain"],
            deadline=proposal_data["deadline"],
            finalized_at_chain=(
                None 
                if has_breaking 
                else proposal_data["created_at_chain"]
            ),
            creation_tx_hash=tx_hash,
            finalization_tx_hash=(
                None 
                if has_breaking 
                else tx_hash
            ),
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
        conn = self._require_listener_connection()
        repo = GovernanceRepository(conn)

        api_id = normalize_bytes32(api_id)
        consumer_address = normalize_address(consumer_address)
        tx_hash = normalize_bytes32(tx_hash)
        registered_at = normalize_uint256(timestamp)

        existing = repo.get(
            "consumer_dependencies",
            deployment_id,
            api_id=api_id,
            consumer_address=consumer_address,
        )

        if existing is not None:
            if (
                existing["registration_tx_hash"] != tx_hash
                or existing["registered_at"] != registered_at
            ):
                raise ValueError(
                    "Conflicting consumer registration"
                )
            return

        api = repo.get(
            "apis",
            deployment_id,
            api_id=api_id,
        )

        if api is None:
            raise ValueError(
                "Consumer registration references unknown API"
            )

        if consumer_address == api["provider_address"]:
            raise ValueError(
                "Provider cannot register as Consumer"
            )

        repo.register_consumer(
            deployment_id=deployment_id,
            api_id=api_id,
            consumer_address=consumer_address,
            registration_tx_hash=tx_hash,
            registered_at=registered_at,
        )

    def remove_consumer_dependency(
        self,
        *,
        deployment_id: str,
        api_id: str,
        consumer_address: str,
    ) -> None:
        conn = self._require_listener_connection()
        repo = GovernanceRepository(conn)

        api_id = normalize_bytes32(api_id)
        consumer_address = normalize_address(consumer_address)

        existing = repo.get(
            "consumer_dependencies",
            deployment_id,
            api_id=api_id,
            consumer_address=consumer_address,
        )

        if existing is None:
            raise ValueError(
                "Consumer removal references unknown dependency"
            )

        repo.remove_consumer(
            deployment_id=deployment_id,
            api_id=api_id,
            consumer_address=consumer_address,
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
        conn = self._require_listener_connection()
        repo = GovernanceRepository(conn)

        proposal_id_str = normalize_uint256(
            proposal_id, positive=True
        )
        consumer = normalize_address(consumer_address)

        proposal = repo.get(
            "proposals",
            deployment_id,
            proposal_id=proposal_id_str,
        )

        if proposal is None:
            raise ValueError("Objection references unknown proposal")

        existing = repo.get(
            "objections",
            deployment_id,
            proposal_id=proposal_id_str,
            consumer_address=consumer,
        )

        data = {
            "proposal_id": proposal_id_str,
            "consumer_address": consumer,
            "transaction_hash": normalize_bytes32(tx_hash),
            "block_number": normalize_uint256(block_number),
            "transaction_index": transaction_index,
            "log_index": log_index,
            "submitted_at_chain": normalize_uint256(
                submitted_at_chain
            ),
        }

        if existing is not None:
            if any(
                existing[key] != value
                for key, value in data.items()
            ):
                raise ValueError("Conflicting objection replay")
            return

        if proposal["state"] != "Pending":
            raise ValueError(
                "New objection requires a Pending proposal"
            )

        repo.record_objection(
            deployment_id=deployment_id,
            **data,
        )

        local_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM objections
            WHERE deployment_id = ?
              AND proposal_id = ?
            """,
            (
                normalize_uuid(deployment_id),
                proposal_id_str,
            ),
        ).fetchone()[0]

        if local_count > int(proposal["eligible_consumer_count"]):
            raise ValueError(
                "Objection count exceeds eligible consumers"
            )

        repo.update_proposal(
            deployment_id=deployment_id,
            proposal_id=proposal_id_str,
            objection_count=str(local_count),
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
        conn = self._require_listener_connection()
        repo = GovernanceRepository(conn)

        proposal_id_str = normalize_uint256(
            proposal_id, positive=True
        )
        eligible_str = normalize_uint256(
            eligible_consumer_count
        )
        threshold_str = normalize_uint256(
            objection_threshold
        )
        deadline_str = normalize_uint256(
            deadline, positive=True
        )

        proposal = repo.get(
            "proposals",
            deployment_id,
            proposal_id=proposal_id_str,
        )

        if proposal is None:
            raise ValueError(
                f"Proposal {proposal_id} not found"
            )

        if proposal["state"] != "Pending":
            raise ValueError(
                "Objection window requires a Pending proposal"
            )

        if proposal["has_breaking"] != 1:
            raise ValueError(
                "Objection window requires breaking changes"
            )

        if (
            eligible_consumer_count == 0
            and objection_threshold != 0
        ) or (
            eligible_consumer_count > 0
            and not 1 <= objection_threshold <= eligible_consumer_count
        ):
            raise ValueError(
                "Invalid objection threshold"
            )

        existing_values = (
            proposal["eligible_consumer_count"],
            proposal["objection_threshold"],
            proposal["deadline"],
        )
        incoming_values = (
            eligible_str,
            threshold_str,
            deadline_str,
        )

        if existing_values != incoming_values:
            raise ValueError(
                "Objection window differs from persisted "
                "on-chain proposal data"
            )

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
        conn = self._require_listener_connection()
        repo = GovernanceRepository(conn)

        existing = repo.get(
            "apis",
            deployment_id,
            api_id=api_id,
        )

        if existing is not None:
            if (
                existing["provider_address"] != provider_address
                or existing["api_name"] != api_name
                or existing["registration_tx_hash"] != tx_hash
            ):
                raise ValueError("Conflicting API registration")
            return

        if (
            latest_approved_version != 1
            or not latest_approved_hash
        ):
            raise ValueError(
                "API registration requires authorized baseline v1"
            )

        repo.register_api(
            deployment_id=deployment_id,
            api_id=api_id,
            provider_address=provider_address,
            api_name=api_name,
            latest_approved_version=str(
                latest_approved_version
            ),
            latest_approved_hash=latest_approved_hash,
            registration_tx_hash=tx_hash,
            registered_at=str(timestamp),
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
        conn = self._require_listener_connection()
        repo = GovernanceRepository(conn)

        existing = repo.get(
            "authorized_releases",
            deployment_id,
            api_id=api_id,
            version=str(version),
        )

        if existing is not None:
            if (
                existing["openapi_hash"] != openapi_hash
                or existing["proposal_id"]
                != (
                    str(proposal_id)
                    if proposal_id is not None
                    else None
                )
                or existing["authorization_tx_hash"] != tx_hash
            ):
                raise ValueError(
                    "Conflicting authorized release"
                )
            return

        repo.authorize_release(
            deployment_id=deployment_id,
            api_id=api_id,
            version=str(version),
            openapi_hash=openapi_hash,
            proposal_id=(
                str(proposal_id)
                if proposal_id is not None
                else None
            ),
            authorization_tx_hash=tx_hash,
        )

    def enqueue_outbox_tasks(
        self,
        *,
        deployment_id: str,
        source_event_keys: list[tuple[str, str, int]],
        tasks: list[OutboxTaskDraft],
        created_at_iso: str,
    ) -> None:
        conn = self._require_listener_connection()
        outbox = OutboxRepository(conn)

        if not source_event_keys:
            raise ValueError("Missing source event")

        if len(source_event_keys) not in (1, len(tasks)):
            raise ValueError(
                "Ambiguous task-to-event correlation"
            )

        for index, task in enumerate(tasks):
            event_key = source_event_keys[
                index if len(source_event_keys) > 1 else 0
            ]
            block_hash, contract_address, log_index = event_key

            event = conn.execute(
                """
                SELECT event_id
                FROM blockchain_events
                WHERE deployment_id = ?
                  AND block_hash = ?
                  AND contract_address = ?
                  AND log_index = ?
                """,
                (
                    normalize_uuid(deployment_id),
                    normalize_bytes32(block_hash),
                    normalize_address(contract_address),
                    log_index,
                ),
            ).fetchone()

            if event is None:
                raise ValueError(
                    "Source blockchain event not persisted"
                )

            outbox.create_task(
                deployment_id=deployment_id,
                api_id=task.api_id,
                proposal_id=task.proposal_id,
                source_event_id=int(event["event_id"]),
                task_type=task.task_type.value,
                scheduled_at_chain=task.scheduled_at_chain,
            )


    def run_listener_batch(
        self,
        *,
        deployment_id: str,
        chain_id: int,
        events: tuple[RawLogEvent, ...],
        processed_at_iso: str,
        checkpoint_block: int,
        checkpoint_block_hash: str,
        operations: Callable[[], None],
        expected_block: int | None = None,
        expected_hash: str | None = None,
    ) -> EventCheckpoint:
        
        deployment_id = normalize_uuid(deployment_id)

        prepared_events = [
            {
                "chain_id": chain_id,
                "contract_address": ev.contract_address,
                "block_number": ev.block_number,
                "block_hash": ev.block_hash,
                "transaction_hash": ev.transaction_hash,
                "transaction_index": ev.transaction_index,
                "log_index": ev.log_index,
                "event_name": ev.event_name,
                "event_payload": dict(ev.args),
            }
            for ev in events
        ]

        try:
            with self._db.transaction(immediate=True) as conn:
                repository = BlockchainEventRepository(conn)

                checkpoint_row = repository.apply_batch(
                    deployment_id=deployment_id,
                    events=prepared_events,
                    last_block=checkpoint_block,
                    last_block_hash=checkpoint_block_hash,
                    expected_block=expected_block,
                    expected_hash=expected_hash,
                )

                token = self._listener_connection.set(conn)
                try:
                    operations()
                finally:
                    self._listener_connection.reset(token)

                checkpoint = EventCheckpoint(
                    deployment_id=checkpoint_row["deployment_id"],
                    last_processed_block=int(
                        checkpoint_row["last_processed_block"]
                    ),
                    last_processed_block_hash=(
                        checkpoint_row["last_processed_block_hash"]
                    ),
                    updated_at=checkpoint_row["updated_at"],
                )

        except RepoEventPersistenceError as exc:
            raise ListenerEventPersistenceError(
                str(exc)
            ) from exc

        return checkpoint

    def _require_listener_connection(self):
        conn = self._listener_connection.get()
        if conn is None:
            raise RuntimeError(
                "Listener operation requires an active SQLite batch"
            )
        return conn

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

    def update_api_latest_release(
        self,
        *,
        deployment_id: str,
        api_id: str,
        version: int,
        openapi_hash: str,
        tx_hash: str,
    ) -> None:
        conn = self._require_listener_connection()
        repo = GovernanceRepository(conn)

        api = repo.get(
            "apis",
            deployment_id,
            api_id=api_id,
        )

        if api is None:
            raise ValueError(
                "Cannot update baseline of unknown API"
            )

        version_str = normalize_uint256(
            version, positive=True
        )
        normalized_hash = normalize_bytes32(openapi_hash)
        normalize_bytes32(tx_hash)

        current_version = int(
            api["latest_approved_version"]
        )

        if version <= current_version:
            raise ValueError(
                "Authorized release version must increase"
            )

        if version != current_version + 1:
            raise ValueError(
                "Non-consecutive authorized release"
            )

        repo.update_api_baseline(
            deployment_id=deployment_id,
            api_id=api_id,
            version=version_str,
            openapi_hash=normalized_hash,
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
        conn = self._require_listener_connection()
        repo = GovernanceRepository(conn)

        proposal_id_str = normalize_uint256(
            proposal_id, positive=True
        )
        count_str = normalize_uint256(objection_count)
        finalized_str = normalize_uint256(
            finalized_at_chain, positive=True
        )
        final_tx = normalize_bytes32(tx_hash)

        if final_state not in ("Approved", "Rejected"):
            raise ValueError(
                f"Invalid final proposal state: {final_state}"
            )

        proposal = repo.get(
            "proposals",
            deployment_id,
            proposal_id=proposal_id_str,
        )

        if proposal is None:
            raise ValueError(
                f"Proposal {proposal_id} not found"
            )
        
        if not bool(proposal["has_breaking"]):
            if (
                final_state != "Approved"
                or proposal["state"] != "Approved"
                or objection_count != 0
                or proposal["objection_count"] != "0"
                or proposal["finalized_at_chain"] != finalized_str
                or proposal["finalization_tx_hash"] != final_tx
                or proposal["creation_tx_hash"] != final_tx
                or proposal["created_at_chain"] != finalized_str
            ):
                raise ValueError(
                    "Fast-track finalization mismatch"
                )

            return

        if proposal["state"] != "Pending":
            raise ValueError(
                "Only Pending proposals can be finalized"
            )

        if finalized_at_chain < int(proposal["deadline"]):
            raise ValueError(
                "Proposal finalized before objection deadline"
            )

        if objection_count > int(
            proposal["eligible_consumer_count"]
        ):
            raise ValueError(
                "Objection count exceeds eligible consumers"
            )

        local_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM objections
            WHERE deployment_id = ?
              AND proposal_id = ?
            """,
            (
                normalize_uuid(deployment_id),
                proposal_id_str,
            ),
        ).fetchone()[0]

        if local_count != objection_count:
            raise ValueError(
                "On-chain objection count differs "
                "from persisted objections"
            )

        eligible = int(
            proposal["eligible_consumer_count"]
        )
        threshold = int(
            proposal["objection_threshold"]
        )

        rejected = (
            eligible > 0
            and objection_count >= threshold
        )

        expected_state = (
            "Rejected" if rejected else "Approved"
        )

        if final_state != expected_state:
            raise ValueError(
                "Finalization state conflicts "
                "with objection quorum"
            )

        repo.update_proposal(
            deployment_id=deployment_id,
            proposal_id=proposal_id_str,
            state=final_state,
            objection_count=count_str,
            finalized_at_chain=finalized_str,
            finalization_tx_hash=final_tx,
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
