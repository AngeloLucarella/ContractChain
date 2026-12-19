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
    NotaryKeyStatus,
    ProposalState,
    RpcConnectionError,
    RpcTimeoutError,
    load_deployment_manifest,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
BLOCKCHAIN_ROOT = REPO_ROOT / "blockchain"
MANIFEST_PATH = BLOCKCHAIN_ROOT / "deployments" / "default" / "governance.manifest.json"


def _make_manifest(tmp_path: Path) -> Path:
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
    abi_dir.mkdir(parents=True)
    (abi_dir / "APIGovernance.json").write_text(json.dumps(gov_abi), encoding="utf-8")
    (abi_dir / "ConsumerDependencyRegistry.json").write_text(
        json.dumps(reg_abi), encoding="utf-8"
    )

    gov_addr = "0xe7f1725e7734ce288f8367e1bb143e90bb3f0512"
    reg_addr = "0x5fbdb2315678afecb367f032d93f642f64180aa3"
    manifest = {
        "networkName": "default",
        "chainId": 31337,
        "blockNumber": "3",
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


def _make_mock_web3(chain_id_getter) -> MagicMock:
    class _FakeEth:
        def __init__(self) -> None:
            self.contract = MagicMock(return_value=MagicMock())
            self.get_code = MagicMock(return_value=b"\x00")
            self.get_block = MagicMock()
            self.get_logs = MagicMock(return_value=[])

        @property
        def chain_id(self) -> int:
            return chain_id_getter()

    w3 = MagicMock()
    w3.eth = _FakeEth()
    return w3


def test_load_repo_manifest_if_present():
    if not MANIFEST_PATH.exists():
        pytest.skip("Manifest del repository non presente nel percorso atteso.")
    manifest = load_deployment_manifest(MANIFEST_PATH, blockchain_root=BLOCKCHAIN_ROOT)
    assert manifest.chain_id == 31337
    assert manifest.governance.address == Web3.to_checksum_address(
        "0xe7f1725e7734ce288f8367e1bb143e90bb3f0512"
    )
    assert manifest.registry.address == Web3.to_checksum_address(
        "0x5fbdb2315678afecb367f032d93f642f64180aa3"
    )


def test_verify_context_chain_id_mismatch(tmp_path: Path):
    manifest_path = _make_manifest(tmp_path)
    manifest = load_deployment_manifest(manifest_path, blockchain_root=tmp_path)

    w3 = _make_mock_web3(lambda: 1)
    adapter = BlockchainAdapter(w3, manifest)
    with pytest.raises(ManifestError):
        adapter.verify_context()


def test_rpc_timeout_and_connection_errors(tmp_path: Path):
    manifest_path = _make_manifest(tmp_path)
    manifest = load_deployment_manifest(manifest_path, blockchain_root=tmp_path)

    def raise_timeout():
        raise TimeoutError("timeout")

    w3 = _make_mock_web3(raise_timeout)
    adapter = BlockchainAdapter(w3, manifest)
    with pytest.raises(RpcTimeoutError):
        adapter.get_chain_id()

    def raise_rpc():
        raise Web3RPCError("rpc down")

    w3 = _make_mock_web3(raise_rpc)
    adapter = BlockchainAdapter(w3, manifest)
    with pytest.raises(RpcConnectionError):
        adapter.get_chain_id()


def test_enums_values():
    assert ProposalState.PENDING == 0
    assert ProposalState.APPROVED == 1
    assert ProposalState.REJECTED == 2
    assert NotaryKeyStatus.UNREGISTERED == 0
    assert NotaryKeyStatus.ACTIVE == 2
