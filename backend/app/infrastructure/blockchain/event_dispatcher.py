from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from backend.app.infrastructure.blockchain.event_errors import EventDecodingError
from backend.app.infrastructure.blockchain.event_models import DispatchContext, TxEventGroup
from backend.app.infrastructure.blockchain.models import RawLogEvent

EventHandler = Callable[[RawLogEvent, TxEventGroup, DispatchContext], None]

KNOWN_GOVERNANCE_EVENTS = frozenset(
    {
        "ApiRegistered",
        "ProposalCreated",
        "ObjectionWindowOpened",
        "ObjectionSubmitted",
        "ProposalFinalized",
        "ReleaseAuthorized",
        "CompatibilityPolicyUpdated",
        "NotaryKeyRegistered",
        "NotaryKeyActivated",
        "NotaryKeyRetired",
        "NotaryRotated",
        "NotaryRevoked",
        "RoleGranted",
        "RoleRevoked",
    }
)

KNOWN_REGISTRY_EVENTS = frozenset(
    {
        "GovernanceBound",
        "ConsumerRegistered",
        "ConsumerRemoved",
        "RoleGranted",
        "RoleRevoked",
    }
)


@dataclass(frozen=True)
class EventKey:
    contract_name: str
    event_name: str


class EventDispatcher:
    """Ordina i log in modo deterministico e instrada verso gli handler registrati."""

    def __init__(self) -> None:
        self._handlers: dict[EventKey, EventHandler] = {}

    def register(self, contract_name: str, event_name: str, handler: EventHandler) -> None:
        self._handlers[EventKey(contract_name=contract_name, event_name=event_name)] = handler

    @staticmethod
    def sort_logs(logs: Iterable[RawLogEvent]) -> tuple[RawLogEvent, ...]:
        return tuple(
            sorted(
                logs,
                key=lambda e: (
                    e.block_number,
                    e.transaction_index,
                    e.log_index,
                    e.contract_name,
                ),
            )
        )

    def dispatch_batch(
        self,
        logs: Iterable[RawLogEvent],
        context: DispatchContext,
    ) -> None:
        ordered = self.sort_logs(logs)
        if not ordered:
            return

        seen_keys: set[tuple[str, str, int]] = set()
        for ev in ordered:
            key = (ev.block_hash.lower(), ev.contract_address.lower(), ev.log_index)
            if key in seen_keys:
                raise EventDecodingError(f"Log duplicato nel batch: {key}")
            seen_keys.add(key)

        by_tx: dict[str, list[RawLogEvent]] = defaultdict(list)
        for ev in ordered:
            by_tx[ev.transaction_hash.lower()].append(ev)

        tx_groups: dict[str, TxEventGroup] = {
            tx_hash: TxEventGroup(
                transaction_hash=tx_hash,
                block_number=group[0].block_number,
                block_hash=group[0].block_hash,
                events=tuple(group),
            )
            for tx_hash, group in by_tx.items()
        }

        for ev in ordered:
            self._validate_known_event(ev)
            key = EventKey(contract_name=ev.contract_name, event_name=ev.event_name)
            handler = self._handlers.get(key)
            if handler is None:
                continue
            handler(ev, tx_groups[ev.transaction_hash.lower()], context)

    @staticmethod
    def _validate_known_event(ev: RawLogEvent) -> None:
        if ev.contract_name == "APIGovernance":
            if ev.event_name not in KNOWN_GOVERNANCE_EVENTS:
                raise EventDecodingError(
                    f"Evento APIGovernance non riconosciuto: {ev.event_name}"
                )
        elif ev.contract_name == "ConsumerDependencyRegistry":
            if ev.event_name not in KNOWN_REGISTRY_EVENTS:
                raise EventDecodingError(
                    f"Evento ConsumerDependencyRegistry non riconosciuto: {ev.event_name}"
                )
        else:
            raise EventDecodingError(f"Contratto non supportato: {ev.contract_name}")
