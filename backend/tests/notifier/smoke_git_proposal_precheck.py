from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
from web3 import Web3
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


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--deployment-id", required=True)
    parser.add_argument("--api-id", required=True)

    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN missing")

    web3 = Web3(
        Web3.HTTPProvider("http://127.0.0.1:8545")
    )

    if not web3.is_connected():
        raise RuntimeError("Hardhat unavailable")

    manifest = load_deployment_manifest(
        MANIFEST_PATH,
        blockchain_root=BLOCKCHAIN_ROOT,
    )

    chain = BlockchainAdapter(web3, manifest)
    chain.verify_context()

    config = GitHubConfig(
        owner="AngeloLucarella",
        repo="ContractChain-API-Specs",
        token=token,
    )

    namespace = (
        f"deployments/{args.deployment_id}/"
        f"apis/{args.api_id}"
    )

    with GitHubClient(config) as github:
        main_sha = github.ref("main")

        if main_sha is None:
            raise RuntimeError("GitHub main unavailable")

        raw_metadata = github.read_file(
            f"{namespace}/metadata.json",
            main_sha,
        )

        raw_spec = github.read_file(
            f"{namespace}/versions/1.json",
            main_sha,
        )

        if raw_metadata is None or raw_spec is None:
            raise RuntimeError("Baseline v1 not found")

        metadata = json.loads(raw_metadata)
        document = json.loads(raw_spec)

        from contractchain_openapi import canonicalize

        baseline = PublicationSpec(
            deployment_id=metadata["deploymentId"],
            api_id=metadata["apiId"],
            api_name=metadata["apiName"],
            provider=metadata["provider"],
            version=1,
            openapi_hash=metadata["openApiHash"],
            canonical_bytes=canonicalize(document),
        )

        if (
            baseline.deployment_id != args.deployment_id
            or baseline.api_id != args.api_id
        ):
            raise RuntimeError("Namespace mismatch")

        publisher = GitPublisher(github, chain)

        publisher._verify_authorized(baseline)

        baseline_commit = publisher._find_baseline_commit(
            baseline
        )

        api = chain.get_api(args.api_id)

        if (
            not api.exists
            or api.latest_approved_version != 1
            or api.latest_approved_hash != baseline.openapi_hash
            or api.pending_proposal_id != 0
        ):
            raise RuntimeError(
                "API not ready for a v2 proposal"
            )

        print("\nV2 PRECHECK: PASSED")
        print("API:", baseline.api_name)
        print("Provider:", baseline.provider)
        print("Deployment:", baseline.deployment_id)
        print("API ID:", baseline.api_id)
        print("Baseline hash:", baseline.openapi_hash)
        print("Historical commit:", baseline_commit)
        print("No GitHub or blockchain writes performed.")


if __name__ == "__main__":
    main()
