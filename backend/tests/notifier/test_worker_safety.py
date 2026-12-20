from __future__ import annotations
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4
import pytest
from backend.app.infrastructure.blockchain.models import ProposalState
from backend.app.infrastructure.github.client import GitHubError
from backend.app.services.notifier.git_publisher import (
    GitPublisher,
    PublicationError,
)
from backend.app.services.notifier.worker import (
    DependencyPending,
    NotifierWorker,
    WorkerConfig,
)


DEPLOYMENT_ID = str(uuid4())
GOVERNANCE = "0x" + "11" * 20
REGISTRY = "0x" + "22" * 20
CONSUMER = "0x" + "33" * 20
API_ID = "0x" + "44" * 32

COMMIT = "a" * 40
BASE_COMMIT = "b" * 40

PR_URL = "https://github.com/example/specs/pull/12"


def make_worker() -> NotifierWorker:
    database = MagicMock()

    chain = Mock()
    chain.get_chain_id.return_value = 31337
    chain.get_latest_block.return_value = SimpleNamespace(
        timestamp=1000
    )
    chain.manifest = SimpleNamespace(
        chain_id=31337,
        governance=SimpleNamespace(address=GOVERNANCE),
        registry=SimpleNamespace(address=REGISTRY),
    )

    git = Mock()
    git.git.config.full_name = "example/specs"

    return NotifierWorker(
        database=database,
        chain=chain,
        git=git,
        sources=Mock(),
        notifications=Mock(),
        smtp=Mock(),
        config=WorkerConfig(
            deployment_id=DEPLOYMENT_ID,
        ),
    )


def notification_row() -> dict:
    return {
        "notification_id": str(uuid4()),
        "proposal_id": "12",
        "consumer_address": CONSUMER,
        "notification_type": "OPENING_NOTIFICATION",
        "recipient_email": "consumer@example.com",
    }


def proposal(state: ProposalState):
    return SimpleNamespace(
        exists=True,
        state=state,
        deadline=1200,
        api_id=API_ID,
        baseline_version=1,
        candidate_version=2,
    )


def test_deployment_mismatch_blocks_worker():
    w = make_worker()

    context = {
        "deployment_id": DEPLOYMENT_ID,
        "chain_id": "31337",
        "governance_address": GOVERNANCE,
        "registry_address": "0x" + "ff" * 20,
    }

    with patch(
        "backend.app.services.notifier.worker.DeploymentRepository"
    ) as repository_class:
        repository_class.return_value.require_active.return_value = (
            context
        )

        with pytest.raises(
            DependencyPending,
            match="DEPLOYMENT_CONTRACT_MISMATCH",
        ):
            w._active()

    w.smtp.send.assert_not_called()
    w.git.publish_baseline.assert_not_called()
    w.git.publish_proposal.assert_not_called()


def test_proposal_rejected_before_smtp_is_cancelled():
    w = make_worker()
    w._active = Mock()
    w._notice_result = Mock()

    row = notification_row()

    w.chain.get_proposal.side_effect = [
        proposal(ProposalState.PENDING),
        proposal(ProposalState.REJECTED),
    ]

    w.sources.verified_pr_url.return_value = PR_URL
    w.sources.api_name.return_value = "orders-api"

    with patch(
        "backend.app.services.notifier.worker.IdentityRepository"
    ) as identity_class:
        identity_class.return_value.get_active_contact.return_value = {
            "email": row["recipient_email"]
        }

        w._send_notification(row)

    w.notifications.build_message.assert_called_once()
    w.smtp.send.assert_not_called()

    w._notice_result.assert_called_once_with(
        row["notification_id"],
        status="CANCELLED",
        code="WINDOW_NOT_ACTIVE",
    )


def test_changed_pr_head_is_rejected():
    w = make_worker()

    spec = Mock()
    spec.branch = "proposals/example/12"

    publication = {
        "status": "PR_OPEN",
        "pull_request_number": 12,
        "commit_sha": COMMIT,
        "base_commit_sha": BASE_COMMIT,
        "pull_request_url": PR_URL,
        "merge_commit_sha": None,
    }

    remote_pr = {
        "number": 12,
        "html_url": PR_URL,
        "state": "open",
        "merged_at": None,
        "base": {
            "ref": "main",
            "repo": {"full_name": "example/specs"},
        },
        "head": {
            "ref": spec.branch,
            "sha": "c" * 40,  # Diverso da COMMIT.
            "repo": {"full_name": "example/specs"},
        },
    }

    w.git.git.pull_request.return_value = remote_pr

    w.git._verify_pr.side_effect = (
        lambda pr, branch, sha:
        GitPublisher._verify_pr(w.git, pr, branch, sha)
    )

    with pytest.raises(PublicationError) as exc_info:
        w._verify_recorded_publication(
            spec,
            publication,
        )

    assert exc_info.value.code == "GITHUB_PR_MISMATCH"

    w.git._verify_files.assert_not_called()


def test_uncertain_git_outcome_never_retries_automatically():
    w = make_worker()

    w._run_git = Mock(
        side_effect=GitHubError(
            "GITHUB_OUTCOME_UNKNOWN",
            "Remote Git write outcome is uncertain",
        )
    )
    w._task_result = Mock()

    task_id = str(uuid4())

    w._run_task(
        {
            "task_id": task_id,
            "task_type": "PUBLISH_PROPOSAL",
            "api_id": API_ID,
            "proposal_id": "12",
        },
        chain_time=1000,
    )

    w._task_result.assert_called_once()

    kwargs = w._task_result.call_args.kwargs

    assert kwargs["status"] == "FAILED"
    assert kwargs["code"] == "GITHUB_OUTCOME_UNKNOWN"
    assert kwargs["attempted"] is True
