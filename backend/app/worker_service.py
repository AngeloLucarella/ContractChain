import os
import logging

from backend.app.main import build_runtime
from backend.app.infrastructure.persistence.artifacts import ArtifactStorage
from backend.app.infrastructure.github.client import GitHubClient, GitHubConfig
from backend.app.infrastructure.smtp.client import SMTPClient, SMTPConfig
from backend.app.services.notifier.git_publisher import GitPublisher
from backend.app.services.notifier.sources import PublicationSources
from backend.app.services.notifier.notification_service import NotificationService, NotificationConfig
from backend.app.services.notifier.worker import NotifierWorker, WorkerConfig

logging.basicConfig(level=logging.INFO)

runtime = build_runtime()

config = GitHubConfig(
    owner=os.environ["GITHUB_OWNER"],
    repo=os.environ["GITHUB_REPO"],
    token=os.environ["GITHUB_TOKEN"],
)

with GitHubClient(config) as github:
    publisher = GitPublisher(github, runtime.blockchain)

    worker = NotifierWorker(
        database=runtime.database,
        chain=runtime.blockchain,
        git=publisher,
        sources=PublicationSources(
            database=runtime.database,
            storage=ArtifactStorage(os.environ["ARTIFACTS_PATH"]),
            deployment_id=runtime.deployment_id,
            publisher=publisher,
            frontend_base_url="http://localhost:5173",
        ),
        notifications=NotificationService(
            database=runtime.database,
            blockchain=runtime.blockchain,
            config=NotificationConfig(
                sender="governance@contractchain.test",
                frontend_base_url="http://localhost:5173",
                reminder_lead_seconds=30,
            ),
        ),
        smtp=SMTPClient(
            SMTPConfig(host="mailpit", port=1025)
        ),
        config=WorkerConfig(
            deployment_id=runtime.deployment_id,
            poll_seconds=2.0,
        ),
    )

    print("ContractChain Notifier Worker avviato", flush=True)
    worker.run_forever()
