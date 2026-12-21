from __future__ import annotations
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage


class SMTPDeliveryError(RuntimeError):
    """Errore base del trasporto SMTP."""


class SMTPNotAccepted(SMTPDeliveryError):
    """Il server ha rifiutato il messaggio in modo verificabile."""

    def __init__(self, message: str, *, temporary: bool) -> None:
        super().__init__(message)
        self.temporary = temporary


class SMTPOutcomeUnknown(SMTPDeliveryError):
    """Non è possibile sapere se SMTP abbia accettato il messaggio."""


@dataclass(frozen=True)
class SMTPConfig:
    host: str = "mailpit"
    port: int = 1025
    timeout_seconds: float = 10.0
    use_starttls: bool = False
    username: str | None = None
    password: str | None = None

    def __post_init__(self) -> None:
        if not self.host.strip():
            raise ValueError("SMTP host obbligatorio.")
        if not 1 <= self.port <= 65535:
            raise ValueError("Porta SMTP non valida.")
        if self.timeout_seconds <= 0:
            raise ValueError("Timeout SMTP non valido.")
        if bool(self.username) != bool(self.password):
            raise ValueError("Username e password devono essere configurati insieme.")
        if self.username and not self.use_starttls:
            raise ValueError("L'autenticazione richiede STARTTLS.")


class SMTPClient:
    def __init__(self, config: SMTPConfig) -> None:
        self.config = config

    def send(self, message: EmailMessage) -> None:
        if not isinstance(message, EmailMessage):
            raise TypeError("È richiesto un EmailMessage.")

        recipients = message.get_all("To", [])
        if len(recipients) != 1 or "," in recipients[0]:
            raise ValueError("È consentito un solo destinatario.")

        if message.get_all("Cc") or message.get_all("Bcc"):
            raise ValueError("Cc e Bcc non sono consentiti.")

        try:
            smtp = smtplib.SMTP(
                self.config.host,
                self.config.port,
                timeout=self.config.timeout_seconds,
            )
        except (OSError, smtplib.SMTPException) as exc:
            raise SMTPNotAccepted(
                "Connessione SMTP non stabilita.",
                temporary=True,
            ) from exc

        try:
            with smtp:
                if self.config.use_starttls:
                    smtp.starttls(context=ssl.create_default_context())

                if self.config.username:
                    smtp.login(
                        self.config.username,
                        self.config.password,
                    )

                try:
                    rejected = smtp.send_message(message)

                except smtplib.SMTPRecipientsRefused as exc:
                    codes = [
                        int(value[0])
                        for value in exc.recipients.values()
                    ]
                    temporary = bool(codes) and all(
                        400 <= code < 500 for code in codes
                    )
                    raise SMTPNotAccepted(
                        "Destinatario rifiutato dal server SMTP.",
                        temporary=temporary,
                    ) from exc

                except smtplib.SMTPDataError as exc:
                    raise SMTPNotAccepted(
                        "Messaggio rifiutato durante SMTP DATA.",
                        temporary=400 <= exc.smtp_code < 500,
                    ) from exc

                except smtplib.SMTPSenderRefused as exc:
                    raise SMTPNotAccepted(
                        "Mittente rifiutato dal server SMTP.",
                        temporary=400 <= exc.smtp_code < 500,
                    ) from exc

                except (OSError, smtplib.SMTPException) as exc:
                    raise SMTPOutcomeUnknown(
                        "Esito dell'invio SMTP non determinabile."
                    ) from exc

                if rejected:
                    raise SMTPNotAccepted(
                        "Destinatario non accettato.",
                        temporary=False,
                    )

        except (SMTPNotAccepted, SMTPOutcomeUnknown):
            raise

        except (OSError, smtplib.SMTPException) as exc:
            raise SMTPOutcomeUnknown(
                "Sessione SMTP interrotta con esito incerto."
            ) from exc
