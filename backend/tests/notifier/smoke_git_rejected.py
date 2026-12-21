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
    parser.add_argument("--close", action="store_true")
    args = parser.parse_args()

    if args.proposal_id <= 0 or args.pr_number <= 0:
        raise ValueError("Invalid proposal or PR number")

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

    if proposal.state.name != "REJECTED":
        raise RuntimeError(
            f"Expected REJECTED, found {proposal.state.name}"
        )

    if proposal.api_id != args.api_id.lower():
        raise RuntimeError("Proposal API mismatch")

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
        main_before = github.ref("main")
        branch_sha = github.ref(branch)

        if not main_before or not branch_sha:
            raise RuntimeError("Missing GitHub references")

        pr = github.pull_request(args.pr_number)

        if pr.get("merged_at"):
            raise RuntimeError(
                "Rejected proposal PR is already merged"
            )

        if pr["state"] != "open":
            raise RuntimeError(
                "Expected an open PR before closure"
            )

        if pr["head"]["sha"] != branch_sha:
            raise RuntimeError("PR head mismatch")

        baseline_meta = read_json(
            github,
            f"{namespace}/metadata.json",
            main_before,
        )
        baseline_doc = read_json(
            github,
            f"{namespace}/versions/1.json",
            main_before,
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
            raise RuntimeError("Unexpected Git versions")

        for meta in (baseline_meta, candidate_meta):
            if (
                meta["deploymentId"] != args.deployment_id
                or meta["apiId"] != args.api_id
            ):
                raise RuntimeError(
                    "Git metadata identity mismatch"
                )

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
        publisher._verify_files(candidate, branch_sha)
        publisher._verify_pr(pr, branch, branch_sha)

        if (
            baseline.api_id != candidate.api_id
            or baseline.provider != candidate.provider
            or baseline.api_name != candidate.api_name
            or candidate.baseline_hash != baseline.openapi_hash
        ):
            raise RuntimeError(
                "Baseline/candidate mismatch"
            )

        if chain.is_release_authorized(
            args.api_id,
            2,
            candidate.openapi_hash,
        ):
            raise RuntimeError(
                "Rejected v2 unexpectedly authorized"
            )

        if github.read_file(
            f"{namespace}/versions/2.json",
            main_before,
        ) is not None:
            raise RuntimeError(
                "Rejected v2 already exists on main"
            )

        publication = PublicationResult(
            status="PR_OPEN",
            branch_name=branch,
            base_commit_sha=baseline_commit,
            commit_sha=branch_sha,
            pull_request_number=args.pr_number,
            pull_request_url=pr["html_url"],
        )

        print("Proposal ID:", args.proposal_id)
        print("Governance state:", proposal.state.name)
        print("PR:", pr["html_url"])
        print("PR state:", pr["state"])
        print("Baseline commit:", baseline_commit)
        print("Candidate commit:", branch_sha)
        print("Main before:", main_before)

        if not args.close:
            print("\nREJECTED PRECHECK: PASSED")
            print("No GitHub writes performed.")
            return

        result = publisher.finalize(
            candidate,
            publication,
        )

        if result.status != "CLOSED":
            raise RuntimeError(
                f"Unexpected result: {result.status}"
            )

        closed_pr = github.pull_request(args.pr_number)

        if (
            closed_pr["state"] != "closed"
            or closed_pr.get("merged_at") is not None
        ):
            raise RuntimeError(
                "PR was not closed without merge"
            )

        main_after = github.ref("main")

        if main_after != main_before:
            raise RuntimeError(
                "GitHub main changed during PR closure"
            )

        if github.read_file(
            f"{namespace}/versions/2.json",
            main_after,
        ) is not None:
            raise RuntimeError(
                "Rejected candidate found on main"
            )

        publisher._verify_files(baseline, main_after)

        print("\nGIT PUBLISHER REJECTION: PASSED")
        print("Status:", result.status)
        print("PR state:", closed_pr["state"])
        print("Merged:", closed_pr.get("merged_at") is not None)
        print("Main unchanged:", main_after == main_before)
        print("Rejected v2 absent from main: True")


if __name__ == "__main__":
    main()
