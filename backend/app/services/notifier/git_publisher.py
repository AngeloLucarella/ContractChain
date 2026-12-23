from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import quote
from contractchain_openapi import canonicalize
from backend.app.infrastructure.github.client import GitHubClient, GitHubError
from backend.app.infrastructure.persistence.database import normalize_bytes32, normalize_uuid, normalize_address, normalize_uint256


class PublicationError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class ChainReader(Protocol):
    def get_authorized_release(self, api_id: str, version: int): ...
    def is_release_authorized(self, api_id: str, version: int, runtime_hash: str) -> bool: ...
    def get_proposal(self, proposal_id: int): ...


@dataclass(frozen=True)
class PublicationSpec:
    
    deployment_id: str
    api_id: str
    api_name: str
    provider: str
    version: int
    openapi_hash: str
    canonical_bytes: bytes
    proposal_id: int | None = None
    baseline_version: int | None = None
    baseline_hash: str | None = None
    report_hash: str | None = None
    strategy_id: str | None = None
    policy_version: int | None = None
    attestation_digest: str | None = None

    def __post_init__(self) -> None:
        normalize_uuid(self.deployment_id)
        normalize_bytes32(self.api_id)
        normalize_address(self.provider)
        normalize_bytes32(self.openapi_hash)
        if not self.api_name or len(self.api_name) > 64 or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in self.api_name):
            raise ValueError("Invalid API name")
        normalize_uint256(self.version, positive=True)
        if (self.version == 1) != (self.proposal_id is None):
            raise ValueError("Baseline must be v1 and have no proposal")
        if self.proposal_id is not None:
            normalize_uint256(self.proposal_id, positive=True)
            if self.baseline_version is None or self.baseline_version >= self.version:
                raise ValueError("Missing/invalid baseline version")
            normalize_uint256(self.baseline_version, positive=True)
            for field in (self.baseline_hash, self.report_hash, self.strategy_id, self.attestation_digest):
                normalize_bytes32(field)
            normalize_uint256(self.policy_version, positive=True)
        if not isinstance(self.canonical_bytes, bytes):
            raise ValueError("Canonical artifact must be bytes")
        if "0x" + hashlib.sha256(self.canonical_bytes).hexdigest() != self.openapi_hash:
            raise PublicationError("ARTIFACT_INTEGRITY_ERROR", "Canonical SHA-256 mismatch")
        try:
            document = json.loads(self.canonical_bytes.decode("utf-8"))
            if canonicalize(document) != self.canonical_bytes:
                raise ValueError("Not canonical")
        except (ValueError, UnicodeError, TypeError) as exc:
            raise PublicationError("ARTIFACT_INTEGRITY_ERROR", "Invalid canonical JSON") from exc

    @property
    def namespace(self) -> str:
        return f"deployments/{self.deployment_id}/apis/{self.api_id}"

    @property
    def branch(self) -> str:
        if self.proposal_id is None:
            raise ValueError("Bootstrap has no proposal branch")
        return f"proposals/{self.deployment_id}/{self.proposal_id}"

    def readable_json(self) -> bytes:
        parsed = json.loads(self.canonical_bytes)
        return (json.dumps(parsed, sort_keys=True, indent=2, ensure_ascii=False,
                           allow_nan=False) + "\n").encode("utf-8")

    def files(self) -> dict[str, bytes]:
        metadata = {
            "deploymentId": self.deployment_id,
            "apiId": self.api_id,
            "apiName": self.api_name,
            "provider": self.provider,
            "version": str(self.version),
            "openApiHash": self.openapi_hash,
            "proposalId": str(self.proposal_id) if self.proposal_id is not None else None,
            "baselineVersion": str(self.baseline_version) if self.baseline_version is not None else None,
            "baselineHash": self.baseline_hash,
            "reportHash": self.report_hash,
            "strategyId": self.strategy_id,
            "policyVersion": str(self.policy_version) if self.policy_version is not None else None,
            "attestationDigest": self.attestation_digest,
        }
        prefix = self.namespace
        readable = self.readable_json()
        return {
            f"{prefix}/openapi.json": readable,
            f"{prefix}/metadata.json": (json.dumps(metadata, sort_keys=True, indent=2,
                                        ensure_ascii=False) + "\n").encode("utf-8"),
            f"{prefix}/versions/{self.version}.json": readable,
        }


@dataclass(frozen=True)
class PublicationResult:
    status: str
    branch_name: str | None = None
    base_commit_sha: str | None = None
    commit_sha: str | None = None
    merge_commit_sha: str | None = None
    pull_request_number: int | None = None
    pull_request_url: str | None = None


class GitPublisher:
    def __init__(self, client: GitHubClient, chain: ChainReader):
        self.git = client
        self.chain = chain

    @staticmethod
    def _checked_remote_json(path: str, raw: bytes | None, expected: bytes) -> None:
        if raw is None or raw != expected:
            raise PublicationError("GITHUB_CONTENT_MISMATCH", f"Unexpected Git content: {path}")

    def _verify_files(self, spec: PublicationSpec, commit: str, *, current: bool = True) -> None:
        files = spec.files()
        for path, expected in files.items():
            remote = self.git.read_file(path, commit)
            self._checked_remote_json(path, remote, expected)
            if path.endswith("openapi.json") or "/versions/" in path:
                try:
                    obj = json.loads(remote.decode("utf-8"))
                    if "0x" + hashlib.sha256(canonicalize(obj)).hexdigest() != spec.openapi_hash:
                        raise ValueError("Digest mismatch")
                except (ValueError, UnicodeError, TypeError) as exc:
                    raise PublicationError("GITHUB_CONTENT_MISMATCH", "Git JSON has invalid digest") from exc

    def _verify_authorized(self, spec: PublicationSpec) -> None:
        record = self.chain.get_authorized_release(spec.api_id, spec.version)
        if not record.authorized or record.open_api_hash.lower() != spec.openapi_hash:
            raise PublicationError("RELEASE_NOT_AUTHORIZED", "Missing or mismatched on-chain release")
        if not self.chain.is_release_authorized(spec.api_id, spec.version, spec.openapi_hash):
            raise PublicationError("RELEASE_NOT_AUTHORIZED", "On-chain authorization rejected")

    def _verify_proposal(self, spec: PublicationSpec):
        if spec.proposal_id is None:
            raise ValueError("Proposal required")
        proposal = self.chain.get_proposal(spec.proposal_id)
        fields = (
            (proposal.exists, True), (proposal.api_id.lower(), spec.api_id),
            (proposal.provider.lower(), spec.provider),
            (proposal.candidate_version, spec.version),
            (proposal.open_api_hash.lower(), spec.openapi_hash),
            (proposal.baseline_version, spec.baseline_version),
            (proposal.baseline_hash.lower(), spec.baseline_hash),
            (proposal.report_hash.lower(), spec.report_hash),
            (proposal.strategy_id.lower(), spec.strategy_id),
            (proposal.policy_version, spec.policy_version),
            (proposal.attestation_digest.lower(), spec.attestation_digest),
        )
        if any(actual != expected for actual, expected in fields):
            raise PublicationError("PROPOSAL_MISMATCH", "On-chain proposal differs from verified source")
        return proposal

    def _find_baseline_commit(self, spec: PublicationSpec) -> str:

        version_path = (f"{spec.namespace}/versions/1.json")
        history = self.git.commits_for_path(version_path, ref="main")

        if len(history) != 1:
            raise PublicationError(
                "GITHUB_BASELINE_HISTORY_CONFLICT",
                "Baseline v1 history is not unique",
            )

        baseline_commit = history[0]
        self._verify_files(spec, baseline_commit)
        return baseline_commit

    def publish_baseline(self, spec: PublicationSpec) -> PublicationResult:
        if spec.proposal_id is not None:
            raise ValueError("Expected baseline")
        self._verify_authorized(spec)
        main = self.git.ref("main")
        if main is None:
            raise PublicationError("GITHUB_REPOSITORY_NOT_READY", "Consortium repository main is absent")
        prefix = spec.namespace
        version_file = f"{prefix}/versions/1.json"
        existing = self.git.read_file(version_file, main)
        
        if existing is not None:
            if existing != spec.readable_json():
                raise PublicationError(
                    "GITHUB_CONTENT_MISMATCH",
                    "Conflicting baseline on main",
                )
            baseline_commit = self._find_baseline_commit(spec)
            current = self.git.read_file(f"{prefix}/openapi.json", main)
            if current == spec.readable_json():
                self._verify_files(spec, main)
            return PublicationResult(status="BASELINE_PUBLISHED", commit_sha=baseline_commit)

        for path in (f"{prefix}/openapi.json", f"{prefix}/metadata.json"):
            if self.git.read_file(path, main) is not None:
                raise PublicationError("GITHUB_CONTENT_MISMATCH", "Partial/mismatched API namespace")
        new_commit = self.git.write_commit(parent_sha=main, files=spec.files(),
                                            message=f"Bootstrap {spec.api_name} v1 [{spec.api_id}]")
        try:
            self.git.update_branch("main", new_commit)
        except GitHubError:
            latest = self.git.ref("main")
            if latest is not None:
                try:
                    self._verify_files(spec, latest)
                except PublicationError:
                    raise
                return PublicationResult(status="BASELINE_PUBLISHED", commit_sha=latest)
            raise
        latest = self.git.ref("main")
        if latest != new_commit:
            raise PublicationError("GITHUB_STATE_UNCERTAIN", "main changed during bootstrap")
        self._verify_files(spec, latest)
        return PublicationResult(status="BASELINE_PUBLISHED", commit_sha=new_commit)

    def publish_proposal(self, spec: PublicationSpec, *, baseline_commit: str,
                         baseline_spec: PublicationSpec, title: str, body: str) -> PublicationResult:
        
        proposal = self._verify_proposal(spec)
        if baseline_spec.api_id != spec.api_id or baseline_spec.version != spec.baseline_version or baseline_spec.openapi_hash != spec.baseline_hash:
            raise PublicationError("BASELINE_MISMATCH", "Incorrect historical baseline")
        self._verify_files(baseline_spec, baseline_commit)
        branch = spec.branch
        files = spec.files()
        current = self.git.ref(branch)
        if current is None:
            
            try:
                self.git.create_branch(branch, baseline_commit)
            except GitHubError:
                current = self.git.ref(branch)
                if current is None:
                    raise
            current = current or baseline_commit
        if current == baseline_commit:
            commit = self.git.write_commit(parent_sha=current, files=files,
                                           message=f"Candidate {spec.api_name} v{spec.version} proposal {spec.proposal_id}")
            try:
                self.git.update_branch(branch, commit)
            except GitHubError:
                latest = self.git.ref(branch)
                if latest != commit:
                    raise PublicationError("GITHUB_STATE_UNCERTAIN", "Cannot reconcile branch write")
            current = commit
        
        self._verify_files(spec, current)
        changes = self.git.changed_paths(baseline_commit, current)
        if changes != set(files):
            raise PublicationError("GITHUB_DIFF_MISMATCH", "Proposal commit changes unexpected paths")

        repository_url = (f"https://github.com/{self.git.config.full_name}")
        baseline_link = (f"{repository_url}/commit/{baseline_commit}")
        candidate_link = (f"{repository_url}/commit/{current}")
        candidate_file = (
            f"{repository_url}/blob/{current}/"
            f"{spec.namespace}/versions/{spec.version}.json"
        )
        body = (
            body
            + "\nImmutable Git references:\n"
            + f"Baseline commit: {baseline_link}\n"
            + f"Candidate commit: {candidate_link}\n"
            + f"Candidate specification: {candidate_file}\n"
        )
        
        prs = self.git.pull_requests(branch)
        if len(prs) > 1:
            raise PublicationError("GITHUB_DUPLICATE_PR", "Multiple PRs for the same proposal")
        if prs:
            pr = prs[0]
            if pr.get("body") != body:
                raise PublicationError("GITHUB_PR_BODY_MISMATCH", "Existing PR body does not match verified metadata")
        else:
            try:
                pr = self.git.create_pull_request(branch=branch, title=title, body=body)
            except GitHubError:
                prs = self.git.pull_requests(branch)
                if len(prs) != 1:
                    raise
                pr = prs[0]
        self._verify_pr(pr, branch, current)
        return PublicationResult(status="PR_OPEN" if pr["state"] == "open" else "CLOSED",
                                 branch_name=branch, base_commit_sha=baseline_commit,
                                 commit_sha=current, pull_request_number=pr["number"],
                                 pull_request_url=pr["html_url"])

    def _verify_pr(self, pr: dict, branch: str, head_sha: str) -> None:
        if (pr.get("base", {}).get("ref") != "main" or
            pr.get("head", {}).get("ref") != branch or
            pr.get("head", {}).get("sha") != head_sha or
            pr.get("base", {}).get("repo", {}).get("full_name") != self.git.config.full_name or
            pr.get("head", {}).get("repo", {}).get("full_name") != self.git.config.full_name):
            raise PublicationError("GITHUB_PR_MISMATCH", "PR head/base/repository does not match")
        url = pr.get("html_url", "")
        expected = f"https://github.com/{self.git.config.full_name}/pull/{pr.get('number')}"
        if url != expected:
            raise PublicationError("GITHUB_PR_MISMATCH", "Unexpected PR URL")

    def finalize(self, spec: PublicationSpec, publication: PublicationResult) -> PublicationResult:
        proposal = self._verify_proposal(spec)
        if proposal.state.name not in ("APPROVED", "REJECTED"):
            raise PublicationError("PROPOSAL_NOT_FINAL", "Pending proposals must not be merged")
        if publication.pull_request_number is None or publication.commit_sha is None:
            raise PublicationError("GITHUB_PUBLICATION_PENDING", "Proposal must be published before finalization")
        number = publication.pull_request_number
        pr = self.git.pull_request(number)
        self._verify_pr(pr, spec.branch, publication.commit_sha)
        self._verify_files(spec, publication.commit_sha)
        if proposal.state.name == "REJECTED":
            if pr.get("merged_at"):
                raise PublicationError("GITHUB_STATE_CONFLICT", "Rejected proposal already merged")
            if pr["state"] != "closed":
                try:
                    self.git.close_pull_request(number)
                except GitHubError:
                    latest = self.git.pull_request(number)
                    if latest["state"] != "closed" or latest.get("merged_at"):
                        raise
            latest = self.git.pull_request(number)
            if latest["state"] != "closed" or latest.get("merged_at"):
                raise PublicationError("GITHUB_STATE_UNCERTAIN", "Rejected PR closure unverified")
            return PublicationResult(status="CLOSED", **{k: getattr(publication, k) for k in (
                "branch_name", "base_commit_sha", "commit_sha", "pull_request_number", "pull_request_url")})

        self._verify_authorized(spec)
        main = self.git.ref("main")
        if main is None:
            raise PublicationError("GITHUB_REPOSITORY_NOT_READY", "Main missing")
        if pr.get("merged_at"):
            historical = self.git.read_file(f"{spec.namespace}/versions/{spec.version}.json", main)
            if historical != spec.readable_json():
                raise PublicationError("GITHUB_CONTENT_MISMATCH", "Merged historical artifact mismatch")
            return PublicationResult(status="MERGED", merge_commit_sha=self._resolve_merge_commit(spec, pr, main, publication.commit_sha),
                                     **{k: getattr(publication, k) for k in (
                                         "branch_name", "base_commit_sha", "commit_sha", "pull_request_number", "pull_request_url")})
        if pr["state"] != "open":
            raise PublicationError("GITHUB_STATE_CONFLICT", "Closed PR requires admin recovery")
        base_version_path = f"{spec.namespace}/versions/{spec.baseline_version}.json"
        baseline_on_main = self.git.read_file(base_version_path, main)
        try:
            valid_base = (baseline_on_main is not None and
                          "0x" + hashlib.sha256(canonicalize(json.loads(baseline_on_main))).hexdigest() == spec.baseline_hash)
        except (ValueError, UnicodeError, TypeError):
            valid_base = False
        if not valid_base:
            raise PublicationError("BASELINE_NOT_SYNCHRONIZED", "Previous release absent/mismatched on main")
        meta_bytes = self.git.read_file(f"{spec.namespace}/metadata.json", main)
        try:
            base_version = json.loads(meta_bytes).get("version") if meta_bytes else None
        except (ValueError, UnicodeError, TypeError):
            base_version = None
        if base_version != str(spec.baseline_version):
            raise PublicationError("GITHUB_ORDER_CONFLICT", "Cannot merge out of release order")
        try:
            self.git.merge_pull_request(number, publication.commit_sha)
        except GitHubError:
            check = self.git.pull_request(number)
            if not check.get("merged_at"):
                raise
        check = self.git.pull_request(number)
        if not check.get("merged_at"):
            raise PublicationError("GITHUB_STATE_UNCERTAIN", "Merge outcome unverified")
        main_after = self.git.ref("main")
        self._verify_files(spec, main_after)
        return PublicationResult(status="MERGED", merge_commit_sha=self._resolve_merge_commit(spec, check, main_after, publication.commit_sha),
                                 **{k: getattr(publication, k) for k in (
                                     "branch_name", "base_commit_sha", "commit_sha", "pull_request_number", "pull_request_url")})

    def _resolve_merge_commit(self, spec: PublicationSpec, pr: dict, main_sha: str, expected_head_sha: str) -> str:
        if not pr.get("merged_at"):
            raise PublicationError(
                "GITHUB_STATE_UNCERTAIN",
                "Pull request not merged",
            )
        sha = pr.get("merge_commit_sha")
        if sha is None:
            sha = main_sha
        commit = self.git.commit(sha)
        parents = {
            parent["sha"]
            for parent in commit["parents"]
        }
        if expected_head_sha not in parents:
            raise PublicationError(
                "GITHUB_STATE_UNCERTAIN",
                "Cannot verify merge commit ancestry",
            )
        self._verify_files(spec, sha)
        return sha    
