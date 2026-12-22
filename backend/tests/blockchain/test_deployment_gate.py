from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from contractchain_gate import (
    DeploymentGate,
    GateAuthorizationError,
    GateConfig,
    GateConfigError,
    GateManifestError,
    GateOpenApiError,
    GateRpcError,
    derive_api_id,
    derive_api_id_hex,
    extract_app_openapi_hash,
    gate_lifespan,
)


class _FakeReader:
    def __init__(
        self,
        *,
        chain_id: int = 31337,
        code: bytes = b"\x60\x80",
        authorized: bool = True,
        fail_chain_id: Exception | None = None,
        fail_code: Exception | None = None,
        fail_auth: Exception | None = None,
        delay_seconds: float = 0.0,
    ) -> None:
        self._chain_id = chain_id
        self._code = code
        self._authorized = authorized
        self._fail_chain_id = fail_chain_id
        self._fail_code = fail_code
        self._fail_auth = fail_auth
        self._delay_seconds = delay_seconds

    def get_chain_id(self) -> int:
        if self._delay_seconds:
            time.sleep(self._delay_seconds)
        if self._fail_chain_id is not None:
            raise self._fail_chain_id
        return self._chain_id

    def get_code(self, address: str) -> bytes:
        del address
        if self._fail_code is not None:
            raise self._fail_code
        return self._code

    def is_release_authorized(self, api_id: bytes, version: int, openapi_hash_hex: str) -> bool:
        del api_id, version, openapi_hash_hex
        if self._fail_auth is not None:
            raise self._fail_auth
        return self._authorized


def _write_manifest(tmp_path: Path, *, chain_id: int = 31337) -> Path:
    abi_dir = tmp_path / "abi"
    abi_dir.mkdir(parents=True, exist_ok=True)
    abi_path = abi_dir / "APIGovernance.json"
    abi_path.write_text(
        json.dumps(
            [
                {
                    "type": "function",
                    "name": "isReleaseAuthorized",
                    "stateMutability": "view",
                    "inputs": [
                        {"name": "apiId", "type": "bytes32"},
                        {"name": "version", "type": "uint256"},
                        {"name": "openApiHash", "type": "bytes32"},
                    ],
                    "outputs": [{"name": "", "type": "bool"}],
                }
            ]
        ),
        encoding="utf-8",
    )
    manifest_path = tmp_path / "governance.manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "networkName": "localhost",
                "chainId": chain_id,
                "governance": {
                    "address": "0xe7f1725e7734ce288f8367e1bb143e90bb3f0512",
                    "abiPath": "abi/APIGovernance.json",
                },
            }
        ),
        encoding="utf-8",
    )
    return manifest_path


def _make_app(title: str = "Payments API") -> FastAPI:
    app = FastAPI(title=title, version="1.0.0")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


def test_derive_api_id_deterministic_and_checksum_invariant() -> None:
    lower_provider = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"
    checksum_provider = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"
    assert derive_api_id(lower_provider, "payments-api") == derive_api_id(
        checksum_provider, "payments-api"
    )
    hex_id = derive_api_id_hex(checksum_provider, "payments-api")
    assert hex_id.startswith("0x") and len(hex_id) == 66


def test_config_validation_rejects_invalid_values(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    with pytest.raises(GateConfigError):
        GateConfig(
            provider_address="not-an-address",
            api_slug="payments-api",
            version=1,
            manifest_path=manifest,
            rpc_url="http://127.0.0.1:8545",
        )
    with pytest.raises(GateConfigError):
        GateConfig(
            provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
            api_slug="Invalid_Slug",
            version=1,
            manifest_path=manifest,
            rpc_url="http://127.0.0.1:8545",
        )
    with pytest.raises(GateConfigError):
        GateConfig(
            provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
            api_slug="payments-api",
            version=0,
            manifest_path=manifest,
            rpc_url="http://127.0.0.1:8545",
        )


def test_gate_approved_and_lifespan_sets_ready(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    cfg = GateConfig(
        provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
        api_slug="payments-api",
        version=1,
        manifest_path=manifest,
        rpc_url="http://127.0.0.1:8545",
    )
    gate = DeploymentGate(cfg, reader_factory=lambda _cfg, _m: _FakeReader(authorized=True))
    app = FastAPI(title="Payments API", version="1.0.0", lifespan=gate_lifespan(gate))

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        assert gate.is_ready is True
        assert gate.last_result is not None
        assert gate.last_result.authorized is True
        assert gate.last_result.runtime_hash_hex == extract_app_openapi_hash(app)


def test_gate_rejects_unauthorized_release_fail_closed(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    cfg = GateConfig(
        provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
        api_slug="payments-api",
        version=1,
        manifest_path=manifest,
        rpc_url="http://127.0.0.1:8545",
    )
    gate = DeploymentGate(cfg, reader_factory=lambda _cfg, _m: _FakeReader(authorized=False))
    app = _make_app()
    with pytest.raises(GateAuthorizationError):
        gate.verify_app(app)
    assert gate.is_ready is False


def test_gate_rejects_chain_id_mismatch_and_missing_bytecode(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path, chain_id=31337)
    cfg = GateConfig(
        provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
        api_slug="payments-api",
        version=1,
        manifest_path=manifest,
        rpc_url="http://127.0.0.1:8545",
    )
    gate_wrong_chain = DeploymentGate(
        cfg, reader_factory=lambda _cfg, _m: _FakeReader(chain_id=1, authorized=True)
    )
    with pytest.raises(GateAuthorizationError, match="chainId"):
        gate_wrong_chain.verify_app(_make_app())

    gate_no_code = DeploymentGate(
        cfg, reader_factory=lambda _cfg, _m: _FakeReader(code=b"", authorized=True)
    )
    with pytest.raises(GateAuthorizationError, match="bytecode"):
        gate_no_code.verify_app(_make_app())


def test_gate_propagates_rpc_error_and_budget_timeout(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    cfg = GateConfig(
        provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
        api_slug="payments-api",
        version=1,
        manifest_path=manifest,
        rpc_url="http://127.0.0.1:8545",
        total_budget_seconds=0.01,
    )
    gate_rpc_down = DeploymentGate(
        cfg,
        reader_factory=lambda _cfg, _m: _FakeReader(
            fail_chain_id=GateRpcError("RPC unreachable")
        ),
    )
    with pytest.raises(GateRpcError):
        gate_rpc_down.verify_app(_make_app())
    assert gate_rpc_down.is_ready is False

    gate_timeout = DeploymentGate(
        cfg,
        reader_factory=lambda _cfg, _m: _FakeReader(delay_seconds=0.03, authorized=True),
    )
    with pytest.raises(GateRpcError, match="Budget"):
        gate_timeout.verify_app(_make_app())


def test_gate_manifest_and_openapi_errors(tmp_path: Path) -> None:
    missing_manifest = tmp_path / "missing.json"
    cfg = GateConfig(
        provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
        api_slug="payments-api",
        version=1,
        manifest_path=missing_manifest,
        rpc_url="http://127.0.0.1:8545",
    )
    gate = DeploymentGate(cfg, reader_factory=lambda _cfg, _m: _FakeReader())
    with pytest.raises(GateManifestError):
        gate.verify_app(_make_app())

    manifest = _write_manifest(tmp_path)
    cfg_ok = GateConfig(
        provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
        api_slug="payments-api",
        version=1,
        manifest_path=manifest,
        rpc_url="http://127.0.0.1:8545",
    )
    gate_ok = DeploymentGate(cfg_ok, reader_factory=lambda _cfg, _m: _FakeReader())

    class _BrokenApp:
        def openapi(self) -> dict[str, object]:
            return {"openapi": "3.1.0"}

    with pytest.raises(GateOpenApiError):
        gate_ok.verify_app(_BrokenApp())


def test_gate_rejects_tampered_runtime_openapi_hash(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)
    cfg = GateConfig(
        provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
        api_slug="payments-api",
        version=1,
        manifest_path=manifest,
        rpc_url="http://127.0.0.1:8545",
    )
    app_v1 = _make_app("Payments API v1")
    expected_hash_v1 = extract_app_openapi_hash(app_v1)

    class _HashAwareReader(_FakeReader):
        def is_release_authorized(self, api_id: bytes, version: int, openapi_hash_hex: str) -> bool:
            del api_id, version
            return openapi_hash_hex == expected_hash_v1

    gate = DeploymentGate(cfg, reader_factory=lambda _cfg, _m: _HashAwareReader())
    assert gate.verify_app(app_v1).authorized is True

    app_tampered = _make_app("Payments API v1")

    @app_tampered.post("/refund")
    def refund() -> dict[str, str]:
        return {"status": "refunded"}

    with pytest.raises(GateAuthorizationError):
        gate.verify_app(app_tampered)
    assert gate.is_ready is False


def test_readyz_endpoint_and_structured_log_event(tmp_path: Path) -> None:
    from contractchain_gate import create_readyz_router, format_gate_event

    manifest = _write_manifest(tmp_path)
    cfg = GateConfig(
        provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
        api_slug="payments-api",
        version=1,
        manifest_path=manifest,
        rpc_url="http://127.0.0.1:8545",
    )
    gate = DeploymentGate(cfg, reader_factory=lambda _cfg, _m: _FakeReader(authorized=True))
    app = FastAPI(title="Payments API", version="1.0.0", lifespan=gate_lifespan(gate))
    app.include_router(create_readyz_router(gate))

    with TestClient(app) as client:
        resp = client.get("/readyz")
        assert resp.status_code == 200
        body = resp.json()
        assert body["ready"] is True
        assert body["version"] == 1

    raw_event = format_gate_event("startup_verification", status="approved", gate=gate)
    parsed = json.loads(raw_event)
    assert parsed["event"] == "startup_verification"
    assert parsed["ready"] is True


def test_gate_reuse_across_distinct_service_releases(tmp_path: Path) -> None:
    manifest = _write_manifest(tmp_path)

    cfg_v1 = GateConfig(
        provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
        api_slug="payments-api",
        version=1,
        manifest_path=manifest,
        rpc_url="http://127.0.0.1:8545",
    )
    cfg_v2 = GateConfig(
        provider_address="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
        api_slug="payments-api",
        version=2,
        manifest_path=manifest,
        rpc_url="http://127.0.0.1:8545",
    )

    gate_v1 = DeploymentGate(cfg_v1, reader_factory=lambda _cfg, _m: _FakeReader(authorized=True))
    gate_v2 = DeploymentGate(cfg_v2, reader_factory=lambda _cfg, _m: _FakeReader(authorized=True))

    app_v1 = _make_app("Payments v1")
    app_v2 = _make_app("Payments v2")

    res_v1 = gate_v1.verify_app(app_v1)
    res_v2 = gate_v2.verify_app(app_v2)

    assert res_v1.api_id_hex == res_v2.api_id_hex
    assert res_v1.version == 1 and res_v2.version == 2
    assert res_v1.runtime_hash_hex != res_v2.runtime_hash_hex


def test_gate_reads_real_deployment_manifest_format(tmp_path: Path) -> None:
    from contractchain_gate.blockchain_client import load_gate_manifest

    abi_dir = tmp_path / "abi"
    abi_dir.mkdir()

    (abi_dir / "APIGovernance.json").write_text(
        json.dumps([
            {
                "type": "function",
                "name": "isReleaseAuthorized",
                "stateMutability": "view",
                "inputs": [
                    {"name": "apiId", "type": "bytes32"},
                    {"name": "version", "type": "uint256"},
                    {"name": "openApiHash", "type": "bytes32"},
                ],
                "outputs": [{"name": "", "type": "bool"}],
            }
        ]),
        encoding="utf-8",
    )

    address = "0xe7f1725e7734ce288f8367e1bb143e90bb3f0512"

    manifest_path = tmp_path / "governance.manifest.json"
    manifest_path.write_text(
        json.dumps({
            "networkName": "localhost",
            "chainId": 31337,
            "contracts": {
                "apiGovernance": {
                    "address": address,
                    "deployTxHash": "n/a-viem-deployContract",
                    "bindTxHash": "0x" + "1" * 64,
                }
            },
            "abiFiles": {
                "apiGovernance": "deployments/localhost/abi/APIGovernance.json"
            },
        }),
        encoding="utf-8",
    )

    manifest = load_gate_manifest(manifest_path)

    assert manifest.network_name == "localhost"
    assert manifest.chain_id == 31337
    assert manifest.governance_address.lower() == address.lower()
    assert any(
        item.get("name") == "isReleaseAuthorized"
        for item in manifest.governance_abi
    )
