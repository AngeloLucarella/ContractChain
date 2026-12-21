from __future__ import annotations
import argparse
import hashlib
import os
from pathlib import Path
from uuid import uuid4
from web3 import Web3
from contractchain_openapi import canonicalize
from backend.app.infrastructure.blockchain import (
    BlockchainAdapter,
    load_deployment_manifest,
)
from backend.app.infrastructure.github.client import (
    GitHubClient,
    GitHubConfig,
)
from backend.app.services.notifier.git_publisher import (
    GitPublisher,
    PublicationSpec,
)


ROOT = Path(__file__).resolve().parents[3]
BLOCKCHAIN_ROOT = ROOT / "blockchain"

MANIFEST_PATH = (
    BLOCKCHAIN_ROOT
    / "deployments"
    / "localhost"
    / "governance.manifest.json"
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Register baseline on Hardhat and publish to GitHub",
    )
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")

    if not token:
        raise RuntimeError("GITHUB_TOKEN not configured")

    if not MANIFEST_PATH.is_file():
        raise RuntimeError(
            f"Deployment manifest not found: {MANIFEST_PATH}"
        )

    web3 = Web3(
        Web3.HTTPProvider(
            "http://127.0.0.1:8545",
            request_kwargs={"timeout": 10},
        )
    )

    if not web3.is_connected():
        raise RuntimeError("Hardhat RPC unavailable")

    manifest = load_deployment_manifest(
        MANIFEST_PATH,
        blockchain_root=BLOCKCHAIN_ROOT,
    )

    chain = BlockchainAdapter(web3, manifest)
    chain.verify_context()

    accounts = web3.eth.accounts

    if not accounts:
        raise RuntimeError("No unlocked Hardhat accounts")

    admin = accounts[0]
    provider = accounts[1] if len(accounts) > 1 else admin

    api_name = f"i10-smoke-{uuid4().hex[:12]}"
    deployment_id = str(uuid4())

    document = {
        "openapi": "3.1.0",
        "info": {
            "title": "ContractChain I-10 Smoke API",
            "version": "1.0.0",
        },
        "paths": {
            "/health": {
                "get": {
                    "responses": {
                        "200": {
                            "description": "Service available"
                        }
                    }
                }
            }
        },
    }

    canonical_bytes = canonicalize(document)

    openapi_hash = (
        "0x"
        + hashlib.sha256(canonical_bytes).hexdigest()
    )

    governance = web3.eth.contract(
        address=manifest.governance.address,
        abi=list(manifest.governance.abi),
    )

    api_id = Web3.to_hex(
        governance.functions.computeApiId(
            provider,
            api_name,
        ).call()
    ).lower()

    config = GitHubConfig(
        owner="AngeloLucarella",
        repo="ContractChain-API-Specs",
        token=token,
    )

    spec = PublicationSpec(
        deployment_id=deployment_id,
        api_id=api_id,
        api_name=api_name,
        provider=provider.lower(),
        version=1,
        openapi_hash=openapi_hash,
        canonical_bytes=canonical_bytes,
    )

    print("Repository:", config.full_name)
    print("Hardhat chain ID:", web3.eth.chain_id)
    print("API:", api_name)
    print("Deployment ID:", deployment_id)
    print("OpenAPI hash:", openapi_hash)

    with GitHubClient(config) as github:
        main_before = github.ref("main")

        if main_before is None:
            raise RuntimeError("GitHub main not found")

        print("GitHub main:", main_before)

        if not args.publish:
            print("\nPRECHECK PASSED")
            print("No blockchain transaction performed.")
            print("No GitHub writes performed.")
            print("Use --publish to execute the test.")
            return

        # Hardhat-only governance transaction.
        tx_hash = governance.functions.registerBaseline(
            provider,
            api_name,
            bytes.fromhex(openapi_hash[2:]),
        ).transact({"from": admin})

        receipt = web3.eth.wait_for_transaction_receipt(
            tx_hash,
            timeout=30,
        )

        if receipt.status != 1:
            raise RuntimeError(
                "Baseline registration reverted"
            )

        print("\nBaseline registered on Hardhat")
        print("Transaction:", Web3.to_hex(tx_hash))

        authorized = chain.get_authorized_release(
            api_id,
            1,
        )

        if (
            not authorized.authorized
            or authorized.open_api_hash.lower()
            != openapi_hash
        ):
            raise RuntimeError(
                "On-chain release verification failed"
            )

        publisher = GitPublisher(github, chain)

        result = publisher.publish_baseline(spec)

        if result.status != "BASELINE_PUBLISHED":
            raise RuntimeError(
                f"Unexpected publication: {result.status}"
            )

        if result.commit_sha is None:
            raise RuntimeError("Missing Git commit SHA")

        for path, expected in spec.files().items():
            actual = github.read_file(
                path,
                result.commit_sha,
            )
            if actual != expected:
                raise RuntimeError(
                    f"Git artifact mismatch: {path}"
                )

        if github.ref("main") != result.commit_sha:
            raise RuntimeError(
                "GitHub main does not reference the published commit"
            )

        print("\nGIT PUBLISHER BASELINE: PASSED")
        print("Status:", result.status)
        print("Commit SHA:", result.commit_sha)
        print(
            "Commit URL:",
            f"https://github.com/{config.full_name}/"
            f"commit/{result.commit_sha}",
        )
        print("Verified artifacts:", len(spec.files()))


if __name__ == "__main__":
    main()
