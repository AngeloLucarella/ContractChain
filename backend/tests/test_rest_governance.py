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
    Database,
    DeploymentRepository,
)


PROVIDER = "0x" + "34" * 20
CONSUMER = "0x" + "56" * 20
OTHER = "0x" + "78" * 20
GOVERNANCE = "0x" + "ab" * 20
REGISTRY = "0x" + "cd" * 20
API_ID = "0x" + "11" * 32
BASELINE_HASH = "0x" + "22" * 32
STRATEGY_ID = "0x" + "33" * 32
TX_HASH = "0x" + "44" * 32


class FakeRoles:
    def is_admin(self, contract, wallet):
        return False


class FakeBlockchain:
    def get_api(self, api_id):
        return SimpleNamespace(
            exists=api_id == API_ID,
            api_id=api_id,
            provider=PROVIDER,
            api_name="payments-api",
            latest_approved_version=1,
            latest_approved_hash=BASELINE_HASH,
            pending_proposal_id=0,
        )

    def is_consumer(self, api_id, wallet):
        return api_id == API_ID and wallet == CONSUMER

    def get_consumers(self, api_id):
        return (CONSUMER, OTHER)

    def get_compatibility_policy(self):
        return SimpleNamespace(
            strategy_id=STRATEGY_ID,
            policy_version=1,
        )

    def get_notary_config(self):
        return SimpleNamespace(
            active_notary="0x" + "00" * 20,
            standby_notaries=(CONSUMER, PROVIDER),
        )

    def get_latest_block(self):
        return SimpleNamespace(
            number=12,
            block_hash="0x" + "aa" * 32,
        )

    def get_block_by_number(self, block_number):
        return SimpleNamespace(
            number=block_number,
            block_hash="0x" + "aa" * 32,
        )

    def get_proposal(self, proposal_id):
        return SimpleNamespace(exists=False)


@pytest.fixture
def environment(tmp_path):
    database = Database(tmp_path / "governance-rest.db")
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

        connection.execute(
            """
            INSERT INTO apis (
                deployment_id,api_id,provider_address,
                api_name,latest_approved_version,
                latest_approved_hash,registration_tx_hash,
                registered_at
            )
            VALUES (?,?,?,?,?,?,?,?)
            """,
            (
                deployment_id,
                API_ID,
                PROVIDER,
                "payments-api",
                "1",
                BASELINE_HASH,
                TX_HASH,
                "10",
            ),
        )

        connection.execute(
            """
            INSERT INTO authorized_releases (
                deployment_id,api_id,version,
                openapi_hash,proposal_id,authorization_tx_hash
            )
            VALUES (?,?,?,?,NULL,?)
            """,
            (
                deployment_id,
                API_ID,
                "1",
                BASELINE_HASH,
                TX_HASH,
            ),
        )

    runtime = RestRuntime(
        database=database,
        blockchain=FakeBlockchain(),
        roles=FakeRoles(),
        deployment_id=deployment_id,
    )

    return create_app(runtime), database, deployment_id


def client_for(app, wallet):
    app.dependency_overrides[get_identity] = lambda: (
        AuthenticatedIdentity(
            credential_id=str(uuid4()),
            wallet_address=wallet,
        )
    )
    return TestClient(app)


def test_api_details_are_authoritative(environment):
    app, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get("/api/v1/apis/" + API_ID)

    assert response.status_code == 200
    assert response.json()["apiId"] == API_ID
    assert response.json()["latestApprovedVersion"] == "1"
    assert response.json()["pendingProposalId"] == "0"


def test_api_list_uses_sqlite_projection(environment):
    app, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get("/api/v1/apis")

    assert response.status_code == 200
    body = response.json()
    assert body["pagination"]["total"] == 1
    assert len(body["items"]) == 1
    assert body["sync"]["synchronized"] is False
    assert body["sync"]["lastProcessedBlock"] is None
    assert body["sync"]["latestObservedBlock"] == "12"


def test_unauthorized_list_is_filtered(environment):
    app, _, _ = environment

    with client_for(app, OTHER) as client:
        response = client.get("/api/v1/apis")

    assert response.status_code == 200
    assert response.json()["pagination"]["total"] == 0
    assert response.json()["items"] == []


def test_consumer_has_api_access(environment):
    app, _, _ = environment

    with client_for(app, CONSUMER) as client:
        response = client.get("/api/v1/apis/" + API_ID)

    assert response.status_code == 200


def test_consumer_pagination(environment):
    app, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get(
            "/api/v1/apis/" + API_ID
            + "/consumers?offset=1&limit=1"
        )

    assert response.status_code == 200
    body = response.json()
    assert body["pagination"]["total"] == 2
    assert len(body["items"]) == 1
    assert body["sync"] is None


def test_release_list(environment):
    app, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get(
            "/api/v1/apis/" + API_ID + "/releases"
        )

    assert response.status_code == 200
    body = response.json()
    assert body["pagination"]["total"] == 1
    assert body["items"][0]["version"] == "1"


def test_policy_is_read_from_blockchain(environment):
    app, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get("/api/v1/governance/policy")

    assert response.status_code == 200
    assert response.json() == {
        "strategyId": STRATEGY_ID,
        "policyVersion": "1",
    }


def test_revoked_active_notary_is_null(environment):
    app, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get("/api/v1/governance/notaries")

    assert response.status_code == 200
    body = response.json()
    assert body["activeNotary"] is None
    assert body["standbyNotaries"] == sorted([
        CONSUMER, PROVIDER,
    ])


def test_invalid_pagination_rejected(environment):
    app, _, _ = environment

    with client_for(app, PROVIDER) as client:
        response = client.get("/api/v1/apis?limit=101")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == (
        "VALIDATION_ERROR"
    )
