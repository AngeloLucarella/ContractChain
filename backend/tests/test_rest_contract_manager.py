from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.api.dependencies import RestRuntime
from backend.app.infrastructure.persistence import (
    Database, DeploymentRepository, IdentityRepository,
)


ADMIN = "0x" + "12" * 20
PROVIDER = "0x" + "34" * 20
GOVERNANCE = "0x" + "ab" * 20
REGISTRY = "0x" + "cd" * 20

OPENAPI = (
    b'{"openapi":"3.1.0",'
    b'"info":{"title":"Payments","version":"1"},'
    b'"paths":{}}'
)


class FakeRoles:
    def is_admin(self, contract, wallet):
        return contract == "governance" and wallet == ADMIN


class FakeBlockchain:
    def __init__(self):
        self.registered = False

    def api_exists(self, api_id):
        return self.registered


@pytest.fixture
def environment(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "ARTIFACTS_PATH",
        str(tmp_path / "artifacts"),
    )

    db = Database(tmp_path / "contracts.db")
    db.initialize()

    deployment_id = str(uuid4())

    with db.transaction() as connection:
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
        key = identities.issue_credential(ADMIN).api_key

    blockchain = FakeBlockchain()

    runtime = RestRuntime(
        database=db,
        blockchain=blockchain,
        roles=FakeRoles(),
        deployment_id=deployment_id,
    )

    return runtime, blockchain, key


def request(client, key, *, idempotency_key, raw=OPENAPI):
    return client.post(
        "/api/v1/baselines/prepare",
        headers={
            "Authorization": f"Bearer {key}",
            "Idempotency-Key": idempotency_key,
        },
        data={
            "provider": PROVIDER,
            "apiName": "payments-api",
        },
        files={
            "file": (
                "payments.json",
                raw,
                "application/json",
            )
        },
    )


def test_baseline_preparation(environment):
    runtime, _, key = environment

    with TestClient(create_app(runtime)) as client:
        response = request(
            client,
            key,
            idempotency_key=str(uuid4()),
        )

    assert response.status_code == 201
    body = response.json()
    assert body["provider"] == PROVIDER
    assert body["baselineVersion"] == "1"
    assert body["apiId"].startswith("0x")
    assert len(body["baselineHash"]) == 66


def test_idempotent_replay(environment):
    runtime, blockchain, key = environment
    identifier = str(uuid4())

    with TestClient(create_app(runtime)) as client:
        original = request(
            client, key, idempotency_key=identifier
        )
        assert original.status_code == 201

        blockchain.registered = True

        replay = request(
            client, key, idempotency_key=identifier
        )

    assert replay.status_code == 201
    assert replay.json() == original.json()


def test_idempotency_key_reuse(environment):
    runtime, _, key = environment
    identifier = str(uuid4())

    with TestClient(create_app(runtime)) as client:
        first = request(
            client, key, idempotency_key=identifier
        )
        second = request(
            client,
            key,
            idempotency_key=identifier,
            raw=OPENAPI + b"\n",
        )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["error"]["code"] == (
        "IDEMPOTENCY_KEY_REUSED"
    )


def test_registered_api_rejected(environment):
    runtime, blockchain, key = environment
    blockchain.registered = True

    with TestClient(create_app(runtime)) as client:
        response = request(
            client,
            key,
            idempotency_key=str(uuid4()),
        )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == (
        "API_ALREADY_REGISTERED"
    )


def test_missing_idempotency_key(environment):
    runtime, _, key = environment

    with TestClient(create_app(runtime)) as client:
        response = client.post(
            "/api/v1/baselines/prepare",
            headers={
                "Authorization": f"Bearer {key}",
            },
            data={
                "provider": PROVIDER,
                "apiName": "payments-api",
            },
            files={
                "file": (
                    "payments.json",
                    OPENAPI,
                    "application/json",
                )
            },
        )

    assert response.status_code == 422
