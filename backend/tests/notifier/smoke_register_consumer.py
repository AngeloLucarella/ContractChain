from __future__ import annotations
import argparse
from pathlib import Path
from web3 import Web3
from backend.app.infrastructure.blockchain import (
    BlockchainAdapter,
    load_deployment_manifest,
)


ROOT = Path(__file__).resolve().parents[3]
BLOCKCHAIN_ROOT = ROOT / "blockchain"
MANIFEST_PATH = (
    BLOCKCHAIN_ROOT
    / "deployments"
    / "localhost"
    / "governance.manifest.json"
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-id", required=True)
    parser.add_argument("--register", action="store_true")
    args = parser.parse_args()

    web3 = Web3(
        Web3.HTTPProvider(
            "http://127.0.0.1:8545",
            request_kwargs={"timeout": 10},
        )
    )

    if not web3.is_connected():
        raise RuntimeError("Hardhat unavailable")

    manifest = load_deployment_manifest(
        MANIFEST_PATH,
        blockchain_root=BLOCKCHAIN_ROOT,
    )

    chain = BlockchainAdapter(web3, manifest)
    chain.verify_context()

    if chain.get_chain_id() != 31337:
        raise RuntimeError("Local Hardhat required")

    if not chain.api_exists(args.api_id):
        raise RuntimeError("API not registered")

    api = chain.get_api(args.api_id)

    if (
        api.latest_approved_version != 1
        or api.pending_proposal_id != 0
    ):
        raise RuntimeError(
            "Expected an API at baseline v1 "
            "without pending proposals"
        )

    accounts = web3.eth.accounts

    if len(accounts) < 3:
        raise RuntimeError("At least 3 Hardhat accounts required")

    admin = accounts[0]
    consumer = accounts[2]

    if consumer.lower() == api.provider.lower():
        raise RuntimeError(
            "Provider cannot register as consumer"
        )

    registry = web3.eth.contract(
        address=manifest.registry.address,
        abi=list(manifest.registry.abi),
    )

    existing = chain.get_consumers(args.api_id)

    print("API ID:", args.api_id)
    print("Provider:", api.provider)
    print("Admin:", admin)
    print("Consumer:", consumer)
    print("Existing consumers:", len(existing))

    if not args.register:
        print("\nCONSUMER PRECHECK: PASSED")
        print("No blockchain writes performed.")
        return

    if existing:
        raise RuntimeError(
            "Expected zero consumers before registration"
        )

    tx_hash = registry.functions.registerConsumer(
        bytes.fromhex(args.api_id[2:]),
        consumer,
    ).transact({"from": admin})

    receipt = web3.eth.wait_for_transaction_receipt(
        tx_hash,
        timeout=30,
    )

    if receipt.status != 1:
        raise RuntimeError("Consumer registration failed")

    consumers = chain.get_consumers(args.api_id)

    if len(consumers) != 1 or consumers[0].lower() != consumer.lower():
        raise RuntimeError(
            "Registered consumer does not match expected state"
        )

    print("\nCONSUMER REGISTRATION: PASSED")
    print("Consumer count:", len(consumers))
    print("Transaction:", Web3.to_hex(tx_hash))


if __name__ == "__main__":
    main()
