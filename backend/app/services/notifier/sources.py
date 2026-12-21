from __future__ import annotations
from urllib.parse import quote
from backend.app.infrastructure.persistence.artifacts import (
    ArtifactRepository,
    ArtifactStorage,
    StoredArtifact,
)
from backend.app.infrastructure.persistence.database import (
    Database,
    normalize_bytes32,
    normalize_uint256,
)
from backend.app.services.notifier.git_publisher import (
    GitPublisher,
    PublicationError,
    PublicationSpec,
)
from datetime import datetime, timezone

class SourceNotReady(RuntimeError):
    """Required persistence or Git correlation is not ready."""


class PublicationSources:
    def __init__(
        self,
        *,
        database: Database,
        storage: ArtifactStorage,
        deployment_id: str,
        publisher: GitPublisher,
        frontend_base_url: str,
    ):
        self.db = database
        self.storage = storage
        self.deployment_id = deployment_id
        self.publisher = publisher
        self.frontend_base_url = frontend_base_url.rstrip("/")

    def _bytes(self, row) -> bytes:
        if row is None:
            raise SourceNotReady("ARTIFACT_METADATA_PENDING")

        artifact = StoredArtifact.from_row(row)

        return self.storage.read(
            artifact,
            expected_sha256=artifact.sha256,
        )

    def api_name(self, api_id: str) -> str:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT api_name FROM apis "
                "WHERE deployment_id=? AND api_id=?",
                (
                    self.deployment_id,
                    normalize_bytes32(api_id),
                ),
            ).fetchone()

        if row is None:
            raise SourceNotReady("API_PROJECTION_PENDING")

        return row["api_name"]

    def baseline(self, api_id: str) -> PublicationSpec:
        api_id = normalize_bytes32(api_id)

        with self.db.connection() as conn:
            api = conn.execute(
                "SELECT * FROM apis "
                "WHERE deployment_id=? AND api_id=?",
                (self.deployment_id, api_id),
            ).fetchone()

            release = conn.execute(
                "SELECT * FROM authorized_releases "
                "WHERE deployment_id=? AND api_id=? "
                "AND version='1'",
                (self.deployment_id, api_id),
            ).fetchone()

            if api is None or release is None:
                raise SourceNotReady(
                    "BASELINE_PROJECTION_PENDING"
                )

            row = conn.execute(
                "SELECT a.* "
                "FROM baseline_preparations b "
                "JOIN artifacts a "
                "ON a.deployment_id=b.deployment_id "
                "AND a.artifact_id=b.baseline_artifact_id "
                "WHERE b.deployment_id=? "
                "AND b.api_id=? "
                "AND b.provider_address=? "
                "AND a.sha256=? "
                "ORDER BY b.created_at, b.preparation_id "
                "LIMIT 1",
                (
                    self.deployment_id,
                    api_id,
                    api["provider_address"],
                    release["openapi_hash"],
                ),
            ).fetchone()

        return PublicationSpec(
            deployment_id=self.deployment_id,
            api_id=api_id,
            api_name=api["api_name"],
            provider=api["provider_address"],
            version=1,
            openapi_hash=release["openapi_hash"],
            canonical_bytes=self._bytes(row),
        )

    def proposal(
        self,
        proposal_id: int,
    ) -> tuple[PublicationSpec, str]:

        proposal_id = normalize_uint256(
            proposal_id,
            positive=True,
        )

        with self.db.connection() as conn:
            proposal = conn.execute(
                "SELECT p.*, a.api_name "
                "FROM proposals p "
                "JOIN apis a "
                "ON a.deployment_id=p.deployment_id "
                "AND a.api_id=p.api_id "
                "WHERE p.deployment_id=? "
                "AND p.proposal_id=?",
                (self.deployment_id, proposal_id),
            ).fetchone()

            if proposal is None:
                raise SourceNotReady(
                    "PROPOSAL_PROJECTION_PENDING"
                )

            link = conn.execute(
                "SELECT pa.attestation_id, "
                "pa.attestation_digest, x.* "
                "FROM proposal_attestations pa "
                "JOIN attestations at "
                "ON at.deployment_id=pa.deployment_id "
                "AND at.attestation_id=pa.attestation_id "
                "JOIN analyses x "
                "ON x.deployment_id=at.deployment_id "
                "AND x.analysis_id=at.analysis_id "
                "WHERE pa.deployment_id=? "
                "AND pa.proposal_id=?",
                (self.deployment_id, proposal_id),
            ).fetchone()

            if link is None:
                raise SourceNotReady(
                    "ATTESTATION_CORRELATION_PENDING"
                )

            expected = (
                ("api_id", "api_id"),
                ("provider_address", "provider_address"),
                ("candidate_version", "candidate_version"),
                ("baseline_version", "baseline_version"),
                ("strategy_id", "strategy_id"),
                ("policy_version", "policy_version"),
                ("has_breaking", "has_breaking"),
                ("attestation_digest", "attestation_digest"),
            )

            if any(
                link[left] != proposal[right]
                for left, right in expected
            ):
                raise PublicationError(
                    "CORRELATION_MISMATCH",
                    "Proposal/analysis correlation mismatch",
                )

            artifacts = ArtifactRepository(conn)

            baseline = artifacts.get(
                deployment_id=self.deployment_id,
                artifact_id=link["baseline_artifact_id"],
            )

            candidate = artifacts.get(
                deployment_id=self.deployment_id,
                artifact_id=link["candidate_artifact_id"],
            )

            report = artifacts.get(
                deployment_id=self.deployment_id,
                artifact_id=link["report_artifact_id"],
            )

        if (
            baseline is None
            or baseline["sha256"] != proposal["baseline_hash"]
            or candidate is None
            or candidate["sha256"] != proposal["openapi_hash"]
            or report is None
            or report["sha256"] != proposal["report_hash"]
        ):
            raise PublicationError(
                "ARTIFACT_INTEGRITY_ERROR",
                "Proposal artifacts mismatch",
            )

        self._bytes(baseline)
        self._bytes(report)
        candidate_bytes = self._bytes(candidate)

        spec = PublicationSpec(
            deployment_id=self.deployment_id,
            api_id=proposal["api_id"],
            api_name=proposal["api_name"],
            provider=proposal["provider_address"],
            version=int(proposal["candidate_version"]),
            openapi_hash=proposal["openapi_hash"],
            canonical_bytes=candidate_bytes,
            proposal_id=int(proposal_id),
            baseline_version=int(proposal["baseline_version"]),
            baseline_hash=proposal["baseline_hash"],
            report_hash=proposal["report_hash"],
            strategy_id=proposal["strategy_id"],
            policy_version=int(proposal["policy_version"]),
            attestation_digest=proposal["attestation_digest"],
        )

        return spec, link["analysis_id"]

    def prerequisite(
        self,
        spec: PublicationSpec,
    ) -> tuple[PublicationSpec, str]:

        version = spec.baseline_version

        with self.db.connection() as conn:
            publication = conn.execute(
                "SELECT * FROM git_publications "
                "WHERE deployment_id=? AND api_id=? "
                "AND version=? "
                "AND status IN ('BASELINE_PUBLISHED','MERGED')",
                (
                    self.deployment_id,
                    spec.api_id,
                    str(version),
                ),
            ).fetchone()

        if publication is None:
            raise SourceNotReady(
                "BASELINE_NOT_SYNCHRONIZED"
            )

        baseline_commit = (
            publication["merge_commit_sha"]
            or publication["commit_sha"]
        )

        if not baseline_commit:
            raise SourceNotReady(
                "BASELINE_COMMIT_MISSING"
            )

        if version == 1:
            source = self.baseline(spec.api_id)
        else:
            if publication["proposal_id"] is None:
                raise PublicationError(
                    "BASELINE_CORRELATION_ERROR",
                    "Missing previous proposal",
                )

            source, _ = self.proposal(
                int(publication["proposal_id"])
            )

        if source.openapi_hash != spec.baseline_hash:
            raise PublicationError(
                "BASELINE_MISMATCH",
                "Previous release does not match proposal",
            )

        return source, baseline_commit

    
    def pr_body(self, spec: PublicationSpec) -> str:
        if spec.proposal_id is None:
            raise ValueError("Proposal required")

        with self.db.connection() as conn:
            row = conn.execute(
                """
                SELECT
                    p.deadline,
                    p.has_breaking,
                    a.breaking_changes,
                    a.non_breaking_changes,
                    a.unknown_changes
                FROM proposals p
                JOIN proposal_attestations pa
                  ON pa.deployment_id = p.deployment_id
                 AND pa.proposal_id = p.proposal_id
                JOIN attestations att
                  ON att.deployment_id = pa.deployment_id
                 AND att.attestation_id = pa.attestation_id
                JOIN analyses a
                  ON a.deployment_id = att.deployment_id
                 AND a.analysis_id = att.analysis_id
                WHERE p.deployment_id = ?
                  AND p.proposal_id = ?
                  AND p.api_id = ?
                  AND p.openapi_hash = ?
                  AND p.attestation_digest = ?
                """,
                (
                    self.deployment_id,
                    str(spec.proposal_id),
                    spec.api_id,
                    spec.openapi_hash,
                    spec.attestation_digest,
                ),
            ).fetchone()

        if row is None:
            raise SourceNotReady("PR_METADATA_NOT_READY")

        deadline = int(row["deadline"])

        deadline_text = (
            datetime.fromtimestamp(
                deadline,
                tz=timezone.utc,
            ).strftime("%Y-%m-%d %H:%M:%S UTC")
            if deadline > 0
            else "N/A (Fast-Track)"
        )

        proposal_url = (
            f"{self.frontend_base_url}/proposals/"
            f"{spec.proposal_id}"
            f"?deploymentId={quote(spec.deployment_id)}"
        )

        return (
            f"ContractChain proposal #{spec.proposal_id}\n"
            f"Deployment: {spec.deployment_id}\n"
            f"API: {spec.api_id}\n"
            f"Provider: {spec.provider}\n"
            f"Baseline: v{spec.baseline_version} "
            f"({spec.baseline_hash})\n"
            f"Candidate: v{spec.version} "
            f"({spec.openapi_hash})\n"
            f"Report hash: {spec.report_hash}\n"
            f"Attestation digest: "
            f"{spec.attestation_digest}\n"
            f"Strategy: {spec.strategy_id}\n"
            f"Policy version: {spec.policy_version}\n"
            f"Has breaking changes: "
            f"{bool(row['has_breaking'])}\n"
            f"Breaking changes: "
            f"{row['breaking_changes']}\n"
            f"Non-breaking changes: "
            f"{row['non_breaking_changes']}\n"
            f"Unknown changes: "
            f"{row['unknown_changes']}\n"
            f"Deadline: {deadline_text}\n\n"
            f"ContractChain review: {proposal_url}\n\n"
            "Only wallet-signed on-chain objections count. "
            "GitHub reviews do not constitute objections.\n"
        )


    def verified_pr_url(
        self,
        proposal_id: int,
    ) -> str | None:

        with self.db.connection() as conn:
            publication = conn.execute(
                "SELECT * FROM git_publications "
                "WHERE deployment_id=? AND proposal_id=?",
                (
                    self.deployment_id,
                    normalize_uint256(
                        proposal_id,
                        positive=True,
                    ),
                ),
            ).fetchone()

        if publication is None:
            return None

        if publication["status"] not in (
            "PR_OPEN",
            "MERGED",
            "CLOSED",
        ):
            return None

        if (
            not publication["pull_request_number"]
            or not publication["commit_sha"]
        ):
            return None

        pr = self.publisher.git.pull_request(
            publication["pull_request_number"]
        )

        branch = (
            f"proposals/{self.deployment_id}/"
            f"{proposal_id}"
        )

        self.publisher._verify_pr(
            pr,
            branch,
            publication["commit_sha"],
        )

        if pr["html_url"] != publication["pull_request_url"]:
            raise PublicationError(
                "GITHUB_PR_MISMATCH",
                "Stored PR URL is inconsistent",
            )

        return pr["html_url"]

    def pr_ready(self, proposal_id: int) -> bool:
        return self.verified_pr_url(proposal_id) is not None
