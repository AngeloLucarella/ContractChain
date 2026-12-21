from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
from contractchain_openapi import canonicalize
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
    PublicationResult,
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


def read_json(github, path, sha):
    raw = github.read_file(path, sha)
    if raw is None:
        raise RuntimeError(f"Missing GitHub file: {path}")
    return json.loads(raw)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--deployment-id", required=True)
    parser.add_argument("--api-id", required=True)
    parser.add_argument("--proposal-id", type=int, required=True)
    parser.add_argument("--pr-number", type=int, required=True)
    parser.add_argument("--merge", action="store_true")
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN missing")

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

    proposal = chain.get_proposal(args.proposal_id)

    if not proposal.exists:
        raise RuntimeError("Proposal not found")

    if proposal.api_id != args.api_id:
        raise RuntimeError("Proposal API mismatch")

    if proposal.state.name != "APPROVED":
        raise RuntimeError(
            f"Proposal must be APPROVED, found {proposal.state.name}"
        )

    namespace = (
        f"deployments/{args.deployment_id}/"
        f"apis/{args.api_id}"
    )

    branch = (
        f"proposals/{args.deployment_id}/"
        f"{args.proposal_id}"
    )

    config = GitHubConfig(
        owner="AngeloLucarella",
        repo="ContractChain-API-Specs",
        token=token,
    )

    with GitHubClient(config) as github:
        main_sha = github.ref("main")
        branch_sha = github.ref(branch)

        if not main_sha or not branch_sha:
            raise RuntimeError("Git refs missing")

        pr = github.pull_request(args.pr_number)

        if pr["state"] != "open" or pr.get("merged_at"):
            raise RuntimeError("Expected an open, unmerged PR")

        if pr["head"]["sha"] != branch_sha:
            raise RuntimeError("PR head differs from branch")

        baseline_meta = read_json(
            github,
            f"{namespace}/metadata.json",
            main_sha,
        )
        baseline_doc = read_json(
            github,
            f"{namespace}/versions/1.json",
            main_sha,
        )

        candidate_meta = read_json(
            github,
            f"{namespace}/metadata.json",
            branch_sha,
        )
        candidate_doc = read_json(
            github,
            f"{namespace}/versions/2.json",
            branch_sha,
        )

        if (
            baseline_meta["version"] != "1"
            or candidate_meta["version"] != "2"
        ):
            raise RuntimeError("Unexpected Git version metadata")

        if (
            baseline_meta["deploymentId"] != args.deployment_id
            or candidate_meta["deploymentId"] != args.deployment_id
            or baseline_meta["apiId"] != args.api_id
            or candidate_meta["apiId"] != args.api_id
        ):
            raise RuntimeError("Git metadata identity mismatch")

        baseline = PublicationSpec(
            deployment_id=args.deployment_id,
            api_id=args.api_id,
            api_name=baseline_meta["apiName"],
            provider=baseline_meta["provider"],
            version=1,
            openapi_hash=baseline_meta["openApiHash"],
            canonical_bytes=canonicalize(baseline_doc),
        )

        candidate = PublicationSpec(
            deployment_id=args.deployment_id,
            api_id=args.api_id,
            api_name=candidate_meta["apiName"],
            provider=candidate_meta["provider"],
            version=2,
            openapi_hash=candidate_meta["openApiHash"],
            canonical_bytes=canonicalize(candidate_doc),
            proposal_id=args.proposal_id,
            baseline_version=int(candidate_meta["baselineVersion"]),
            baseline_hash=candidate_meta["baselineHash"],
            report_hash=candidate_meta["reportHash"],
            strategy_id=candidate_meta["strategyId"],
            policy_version=int(candidate_meta["policyVersion"]),
            attestation_digest=candidate_meta["attestationDigest"],
        )

        publisher = GitPublisher(github, chain)

        baseline_commit = publisher._find_baseline_commit(
            baseline
        )
        publisher._verify_authorized(baseline)
        publisher._verify_proposal(candidate)
        publisher._verify_authorized(candidate)
        publisher._verify_files(candidate, branch_sha)
        publisher._verify_pr(pr, branch, branch_sha)

        if (
            baseline_commit == branch_sha
            or candidate.baseline_hash != baseline.openapi_hash
            or candidate.provider != baseline.provider
            or candidate.api_name != baseline.api_name
        ):
            raise RuntimeError("Baseline/candidate mismatch")

        publication = PublicationResult(
            status="PR_OPEN",
            branch_name=branch,
            base_commit_sha=baseline_commit,
            commit_sha=branch_sha,
            pull_request_number=args.pr_number,
            pull_request_url=pr["html_url"],
        )

        print("Proposal state:", proposal.state.name)
        print("API:", candidate.api_name)
        print("Baseline commit:", baseline_commit)
        print("Candidate commit:", branch_sha)
        print("PR:", pr["html_url"])
        print("GitHub main before:", main_sha)

        if not args.merge:
            print("\nMERGE PRECHECK: PASSED")
            print("No GitHub writes performed.")
            return

        result = publisher.finalize(candidate, publication)

        if result.status != "MERGED":
            raise RuntimeError(
                f"Unexpected result: {result.status}"
            )

        merged_pr = github.pull_request(args.pr_number)

        if not merged_pr.get("merged_at"):
            raise RuntimeError("PR not marked as merged")

        main_after = github.ref("main")

        if not main_after:
            raise RuntimeError("Main unavailable after merge")

        publisher._verify_files(candidate, main_after)

        if main_after == main_sha:
            raise RuntimeError(
                "Main did not advance after merge"
            )

        print("\nGIT PUBLISHER FINALIZATION: PASSED")
        print("Status:", result.status)
        print("Merge commit:", result.merge_commit_sha)
        print("GitHub main after:", main_after)
        print("PR:", merged_pr["html_url"])


if __name__ == "__main__":
    main()
