from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
from web3 import Web3
from contractchain_openapi import (
    canonicalize,
    parse_openapi,
    validate_openapi,
)

from backend.app.schemas.compatibility import (
    ReportIdentity,
    SpecificationIdentity,
)
from backend.app.infrastructure.blockchain import (
    BlockchainAdapter,
    load_deployment_manifest,
)
from backend.app.infrastructure.blockchain.models import ProposalState
from backend.app.infrastructure.github.client import (
    GitHubClient,
    GitHubConfig,
)
from backend.app.services.compatibility import (
    CompatibilityChecker,
    serialize_report,
)
from backend.app.services.compatibility.policy import (
    select_compatibility_policy,
)
from backend.app.services.notary import (
    EIP712Domain,
    NotaryEngine,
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


def canonical_hash(data: bytes) -> str:
    return "0x" + hashlib.sha256(data).hexdigest()


def prepare_document(document: dict) -> dict:
    raw = json.dumps(
        document,
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")

    parsed = parse_openapi(raw, "openapi.json")
    validate_openapi(parsed)
    return parsed


def attestation_arguments(attestation):
    """Ordine dei campi previsto da APIGovernance.sol."""
    return (
        attestation.apiId,
        attestation.provider,
        attestation.baselineVersion,
        attestation.baselineHash,
        attestation.candidateVersion,
        attestation.openApiHash,
        attestation.reportHash,
        attestation.hasBreaking,
        attestation.strategyId,
        attestation.policyVersion,
        attestation.nonce,
        attestation.expiresAt,
    )


def main() -> None:
    parser = argparse.ArgumentParser()

    parser.add_argument("--deployment-id", required=True)
    parser.add_argument("--api-id", required=True)
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Create on-chain proposal and GitHub PR",
    )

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
        raise RuntimeError("Hardhat RPC unavailable")

    manifest = load_deployment_manifest(
        MANIFEST_PATH,
        blockchain_root=BLOCKCHAIN_ROOT,
    )

    chain = BlockchainAdapter(web3, manifest)
    chain.verify_context()

    if web3.eth.chain_id != 31337:
        raise RuntimeError("Local Hardhat chain required")

    config = GitHubConfig(
        owner="AngeloLucarella",
        repo="ContractChain-API-Specs",
        token=token,
    )

    namespace = (
        f"deployments/{args.deployment_id}/"
        f"apis/{args.api_id}"
    )

    governance = web3.eth.contract(
        address=manifest.governance.address,
        abi=list(manifest.governance.abi),
    )

    with GitHubClient(config) as github:
        main_sha = github.ref("main")

        if main_sha is None:
            raise RuntimeError("GitHub main unavailable")

        raw_metadata = github.read_file(
            f"{namespace}/metadata.json",
            main_sha,
        )
        raw_baseline = github.read_file(
            f"{namespace}/versions/1.json",
            main_sha,
        )

        if raw_metadata is None or raw_baseline is None:
            raise RuntimeError(
                "Baseline v1 files not found on GitHub"
            )

        metadata = json.loads(raw_metadata)
        baseline_document = prepare_document(
            json.loads(raw_baseline)
        )

        baseline_bytes = canonicalize(
            baseline_document
        )
        baseline_hash = canonical_hash(
            baseline_bytes
        )

        if (
            metadata["deploymentId"] != args.deployment_id
            or metadata["apiId"] != args.api_id
            or metadata["openApiHash"] != baseline_hash
            or metadata["version"] != "1"
        ):
            raise RuntimeError(
                "GitHub baseline metadata mismatch"
            )

        baseline = PublicationSpec(
            deployment_id=args.deployment_id,
            api_id=args.api_id,
            api_name=metadata["apiName"],
            provider=metadata["provider"],
            version=1,
            openapi_hash=baseline_hash,
            canonical_bytes=baseline_bytes,
        )

        publisher = GitPublisher(github, chain)
        publisher._verify_authorized(baseline)

        baseline_commit = publisher._find_baseline_commit(
            baseline
        )

        api = chain.get_api(args.api_id)

        if (
            not api.exists
            or api.latest_approved_version != 1
            or api.latest_approved_hash != baseline_hash
            or api.pending_proposal_id != 0
        ):
            raise RuntimeError(
                "API not ready for a new v2 proposal"
            )

        candidate_document = json.loads(
            json.dumps(baseline_document)
        )

        if "/health" not in candidate_document["paths"]:
            raise RuntimeError(
                "Expected /health endpoint in baseline"
            )

        del candidate_document["paths"]["/health"]
        candidate_document["info"]["version"] = "2.0.0"

        candidate_document = prepare_document(
            candidate_document
        )

        candidate_bytes = canonicalize(
            candidate_document
        )
        candidate_hash = canonical_hash(
            candidate_bytes
        )

        policy = chain.get_compatibility_policy()

        selected = select_compatibility_policy(
            bytes.fromhex(policy.strategy_id[2:]),
            policy.policy_version,
        )

        checker = CompatibilityChecker(
            selected.strategy
        )

        report = checker.analyze(
            identity=ReportIdentity(
                reportVersion="1",
                apiId=args.api_id,
            ),
            baseline=SpecificationIdentity(
                version="1",
                openApiHash=baseline_hash,
            ),
            candidate=SpecificationIdentity(
                version="2",
                openApiHash=candidate_hash,
            ),
            baseline_document=baseline_document,
            candidate_document=candidate_document,
            policy_version=selected.policy_version,
        )

        artifact = serialize_report(report)

        if (
            not report.analysis.hasBreaking
            or report.summary.breakingChanges < 1
        ):
            raise RuntimeError(
                "Expected a real breaking compatibility report"
            )

        engine = NotaryEngine(
            read_active_notary=lambda:
                chain.get_notary_config().active_notary
        )

        engine.validate_startup()

        domain = EIP712Domain(
            chainId=manifest.chain_id,
            verifyingContract=manifest.governance.address,
        )

        signed = engine.issue_attestation(
            artifact=artifact,
            provider=baseline.provider,
            domain=domain,
            blockchain_timestamp=(
                chain.get_latest_block().timestamp
            ),
        )

        if signed.attestation.hasBreaking is not True:
            raise RuntimeError(
                "Attestation must identify a breaking change"
            )

        print("API:", baseline.api_name)
        print("Deployment:", baseline.deployment_id)
        print("API ID:", baseline.api_id)
        print("Baseline hash:", baseline_hash)
        print("Candidate hash:", candidate_hash)
        print("Report hash:", artifact.report_hash_hex)
        print("Breaking changes:", report.summary.breakingChanges)
        print("Active notary:", engine.signer_address)
        print("Baseline commit:", baseline_commit)

        if not args.publish:
            print("\nV2 PRECHECK: PASSED")
            print("No blockchain or GitHub writes.")
            return

        tx_hash = governance.functions.createProposal(
            attestation_arguments(signed.attestation),
            signed.signature,
        ).transact({
            "from": Web3.to_checksum_address(
                baseline.provider
            )
        })

        receipt = web3.eth.wait_for_transaction_receipt(
            tx_hash,
            timeout=30,
        )

        if receipt.status != 1:
            raise RuntimeError("Proposal transaction reverted")

        proposal_id = int(
            governance.functions.getPendingProposalId(
                bytes.fromhex(args.api_id[2:])
            ).call()
        )

        if proposal_id == 0:
            raise RuntimeError(
                "Expected pending proposal not found"
            )

        proposal = chain.get_proposal(proposal_id)

        if proposal.state != ProposalState.PENDING:
            raise RuntimeError(
                "Proposal did not enter Pending state"
            )

        print("\nOn-chain proposal created:", proposal_id)
        print("Transaction:", Web3.to_hex(tx_hash))

        candidate = PublicationSpec(
            deployment_id=baseline.deployment_id,
            api_id=baseline.api_id,
            api_name=baseline.api_name,
            provider=baseline.provider,
            version=2,
            openapi_hash=candidate_hash,
            canonical_bytes=candidate_bytes,
            proposal_id=proposal_id,
            baseline_version=1,
            baseline_hash=baseline_hash,
            report_hash=artifact.report_hash_hex,
            strategy_id=policy.strategy_id,
            policy_version=policy.policy_version,
            attestation_digest=signed.digest_hex,
        )

        body = (
            f"ContractChain I-10 integration proposal #{proposal_id}\n"
            f"Deployment: {baseline.deployment_id}\n"
            f"API ID: {baseline.api_id}\n"
            f"Baseline: v1 ({baseline_hash})\n"
            f"Candidate: v2 ({candidate_hash})\n"
            f"Report hash: {artifact.report_hash_hex}\n"
            f"Breaking changes: {report.summary.breakingChanges}\n"
            f"Deadline (chain timestamp): {proposal.deadline}\n"
            f"Attestation digest: {signed.digest_hex}\n\n"
            "Only on-chain wallet-signed objections count. "
            "GitHub reviews do not.\n"
        )

        result = publisher.publish_proposal(
            candidate,
            baseline_commit=baseline_commit,
            baseline_spec=baseline,
            title=(
                f"[I-10 TEST] {baseline.api_name} "
                f"v2 - Proposal #{proposal_id}"
            ),
            body=body,
        )

        if (
            result.status != "PR_OPEN"
            or result.pull_request_number is None
            or result.commit_sha is None
        ):
            raise RuntimeError(
                f"Unexpected publication result: {result}"
            )

        remote_pr = github.pull_request(
            result.pull_request_number
        )

        publisher._verify_pr(
            remote_pr,
            candidate.branch,
            result.commit_sha,
        )

        publisher._verify_files(
            candidate,
            result.commit_sha,
        )

        print("\nGIT PUBLISHER PROPOSAL: PASSED")
        print("Proposal ID:", proposal_id)
        print("Status:", result.status)
        print("Branch:", result.branch_name)
        print("Commit SHA:", result.commit_sha)
        print("Pull Request:", result.pull_request_url)
        print("No merge performed.")


if __name__ == "__main__":
    main()
