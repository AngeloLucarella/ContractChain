from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4
from backend.app.services.notifier.sources import PublicationSources


def test_pr_body_contains_governance_metadata():
    deployment_id = str(uuid4())

    row = {
        "deadline": "1200",
        "has_breaking": 1,
        "breaking_changes": 2,
        "non_breaking_changes": 3,
        "unknown_changes": 1,
    }

    connection = MagicMock()
    connection.execute.return_value.fetchone.return_value = row

    database = MagicMock()
    database.connection.return_value.__enter__.return_value = (
        connection
    )

    sources = PublicationSources(
        database=database,
        storage=MagicMock(),
        deployment_id=deployment_id,
        publisher=MagicMock(),
        frontend_base_url="http://localhost:5173",
    )

    spec = SimpleNamespace(
        deployment_id=deployment_id,
        proposal_id=12,
        api_id="0x" + "11" * 32,
        provider="0x" + "22" * 20,
        baseline_version=1,
        baseline_hash="0x" + "33" * 32,
        version=2,
        openapi_hash="0x" + "44" * 32,
        report_hash="0x" + "55" * 32,
        attestation_digest="0x" + "66" * 32,
        strategy_id="0x" + "77" * 32,
        policy_version=1,
    )

    body = sources.pr_body(spec)

    assert "Proposal #12" in body or "proposal #12" in body
    assert "Breaking changes: 2" in body
    assert "Non-breaking changes: 3" in body
    assert "Unknown changes: 1" in body
    assert "Policy version: 1" in body
    assert "Deadline: 1970-01-01 00:20:00 UTC" in body
    assert deployment_id in body
    assert spec.report_hash in body
    assert "GitHub reviews do not constitute objections" in body
