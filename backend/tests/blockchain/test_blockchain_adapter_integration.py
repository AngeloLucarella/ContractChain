from __future__ import annotations

import os
from pathlib import Path
import pytest
from web3 import HTTPProvider, Web3

from backend.app.infrastructure.blockchain import (
    BlockchainAdapter,
    load_deployment_manifest,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
BLOCKCHAIN_ROOT = REPO_ROOT / "blockchain"
LOCALHOST_MANIFEST = BLOCKCHAIN_ROOT / "deployments" / "localhost" / "governance.manifest.json"
DEFAULT_MANIFEST = BLOCKCHAIN_ROOT / "deployments" / "default" / "governance.manifest.json"
MANIFEST_PATH = LOCALHOST_MANIFEST if LOCALHOST_MANIFEST.exists() else DEFAULT_MANIFEST
RPC_URL = os.getenv("CONTRACTCHAIN_RPC_URL", "http://127.0.0.1:8545")


@pytest.fixture(scope="module")
def live_adapter() -> BlockchainAdapter:
    if not MANIFEST_PATH.exists():
        pytest.skip("Manifest del repository non presente.")

    w3 = Web3(HTTPProvider(RPC_URL, request_kwargs={"timeout": 5}))
    if not w3.is_connected():
        pytest.skip(f"Nodo Hardhat non raggiungibile su {RPC_URL}.")

    manifest = load_deployment_manifest(MANIFEST_PATH, blockchain_root=BLOCKCHAIN_ROOT)
    adapter = BlockchainAdapter(w3, manifest)
    adapter.verify_context()
    return adapter


def test_integration_context_and_blocks(live_adapter: BlockchainAdapter):
    assert live_adapter.get_chain_id() == live_adapter.manifest.chain_id
    latest = live_adapter.get_latest_block()
    assert latest.number >= 0
    assert latest.block_hash.startswith("0x")

    genesis = live_adapter.get_block_by_number(0)
    assert genesis.number == 0


def test_integration_policy_and_notary_config(live_adapter: BlockchainAdapter):
    policy = live_adapter.get_compatibility_policy()
    assert policy.strategy_id.startswith("0x")
    assert policy.policy_version >= 0

    notary = live_adapter.get_notary_config()
    assert notary.active_notary.startswith("0x")
    assert notary.standby_count == len(notary.standby_notaries)
    assert notary.standby_count <= notary.max_standby_notaries


def test_integration_logs_range(live_adapter: BlockchainAdapter):
    latest = live_adapter.get_latest_block()
    logs = live_adapter.get_logs(0, latest.number)
    assert isinstance(logs, tuple)
