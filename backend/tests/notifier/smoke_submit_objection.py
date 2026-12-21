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
    parser.add_argument("--proposal-id", type=int, required=True)
    parser.add_argument(
        "--submit",
        action="store_true",
        help="Submit the consumer objection on Hardhat",
    )
    args = parser.parse_args()

    if args.proposal_id <= 0:
        raise ValueError("Invalid proposal ID")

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

    accounts = web3.eth.accounts

    if len(accounts) < 3:
        raise RuntimeError(
            "At least three Hardhat accounts required"
        )

    consumer = accounts[2]

    proposal = chain.get_proposal(args.proposal_id)

    if not proposal.exists:
        raise RuntimeError("Proposal not found")

    if proposal.state.name != "PENDING":
        raise RuntimeError(
            f"Expected PENDING, found {proposal.state.name}"
        )

    if not proposal.has_breaking:
        raise RuntimeError("Expected a breaking proposal")

    eligible = chain.is_eligible_consumer(
        args.proposal_id,
        consumer,
    )

    already_objected = chain.has_objected(
        args.proposal_id,
        consumer,
    )

    latest_block = web3.eth.get_block("latest")
    timestamp = int(latest_block["timestamp"])

    print("Proposal ID:", args.proposal_id)
    print("State:", proposal.state.name)
    print("Consumer:", consumer)
    print("Eligible:", eligible)
    print("Already objected:", already_objected)
    print(
        "Eligible consumers:",
        proposal.eligible_consumer_count,
    )
    print(
        "Objection threshold:",
        proposal.objection_threshold,
    )
    print("Current objections:", proposal.objection_count)
    print("Deadline:", proposal.deadline)
    print("Current timestamp:", timestamp)

    if not eligible:
        raise RuntimeError(
            "Consumer is not eligible for this proposal"
        )

    if already_objected:
        raise RuntimeError(
            "Consumer has already objected"
        )

    if timestamp >= proposal.deadline:
        raise RuntimeError(
            "Objection window is already closed"
        )

    if (
        proposal.eligible_consumer_count != 1
        or proposal.objection_threshold != 1
        or proposal.objection_count != 0
    ):
        raise RuntimeError(
            "Unexpected consumer snapshot or threshold"
        )

    if not args.submit:
        print("\nOBJECTION PRECHECK: PASSED")
        print("No blockchain writes performed.")
        return

    governance = web3.eth.contract(
        address=manifest.governance.address,
        abi=list(manifest.governance.abi),
    )

    tx_hash = governance.functions.submitObjection(
        args.proposal_id
    ).transact({"from": consumer})

    receipt = web3.eth.wait_for_transaction_receipt(
        tx_hash,
        timeout=30,
    )

    if receipt.status != 1:
        raise RuntimeError("Objection transaction reverted")

    updated = chain.get_proposal(args.proposal_id)

    if (
        updated.state.name != "PENDING"
        or updated.objection_count != 1
        or not chain.has_objected(
            args.proposal_id,
            consumer,
        )
    ):
        raise RuntimeError(
            "Objection not correctly recorded on-chain"
        )

    print("\nOBJECTION SUBMISSION: PASSED")
    print("Proposal state:", updated.state.name)
    print("Objections:", updated.objection_count)
    print(
        "Threshold reached:",
        updated.objection_count
        >= updated.objection_threshold,
    )
    print("Transaction:", Web3.to_hex(tx_hash))


if __name__ == "__main__":
    main()
