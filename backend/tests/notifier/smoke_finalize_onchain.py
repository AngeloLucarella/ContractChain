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


def rpc(web3, method, params):
    result = web3.provider.make_request(method, params)

    if "error" in result:
        raise RuntimeError(
            f"{method} failed: {result['error']}"
        )

    return result.get("result")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--proposal-id",
        type=int,
        required=True,
    )

    parser.add_argument(
        "--finalize",
        action="store_true",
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

    if web3.eth.chain_id != 31337:
        raise RuntimeError("Local Hardhat required")

    governance = web3.eth.contract(
        address=manifest.governance.address,
        abi=list(manifest.governance.abi),
    )

    proposal = chain.get_proposal(args.proposal_id)

    if not proposal.exists:
        raise RuntimeError("Proposal not found")

    print("Proposal ID:", args.proposal_id)
    print("State:", proposal.state.name)
    print("Deadline:", proposal.deadline)
    print(
        "Eligible consumers:",
        proposal.eligible_consumer_count,
    )
    print(
        "Objections:",
        proposal.objection_count,
    )
    print(
        "Objection threshold:",
        proposal.objection_threshold,
    )

    if not args.finalize:
        print("\nFINALIZATION PRECHECK: PASSED")
        print("No blockchain writes performed.")
        return

    if proposal.state.name != "PENDING":
        raise RuntimeError(
            "Proposal is not Pending; do not finalize again"
        )

    latest = chain.get_latest_block()
    seconds = max(
        0,
        proposal.deadline - latest.timestamp + 2,
    )

    if seconds:
        rpc(
            web3,
            "evm_increaseTime",
            [seconds],
        )
        rpc(web3, "evm_mine", [])

    tx_hash = governance.functions.finalizeProposal(
        args.proposal_id
    ).transact({
        "from": web3.eth.accounts[0],
    })

    receipt = web3.eth.wait_for_transaction_receipt(
        tx_hash,
        timeout=30,
    )

    if receipt.status != 1:
        raise RuntimeError(
            "Finalization transaction reverted"
        )

    finalized = chain.get_proposal(args.proposal_id)

    if finalized.state.name not in (
        "APPROVED",
        "REJECTED",
    ):
        raise RuntimeError(
            "Proposal did not reach a final state"
        )

    print("\nON-CHAIN FINALIZATION: PASSED")
    print("Proposal ID:", args.proposal_id)
    print("Final state:", finalized.state.name)
    print("Transaction:", Web3.to_hex(tx_hash))


if __name__ == "__main__":
    main()
