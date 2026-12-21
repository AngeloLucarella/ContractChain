from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from backend.app.infrastructure.blockchain.models import RawLogEvent


class ListenerStatus(StrEnum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    SUSPENDED = "SUSPENDED"
    STOPPED = "STOPPED"


class OutboxTaskType(StrEnum):
    PUBLISH_BASELINE = "PUBLISH_BASELINE"
    PUBLISH_PROPOSAL = "PUBLISH_PROPOSAL"
    OPENING_NOTIFICATION = "OPENING_NOTIFICATION"
    REMINDER_NOTIFICATION = "REMINDER_NOTIFICATION"
    SYNC_FINALIZATION = "SYNC_FINALIZATION"


@dataclass(frozen=True)
class EventCheckpoint:
    deployment_id: str
    last_processed_block: int
    last_processed_block_hash: str
    updated_at: str | None = None


@dataclass(frozen=True)
class ListenerConfig:
    deployment_id: str
    chain_id: int
    governance_address: str
    registry_address: str
    deployment_block: int
    poll_interval_seconds: float = 2.0
    batch_size: int = 500
    reminder_lead_seconds: int = 30
    objection_window_duration_seconds: int = 120

    def validate(self) -> None:
        if not self.deployment_id.strip():
            raise ValueError("deployment_id non può essere vuoto.")
        if self.batch_size <= 0:
            raise ValueError("batch_size deve essere > 0.")
        if self.poll_interval_seconds <= 0:
            raise ValueError("poll_interval_seconds deve essere > 0.")
        if self.reminder_lead_seconds <= 0:
            raise ValueError("reminder_lead_seconds deve essere > 0.")
        if self.objection_window_duration_seconds <= 0:
            raise ValueError("objection_window_duration_seconds deve essere > 0.")
        if self.reminder_lead_seconds >= self.objection_window_duration_seconds:
            raise ValueError(
                "reminder_lead_seconds deve essere strettamente minore di objection_window_duration_seconds."
            )


@dataclass(frozen=True)
class OutboxTaskDraft:
    task_type: OutboxTaskType
    api_id: str
    proposal_id: int | None
    scheduled_at_chain: int | None = None


@dataclass(frozen=True)
class TxEventGroup:
    """Raggruppa i log della stessa transazione per correlare eventi nello stesso receipt."""

    transaction_hash: str
    block_number: int
    block_hash: str
    events: tuple[RawLogEvent, ...]


@dataclass
class DispatchContext:
    """Stato accumulato durante l'elaborazione atomica di un batch."""

    deployment_id: str
    chain_id: int
    processed_at_iso: str
    outbox_tasks: list[OutboxTaskDraft] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    block_timestamps: dict[int, int] = field(default_factory=dict)
    proposals_by_id: dict[int, Any] = field(default_factory=dict)
