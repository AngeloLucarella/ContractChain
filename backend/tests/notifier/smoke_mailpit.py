from email.message import EmailMessage
from uuid import uuid4
from backend.app.infrastructure.smtp.client import (
    SMTPClient,
    SMTPConfig,
)

message = EmailMessage()
message["From"] = "governance@contractchain.test"
message["To"] = "consumer@example.test"
message["Subject"] = "ContractChain - I-10 SMTP Smoke Test"
message["Message-ID"] = (
    f"<contractchain-smoke-{uuid4().hex}@contractchain.test>"
)

message.set_content(
    "Test di integrazione I-10.\n"
    "Questo messaggio verifica la connessione SMTP "
    "reale al container Mailpit.\n"
)

client = SMTPClient(
    SMTPConfig(
        host="127.0.0.1",
        port=1025,
        timeout_seconds=10,
        use_starttls=False,
    )
)

client.send(message)

print("SMTP ACCEPTED: messaggio consegnato a Mailpit.")
