from __future__ import annotations
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Event
from backend.app.infrastructure.blockchain.adapter import (
    BlockchainAccessInterface,
)
from backend.app.infrastructure.blockchain.models import ProposalState
from backend.app.infrastructure.github.client import GitHubError
from backend.app.infrastructure.persistence.database import (
    Database,
    DeploymentRepository,
    normalize_uuid,
    utc_now,
)
from backend.app.infrastructure.persistence.repositories.identity import (
    IdentityRepository,
)
from backend.app.infrastructure.persistence.repositories.outbox import (
    OutboxRepository,
)
from backend.app.infrastructure.smtp.client import (
    SMTPClient,
    SMTPNotAccepted,
    SMTPOutcomeUnknown,
)
from backend.app.services.notifier.git_publisher import (
    GitPublisher,
    PublicationError,
    PublicationResult,
)
from backend.app.services.notifier.notification_service import (
    NotificationNotDue,
    NotificationService,
)
from backend.app.services.notifier.sources import SourceNotReady
from backend.app.infrastructure.persistence.database import (
    Database,
    DeploymentRepository,
    normalize_address,
    normalize_uuid,
    utc_now,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkerConfig:
    deployment_id: str
    poll_seconds: float = 2.0
    initial_backoff_seconds: int = 5
    max_backoff_seconds: int = 300
    max_attempts: int = 5

    def __post_init__(self) -> None:
        normalize_uuid(self.deployment_id)

        if (
            self.poll_seconds <= 0
            or self.initial_backoff_seconds <= 0
        ):
            raise ValueError("Invalid polling/backoff")

        if (
            self.max_backoff_seconds
            < self.initial_backoff_seconds
            or self.max_attempts < 1
        ):
            raise ValueError("Invalid retry settings")


def next_retry(
    attempt_number: int,
    config: WorkerConfig,
    *,
    minimum: float = 0,
) -> str:
    delay = min(
        config.initial_backoff_seconds
        * (2 ** max(0, attempt_number - 1)),
        config.max_backoff_seconds,
    )

    delay = max(delay, minimum)

    return (
        datetime.now(timezone.utc)
        + timedelta(seconds=delay)
    ).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class DependencyPending(RuntimeError):
    """Prerequisite unavailable; no attempt consumed."""


class NotifierWorker:
    def __init__(
        self,
        *,
        database: Database,
        chain: BlockchainAccessInterface,
        git: GitPublisher,
        sources,
        notifications: NotificationService,
        smtp: SMTPClient,
        config: WorkerConfig,
    ) -> None:
        self.db = database
        self.chain = chain
        self.git = git
        self.sources = sources
        self.notifications = notifications
        self.smtp = smtp
        self.config = config
        self._stop = Event()

    
    def _active(self) -> None:
        with self.db.connection() as conn:
            context = dict(
                DeploymentRepository(conn).require_active()
            )

        if context["deployment_id"] != self.config.deployment_id:
            raise DependencyPending(
                "ACTIVE_DEPLOYMENT_CHANGED"
            )

        self.chain.verify_context()

        manifest = self.chain.manifest

        if (
            int(context["chain_id"]) != manifest.chain_id
            or self.chain.get_chain_id() != manifest.chain_id
        ):
            raise DependencyPending("CHAIN_ID_MISMATCH")

        if (
            normalize_address(context["governance_address"])
            != normalize_address(manifest.governance.address)
            or normalize_address(context["registry_address"])
            != normalize_address(manifest.registry.address)
        ):
            raise DependencyPending(
                "DEPLOYMENT_CONTRACT_MISMATCH"
            )

    def _task_result(
        self,
        task_id: str,
        *,
        status: str,
        code: str | None = None,
        attempted: bool = False,
        minimum_wait: float = 0,
    ) -> None:
        with self.db.transaction() as conn:
            repository = OutboxRepository(conn)

            row = repository.get_task(
                self.config.deployment_id,
                task_id,
            )

            if row is None or row["status"] != "PROCESSING":
                raise RuntimeError("Task claim lost")

            count = row["attempt_count"] + int(attempted)

            if (
                status == "RETRY_WAIT"
                and attempted
                and count >= self.config.max_attempts
            ):
                status = "FAILED"
                code = "MAX_ATTEMPTS_EXCEEDED"

            repository.transition_task(
                deployment_id=self.config.deployment_id,
                task_id=task_id,
                status=status,
                last_error_code=code,
                next_attempt_at=(
                    next_retry(
                        max(1, count),
                        self.config,
                        minimum=minimum_wait,
                    )
                    if status == "RETRY_WAIT"
                    else None
                ),
                attempted=attempted,
            )

    def _notice_result(
        self,
        notification_id: str,
        *,
        status: str,
        code: str | None = None,
        attempted: bool = False,
    ) -> None:
        with self.db.transaction() as conn:
            repository = OutboxRepository(conn)

            row = repository.get_notification(
                self.config.deployment_id,
                notification_id,
            )

            if row is None or row["status"] != "PROCESSING":
                raise RuntimeError("Notification claim lost")

            count = row["attempt_count"] + int(attempted)

            if (
                status == "RETRY_WAIT"
                and attempted
                and count >= self.config.max_attempts
            ):
                status = "FAILED"
                code = "MAX_ATTEMPTS_EXCEEDED"

            repository.transition_notification(
                deployment_id=self.config.deployment_id,
                notification_id=notification_id,
                status=status,
                error_code=code,
                next_attempt_at=(
                    next_retry(max(1, count), self.config)
                    if status == "RETRY_WAIT"
                    else None
                ),
                attempted=attempted,
            )

    def _store_publication(
        self,
        publication_id: str,
        result: PublicationResult,
    ) -> None:
        fields = {}

        for key in (
            "branch_name",
            "base_commit_sha",
            "commit_sha",
            "merge_commit_sha",
            "pull_request_number",
            "pull_request_url",
        ):
            value = getattr(result, key)
            if value is not None:
                fields[key] = value

        with self.db.transaction() as conn:
            OutboxRepository(conn).update_publication(
                deployment_id=self.config.deployment_id,
                publication_id=publication_id,
                status=result.status,
                **fields,
            )


    def _verify_recorded_publication(self, spec, publication: dict) -> None:

        status = publication["status"]
        if status not in ("PR_OPEN", "MERGED", "CLOSED"):
            raise ValueError("Invalid publication status")

        number = publication["pull_request_number"]
        commit_sha = publication["commit_sha"]
        base_sha = publication["base_commit_sha"]

        if not number or not commit_sha or not base_sha:
            raise PublicationError(
                "GITHUB_STATE_CONFLICT",
                "Incomplete publication record",
            )

        pr = self.git.git.pull_request(number)

        self.git._verify_pr(pr, spec.branch, commit_sha)

        if pr["html_url"] != publication["pull_request_url"]:
            raise PublicationError(
                "GITHUB_PR_MISMATCH",
                "PR URL differs from persisted publication",
            )

        self.git._verify_files(spec, commit_sha)

        changed = self.git.git.changed_paths(base_sha, commit_sha)

        if changed != set(spec.files()):
            raise PublicationError(
                "GITHUB_DIFF_MISMATCH",
                "Unexpected changes in proposal commit",
            )

        if status == "MERGED":
            valid = (
                bool(pr.get("merged_at"))
                and pr.get("merge_commit_sha")
                == publication["merge_commit_sha"]
            )

        elif status == "CLOSED":
            valid = (
                pr["state"] == "closed"
                and not pr.get("merged_at")
            )

        else:
            valid = pr["state"] == "open" or bool(pr.get("merged_at"))

        if not valid:
            raise PublicationError(
                "GITHUB_STATE_CONFLICT",
                "GitHub state differs from SQLite",
            )

    def _run_git(self, task: dict) -> None:
        task_type = task["task_type"]
        api_id = task["api_id"]

        proposal_id = (
            int(task["proposal_id"])
            if task["proposal_id"] is not None
            else None
        )

        if task_type == "PUBLISH_BASELINE":
            source = self.sources.baseline(api_id)

            self.chain.verify_context()

            with self.db.transaction() as conn:
                publication, _ = OutboxRepository(
                    conn
                ).create_publication(
                    deployment_id=self.config.deployment_id,
                    api_id=api_id,
                    version=1,
                    openapi_hash=source.openapi_hash,
                    repository=self.git.git.config.full_name,
                )

                publication = dict(publication)
                publication_id = publication["publication_id"]
                already_done = (publication["status"] == "BASELINE_PUBLISHED")

            result = self.git.publish_baseline(source)

            if already_done:
                if publication["commit_sha"] != result.commit_sha:
                    raise PublicationError(
                        "GITHUB_STATE_CONFLICT",
                        "Historical baseline commit differs",
                    )
            else:
                self._store_publication(
                    publication_id,
                    result,
                )
            return

        if proposal_id is None:
            raise ValueError("Proposal required")

        specification, analysis_id = (
            self.sources.proposal(proposal_id)
        )

        with self.db.transaction() as conn:
            publication, _ = OutboxRepository(
                conn
            ).create_publication(
                deployment_id=self.config.deployment_id,
                api_id=api_id,
                version=specification.version,
                openapi_hash=specification.openapi_hash,
                repository=self.git.git.config.full_name,
                proposal_id=proposal_id,
                analysis_id=analysis_id,
            )

            publication = dict(publication)

        if task_type == "PUBLISH_PROPOSAL":
            if publication["status"] in (
                "PR_OPEN",
                "MERGED",
                "CLOSED",
            ):
                self._verify_recorded_publication(
                    specification, publication
                )
                return

            baseline_spec, baseline_commit = (
                self.sources.prerequisite(specification)
            )

            title = (
                f"{specification.api_name} - "
                f"v{specification.version} - "
                f"Proposal #{proposal_id}"
            )

            self.chain.verify_context()

            result = self.git.publish_proposal(
                specification,
                baseline_commit=baseline_commit,
                baseline_spec=baseline_spec,
                title=title,
                body=self.sources.pr_body(specification),
            )

            self._store_publication(
                publication["publication_id"],
                result,
            )

            return

        if task_type == "SYNC_FINALIZATION":
            if publication["status"] in (
                "MERGED",
                "CLOSED",
            ):
                self._verify_recorded_publication(
                    specification, publication
                )
                return

            if publication["status"] != "PR_OPEN":
                raise DependencyPending(
                    "PUBLICATION_PENDING"
                )

            current = PublicationResult(
                status=publication["status"],
                branch_name=publication["branch_name"],
                base_commit_sha=publication["base_commit_sha"],
                commit_sha=publication["commit_sha"],
                pull_request_number=publication[
                    "pull_request_number"
                ],
                pull_request_url=publication[
                    "pull_request_url"
                ],
            )

            self.chain.verify_context()

            result = self.git.finalize(
                specification,
                current,
            )

            self._store_publication(
                publication["publication_id"],
                result,
            )

            return

        raise ValueError("Unsupported Git task")

    def _run_task(self, task: dict, chain_time: int) -> None:
        task_id = task["task_id"]
        task_type = task["task_type"]

        try:
            if task_type in (
                "PUBLISH_BASELINE",
                "PUBLISH_PROPOSAL",
                "SYNC_FINALIZATION",
            ):
                self._run_git(task)

            elif task_type in (
                "OPENING_NOTIFICATION",
                "REMINDER_NOTIFICATION",
            ):
                proposal_id = int(task["proposal_id"])

                publication_ready = (
                    self.sources.pr_ready(proposal_id)
                    if task_type == "OPENING_NOTIFICATION"
                    else False
                )

                self.notifications.materialize(
                    deployment_id=self.config.deployment_id,
                    proposal_id=proposal_id,
                    notification_type=task_type,
                    publication_ready=publication_ready,
                    scheduled_at_chain=(
                        int(task["scheduled_at_chain"])
                        if task["scheduled_at_chain"] is not None
                        else None
                    ),
                )

            else:
                raise ValueError("Unknown task type")

        except NotificationNotDue:
            self._task_result(
                task_id,
                status="CANCELLED",
                code="WINDOW_NOT_ACTIVE",
            )

        except (SourceNotReady, DependencyPending) as exc:
            self._task_result(
                task_id,
                status="RETRY_WAIT",
                code=str(exc),
            )

        except (GitHubError, PublicationError) as exc:
            permanent = exc.code in {
                "GITHUB_PERMISSION_DENIED",
                "GITHUB_CONFLICT",
                "GITHUB_CONTENT_MISMATCH",
                "GITHUB_DIFF_MISMATCH",
                "GITHUB_PR_MISMATCH",
                "GITHUB_PR_BODY_MISMATCH",
                "GITHUB_DUPLICATE_PR",
                "PROPOSAL_MISMATCH",
                "BASELINE_MISMATCH",
                "RELEASE_NOT_AUTHORIZED",
                "CORRELATION_MISMATCH",
                "ARTIFACT_INTEGRITY_ERROR",
                "GITHUB_STATE_CONFLICT",
                "GITHUB_STATE_UNCERTAIN",
                "GITHUB_OUTCOME_UNKNOWN",
                "GITHUB_BASELINE_HISTORY_CONFLICT",
                "GITHUB_PR_BODY_MISMATCH",
                "GITHUB_ORDER_CONFLICT",
            }

            self._task_result(
                task_id,
                status=(
                    "FAILED" if permanent
                    else "RETRY_WAIT"
                ),
                code=exc.code,
                attempted=True,
                minimum_wait=(
                    getattr(exc, "retry_after", None) or 0
                ),
            )

        except Exception:
            logger.exception(
                "Notifier task failed: %s",
                task_type,
            )

            self._task_result(
                task_id,
                status="RETRY_WAIT",
                code="TASK_EXECUTION_ERROR",
                attempted=True,
            )

        else:
            self._task_result(
                task_id,
                status="COMPLETED",
            )

    def _refresh_waiting(self) -> None:

        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM notifications "
                "WHERE deployment_id=? "
                "AND status IN "
                "('WAITING_CONTACT','WAITING_PUBLICATION') "
                "ORDER BY created_at LIMIT 100",
                (self.config.deployment_id,),
            ).fetchall()

        for row in rows:
            try:
                proposal_id = int(row["proposal_id"])

                proposal = self.chain.get_proposal(
                    proposal_id
                )

                timestamp = (
                    self.chain.get_latest_block().timestamp
                )

                if (
                    not proposal.exists
                    or proposal.state != ProposalState.PENDING
                    or timestamp >= proposal.deadline
                ):
                    with self.db.transaction() as conn:
                        conn.execute(
                            "UPDATE notifications "
                            "SET status='CANCELLED', "
                            "last_error_code='WINDOW_NOT_ACTIVE', "
                            "updated_at=? "
                            "WHERE notification_id=? "
                            "AND deployment_id=? "
                            "AND status IN "
                            "('WAITING_CONTACT',"
                            "'WAITING_PUBLICATION')",
                            (
                                utc_now(),
                                row["notification_id"],
                                self.config.deployment_id,
                            ),
                        )

                    continue

                with self.db.connection() as conn:
                    contact = IdentityRepository(
                        conn
                    ).get_active_contact(
                        row["consumer_address"]
                    )

                email = (
                    contact["email"]
                    if contact is not None
                    else None
                )

                if email is None and row["recipient_email"] is not None:
                    with self.db.transaction() as conn:
                        conn.execute(
                            "UPDATE notifications "
                            "SET recipient_email=NULL, "
                            "status='WAITING_CONTACT', updated_at=? "
                            "WHERE deployment_id=? AND notification_id=? "
                            "AND status IN ('WAITING_CONTACT','WAITING_PUBLICATION')",
                            (
                                utc_now(),
                                self.config.deployment_id,
                                row["notification_id"],
                            ),
                        )
                    continue
                
                ready = (
                    row["notification_type"]
                    != "OPENING_NOTIFICATION"
                    or self.sources.pr_ready(proposal_id)
                )

                with self.db.transaction() as conn:
                    OutboxRepository(
                        conn
                    ).set_notification_ready(
                        deployment_id=self.config.deployment_id,
                        notification_id=row["notification_id"],
                        recipient_email=email,
                        publication_ready=ready,
                    )

            except Exception:
                logger.exception(
                    "Cannot refresh waiting notification"
                )

    def _send_notification(self, row: dict) -> None:
        notification_id = row["notification_id"]
        smtp_started = False

        try:
            proposal_id = int(row["proposal_id"])

            self.chain.verify_context()
            self._active()

            proposal = self.chain.get_proposal(
                proposal_id
            )

            chain_timestamp = (
                self.chain.get_latest_block().timestamp
            )

            if (
                not proposal.exists
                or proposal.state != ProposalState.PENDING
                or chain_timestamp >= proposal.deadline
            ):
                self._notice_result(
                    notification_id,
                    status="CANCELLED",
                    code="WINDOW_NOT_ACTIVE",
                )
                return

            scheduled_at_chain = None

            if row["notification_type"] == "REMINDER_NOTIFICATION":
                if self.chain.has_objected(
                    proposal_id,
                    row["consumer_address"],
                ):
                    self._notice_result(
                        notification_id,
                        status="CANCELLED",
                        code="ALREADY_OBJECTED",
                    )
                    return

                with self.db.connection() as conn:
                    scheduled = conn.execute(
                        "SELECT scheduled_at_chain "
                        "FROM outbox_tasks "
                        "WHERE deployment_id=? "
                        "AND proposal_id=? "
                        "AND task_type='REMINDER_NOTIFICATION'",
                        (
                            self.config.deployment_id,
                            row["proposal_id"],
                        ),
                    ).fetchone()

                if scheduled is None:
                    raise DependencyPending(
                        "REMINDER_TASK_MISSING"
                    )

                scheduled_at_chain = int(
                    scheduled["scheduled_at_chain"]
                )

                if chain_timestamp < scheduled_at_chain:
                    self._notice_result(
                        notification_id,
                        status="RETRY_WAIT",
                        code="NOT_YET_DUE",
                    )
                    return

            with self.db.connection() as conn:
                contact = IdentityRepository(
                    conn
                ).get_active_contact(
                    row["consumer_address"]
                )

            if (
                contact is None
                or contact["email"] != row["recipient_email"]
            ):
                self._notice_result(
                    notification_id,
                    status="FAILED",
                    code="CONTACT_CHANGED",
                )
                return

            pr_url = self.sources.verified_pr_url(
                proposal_id
            )

            if (
                row["notification_type"]
                == "OPENING_NOTIFICATION"
                and pr_url is None
            ):
                self._notice_result(
                    notification_id,
                    status="RETRY_WAIT",
                    code="PUBLICATION_PENDING",
                )
                return

            message = self.notifications.build_message(
                notification_id=notification_id,
                deployment_id=self.config.deployment_id,
                proposal_id=proposal_id,
                recipient_email=row["recipient_email"],
                api_name=self.sources.api_name(
                    proposal.api_id
                ),
                baseline_version=proposal.baseline_version,
                candidate_version=proposal.candidate_version,
                deadline=proposal.deadline,
                chain_timestamp=chain_timestamp,
                notification_type=row["notification_type"],
                pull_request_url=pr_url,
                scheduled_at_chain=scheduled_at_chain,
            )

            self._active()
            latest_proposal = self.chain.get_proposal(
                proposal_id
            )
            latest_timestamp = (
                self.chain.get_latest_block().timestamp
            )

            if (
                not latest_proposal.exists
                or latest_proposal.state != ProposalState.PENDING
                or latest_timestamp >= latest_proposal.deadline
            ):
                self._notice_result(
                    notification_id,
                    status="CANCELLED",
                    code="WINDOW_NOT_ACTIVE",
                )
                return

            if row["notification_type"] == "REMINDER_NOTIFICATION":
                if self.chain.has_objected(
                    proposal_id,
                    row["consumer_address"],
                ):
                    self._notice_result(
                        notification_id,
                        status="CANCELLED",
                        code="ALREADY_OBJECTED",
                    )
                    return

                if latest_timestamp < scheduled_at_chain:
                    self._notice_result(
                        notification_id,
                        status="RETRY_WAIT",
                        code="NOT_YET_DUE",
                    )
                    return

            smtp_started = True
            self.smtp.send(message)

        except SMTPNotAccepted as exc:
            self._notice_result(
                notification_id,
                status=(
                    "RETRY_WAIT" if exc.temporary
                    else "FAILED"
                ),
                code=(
                    "SMTP_TEMPORARY_REFUSAL"
                    if exc.temporary
                    else "SMTP_PERMANENT_REFUSAL"
                ),
                attempted=True,
            )

        except SMTPOutcomeUnknown:
            self._notice_result(
                notification_id,
                status="FAILED",
                code="SMTP_OUTCOME_UNKNOWN",
                attempted=True,
            )

        except NotificationNotDue:
            self._notice_result(
                notification_id,
                status="CANCELLED",
                code="WINDOW_NOT_ACTIVE",
            )

        except Exception:
            logger.exception(
                "Notification processing failed"
            )

            self._notice_result(
                notification_id,
                status=(
                    "FAILED" if smtp_started
                    else "RETRY_WAIT"
                ),
                code=(
                    "SMTP_OUTCOME_UNKNOWN"
                    if smtp_started
                    else "NOTIFICATION_PRECHECK_ERROR"
                ),
                attempted=smtp_started,
            )

        else:
            self._notice_result(
                notification_id,
                status="SENT",
                attempted=True,
            )

    def poll_once(self) -> None:
        self._active()
        self.chain.verify_context()

        chain_time = (
            self.chain.get_latest_block().timestamp
        )

        with self.db.connection() as conn:
            tasks = [
                dict(row)
                for row in OutboxRepository(
                    conn
                ).due_tasks(
                    self.config.deployment_id,
                    chain_timestamp=chain_time,
                    limit=50,
                )
            ]

        for task in tasks:
            with self.db.transaction() as conn:
                claimed = OutboxRepository(
                    conn
                ).claim_task(
                    deployment_id=self.config.deployment_id,
                    task_id=task["task_id"],
                    chain_timestamp=chain_time,
                )

            if claimed is not None:
                self._run_task(
                    dict(claimed),
                    chain_time,
                )

        self._refresh_waiting()

        with self.db.connection() as conn:
            notices = [
                dict(row)
                for row in OutboxRepository(
                    conn
                ).due_notifications(
                    self.config.deployment_id,
                    limit=50,
                )
            ]

        for notice in notices:
            with self.db.transaction() as conn:
                claimed = OutboxRepository(
                    conn
                ).claim_notification(
                    deployment_id=self.config.deployment_id,
                    notification_id=notice["notification_id"],
                )

            if claimed is not None:
                self._send_notification(
                    dict(claimed)
                )

    def recover_after_confirmed_shutdown(
        self,
    ) -> tuple[int, int]:
        
        with self.db.transaction() as conn:
            repository = OutboxRepository(conn)

            tasks = repository.recover_tasks(
                deployment_id=self.config.deployment_id,
                previous_worker_stopped=True,
            )

            notices = repository.recover_notifications(
                deployment_id=self.config.deployment_id,
                previous_worker_stopped=True,
            )

            return tasks, notices

    def run_forever(self) -> None:
        self._stop.clear()

        while not self._stop.is_set():
            try:
                self.poll_once()

            except Exception:
                logger.exception(
                    "Notifier worker cycle failed"
                )

            self._stop.wait(
                self.config.poll_seconds
            )

    def stop(self) -> None:
        self._stop.set()
