from __future__ import annotations
import logging

import threading
import time
from datetime import datetime, timezone

from backend.app.infrastructure.blockchain.adapter import BlockchainAccessInterface
from backend.app.infrastructure.blockchain.errors import BlockchainAdapterError
from backend.app.infrastructure.blockchain.event_dispatcher import EventDispatcher
from backend.app.infrastructure.blockchain.event_errors import (
    ChainReorgOrResetError,
    EventListenerError,
    EventPersistenceError,
)
from backend.app.infrastructure.blockchain.event_handlers import (
    EventStoreProtocol,
    GovernanceEventHandlers,
)
from backend.app.infrastructure.blockchain.event_models import (
    DispatchContext,
    EventCheckpoint,
    ListenerConfig,
    ListenerStatus,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class BlockchainEventListener:
    """Listener read-only con polling, verifica checkpoint/hash e commit atomico."""

    def __init__(
        self,
        *,
        config: ListenerConfig,
        adapter: BlockchainAccessInterface,
        store: EventStoreProtocol,
        dispatcher: EventDispatcher | None = None,
        handlers: GovernanceEventHandlers | None = None,
    ) -> None:
        config.validate()
        self.config = config
        self.adapter = adapter
        self.store = store
        self.handlers = handlers or GovernanceEventHandlers(
            store=store,
            adapter=adapter,
            reminder_lead_seconds=config.reminder_lead_seconds,
        )
        self.dispatcher = dispatcher or self._build_default_dispatcher(self.handlers)
        self.status = ListenerStatus.IDLE
        self.last_error: str | None = None
        self._stop_event = threading.Event()

    @staticmethod
    def _build_default_dispatcher(handlers: GovernanceEventHandlers) -> EventDispatcher:
        dispatcher = EventDispatcher()
        dispatcher.register("APIGovernance", "ApiRegistered", handlers.handle_api_registered)
        dispatcher.register("APIGovernance", "ReleaseAuthorized", handlers.handle_release_authorized)
        dispatcher.register("APIGovernance", "ProposalCreated", handlers.handle_proposal_created)
        dispatcher.register(
            "APIGovernance", "ObjectionWindowOpened", handlers.handle_objection_window_opened
        )
        dispatcher.register(
            "APIGovernance", "ObjectionSubmitted", handlers.handle_objection_submitted
        )
        dispatcher.register(
            "APIGovernance", "ProposalFinalized", handlers.handle_proposal_finalized
        )
        dispatcher.register(
            "ConsumerDependencyRegistry",
            "ConsumerRegistered",
            handlers.handle_consumer_registered,
        )
        dispatcher.register(
            "ConsumerDependencyRegistry",
            "ConsumerRemoved",
            handlers.handle_consumer_removed,
        )
        return dispatcher

    def verify_checkpoint_against_chain(self, checkpoint: EventCheckpoint | None, head_number: int) -> int:
        if checkpoint is None:
            return max(0, self.config.deployment_block)

        if checkpoint.last_processed_block > head_number:
            raise ChainReorgOrResetError(
                f"Checkpoint ({checkpoint.last_processed_block}) oltre la testa chain ({head_number})."
            )

        chain_block = self.adapter.get_block_by_number(checkpoint.last_processed_block)
        if chain_block.block_hash.lower() != checkpoint.last_processed_block_hash.lower():
            raise ChainReorgOrResetError(
                f"Hash discordante al blocco {checkpoint.last_processed_block}: "
                f"atteso {checkpoint.last_processed_block_hash}, trovato {chain_block.block_hash}."
            )

        return checkpoint.last_processed_block + 1

    def poll_once(self) -> int:
        """Esegue un ciclo di polling e restituisce il numero di log elaborati."""
        if self.status == ListenerStatus.SUSPENDED:
            return 0

        self.adapter.verify_context()
        latest = self.adapter.get_latest_block()
        checkpoint = self.store.get_checkpoint(self.config.deployment_id)
        next_block = self.verify_checkpoint_against_chain(checkpoint, latest.number)

        if next_block > latest.number:
            return 0

        processed_total = 0
        current_from = next_block
        while current_from <= latest.number and not self._stop_event.is_set():
            current_to = min(current_from + self.config.batch_size - 1, latest.number)
            logs = self.adapter.get_logs(current_from, current_to)
            if current_from > current_to:
                raise EventListenerError(f"Intervallo blocchi non valido: [{current_from}, {current_to}].")
            allowed_contracts = {
                self.config.governance_address.lower(),
                self.config.registry_address.lower(),
            }
            for ev in logs:
                if ev.chain_id != self.config.chain_id:
                    raise EventListenerError(
                        f"Chain ID discordante nel log: atteso {self.config.chain_id}, trovato {ev.chain_id}."
                    )
                if ev.contract_address.lower() not in allowed_contracts:
                    raise EventListenerError(f"Contratto non autorizzato nel log: {ev.contract_address}.")
                if not ev.block_hash or not ev.transaction_hash:
                    raise EventListenerError("Log privo di block_hash o transaction_hash.")

            ordered_logs = self.dispatcher.sort_logs(logs)
            # F02: pre-fetch RPC fuori dalla transazione SQLite
            block_numbers = {current_to} | {ev.block_number for ev in ordered_logs}
            block_timestamps: dict[int, int] = {}
            for bn in sorted(block_numbers):
                info = self.adapter.get_block_by_number(bn)
                block_timestamps[bn] = info.timestamp
                if bn == current_to:
                    block_info = info

            proposals_by_id: dict[int, object] = {}
            for ev in ordered_logs:
                if ev.event_name == "ProposalCreated" and "proposalId" in ev.args:
                    pid = int(ev.args["proposalId"])
                    if pid not in proposals_by_id:
                        proposals_by_id[pid] = self.adapter.get_proposal(pid)

            context = DispatchContext(
                deployment_id=self.config.deployment_id,
                chain_id=self.config.chain_id,
                processed_at_iso=_utc_now_iso(),
                block_timestamps=block_timestamps,
                proposals_by_id=proposals_by_id,
            )

            try:
                def _ops() -> None:
                    self.dispatcher.dispatch_batch(
                        ordered_logs,
                        context,
                    )

                listener_batch = getattr(
                    self.store,
                    "run_listener_batch",
                    None,
                )

                if callable(listener_batch):
                    listener_batch(
                        deployment_id=self.config.deployment_id,
                        chain_id=self.config.chain_id,
                        events=ordered_logs,
                        processed_at_iso=context.processed_at_iso,
                        checkpoint_block=current_to,
                        checkpoint_block_hash=(
                            block_info.block_hash.lower()
                        ),
                        operations=_ops,
                        expected_block=(
                            checkpoint.last_processed_block
                            if checkpoint is not None
                            else None
                        ),
                        expected_hash=(
                            checkpoint.last_processed_block_hash
                            if checkpoint is not None
                            else None
                        ),
                    )

                else:
                    
                    self.store.run_in_atomic_batch(
                        deployment_id=self.config.deployment_id,
                        chain_id=self.config.chain_id,
                        events=ordered_logs,
                        processed_at_iso=context.processed_at_iso,
                        checkpoint_block=current_to,
                        checkpoint_block_hash=(
                            block_info.block_hash.lower()
                        ),
                        operations=_ops,
                    )

            except EventListenerError:
                raise
            except Exception as exc:
                raise EventPersistenceError(
                    "Errore atomico SQLite per intervallo "
                    f"[{current_from}, {current_to}]: {exc}"
                ) from exc

            processed_total += len(ordered_logs)
            current_from = current_to + 1

        return processed_total

    def run_forever(self) -> None:
        self.status = ListenerStatus.RUNNING
        self._stop_event.clear()
        try:
            while not self._stop_event.is_set():
                try:
                    self.poll_once()
                    self.last_error = None
                except ChainReorgOrResetError as exc:
                    self.status = ListenerStatus.SUSPENDED
                    self.last_error = str(exc)
                    logger.warning("Listener sospeso per reorg/reset: %s", exc)
                    break
                except (BlockchainAdapterError, EventListenerError) as exc:
                    self.last_error = str(exc)
                    logger.error("Errore recuperabile nel ciclo del listener: %s", exc)
                except Exception as exc:
                    self.last_error = str(exc)
                    self.status = ListenerStatus.STOPPED
                    logger.exception("Errore inatteso nel listener; arresto sicuro.")
                    break

                if self._stop_event.wait(self.config.poll_interval_seconds):
                    break
        finally:
            if self.status != ListenerStatus.SUSPENDED:
                self.status = ListenerStatus.STOPPED

    def stop(self) -> None:
        self._stop_event.set()
        if self.status == ListenerStatus.RUNNING:
            self.status = ListenerStatus.STOPPED


logger = logging.getLogger(__name__)
