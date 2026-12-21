from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from backend.app.infrastructure.blockchain.adapter import BlockchainAccessInterface
from backend.app.infrastructure.blockchain.event_errors import EventDispatchError
from backend.app.infrastructure.blockchain.event_models import (
    DispatchContext,
    EventCheckpoint,
    OutboxTaskDraft,
    OutboxTaskType,
    TxEventGroup,
)
from backend.app.infrastructure.blockchain.models import RawLogEvent


class EventStoreProtocol(Protocol):
    """Contratto di persistenza atomica per I-09 (compatibile con SQLite I-06)."""

    def get_checkpoint(self, deployment_id: str) -> EventCheckpoint | None: ...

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
    ) -> None: ...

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
    ) -> None: ...

    def upsert_authorized_release(
        self,
        *,
        deployment_id: str,
        api_id: str,
        version: int,
        openapi_hash: str,
        proposal_id: int | None,
        tx_hash: str,
    ) -> None: ...

    def upsert_consumer_dependency(
        self,
        *,
        deployment_id: str,
        api_id: str,
        consumer_address: str,
        tx_hash: str,
        timestamp: int,
    ) -> None: ...

    def remove_consumer_dependency(
        self,
        *,
        deployment_id: str,
        api_id: str,
        consumer_address: str,
    ) -> None: ...

    def upsert_proposal_from_chain(
        self,
        *,
        deployment_id: str,
        proposal_data: dict[str, Any],
        tx_hash: str,
    ) -> None: ...

    def try_link_proposal_attestation(
        self,
        *,
        deployment_id: str,
        proposal_id: int,
        attestation_digest: str,
        linked_at_iso: str,
    ) -> None: ...

    def update_proposal_window(
        self,
        *,
        deployment_id: str,
        proposal_id: int,
        eligible_consumer_count: int,
        objection_threshold: int,
        deadline: int,
    ) -> None: ...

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
    ) -> None: ...

    def finalize_proposal(
        self,
        *,
        deployment_id: str,
        proposal_id: int,
        final_state: str,
        objection_count: int,
        finalized_at_chain: int,
        tx_hash: str,
    ) -> None: ...

    def enqueue_outbox_tasks(
        self,
        *,
        deployment_id: str,
        source_event_keys: list[tuple[str, str, int]],
        tasks: list[OutboxTaskDraft],
        created_at_iso: str,
    ) -> None: ...


@dataclass
class GovernanceEventHandlers:
    """Handler applicativi idempotenti (senza effetti esterni GitHub/SMTP)."""

    store: EventStoreProtocol
    adapter: BlockchainAccessInterface
    reminder_lead_seconds: int = 30

    def handle_api_registered(
        self, event: RawLogEvent, tx_group: TxEventGroup, context: DispatchContext
    ) -> None:
        api_id = str(event.args["apiId"]).lower()
        provider = str(event.args["provider"]).lower()
        api_name = str(event.args["apiName"])

        if event.block_number in context.block_timestamps:
            timestamp = context.block_timestamps[event.block_number]
        else:
            timestamp = self.adapter.get_block_by_number(event.block_number).timestamp
        release_event = self._find_tx_event(tx_group, "ReleaseAuthorized")
        
        if (
            release_event is None
            or int(release_event.args["version"]) != 1
            or str(release_event.args["apiId"]).lower() != api_id
        ):
            raise EventDispatchError(
                "ApiRegistered requires matching ReleaseAuthorized(v1)"
            )
        
        baseline_hash = (
            str(release_event.args["openApiHash"]).lower()
            if release_event is not None
            else ""
        )
        version = int(release_event.args["version"]) if release_event is not None else 0

        self.store.upsert_api(
            deployment_id=context.deployment_id,
            api_id=api_id,
            provider_address=provider,
            api_name=api_name,
            latest_approved_version=version,
            latest_approved_hash=baseline_hash,
            tx_hash=event.transaction_hash.lower(),
            timestamp=timestamp,
        )

        if release_event is not None:
            version = int(release_event.args["version"])
            self.store.upsert_authorized_release(
                deployment_id=context.deployment_id,
                api_id=api_id,
                version=version,
                openapi_hash=baseline_hash,
                proposal_id=None,
                tx_hash=release_event.transaction_hash.lower(),
            )
            if version == 1:
                draft = OutboxTaskDraft(
                    task_type=OutboxTaskType.PUBLISH_BASELINE,
                    api_id=api_id,
                    proposal_id=None,
                    scheduled_at_chain=None,
                )
                context.outbox_tasks.append(draft)
                self.store.enqueue_outbox_tasks(
                    deployment_id=context.deployment_id,
                    source_event_keys=[
                        (
                            release_event.block_hash.lower(),
                            release_event.contract_address.lower(),
                            release_event.log_index,
                        )
                    ],
                    tasks=[draft],
                    created_at_iso=context.processed_at_iso,
                )

    def handle_release_authorized(
        self, event: RawLogEvent, tx_group: TxEventGroup, context: DispatchContext
    ) -> None:
        api_id = str(event.args["apiId"]).lower()
        version = int(event.args["version"])
        openapi_hash = str(event.args["openApiHash"]).lower()

        proposal_event = self._find_tx_event(tx_group, "ProposalFinalized") or self._find_tx_event(
            tx_group, "ProposalCreated"
        )
        proposal_id = int(proposal_event.args["proposalId"]) if proposal_event is not None else None

        if version == 1 and proposal_id is None:
            api_reg = self._find_tx_event(tx_group, "ApiRegistered")
            if api_reg is not None:
                return

        self.store.upsert_authorized_release(
            deployment_id=context.deployment_id,
            api_id=api_id,
            version=version,
            openapi_hash=openapi_hash,
            proposal_id=proposal_id,
            tx_hash=event.transaction_hash.lower(),
        )
        updater = getattr(self.store, "update_api_latest_release", None)
        if callable(updater):
            updater(
                deployment_id=context.deployment_id,
                api_id=api_id,
                version=version,
                openapi_hash=openapi_hash,
                tx_hash=event.transaction_hash.lower(),
            )

    def handle_consumer_registered(
        self, event: RawLogEvent, tx_group: TxEventGroup, context: DispatchContext
    ) -> None:
        del tx_group
        timestamp = (
            context.block_timestamps[event.block_number]
            if event.block_number in context.block_timestamps
            else self.adapter.get_block_by_number(event.block_number).timestamp
        )
        self.store.upsert_consumer_dependency(
            deployment_id=context.deployment_id,
            api_id=str(event.args["apiId"]).lower(),
            consumer_address=str(event.args["consumer"]).lower(),
            tx_hash=event.transaction_hash.lower(),
            timestamp=timestamp,
        )

    def handle_consumer_removed(
        self, event: RawLogEvent, tx_group: TxEventGroup, context: DispatchContext
    ) -> None:
        del tx_group
        self.store.remove_consumer_dependency(
            deployment_id=context.deployment_id,
            api_id=str(event.args["apiId"]).lower(),
            consumer_address=str(event.args["consumer"]).lower(),
        )

    def handle_proposal_created(
        self, event: RawLogEvent, tx_group: TxEventGroup, context: DispatchContext
    ) -> None:
        proposal_id = int(event.args["proposalId"])
        proposal = (
            context.proposals_by_id.get(proposal_id)
            if proposal_id in context.proposals_by_id
            else self.adapter.get_proposal(proposal_id)
        )
        if not proposal.exists:
            raise EventDispatchError(f"Proposta {proposal_id} non trovata on-chain.")

        # F03: ricostruzione storica: ProposalCreated non deve mai attribuire stato/tx di finalizzazione.
                # A non-breaking proposal is approved atomically
        # in the same transaction in which it is created.
        if not proposal.has_breaking:
            release_event = self._find_tx_event(
                tx_group, "ReleaseAuthorized"
            )
            finalized_event = self._find_tx_event(
                tx_group, "ProposalFinalized"
            )

            if release_event is None or finalized_event is None:
                raise EventDispatchError(
                    "Fast-track transaction missing release "
                    "authorization or finalization"
                )

            if (
                int(release_event.args["version"])
                != proposal.candidate_version
                or str(release_event.args["apiId"]).lower()
                != proposal.api_id.lower()
                or str(release_event.args["openApiHash"]).lower()
                != proposal.open_api_hash.lower()
                or int(finalized_event.args["proposalId"])
                != proposal_id
                or int(finalized_event.args["finalState"]) != 1
                or int(finalized_event.args["objectionCount"]) != 0
            ):
                raise EventDispatchError(
                    "Fast-track events are inconsistent"
                )

            historical_state = "Approved"
        else:
            historical_state = "Pending"
        
        proposal_data = {
            "proposal_id": proposal.proposal_id,
            "api_id": proposal.api_id.lower(),
            "provider_address": proposal.provider.lower(),
            "baseline_version": proposal.baseline_version,
            "baseline_hash": proposal.baseline_hash.lower(),
            "candidate_version": proposal.candidate_version,
            "openapi_hash": proposal.open_api_hash.lower(),
            "report_hash": proposal.report_hash.lower(),
            "has_breaking": 1 if proposal.has_breaking else 0,
            "strategy_id": proposal.strategy_id.lower(),
            "policy_version": proposal.policy_version,
            "attestation_digest": proposal.attestation_digest.lower(),
            "notary_signer": proposal.notary_signer.lower(),
            "state": historical_state,
            "eligible_consumer_count": proposal.eligible_consumer_count,
            "objection_threshold": proposal.objection_threshold,
            "objection_count": proposal.objection_count,
            "created_at_chain": proposal.created_at,
            "deadline": proposal.deadline,
            "finalized_at_chain": None,
            "finalization_tx_hash": None,
        }

        self.store.upsert_proposal_from_chain(
            deployment_id=context.deployment_id,
            proposal_data=proposal_data,
            tx_hash=event.transaction_hash.lower(),
        )
        self.store.try_link_proposal_attestation(
            deployment_id=context.deployment_id,
            proposal_id=proposal_id,
            attestation_digest=proposal.attestation_digest.lower(),
            linked_at_iso=context.processed_at_iso,
        )

        draft = OutboxTaskDraft(
            task_type=OutboxTaskType.PUBLISH_PROPOSAL,
            api_id=proposal.api_id.lower(),
            proposal_id=proposal_id,
            scheduled_at_chain=None,
        )
        context.outbox_tasks.append(draft)
        self.store.enqueue_outbox_tasks(
            deployment_id=context.deployment_id,
            source_event_keys=[
                (
                    event.block_hash.lower(),
                    event.contract_address.lower(),
                    event.log_index,
                )
            ],
            tasks=[draft],
            created_at_iso=context.processed_at_iso,
        )

    def handle_objection_window_opened(
        self, event: RawLogEvent, tx_group: TxEventGroup, context: DispatchContext
    ) -> None:
        del tx_group
        proposal_id = int(event.args["proposalId"])
        api_id = str(event.args["apiId"]).lower()
        eligible_count = int(event.args["eligibleConsumerCount"])
        threshold = int(event.args["objectionThreshold"])
        deadline = int(event.args["deadline"])

        self.store.update_proposal_window(
            deployment_id=context.deployment_id,
            proposal_id=proposal_id,
            eligible_consumer_count=eligible_count,
            objection_threshold=threshold,
            deadline=deadline,
        )

        scheduled_reminder = max(0, deadline - self.reminder_lead_seconds)
        drafts = [
            OutboxTaskDraft(
                task_type=OutboxTaskType.OPENING_NOTIFICATION,
                api_id=api_id,
                proposal_id=proposal_id,
                scheduled_at_chain=None,
            ),
            OutboxTaskDraft(
                task_type=OutboxTaskType.REMINDER_NOTIFICATION,
                api_id=api_id,
                proposal_id=proposal_id,
                scheduled_at_chain=scheduled_reminder,
            ),
        ]
        context.outbox_tasks.extend(drafts)
        self.store.enqueue_outbox_tasks(
            deployment_id=context.deployment_id,
            source_event_keys=[
                (
                    event.block_hash.lower(),
                    event.contract_address.lower(),
                    event.log_index,
                )
            ],
            tasks=drafts,
            created_at_iso=context.processed_at_iso,
        )

    def handle_objection_submitted(
        self, event: RawLogEvent, tx_group: TxEventGroup, context: DispatchContext
    ) -> None:
        del tx_group
        submitted_at = (
            context.block_timestamps[event.block_number]
            if event.block_number in context.block_timestamps
            else self.adapter.get_block_by_number(event.block_number).timestamp
        )
        self.store.upsert_objection(
            deployment_id=context.deployment_id,
            proposal_id=int(event.args["proposalId"]),
            consumer_address=str(event.args["consumer"]).lower(),
            tx_hash=event.transaction_hash.lower(),
            block_number=event.block_number,
            transaction_index=event.transaction_index,
            log_index=event.log_index,
            submitted_at_chain=submitted_at,
        )

    def handle_proposal_finalized(
        self, event: RawLogEvent, tx_group: TxEventGroup, context: DispatchContext
    ) -> None:
        del tx_group
        proposal_id = int(event.args["proposalId"])
        api_id = str(event.args["apiId"]).lower()
        raw_state = int(event.args["finalState"])
        if raw_state not in (1, 2):
            raise EventDispatchError(
                f"Invalid on-chain final state: {raw_state}"
            )
        final_state = (
            "Approved" if raw_state == 1 else "Rejected"
            )
        objection_count = int(event.args["objectionCount"])

        finalized_at = (
            context.block_timestamps[event.block_number]
            if event.block_number in context.block_timestamps
            else self.adapter.get_block_by_number(event.block_number).timestamp
        )
        self.store.finalize_proposal(
            deployment_id=context.deployment_id,
            proposal_id=proposal_id,
            final_state=final_state,
            objection_count=objection_count,
            finalized_at_chain=finalized_at,
            tx_hash=event.transaction_hash.lower(),
        )

        draft = OutboxTaskDraft(
            task_type=OutboxTaskType.SYNC_FINALIZATION,
            api_id=api_id,
            proposal_id=proposal_id,
            scheduled_at_chain=None,
        )
        context.outbox_tasks.append(draft)
        self.store.enqueue_outbox_tasks(
            deployment_id=context.deployment_id,
            source_event_keys=[
                (
                    event.block_hash.lower(),
                    event.contract_address.lower(),
                    event.log_index,
                )
            ],
            tasks=[draft],
            created_at_iso=context.processed_at_iso,
        )

    @staticmethod
    def _find_tx_event(tx_group: TxEventGroup, event_name: str) -> RawLogEvent | None:
        for ev in tx_group.events:
            if ev.event_name == event_name:
                return ev
        return None
