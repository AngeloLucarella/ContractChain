from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock
import pytest
from web3 import Web3
from web3.exceptions import Web3RPCError

from backend.app.infrastructure.blockchain import (
    BlockchainAdapter,
    ManifestError,
    RpcConnectionError,
    RpcTimeoutError,
    load_deployment_manifest,
)


def _write_valid_manifest(tmp_path: Path) -> Path:
    gov_abi = [
        {
            "type": "function",
            "name": "getRegistryAddress",
            "stateMutability": "view",
            "inputs": [],
            "outputs": [{"name": "", "type": "address"}],
        },
    ]
    reg_abi = [
        {
            "type": "function",
            "name": "getGovernanceAddress",
            "stateMutability": "view",
            "inputs": [],
            "outputs": [{"name": "", "type": "address"}],
        },
    ]
    abi_dir = tmp_path / "abi"
    abi_dir.mkdir(parents=True, exist_ok=True)
    (abi_dir / "APIGovernance.json").write_text(json.dumps(gov_abi), encoding="utf-8")
    (abi_dir / "ConsumerDependencyRegistry.json").write_text(
        json.dumps(reg_abi), encoding="utf-8"
    )

    gov_addr = "0xe7f1725e7734ce288f8367e1bb143e90bb3f0512"
    reg_addr = "0x5fbdb2315678afecb367f032d93f642f64180aa3"
    manifest = {
        "networkName": "localhost",
        "chainId": 31337,
        "blockNumber": "1",
        "eip712Domain": {
            "name": "ContractChain",
            "version": "1",
            "chainId": 31337,
            "verifyingContract": gov_addr,
        },
        "config": {
            "maxStandbyNotaries": "2",
            "maxApiNameLength": "64",
        },
        "contracts": {
            "consumerDependencyRegistry": {"address": reg_addr},
            "apiGovernance": {"address": gov_addr},
        },
        "abiFiles": {
            "apiGovernance": "abi/APIGovernance.json",
            "consumerDependencyRegistry": "abi/ConsumerDependencyRegistry.json",
        },
    }
    manifest_file = tmp_path / "governance.manifest.json"
    manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_file


def _make_eth_mock(*, chain_id: int = 31337, code: bytes = b"\x60\x00", logs=None):
    contract_mock = MagicMock()

    class _FakeEth:
        def __init__(self) -> None:
            self.contract = MagicMock(return_value=contract_mock)
            self.get_code = MagicMock(return_value=code)
            self.get_block = MagicMock()
            self.get_logs = MagicMock(return_value=[] if logs is None else logs)

        @property
        def chain_id(self) -> int:
            return chain_id

    w3 = MagicMock()
    w3.eth = _FakeEth()
    return w3, contract_mock


def test_manifest_missing_abi_raises(tmp_path: Path):
    manifest_path = _write_valid_manifest(tmp_path)
    (tmp_path / "abi" / "APIGovernance.json").unlink()

    with pytest.raises((ManifestError, FileNotFoundError, OSError)):
        load_deployment_manifest(manifest_path, blockchain_root=tmp_path)


def test_manifest_corrupt_json_raises(tmp_path: Path):
    manifest_path = _write_valid_manifest(tmp_path)
    manifest_path.write_text("{not valid json", encoding="utf-8")

    with pytest.raises((ManifestError, json.JSONDecodeError, ValueError)):
        load_deployment_manifest(manifest_path, blockchain_root=tmp_path)


def test_verify_context_missing_bytecode_raises(tmp_path: Path):
    manifest_path = _write_valid_manifest(tmp_path)
    manifest = load_deployment_manifest(manifest_path, blockchain_root=tmp_path)

    w3, _ = _make_eth_mock(chain_id=31337, code=b"")
    adapter = BlockchainAdapter(w3, manifest)
    with pytest.raises(ManifestError):
        adapter.verify_context()


def test_get_logs_inverted_range_does_not_crash_mock(tmp_path: Path):
    manifest_path = _write_valid_manifest(tmp_path)
    manifest = load_deployment_manifest(manifest_path, blockchain_root=tmp_path)

    w3, _ = _make_eth_mock(logs=[])
    adapter = BlockchainAdapter(w3, manifest)
    logs = adapter.get_logs(10, 5)
    assert isinstance(logs, tuple)
    assert w3.eth.get_logs.called


def test_os_error_maps_to_rpc_connection_error(tmp_path: Path):
    manifest_path = _write_valid_manifest(tmp_path)
    manifest = load_deployment_manifest(manifest_path, blockchain_root=tmp_path)

    w3, _ = _make_eth_mock()
    w3.eth.get_logs = MagicMock(side_effect=OSError("connection refused"))
    adapter = BlockchainAdapter(w3, manifest)
    with pytest.raises(RpcConnectionError):
        adapter.get_logs(0, 1)


def test_adapter_exposes_expected_readonly_interface(tmp_path: Path):
    manifest_path = _write_valid_manifest(tmp_path)
    manifest = load_deployment_manifest(manifest_path, blockchain_root=tmp_path)

    w3, _ = _make_eth_mock()
    adapter = BlockchainAdapter(w3, manifest)

    expected_methods = (
        "verify_context",
        "get_chain_id",
        "get_latest_block",
        "get_block_by_number",
        "get_compatibility_policy",
        "get_notary_config",
        "get_logs",
    )
    for name in expected_methods:
        assert callable(getattr(adapter, name, None)), f"Metodo mancante: {name}"
