"""Transactional Outbox, Git publication and notification persistence (no external I/O)."""
import sqlite3
from uuid import uuid4

from ..database import (
    PersistenceError, normalize_address, normalize_bytes32,
    normalize_uint256, normalize_uuid, utc_now,
)
from .analysis import require_transaction, require_deployment


class OutboxPersistenceError(PersistenceError):
    """Invalid or stale worker state transition."""


TASK_TYPES = frozenset({
    "PUBLISH_BASELINE", "PUBLISH_PROPOSAL", "OPENING_NOTIFICATION",
    "REMINDER_NOTIFICATION", "SYNC_FINALIZATION",
})
NOTIFICATION_TYPES = frozenset({"OPENING_NOTIFICATION", "REMINDER_NOTIFICATION"})
TASK_STATES = frozenset({"PENDING", "PROCESSING", "RETRY_WAIT", "COMPLETED", "FAILED", "CANCELLED"})
GIT_STATES = frozenset({"PENDING", "BRANCH_CREATED", "COMMITTED", "PR_OPEN", "MERGED", "CLOSED", "BASELINE_PUBLISHED", "FAILED"})
NOTICE_STATES = frozenset({
    "PENDING", "WAITING_CONTACT", "WAITING_PUBLICATION", "PROCESSING",
    "RETRY_WAIT", "SENT", "FAILED", "CANCELLED",
})


def _check_choice(value, options):
    if value not in options:
        raise ValueError(f"Unsupported state/type: {value}")
    return value


def _check_time(value):
    if value is not None and (type(value) is not str or not value.endswith("Z")):
        raise ValueError("Expected UTC ISO timestamp")
    return value


class OutboxRepository:
    """All writes require a caller-owned SQLite transaction.

    A single worker is supported; PROCESSING must be recovered only after
    the previous worker has stopped. No distributed leasing is implied.
    """

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def _write(self, deployment_id):
        require_transaction(self.connection)
        require_deployment(self.connection, deployment_id)
        return normalize_uuid(deployment_id)

    def get_task(self, deployment_id, task_id):
        return self.connection.execute(
            "SELECT * FROM outbox_tasks WHERE deployment_id=? AND task_id=?",
            (normalize_uuid(deployment_id), normalize_uuid(task_id)),
        ).fetchone()

    def create_task(
        self, *, deployment_id, api_id, source_event_id, task_type,
        proposal_id=None, scheduled_at_chain=None, task_id=None,
    ):
        deployment_id = self._write(deployment_id)
        _check_choice(task_type, TASK_TYPES)
        api_id = normalize_bytes32(api_id)
        proposal_id = normalize_uint256(proposal_id, positive=True) if proposal_id is not None else None
        scheduled_at_chain = (normalize_uint256(scheduled_at_chain)
                              if scheduled_at_chain is not None else None)
        if (task_type == "PUBLISH_BASELINE") != (proposal_id is None):
            raise ValueError("Invalid proposal for task type")
        if (task_type == "REMINDER_NOTIFICATION") != (scheduled_at_chain is not None):
            raise ValueError("Invalid reminder schedule")
        if type(source_event_id) is not int or source_event_id < 0:
            raise ValueError("Invalid source event")
        candidate = task_id or str(uuid4())
        normalize_uuid(candidate)
        existing = self.connection.execute(
            "SELECT * FROM outbox_tasks WHERE deployment_id=? AND api_id=? "
            "AND proposal_id IS ? AND task_type=?",
            (deployment_id, api_id, proposal_id, task_type),
        ).fetchone()
        if existing is not None:
            if (existing["source_event_id"] != source_event_id or
                existing["scheduled_at_chain"] != scheduled_at_chain):
                raise OutboxPersistenceError("Conflicting task replay")
            return existing, False
        now = utc_now()
        self.connection.execute(
            "INSERT INTO outbox_tasks "
            "(task_id,deployment_id,api_id,proposal_id,source_event_id,task_type,status,"
            "scheduled_at_chain,created_at,updated_at) VALUES (?,?,?,?,?,?,'PENDING',?,?,?)",
            (candidate, deployment_id, api_id, proposal_id, source_event_id,
             task_type, scheduled_at_chain, now, now),
        )
        return self.get_task(deployment_id, candidate), True

    def due_tasks(self, deployment_id, *, chain_timestamp, now=None, limit=50):
        """Reminder eligibility uses observed blockchain time, never local time."""
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("Invalid task limit")
        chain = normalize_uint256(chain_timestamp)
        now = _check_time(now) or utc_now()
        return self._due_tasks_sql(deployment_id, chain, now, limit)

    def _due_tasks_sql(self, deployment_id, chain, now, limit):
        rows = self.connection.execute(
            "SELECT t.* FROM outbox_tasks t JOIN deployment_contexts d "
            "ON d.deployment_id=t.deployment_id WHERE t.deployment_id=? AND d.status='ACTIVE' "
            "AND (t.status='PENDING' OR (t.status='RETRY_WAIT' AND t.next_attempt_at<=?)) "
            "ORDER BY CASE WHEN t.task_type IN ('REMINDER_NOTIFICATION','OPENING_NOTIFICATION') "
            "THEN 0 ELSE 1 END, t.created_at, t.task_id",
            (normalize_uuid(deployment_id), now),
        ).fetchall()
        return [r for r in rows if r["scheduled_at_chain"] is None
                or int(r["scheduled_at_chain"]) <= int(chain)][:limit]

    def claim_task(self, *, deployment_id, task_id, chain_timestamp, now=None):
        """Atomic compare-and-update; use within BEGIN IMMEDIATE."""
        deployment_id = self._write(deployment_id)
        now = _check_time(now) or utc_now()
        row = self.get_task(deployment_id, task_id)
        if row is None:
            return None
        if row["scheduled_at_chain"] is not None and (
            int(normalize_uint256(chain_timestamp)) < int(row["scheduled_at_chain"])
        ):
            return None
        cursor = self.connection.execute(
            "UPDATE outbox_tasks SET status='PROCESSING',updated_at=?,next_attempt_at=NULL "
            "WHERE deployment_id=? AND task_id=? AND "
            "(status='PENDING' OR (status='RETRY_WAIT' AND next_attempt_at<=?))",
            (now, deployment_id, normalize_uuid(task_id), now),
        )
        return self.get_task(deployment_id, task_id) if cursor.rowcount == 1 else None

    def transition_task(
        self, *, deployment_id, task_id, status,
        next_attempt_at=None, last_error_code=None, attempted=False,
    ):
        deployment_id = self._write(deployment_id)
        _check_choice(status, TASK_STATES)
        row = self.get_task(deployment_id, task_id)
        if row is None or row["status"] != "PROCESSING":
            raise OutboxPersistenceError("Task is not claimed")
        if status not in {"RETRY_WAIT", "COMPLETED", "FAILED", "CANCELLED"}:
            raise OutboxPersistenceError("Invalid processing transition")
        if status == "CANCELLED" and row["task_type"] not in NOTIFICATION_TYPES:
            raise OutboxPersistenceError("Only notification tasks can be cancelled")
        if (status == "RETRY_WAIT") != (next_attempt_at is not None):
            raise ValueError("Invalid retry timestamp")
        now = utc_now()
        self.connection.execute(
            "UPDATE outbox_tasks SET status=?,next_attempt_at=?,last_error_code=?, "
            "attempt_count=attempt_count+?,updated_at=? WHERE deployment_id=? AND task_id=?",
            (status, _check_time(next_attempt_at), last_error_code,
             int(attempted), now, deployment_id, normalize_uuid(task_id)),
        )
        return self.get_task(deployment_id, task_id)

    def recover_tasks(self, *, deployment_id, previous_worker_stopped):
        deployment_id = self._write(deployment_id)
        if previous_worker_stopped is not True:
            raise OutboxPersistenceError("Worker shutdown must be confirmed")
        # Git requires reconciliation before replay, never immediate implicit retry.
        cursor = self.connection.execute(
            "UPDATE outbox_tasks SET status='FAILED',last_error_code='RECOVERY_REQUIRES_RECONCILIATION', "
            "next_attempt_at=NULL,updated_at=? WHERE deployment_id=? AND status='PROCESSING'",
            (utc_now(), deployment_id),
        )
        return cursor.rowcount

    def get_publication(self, deployment_id, publication_id):
        return self.connection.execute(
            "SELECT * FROM git_publications WHERE deployment_id=? AND publication_id=?",
            (normalize_uuid(deployment_id), normalize_uuid(publication_id)),
        ).fetchone()

    def create_publication(
        self, *, deployment_id, api_id, version, openapi_hash, repository,
        proposal_id=None, analysis_id=None, publication_id=None,
    ):
        deployment_id = self._write(deployment_id)
        version = normalize_uint256(version, positive=True)
        proposal_id = normalize_uint256(proposal_id, positive=True) if proposal_id is not None else None
        if (version == "1") != (proposal_id is None):
            raise ValueError("Invalid baseline/proposal publication")
        if type(repository) is not str or not repository.strip():
            raise ValueError("Invalid Git repository")
        publication_id = publication_id or str(uuid4())
        normalize_uuid(publication_id)
        existing = self.connection.execute(
            "SELECT * FROM git_publications WHERE deployment_id=? AND api_id=? AND proposal_id IS ?",
            (deployment_id, normalize_bytes32(api_id), proposal_id),
        ).fetchone()
        fields = (version, normalize_bytes32(openapi_hash), repository, normalize_uuid(analysis_id) if analysis_id else None)
        if existing:
            if (existing["version"], existing["openapi_hash"], existing["repository"], existing["analysis_id"]) != fields:
                raise OutboxPersistenceError("Conflicting publication replay")
            return existing, False
        now = utc_now()
        self.connection.execute(
            "INSERT INTO git_publications (publication_id,deployment_id,api_id,version,openapi_hash,"
            "proposal_id,analysis_id,repository,status,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,'PENDING',?,?)",
            (publication_id, deployment_id, normalize_bytes32(api_id), version,
             fields[1], proposal_id, fields[3], repository, now, now),
        )
        return self.get_publication(deployment_id, publication_id), True

    def update_publication(self, *, deployment_id, publication_id, status, **changes):
        deployment_id = self._write(deployment_id)
        _check_choice(status, GIT_STATES)
        allowed = {"branch_name", "base_commit_sha", "commit_sha", "merge_commit_sha",
                   "pull_request_number", "pull_request_url", "analysis_id"}
        if not set(changes) <= allowed:
            raise ValueError("Invalid publication fields")
        row = self.get_publication(deployment_id, publication_id)
        if row is None or row["status"] in ("MERGED", "CLOSED", "BASELINE_PUBLISHED"):
            raise OutboxPersistenceError("Publication cannot be changed")
        if row["status"] == "FAILED" and status != "FAILED":
            raise OutboxPersistenceError("Failed publication requires administrative recovery")
        if status == "BASELINE_PUBLISHED" and row["proposal_id"] is not None:
            raise OutboxPersistenceError("Baseline publication requires version 1")
        if status == "MERGED" and row["proposal_id"] is None:
            raise OutboxPersistenceError("Proposal publication required")
        data = {"status": status, **changes, "updated_at": utc_now()}
        columns = ", ".join(f"{key}=?" for key in data)
        self.connection.execute(
            f"UPDATE git_publications SET {columns} WHERE deployment_id=? AND publication_id=?",
            (*data.values(), deployment_id, normalize_uuid(publication_id)),
        )
        return self.get_publication(deployment_id, publication_id)

    def get_notification(self, deployment_id, notification_id):
        return self.connection.execute(
            "SELECT * FROM notifications WHERE deployment_id=? AND notification_id=?",
            (normalize_uuid(deployment_id), normalize_uuid(notification_id)),
        ).fetchone()

    def create_notification(
        self, *, deployment_id, proposal_id, consumer_address, notification_type,
        recipient_email=None, status="PENDING", notification_id=None,
    ):
        deployment_id = self._write(deployment_id)
        _check_choice(notification_type, NOTIFICATION_TYPES)
        _check_choice(status, {"PENDING", "WAITING_CONTACT", "WAITING_PUBLICATION"})
        if status == "WAITING_PUBLICATION" and notification_type != "OPENING_NOTIFICATION":
            raise ValueError("Only opening can await publication")
        proposal_id = normalize_uint256(proposal_id, positive=True)
        consumer_address = normalize_address(consumer_address)
        existing = self.connection.execute(
            "SELECT * FROM notifications WHERE deployment_id=? AND proposal_id=? "
            "AND consumer_address=? AND notification_type=?",
            (deployment_id, proposal_id, consumer_address, notification_type),
        ).fetchone()
        if existing:
            return existing, False
        notification_id = notification_id or str(uuid4())
        normalize_uuid(notification_id)
        now = utc_now()
        self.connection.execute(
            "INSERT INTO notifications "
            "(notification_id,deployment_id,proposal_id,consumer_address,recipient_email,"
            "notification_type,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (notification_id, deployment_id, proposal_id, consumer_address,
             recipient_email, notification_type, status, now, now),
        )
        return self.get_notification(deployment_id, notification_id), True

    def set_notification_ready(self, *, deployment_id, notification_id,
                               recipient_email=None, publication_ready=False):
        deployment_id = self._write(deployment_id)
        row = self.get_notification(deployment_id, notification_id)
        if row is None or row["status"] not in ("PENDING", "WAITING_CONTACT", "WAITING_PUBLICATION"):
            raise OutboxPersistenceError("Notification is not awaiting prerequisites")
        email = recipient_email if recipient_email is not None else row["recipient_email"]
        if email is not None and (type(email) is not str or not email.strip()):
            raise ValueError("Invalid contact")
        status = ("WAITING_CONTACT" if email is None else
                  "WAITING_PUBLICATION" if row["notification_type"] == "OPENING_NOTIFICATION"
                  and not publication_ready else "PENDING")
        self.connection.execute(
            "UPDATE notifications SET recipient_email=?,status=?,updated_at=? "
            "WHERE deployment_id=? AND notification_id=?",
            (email, status, utc_now(), deployment_id, normalize_uuid(notification_id)),
        )
        return self.get_notification(deployment_id, notification_id)

    def due_notifications(self, deployment_id, *, now=None, limit=50):
        now = _check_time(now) or utc_now()
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("Invalid pagination")
        return self.connection.execute(
            "SELECT n.* FROM notifications n JOIN deployment_contexts d "
            "ON d.deployment_id=n.deployment_id WHERE n.deployment_id=? AND d.status='ACTIVE' "
            "AND (n.status='PENDING' OR (n.status='RETRY_WAIT' AND n.next_attempt_at<=?)) "
            "AND n.recipient_email IS NOT NULL ORDER BY n.created_at,n.notification_id LIMIT ?",
            (normalize_uuid(deployment_id), now, limit),
        ).fetchall()

    def claim_notification(self, *, deployment_id, notification_id, now=None):
        deployment_id = self._write(deployment_id)
        now = _check_time(now) or utc_now()
        cursor = self.connection.execute(
            "UPDATE notifications SET status='PROCESSING',next_attempt_at=NULL,updated_at=? "
            "WHERE deployment_id=? AND notification_id=? AND recipient_email IS NOT NULL "
            "AND (status='PENDING' OR (status='RETRY_WAIT' AND next_attempt_at<=?))",
            (now, deployment_id, normalize_uuid(notification_id), now),
        )
        return self.get_notification(deployment_id, notification_id) if cursor.rowcount else None

    def transition_notification(
        self, *, deployment_id, notification_id, status,
        next_attempt_at=None, error_code=None, attempted=False,
    ):
        deployment_id = self._write(deployment_id)
        _check_choice(status, NOTICE_STATES)
        row = self.get_notification(deployment_id, notification_id)
        if row is None or row["status"] != "PROCESSING":
            raise OutboxPersistenceError("Notification is not claimed")
        if status not in ("SENT", "RETRY_WAIT", "FAILED", "CANCELLED"):
            raise OutboxPersistenceError("Invalid SMTP transition")
        if (status == "RETRY_WAIT") != (next_attempt_at is not None):
            raise ValueError("Invalid retry timestamp")
        if status in ("FAILED", "CANCELLED") and not error_code:
            raise ValueError("Failure reason is required")
        if status == "SENT" and not attempted:
            raise OutboxPersistenceError("SENT requires SMTP acceptance")
        self.connection.execute(
            "UPDATE notifications SET status=?,next_attempt_at=?,last_error_code=?, "
            "attempt_count=attempt_count+?,sent_at=?,updated_at=? "
            "WHERE deployment_id=? AND notification_id=?",
            (status, _check_time(next_attempt_at), error_code, int(attempted),
             utc_now() if status == "SENT" else None, utc_now(),
             deployment_id, normalize_uuid(notification_id)),
        )
        return self.get_notification(deployment_id, notification_id)

    def recover_notifications(self, *, deployment_id, previous_worker_stopped):
        deployment_id = self._write(deployment_id)
        if previous_worker_stopped is not True:
            raise OutboxPersistenceError("Worker shutdown must be confirmed")
        cursor = self.connection.execute(
            "UPDATE notifications SET status='FAILED',last_error_code='SMTP_OUTCOME_UNKNOWN',"
            "next_attempt_at=NULL,updated_at=? WHERE deployment_id=? AND status='PROCESSING'",
            (utc_now(), deployment_id),
        )
        return cursor.rowcount

    def notification_counts(self, deployment_id, proposal_id, *, consumer_address=None):
        args = [normalize_uuid(deployment_id), normalize_uint256(proposal_id, positive=True)]
        sql = "SELECT notification_type,status,COUNT(*) AS n FROM notifications WHERE deployment_id=? AND proposal_id=?"
        if consumer_address is not None:
            sql += " AND consumer_address=?"
            args.append(normalize_address(consumer_address))
        sql += " GROUP BY notification_type,status"
        return self.connection.execute(sql, args).fetchall()
