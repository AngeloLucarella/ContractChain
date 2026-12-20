from __future__ import annotations
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from uuid import UUID
from backend.app.infrastructure.blockchain.adapter import BlockchainAccessInterface
from backend.app.infrastructure.blockchain.models import ProposalState
from backend.app.infrastructure.persistence.database import (
    Database,
    DeploymentRepository,
    normalize_address,
    normalize_uint256,
    normalize_uuid,
)
from backend.app.infrastructure.persistence.repositories.identity import (
    IdentityRepository,
)
from backend.app.infrastructure.persistence.repositories.outbox import (
    OutboxRepository,
)


class NotificationError(RuntimeError):
    pass


class NotificationNotDue(NotificationError):
    pass


class NotificationContextChanged(NotificationError):
    pass


@dataclass(frozen=True)
class NotificationConfig:
    sender: str
    frontend_base_url: str = "http://localhost:5173"
    reminder_lead_seconds: int = 30

    def __post_init__(self) -> None:
        validate_email_address(self.sender)

        if not re.fullmatch(r"https?://[^/\s?#]+(?::\d+)?", self.frontend_base_url):
            raise ValueError("FRONTEND_BASE_URL non valido.")

        if type(self.reminder_lead_seconds) is not int:
            raise ValueError("Reminder lead non valido.")

        if self.reminder_lead_seconds <= 0:
            raise ValueError("Reminder lead deve essere positivo.")


def validate_email_address(value: str) -> str:
    if type(value) is not str:
        raise ValueError("Indirizzo email non valido.")

    if any(ord(char) < 33 or ord(char) == 127 for char in value):
        raise ValueError("Indirizzo email non valido.")

    name, address = parseaddr(value)

    if (
        name
        or address != value
        or value.count("@") != 1
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value)
    ):
        raise ValueError("Indirizzo email non valido.")

    return value


def _safe_label(value: str, *, maximum: int = 80) -> str:
    if type(value) is not str:
        raise ValueError("Etichetta non valida.")

    if (
        not value
        or len(value) > maximum
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ValueError("Etichetta non valida.")

    return value


def _deadline_utc(timestamp: int) -> str:
    return datetime.fromtimestamp(
        timestamp, tz=timezone.utc
    ).strftime("%Y-%m-%d %H:%M:%S UTC")


class NotificationService:
    def __init__(
        self,
        *,
        database: Database,
        blockchain: BlockchainAccessInterface,
        config: NotificationConfig,
    ) -> None:
        self.database = database
        self.blockchain = blockchain
        self.config = config

    def _active_deployment(self, deployment_id: str) -> None:
        with self.database.connection() as connection:
            context = DeploymentRepository(connection).require_active()

        if context["deployment_id"] != deployment_id:
            raise NotificationContextChanged(
                "Il deployment richiesto non è quello attivo."
            )

        if int(context["chain_id"]) != self.blockchain.get_chain_id():
            raise NotificationContextChanged(
                "Chain ID diverso dal deployment attivo."
            )

    def materialize(
        self,
        *,
        deployment_id: str,
        proposal_id: int,
        notification_type: str,
        publication_ready: bool = False,
        scheduled_at_chain: int | None = None,
    ) -> int:
        
        deployment_id = normalize_uuid(deployment_id)
        proposal_id = int(
            normalize_uint256(proposal_id, positive=True)
        )

        if notification_type not in (
            "OPENING_NOTIFICATION",
            "REMINDER_NOTIFICATION",
        ):
            raise ValueError("Tipo di notifica non supportato.")

        self.blockchain.verify_context()
        self._active_deployment(deployment_id)

        latest = self.blockchain.get_latest_block()
        proposal = self.blockchain.get_proposal(proposal_id)

        if not proposal.exists or proposal.state != ProposalState.PENDING:
            raise NotificationNotDue(
                "La proposta non è più Pending."
            )

        if not 0 <= latest.timestamp < proposal.deadline:
            raise NotificationNotDue(
                "La finestra di opposizione è scaduta."
            )

        if notification_type == "REMINDER_NOTIFICATION":
            threshold = (
                scheduled_at_chain
                if scheduled_at_chain is not None
                else proposal.deadline - self.config.reminder_lead_seconds
            )

        if latest.timestamp < threshold:
            raise NotificationNotDue("La soglia blockchain del reminder non è raggiunta.")

        snapshot = self.blockchain.get_proposal_consumers(proposal_id)

        recipients = tuple(sorted({
            normalize_address(consumer)
            for consumer in snapshot
            if (
                notification_type == "OPENING_NOTIFICATION"
                or not self.blockchain.has_objected(
                    proposal_id, consumer
                )
            )
        }))

        with self.database.connection() as connection:
            identities = IdentityRepository(connection)
            contacts = {
                consumer: identities.get_active_contact(consumer)
                for consumer in recipients
            }

        self._active_deployment(deployment_id)

        created = 0

        with self.database.transaction() as connection:
            outbox = OutboxRepository(connection)

            for consumer in recipients:
                contact = contacts[consumer]
                email = (
                    contact["email"] if contact is not None else None
                )

                if email is None:
                    status = "WAITING_CONTACT"
                elif (
                    notification_type == "OPENING_NOTIFICATION"
                    and not publication_ready
                ):
                    status = "WAITING_PUBLICATION"
                else:
                    status = "PENDING"

                _, inserted = outbox.create_notification(
                    deployment_id=deployment_id,
                    proposal_id=proposal_id,
                    consumer_address=consumer,
                    notification_type=notification_type,
                    recipient_email=email,
                    status=status,
                )

                created += int(inserted)

        return created

    def build_message(
        self,
        *,
        notification_id: str,
        deployment_id: str,
        proposal_id: int,
        recipient_email: str,
        api_name: str,
        baseline_version: int,
        candidate_version: int,
        deadline: int,
        chain_timestamp: int,
        notification_type: str,
        pull_request_url: str | None = None,
        scheduled_at_chain: int | None = None,
    ) -> EmailMessage:
        
        notification_id = normalize_uuid(notification_id)
        deployment_id = normalize_uuid(deployment_id)
        recipient_email = validate_email_address(recipient_email)
        api_name = _safe_label(api_name, maximum=64)

        proposal_id = int(
            normalize_uint256(proposal_id, positive=True)
        )
        baseline_version = int(
            normalize_uint256(baseline_version, positive=True)
        )
        candidate_version = int(
            normalize_uint256(candidate_version, positive=True)
        )

        if candidate_version <= baseline_version:
            raise ValueError("Versionamento non valido.")

        if (
            type(deadline) is not int
            or type(chain_timestamp) is not int
            or not 0 <= chain_timestamp < deadline
        ):
            raise NotificationNotDue(
                "La finestra non è più valida per l'invio."
            )

        if notification_type not in (
            "OPENING_NOTIFICATION",
            "REMINDER_NOTIFICATION",
        ):
            raise ValueError("Tipo di notifica non valido.")

        if pull_request_url is not None:
            if not re.fullmatch(
                r"https://github\.com/[A-Za-z0-9_.-]+/"
                r"[A-Za-z0-9_.-]+/pull/[1-9][0-9]*",
                pull_request_url,
            ):
                raise ValueError("URL della Pull Request non valido.")

        if (
            notification_type == "OPENING_NOTIFICATION"
            and pull_request_url is None
        ):
            raise NotificationNotDue(
                "La notifica iniziale richiede una PR verificata."
            )

        proposal_url = (
            f"{self.config.frontend_base_url}/proposals/{proposal_id}"
        )
        deadline_text = _deadline_utc(deadline)

        remaining = deadline - chain_timestamp

        if notification_type == "OPENING_NOTIFICATION":
            subject = (
                f"Objection Window opened - {api_name} "
                f"v{candidate_version} - Proposal #{proposal_id}"
            )

            lines = [
                "La finestra di opposizione è aperta.",
                f"Deployment: {deployment_id}",
                f"API: {api_name}",
                f"Proposta: #{proposal_id}",
                f"Baseline: v{baseline_version}",
                f"Candidata: v{candidate_version}",
                f"Deadline: {deadline_text}",
                "",
                f"ContractChain: {proposal_url}",
                f"Pull Request: {pull_request_url}",
                "",
                "Per presentare opposizione occorre una transazione "
                "on-chain firmata tramite wallet.",
                "Commenti e review su GitHub non costituiscono opposizioni.",
                "Se non intendi opporti, non è richiesta alcuna azione.",
            ]

        else:
            threshold = (
                scheduled_at_chain
                if scheduled_at_chain is not None
                else proposal_url.deadline - self.config.reminder_lead_seconds
            )

            if chain_timestamp < threshold:
                raise NotificationNotDue(
                    "La soglia blockchain del reminder non è raggiunta."
                )

            subject = (
                f"Reminder - Objection Window closing - "
                f"Proposal #{proposal_id}"
            )

            lines = [
                "La finestra di opposizione si avvicina alla scadenza.",
                f"Deployment: {deployment_id}",
                f"API: {api_name}",
                f"Proposta: #{proposal_id}",
                f"Baseline: v{baseline_version}",
                f"Candidata: v{candidate_version}",
                f"Deadline: {deadline_text}",
                f"Tempo residuo osservato: {remaining} secondi",
                "",
                f"ContractChain: {proposal_url}",
                (
                    f"Pull Request: {pull_request_url}"
                    if pull_request_url is not None
                    else "Pull Request: non ancora disponibile"
                ),
                "",
                "All'ultimo controllo on-chain non risultava "
                "una tua opposizione.",
                "Il silenzio-assenso resta valido; "
                "non è obbligatorio partecipare.",
            ]

        message = EmailMessage()
        message["From"] = self.config.sender
        message["To"] = recipient_email
        message["Subject"] = subject

        message_uuid = UUID(notification_id).hex
        message["Message-ID"] = (
            f"<contractchain-{message_uuid}@contractchain.test>"
        )

        message.set_content("\n".join(lines) + "\n")
        return message
