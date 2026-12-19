from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from backend.app.main import create_app
from backend.app.api.dependencies import RestRuntime
from backend.app.infrastructure.persistence import (
    Database,
    DeploymentRepository,
    IdentityRepository,
)
from backend.app.schemas.rest import (
    IdentityResponse,
    PaginationQuery,
    bytes32_hex,
    positive_uint256_string,
    uint256_string,
)


ADMIN = "0x" + "12" * 20
PROVIDER = "0x" + "34" * 20
GOVERNANCE = "0x" + "ab" * 20
REGISTRY = "0x" + "cd" * 20


class FakeRoles:
    def __init__(self, *, available=True):
        self.available = available

    def is_admin(self, contract, wallet):
        if not self.available:
            raise ConnectionError("RPC unavailable")

        return wallet == ADMIN and contract == "governance"


class FakeBlockchain:
    pass


@pytest.fixture
def environment(tmp_path):
    database = Database(tmp_path / "rest.db")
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

        identities = IdentityRepository(connection)

        identities.create_organization(ADMIN, "Administrator")
        identities.create_organization(PROVIDER, "Provider")

        admin_key = identities.issue_credential(ADMIN).api_key
        provider_key = identities.issue_credential(PROVIDER).api_key

    runtime = RestRuntime(
        database=database,
        blockchain=FakeBlockchain(),
        roles=FakeRoles(),
        deployment_id=deployment_id,
    )

    return database, runtime, admin_key, provider_key


def auth(key):
    return {"Authorization": f"Bearer {key}"}


def test_missing_credentials(environment):
    _, runtime, _, _ = environment

    with TestClient(create_app(runtime)) as client:
        response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == (
        "AUTHENTICATION_REQUIRED"
    )
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_invalid_credentials(environment):
    _, runtime, _, _ = environment

    with TestClient(create_app(runtime)) as client:
        response = client.get(
            "/api/v1/auth/me",
            headers=auth("invalid-key"),
        )

    assert response.status_code == 401


def test_administrator_identity(environment):
    _, runtime, admin_key, _ = environment

    with TestClient(create_app(runtime)) as client:
        response = client.get(
            "/api/v1/auth/me",
            headers=auth(admin_key),
        )

    assert response.status_code == 200
    assert response.json() == {
        "walletAddress": ADMIN,
        "isGovernanceAdmin": True,
        "isRegistryAdmin": False,
    }
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-ID"]


def test_provider_identity(environment):
    _, runtime, _, provider_key = environment

    with TestClient(create_app(runtime)) as client:
        response = client.get(
            "/api/v1/auth/me",
            headers=auth(provider_key),
        )

    assert response.status_code == 200
    assert response.json()["walletAddress"] == PROVIDER
    assert response.json()["isGovernanceAdmin"] is False


def test_revoked_credentials(environment):
    database, runtime, _, provider_key = environment

    with database.transaction() as connection:
        repo = IdentityRepository(connection)

        record = repo.authenticate(provider_key)
        assert record is not None

        repo.revoke_credential(record["credential_id"])

    with TestClient(create_app(runtime)) as client:
        response = client.get(
            "/api/v1/auth/me",
            headers=auth(provider_key),
        )

    assert response.status_code == 401


def test_blockchain_unavailable_fails_closed(environment):
    _, runtime, admin_key, _ = environment

    runtime.roles.available = False

    with TestClient(create_app(runtime)) as client:
        response = client.get(
            "/api/v1/auth/me",
            headers=auth(admin_key),
        )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == (
        "BLOCKCHAIN_UNAVAILABLE"
    )


def test_suspended_deployment_rejected(environment):
    database, runtime, admin_key, _ = environment

    with database.transaction() as connection:
        DeploymentRepository(connection).suspend(
            runtime.deployment_id
        )

    with TestClient(create_app(runtime)) as client:
        response = client.get(
            "/api/v1/auth/me",
            headers=auth(admin_key),
        )

    assert response.status_code == 503


def test_uint256_validation():
    assert uint256_string("0") == "0"
    assert positive_uint256_string("1") == "1"
    assert uint256_string(str(2**256 - 1)) == str(2**256 - 1)

    for invalid in ("01", "-1", str(2**256), "1.0"):
        with pytest.raises(ValueError):
            uint256_string(invalid)


def test_bytes32_validation():
    assert bytes32_hex("0x" + "AB" * 32) == (
        "0x" + "ab" * 32
    )

    with pytest.raises(ValueError):
        bytes32_hex("0x1234")


def test_pagination_validation():
    assert PaginationQuery().limit == 20

    with pytest.raises(ValidationError):
        PaginationQuery(limit=101)

    with pytest.raises(ValidationError):
        PaginationQuery(offset=-1)


def test_identity_response_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        IdentityResponse(
            walletAddress=ADMIN,
            isGovernanceAdmin=False,
            isRegistryAdmin=False,
            apiKey="should-not-be-exposed",
        )


def test_openapi_exposes_bearer_authentication(environment):
    _, runtime, _, _ = environment

    with TestClient(create_app(runtime)) as client:
        schema = client.get("/openapi.json").json()

    assert "/api/v1/auth/me" in schema["paths"]
    assert "ContractChainBearer" in (
        schema["components"]["securitySchemes"]
    )
