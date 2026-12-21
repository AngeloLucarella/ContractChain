import hashlib
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.api.dependencies import (
    AuthenticatedIdentity,
    RestRuntime,
    get_identity,
)
from backend.app.infrastructure.persistence import (
    ArtifactRepository,
    ArtifactStorage,
    Database,
    DeploymentRepository,
)


ADMIN = "0x" + "12" * 20
PROVIDER = "0x" + "34" * 20
OTHER = "0x" + "56" * 20
GOVERNANCE = "0x" + "ab" * 20
REGISTRY = "0x" + "cd" * 20

DOCUMENT = (
    b'{"info":{"title":"Payments","version":"1"},'
    b'"openapi":"3.1.0","paths":{}}'
)

HASH = "0x" + hashlib.sha256(DOCUMENT).hexdigest()


class FakeRoles:
    def is_admin(self, contract, wallet):
        return contract == "governance" and wallet == ADMIN


class FakeBlockchain:
    def __init__(self):
        self.release_authorized = True

    def get_api(self, api_id):
        return SimpleNamespace(
            exists=True,
            provider=PROVIDER,
        )

    def get_baseline(self, api_id):
        return SimpleNamespace(
            version=1,
            open_api_hash=HASH,
        )

    def get_authorized_release(self, api_id, version):
        return SimpleNamespace(
            authorized=self.release_authorized and version == 1,
            open_api_hash=HASH,
        )

    def get_proposal(self, proposal_id):
        return SimpleNamespace(
            exists=proposal_id == 7,
            provider=PROVIDER,
            api_id="0x" + "11" * 32,
            report_hash=HASH,
            open_api_hash=HASH,
        )

    def is_consumer(self, api_id, consumer):
        return False

    def is_eligible_consumer(self, proposal_id, consumer):
        return False


@pytest.fixture
def environment(tmp_path, monkeypatch):
    storage_path = tmp_path / "artifacts"
    monkeypatch.setenv("ARTIFACTS_PATH", str(storage_path))

    database = Database(tmp_path / "retrieval.db")
    database.initialize()

    deployment_id = str(uuid4())

    with database.transaction() as connection:
        DeploymentRepository(connection).create(
            deployment_id=deployment_id,
            chain_id=31337,
            governance_address=GOVERNANCE,
            registry_address=REGISTRY,
            governance_deployment_block=2,
            registry_deployment_block=1,
            governance_deployment_tx_hash=b"\x11" * 32,
            registry_deployment_tx_hash=b"\x22" * 32,
            governance_deployment_block_hash=b"\x33" * 32,
            registry_deployment_block_hash=b"\x44" * 32,
        )

    storage = ArtifactStorage(storage_path)

    artifact = storage.store(
        deployment_id=deployment_id,
        artifact_type="OPENAPI",
        canonical_bytes=DOCUMENT,
        expected_sha256=HASH,
    )

    with database.transaction() as connection:
        ArtifactRepository(connection).register(artifact)

    blockchain = FakeBlockchain()

    runtime = RestRuntime(
        database=database,
        blockchain=blockchain,
        roles=FakeRoles(),
        deployment_id=deployment_id,
    )

    app = create_app(runtime)

    return app, runtime, blockchain, storage, artifact


def client_for(app, wallet):
    app.dependency_overrides[get_identity] = lambda: (
        AuthenticatedIdentity(
            credential_id=str(uuid4()),
            wallet_address=wallet,
        )
    )
    return TestClient(app)


def test_baseline_returns_exact_canonical_bytes(environment):
    app, _, _, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get(
            "/api/v1/apis/" + "0x" + "11" * 32 + "/baseline"
        )

    assert response.status_code == 200
    assert response.content == DOCUMENT
    assert response.headers["X-Artifact-SHA256"] == HASH
    assert response.headers["Cache-Control"] == "no-store"


def test_release_retrieval(environment):
    app, _, _, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get(
            "/api/v1/apis/" + "0x" + "11" * 32
            + "/versions/1/specification"
        )

    assert response.status_code == 200
    assert response.content == DOCUMENT


def test_unapproved_release_is_not_exposed(environment):
    app, _, blockchain, _, _ = environment
    blockchain.release_authorized = False

    with client_for(app, PROVIDER) as client:
        response = client.get(
            "/api/v1/apis/" + "0x" + "11" * 32
            + "/versions/1/specification"
        )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == (
        "RELEASE_NOT_FOUND"
    )


def test_unauthorized_cannot_retrieve_baseline(environment):
    app, _, _, _, _ = environment

    with client_for(app, OTHER) as client:
        response = client.get(
            "/api/v1/apis/" + "0x" + "11" * 32 + "/baseline"
        )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == (
        "INSUFFICIENT_PERMISSIONS"
    )


def test_provider_can_retrieve_proposal_specification(environment):
    app, _, _, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get(
            "/api/v1/proposals/7/specification"
        )

    assert response.status_code == 200
    assert response.content == DOCUMENT


def test_unknown_proposal_returns_404(environment):
    app, _, _, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get(
            "/api/v1/proposals/999/specification"
        )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == (
        "PROPOSAL_NOT_FOUND"
    )


def test_corrupt_artifact_is_not_returned(environment):
    app, _, _, storage, artifact = environment

    path = storage.root / artifact.relative_path
    path.write_bytes(b'{"tampered":true}')

    with client_for(app, PROVIDER) as client:
        response = client.get(
            "/api/v1/apis/" + "0x" + "11" * 32 + "/baseline"
        )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == (
        "ARTIFACT_INTEGRITY_ERROR"
    )


def test_missing_artifact_returns_503(environment):
    app, _, _, storage, artifact = environment

    (storage.root / artifact.relative_path).unlink()

    with client_for(app, PROVIDER) as client:
        response = client.get(
            "/api/v1/apis/" + "0x" + "11" * 32 + "/baseline"
        )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == (
        "ARTIFACT_UNAVAILABLE"
    )


def test_invalid_analysis_id_returns_422(environment):
    app, _, _, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get("/api/v1/analyses/not-a-uuid")

    assert response.status_code == 422


def test_unknown_analysis_returns_404(environment):
    app, _, _, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get(
            "/api/v1/analyses/" + str(uuid4())
        )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == (
        "ANALYSIS_NOT_FOUND"
    )
