import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from uuid import uuid4
from eth_abi import encode
from eth_utils import keccak
from contractchain_openapi import canonicalize
from ....schemas.attestation import Attestation
from ....schemas.compatibility import CompatibilityReport
from ....services.compatibility.policy import (
    compute_strategy_id,
    select_compatibility_policy,
)
from ....services.compatibility.report import (
    ReportArtifact,
    serialize_report,
)
from ....services.notary import (
    EIP712Domain,
    SignedAttestation,
    calculate_attestation_digest,
    recover_signer,
)
from ..database import (
    PersistenceError,
    DeploymentRepository,
    normalize_address,
    normalize_bytes32,
    normalize_uint256,
    normalize_uuid,
    utc_now,
)
from ..artifacts import (
    ArtifactRepository,
    StoredArtifact,
)


BASELINE_SCOPE = "POST /api/v1/baselines/prepare"

ANALYSIS_SCOPE_PATTERN = (
    r"POST /api/v1/apis/(0x[0-9a-f]{64})/analyses"
)


class AnalysisPersistenceError(PersistenceError):
    """Invalid baseline, analysis or attestation persistence."""


class IdempotencyError(PersistenceError):
    """Base idempotency error."""


class IdempotencyKeyReusedError(IdempotencyError):
    """The same key was used with a different fingerprint."""


class RequestInProgressError(IdempotencyError):
    """The request already has an active attempt."""


class StaleAttemptError(IdempotencyError):
    """The attempt no longer owns the reservation."""


def require_transaction(connection: sqlite3.Connection) -> None:

    if not connection.in_transaction:
        raise PersistenceError(
            "An explicit transaction is required"
        )


def require_deployment(connection: sqlite3.Connection, deployment_id: str) -> sqlite3.Row:

    context = DeploymentRepository(
        connection
    ).require_active()

    if context["deployment_id"] != normalize_uuid(
        deployment_id
    ):
        raise PersistenceError(
            "Deployment context mismatch"
        )

    return context


def json_object(value: dict) -> str:

    if type(value) is not dict:
        raise ValueError("Expected JSON object")

    return canonicalize(value).decode("utf-8")


def validate_api_name(api_name: str) -> str:

    if (
        type(api_name) is not str
        or not 1 <= len(api_name) <= 64
        or not re.fullmatch(
            r"[a-z0-9]+(?:-[a-z0-9]+)*",
            api_name,
        )
    ):
        raise ValueError("Invalid API name")

    return api_name


def compute_api_id(provider: str, api_name: str) -> str:

    encoded = encode(
        ["address", "string"],
        [
            normalize_address(provider),
            validate_api_name(api_name),
        ],
    )

    return normalize_bytes32(
        bytes(keccak(encoded))
    )


def analysis_scope(api_id: bytes | str) -> str:

    return (
        "POST /api/v1/apis/"
        f"{normalize_bytes32(api_id)}/analyses"
    )


def validate_scope(scope: str) -> str:

    if scope == BASELINE_SCOPE:
        return scope

    if type(scope) is str and re.fullmatch(
        ANALYSIS_SCOPE_PATTERN,
        scope,
    ):
        return scope

    raise IdempotencyError(
        "Unsupported operation scope"
    )


def get_artifact(
    connection: sqlite3.Connection,
    *,
    deployment_id: str,
    artifact_id: str,
    artifact_type: str,
    expected_sha256: bytes | str,
) -> sqlite3.Row:

    row = ArtifactRepository(connection).get(
        deployment_id=deployment_id,
        artifact_id=artifact_id,
    )

    if row is None:
        raise AnalysisPersistenceError(
            "Referenced artifact does not exist"
        )

    if (
        row["artifact_type"] != artifact_type
        or row["sha256"] != normalize_bytes32(
            expected_sha256
        )
    ):
        raise AnalysisPersistenceError(
            "Referenced artifact identity mismatch"
        )

    return row


class BaselinePreparationRepository:

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def create(
        self,
        *,
        deployment_id: str,
        prepared_by: str,
        provider: str,
        api_name: str,
        api_id: bytes | str,
        baseline_artifact_id: str,
        baseline_hash: bytes | str,
    ) -> sqlite3.Row:

        require_transaction(self.connection)

        require_deployment(
            self.connection,
            deployment_id,
        )

        provider = normalize_address(provider)

        prepared_by = normalize_address(
            prepared_by
        )

        api_name = validate_api_name(api_name)

        api_id = normalize_bytes32(api_id)

        if api_id != compute_api_id(
            provider,
            api_name,
        ):
            raise AnalysisPersistenceError(
                "Invalid API identity"
            )

        get_artifact(
            self.connection,
            deployment_id=deployment_id,
            artifact_id=baseline_artifact_id,
            artifact_type="OPENAPI",
            expected_sha256=baseline_hash,
        )

        preparation_id = str(uuid4())

        self.connection.execute(
            """
            INSERT INTO baseline_preparations (
                preparation_id,
                deployment_id,
                prepared_by,
                api_id,
                provider_address,
                api_name,
                baseline_artifact_id,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                preparation_id,
                deployment_id,
                prepared_by,
                api_id,
                provider,
                api_name,
                baseline_artifact_id,
                utc_now(),
            ),
        )

        return self.get(
            deployment_id,
            preparation_id,
        )

    def get(self, deployment_id: str, preparation_id: str) -> sqlite3.Row | None:

        return self.connection.execute(
            """
            SELECT *
            FROM baseline_preparations
            WHERE deployment_id = ?
              AND preparation_id = ?
            """,
            (
                normalize_uuid(deployment_id),
                normalize_uuid(preparation_id),
            ),
        ).fetchone()

    def response(self, deployment_id: str, preparation_id: str) -> dict:

        row = self.connection.execute(
            """
            SELECT p.*, a.sha256 AS baseline_hash
            FROM baseline_preparations AS p
            JOIN artifacts AS a
                ON a.deployment_id = p.deployment_id
               AND a.artifact_id = p.baseline_artifact_id
            WHERE p.deployment_id = ?
              AND p.preparation_id = ?
            """,
            (
                normalize_uuid(deployment_id),
                normalize_uuid(preparation_id),
            ),
        ).fetchone()

        if row is None:
            raise AnalysisPersistenceError(
                "Baseline preparation does not exist"
            )

        return {
            "preparationId": row["preparation_id"],
            "apiId": row["api_id"],
            "provider": row["provider_address"],
            "apiName": row["api_name"],
            "baselineVersion": "1",
            "baselineHash": row["baseline_hash"],
        }


@dataclass(frozen=True, slots=True)
class PreparedAnalysis:

    deployment_id: str

    baseline_artifact: StoredArtifact
    candidate_artifact: StoredArtifact
    report_artifact: StoredArtifact

    api_id: str
    provider_address: str

    baseline_version: str
    candidate_version: str

    strategy_id: str
    strategy_name: str
    policy_version: str

    analysis_status: str
    has_breaking: bool

    total_changes: int
    breaking_changes: int
    non_breaking_changes: int
    unknown_changes: int

    payload_json: str
    domain_json: str

    nonce: str
    attestation_digest: str
    signature: str
    notary_signer: str
    expires_at: str


def prepare_signed_analysis(
    *,
    report_artifact: ReportArtifact,
    signed: SignedAttestation,
    baseline: StoredArtifact,
    candidate: StoredArtifact,
    report: StoredArtifact,
) -> PreparedAnalysis:

    try:
        if not isinstance(
            report_artifact,
            ReportArtifact,
        ):
            raise ValueError("Expected ReportArtifact")

        if not isinstance(signed, SignedAttestation):
            raise ValueError("Expected SignedAttestation")

        if not all(
            isinstance(item, StoredArtifact)
            for item in (baseline, candidate, report)
        ):
            raise ValueError("Expected artifact descriptors")

        deployments = {
            baseline.deployment_id,
            candidate.deployment_id,
            report.deployment_id,
        }

        if len(deployments) != 1:
            raise ValueError("Cross-deployment artifacts")

        if (
            baseline.artifact_type != "OPENAPI"
            or candidate.artifact_type != "OPENAPI"
            or report.artifact_type != "REPORT"
        ):
            raise ValueError("Invalid artifact types")

        model = CompatibilityReport.model_validate(
            json.loads(
                report_artifact.canonical_bytes
            )
        )

        reconstructed = serialize_report(model)

        if (
            reconstructed.canonical_bytes
            != report_artifact.canonical_bytes
            or reconstructed.report_hash
            != report_artifact.report_hash
        ):
            raise ValueError("Invalid canonical report")

        if (
            baseline.sha256
            != model.baseline.openApiHash
            or candidate.sha256
            != model.candidate.openApiHash
            or report.sha256
            != report_artifact.report_hash_hex
            or report.size_bytes
            != report_artifact.size_bytes
        ):
            raise ValueError("Artifact hash mismatch")

        attestation = Attestation.model_validate(
            signed.attestation
        )

        domain = EIP712Domain.model_validate(
            signed.domain
        )

        strategy_id = compute_strategy_id(
            model.analysis.strategy
        )

        select_compatibility_policy(
            strategy_id,
            int(model.analysis.policyVersion),
        )

        expected = (
            model.identity.apiId,
            model.baseline.version,
            model.baseline.openApiHash,
            model.candidate.version,
            model.candidate.openApiHash,
            report.sha256,
            model.analysis.hasBreaking,
            normalize_bytes32(strategy_id),
            model.analysis.policyVersion,
        )

        actual = (
            normalize_bytes32(attestation.apiId),
            str(attestation.baselineVersion),
            normalize_bytes32(attestation.baselineHash),
            str(attestation.candidateVersion),
            normalize_bytes32(attestation.openApiHash),
            normalize_bytes32(attestation.reportHash),
            attestation.hasBreaking,
            normalize_bytes32(attestation.strategyId),
            str(attestation.policyVersion),
        )

        if actual != expected:
            raise ValueError(
                "Attestation does not match report"
            )

        digest = calculate_attestation_digest(
            domain=domain,
            attestation=attestation,
        )

        if digest != signed.digest:
            raise ValueError(
                "Attestation digest mismatch"
            )

        recovered = recover_signer(
            domain=domain,
            attestation=attestation,
            signature=signed.signature,
        )

        signer = normalize_address(recovered)

        if signer != normalize_address(signed.signer):
            raise ValueError(
                "Recovered signer mismatch"
            )

        payload = {
            "apiId": normalize_bytes32(
                attestation.apiId
            ),
            "provider": normalize_address(
                attestation.provider
            ),
            "baselineVersion": str(
                attestation.baselineVersion
            ),
            "baselineHash": normalize_bytes32(
                attestation.baselineHash
            ),
            "candidateVersion": str(
                attestation.candidateVersion
            ),
            "openApiHash": normalize_bytes32(
                attestation.openApiHash
            ),
            "reportHash": normalize_bytes32(
                attestation.reportHash
            ),
            "hasBreaking": attestation.hasBreaking,
            "strategyId": normalize_bytes32(
                attestation.strategyId
            ),
            "policyVersion": str(
                attestation.policyVersion
            ),
            "nonce": normalize_bytes32(
                attestation.nonce
            ),
            "expiresAt": str(
                attestation.expiresAt
            ),
        }

        domain_data = {
            "name": domain.name,
            "version": domain.version,
            "chainId": str(domain.chainId),
            "verifyingContract": normalize_address(
                domain.verifyingContract
            ),
        }

        return PreparedAnalysis(
            deployment_id=baseline.deployment_id,
            baseline_artifact=baseline,
            candidate_artifact=candidate,
            report_artifact=report,
            api_id=model.identity.apiId,
            provider_address=payload["provider"],
            baseline_version=model.baseline.version,
            candidate_version=model.candidate.version,
            strategy_id=payload["strategyId"],
            strategy_name=model.analysis.strategy,
            policy_version=model.analysis.policyVersion,
            analysis_status=model.analysis.status,
            has_breaking=model.analysis.hasBreaking,
            total_changes=model.summary.totalChanges,
            breaking_changes=model.summary.breakingChanges,
            non_breaking_changes=model.summary.nonBreakingChanges,
            unknown_changes=model.summary.unknownChanges,
            payload_json=json_object(payload),
            domain_json=json_object(domain_data),
            nonce=payload["nonce"],
            attestation_digest=normalize_bytes32(digest),
            signature=signed.signature_hex,
            notary_signer=signer,
            expires_at=payload["expiresAt"],
        )

    except Exception:
        raise AnalysisPersistenceError(
            "Inconsistent signed analysis"
        ) from None


class AnalysisRepository:

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def create(
        self,
        prepared: PreparedAnalysis,
        *,
        baseline_artifact_id: str,
        candidate_artifact_id: str,
        report_artifact_id: str,
    ) -> sqlite3.Row:

        require_transaction(self.connection)

        require_deployment(
            self.connection,
            prepared.deployment_id,
        )

        references = (
            (
                baseline_artifact_id,
                prepared.baseline_artifact,
            ),
            (
                candidate_artifact_id,
                prepared.candidate_artifact,
            ),
            (
                report_artifact_id,
                prepared.report_artifact,
            ),
        )

        for artifact_id, expected in references:

            row = get_artifact(
                self.connection,
                deployment_id=prepared.deployment_id,
                artifact_id=artifact_id,
                artifact_type=expected.artifact_type,
                expected_sha256=expected.sha256,
            )

            if StoredArtifact.from_row(row) != expected:
                raise AnalysisPersistenceError(
                    "Artifact metadata mismatch"
                )

        analysis_id = str(uuid4())

        self.connection.execute(
            """
            INSERT INTO analyses (
                analysis_id,
                deployment_id,
                api_id,
                provider_address,
                baseline_version,
                candidate_version,
                baseline_artifact_id,
                candidate_artifact_id,
                report_artifact_id,
                strategy_id,
                strategy_name,
                policy_version,
                analysis_status,
                has_breaking,
                total_changes,
                breaking_changes,
                non_breaking_changes,
                unknown_changes,
                created_at
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                analysis_id,
                prepared.deployment_id,
                prepared.api_id,
                prepared.provider_address,
                prepared.baseline_version,
                prepared.candidate_version,
                baseline_artifact_id,
                candidate_artifact_id,
                report_artifact_id,
                prepared.strategy_id,
                prepared.strategy_name,
                prepared.policy_version,
                prepared.analysis_status,
                int(prepared.has_breaking),
                prepared.total_changes,
                prepared.breaking_changes,
                prepared.non_breaking_changes,
                prepared.unknown_changes,
                utc_now(),
            ),
        )

        return self.get(
            prepared.deployment_id,
            analysis_id,
        )

    def get(self, deployment_id: str, analysis_id: str) -> sqlite3.Row | None:

        return self.connection.execute(
            """
            SELECT *
            FROM analyses
            WHERE deployment_id = ?
              AND analysis_id = ?
            """,
            (
                normalize_uuid(deployment_id),
                normalize_uuid(analysis_id),
            ),
        ).fetchone()


class AttestationRepository:

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def create(self, prepared: PreparedAnalysis, *, analysis_id: str) -> sqlite3.Row:

        require_transaction(self.connection)

        context = require_deployment(
            self.connection,
            prepared.deployment_id,
        )

        domain = json.loads(
            prepared.domain_json
        )

        if (
            domain["chainId"] != context["chain_id"]
            or domain["verifyingContract"]
            != context["governance_address"]
        ):
            raise AnalysisPersistenceError(
                "Attestation domain does not match deployment"
            )

        analysis = AnalysisRepository(
            self.connection
        ).get(
            prepared.deployment_id,
            analysis_id,
        )

        if analysis is None:
            raise AnalysisPersistenceError(
                "Analysis does not exist"
            )

        expected = (
            prepared.api_id,
            prepared.provider_address,
            prepared.baseline_version,
            prepared.candidate_version,
            prepared.strategy_id,
            prepared.strategy_name,
            prepared.policy_version,
            prepared.analysis_status,
            int(prepared.has_breaking),
            prepared.total_changes,
            prepared.breaking_changes,
            prepared.non_breaking_changes,
            prepared.unknown_changes,
        )

        actual = tuple(
            analysis[field]
            for field in (
                "api_id",
                "provider_address",
                "baseline_version",
                "candidate_version",
                "strategy_id",
                "strategy_name",
                "policy_version",
                "analysis_status",
                "has_breaking",
                "total_changes",
                "breaking_changes",
                "non_breaking_changes",
                "unknown_changes",
            )
        )

        if actual != expected:
            raise AnalysisPersistenceError(
                "Attestation does not match analysis"
            )

        for field, artifact in (
            (
                "baseline_artifact_id",
                prepared.baseline_artifact,
            ),
            (
                "candidate_artifact_id",
                prepared.candidate_artifact,
            ),
            (
                "report_artifact_id",
                prepared.report_artifact,
            ),
        ):

            get_artifact(
                self.connection,
                deployment_id=prepared.deployment_id,
                artifact_id=analysis[field],
                artifact_type=artifact.artifact_type,
                expected_sha256=artifact.sha256,
            )

        attestation_id = str(uuid4())

        self.connection.execute(
            """
            INSERT INTO attestations (
                attestation_id,
                deployment_id,
                analysis_id,
                nonce,
                attestation_digest,
                payload_json,
                domain_json,
                signature,
                notary_signer,
                expires_at,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attestation_id,
                prepared.deployment_id,
                normalize_uuid(analysis_id),
                prepared.nonce,
                prepared.attestation_digest,
                prepared.payload_json,
                prepared.domain_json,
                prepared.signature,
                prepared.notary_signer,
                prepared.expires_at,
                utc_now(),
            ),
        )

        return self.get(
            prepared.deployment_id,
            attestation_id,
        )

    def get(self, deployment_id: str, attestation_id: str) -> sqlite3.Row | None:

        return self.connection.execute(
            """
            SELECT *
            FROM attestations
            WHERE deployment_id = ?
              AND attestation_id = ?
            """,
            (
                normalize_uuid(deployment_id),
                normalize_uuid(attestation_id),
            ),
        ).fetchone()

    def find_by_analysis(self, deployment_id: str, analysis_id: str) -> sqlite3.Row | None:

        return self.connection.execute(
            """
            SELECT *
            FROM attestations
            WHERE deployment_id = ?
              AND analysis_id = ?
            """,
            (
                normalize_uuid(deployment_id),
                normalize_uuid(analysis_id),
            ),
        ).fetchone()

    def find_by_digest(self, deployment_id: str, digest: bytes | str) -> sqlite3.Row | None:

        return self.connection.execute(
            """
            SELECT *
            FROM attestations
            WHERE deployment_id = ?
              AND attestation_digest = ?
            """,
            (
                normalize_uuid(deployment_id),
                normalize_bytes32(digest),
            ),
        ).fetchone()

    def response(self, deployment_id: str, attestation_id: str, *, include_analysis: bool = False) -> dict:

        row = self.get(
            deployment_id,
            attestation_id,
        )

        if row is None:
            raise AnalysisPersistenceError(
                "Attestation does not exist"
            )

        result = {
            "analysisId": row["analysis_id"],
            "attestationId": row["attestation_id"],
            "attestation": json.loads(
                row["payload_json"]
            ),
            "domain": json.loads(
                row["domain_json"]
            ),
            "signature": row["signature"],
            "attestationDigest": row["attestation_digest"],
            "notarySigner": row["notary_signer"],
        }

        if include_analysis:

            analysis = AnalysisRepository(
                self.connection
            ).get(
                deployment_id,
                row["analysis_id"],
            )

            if analysis is None:
                raise AnalysisPersistenceError(
                    "Associated analysis does not exist"
                )

            result["analysis"] = {
                "strategy": analysis["strategy_name"],
                "policyVersion": analysis["policy_version"],
                "status": analysis["analysis_status"],
                "hasBreaking": bool(
                    analysis["has_breaking"]
                ),
            }

            result["summary"] = {
                "totalChanges": analysis["total_changes"],
                "breakingChanges": analysis["breaking_changes"],
                "nonBreakingChanges": analysis["non_breaking_changes"],
                "unknownChanges": analysis["unknown_changes"],
            }

        return result


def request_fingerprint(*, scope: str, fields: dict, raw_file: bytes) -> str:

    scope = validate_scope(scope)

    if type(raw_file) is not bytes:
        raise ValueError("Expected original file bytes")

    if type(fields) is not dict:
        raise ValueError("Expected request fields")

    if scope == BASELINE_SCOPE:

        if set(fields) != {"provider", "apiName"}:
            raise ValueError(
                "Invalid baseline request fields"
            )

        normalized = {
            "provider": normalize_address(
                fields["provider"]
            ),
            "apiName": validate_api_name(
                fields["apiName"]
            ),
        }

    else:

        if set(fields) != {
            "apiId",
            "candidateVersion",
        }:
            raise ValueError(
                "Invalid analysis request fields"
            )

        api_id = normalize_bytes32(
            fields["apiId"]
        )

        if analysis_scope(api_id) != scope:
            raise ValueError(
                "API identity and scope mismatch"
            )

        normalized = {
            "apiId": api_id,
            "candidateVersion": normalize_uint256(
                fields["candidateVersion"],
                positive=True,
            ),
        }

    fingerprint_data = {
        "scope": scope,
        "fields": normalized,
        "fileSha256": (
            "0x" + hashlib.sha256(
                raw_file
            ).hexdigest()
        ),
    }

    return "0x" + hashlib.sha256(
        canonicalize(fingerprint_data)
    ).hexdigest()


@dataclass(frozen=True, slots=True)
class IdempotencyReservation:

    request_id: str
    deployment_id: str
    attempt_token: str | None

    replay: bool
    response_json: str | None = None

    def response(self) -> dict | None:

        if self.response_json is None:
            return None

        return json.loads(
            self.response_json
        )


class IdempotencyRepository:

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def reserve(
        self,
        *,
        deployment_id: str,
        wallet_address: str,
        scope: str,
        idempotency_key: str,
        fingerprint: bytes | str,
    ) -> IdempotencyReservation:

        require_transaction(self.connection)

        require_deployment(
            self.connection,
            deployment_id,
        )

        wallet = normalize_address(
            wallet_address
        )

        scope = validate_scope(scope)

        key = normalize_uuid(
            idempotency_key
        )

        fingerprint = normalize_bytes32(
            fingerprint
        )

        existing = self.connection.execute(
            """
            SELECT *
            FROM idempotency_requests
            WHERE deployment_id = ?
              AND wallet_address = ?
              AND operation_scope = ?
              AND idempotency_key = ?
            """,
            (
                deployment_id,
                wallet,
                scope,
                key,
            ),
        ).fetchone()

        if existing is not None:

            if (
                existing["request_fingerprint"]
                != fingerprint
            ):
                raise IdempotencyKeyReusedError(
                    "Idempotency key reused with different input"
                )

            if existing["status"] == "COMPLETED":

                return IdempotencyReservation(
                    request_id=existing["request_id"],
                    deployment_id=deployment_id,
                    attempt_token=None,
                    replay=True,
                    response_json=existing["response_json"],
                )

            if existing["status"] == "IN_PROGRESS":
                raise RequestInProgressError(
                    "Request is already in progress"
                )

            token = str(uuid4())

            cursor = self.connection.execute(
                """
                UPDATE idempotency_requests
                SET status = 'IN_PROGRESS',
                    attempt_token = ?,
                    http_status = NULL,
                    response_json = NULL,
                    updated_at = ?
                WHERE request_id = ?
                  AND deployment_id = ?
                  AND status = 'FAILED'
                  AND attempt_token = ?
                """,
                (
                    token,
                    utc_now(),
                    existing["request_id"],
                    deployment_id,
                    existing["attempt_token"],
                ),
            )

            if cursor.rowcount != 1:
                raise StaleAttemptError(
                    "Unable to acquire new attempt"
                )

            return IdempotencyReservation(
                request_id=existing["request_id"],
                deployment_id=deployment_id,
                attempt_token=token,
                replay=False,
            )

        request_id = str(uuid4())
        token = str(uuid4())
        now = utc_now()

        self.connection.execute(
            """
            INSERT INTO idempotency_requests (
                request_id,
                deployment_id,
                wallet_address,
                operation_scope,
                idempotency_key,
                request_fingerprint,
                status,
                attempt_token,
                created_at,
                updated_at
            )
            VALUES (
                ?, ?, ?, ?, ?, ?,
                'IN_PROGRESS', ?, ?, ?
            )
            """,
            (
                request_id,
                deployment_id,
                wallet,
                scope,
                key,
                fingerprint,
                token,
                now,
                now,
            ),
        )

        return IdempotencyReservation(
            request_id=request_id,
            deployment_id=deployment_id,
            attempt_token=token,
            replay=False,
        )

    def require_attempt(self, reservation: IdempotencyReservation) -> sqlite3.Row:

        require_transaction(self.connection)

        require_deployment(
            self.connection,
            reservation.deployment_id,
        )

        if reservation.replay:
            raise StaleAttemptError(
                "Completed request cannot be modified"
            )

        row = self.connection.execute(
            """
            SELECT *
            FROM idempotency_requests
            WHERE request_id = ?
              AND deployment_id = ?
              AND status = 'IN_PROGRESS'
              AND attempt_token = ?
            """,
            (
                normalize_uuid(
                    reservation.request_id
                ),
                reservation.deployment_id,
                normalize_uuid(
                    reservation.attempt_token
                ),
            ),
        ).fetchone()

        if row is None:
            raise StaleAttemptError(
                "Request attempt is no longer active"
            )

        return row

    def complete(
        self,
        reservation: IdempotencyReservation,
        *,
        preparation_id: str | None = None,
        analysis_id: str | None = None,
        attestation_id: str | None = None,
    ) -> dict:

        attempt = self.require_attempt(
            reservation
        )

        deployment_id = reservation.deployment_id

        if attempt["operation_scope"] == BASELINE_SCOPE:

            if (
                preparation_id is None
                or analysis_id is not None
                or attestation_id is not None
            ):
                raise IdempotencyError(
                    "Invalid baseline result references"
                )

            repository = BaselinePreparationRepository(
                self.connection
            )

            preparation = repository.get(
                deployment_id,
                preparation_id,
            )

            if (
                preparation is None
                or preparation["prepared_by"]
                != attempt["wallet_address"]
            ):
                raise IdempotencyError(
                    "Baseline requester mismatch"
                )

            response = repository.response(
                deployment_id,
                preparation_id,
            )

        else:

            if (
                preparation_id is not None
                or analysis_id is None
                or attestation_id is None
            ):
                raise IdempotencyError(
                    "Invalid analysis result references"
                )

            analysis = AnalysisRepository(
                self.connection
            ).get(
                deployment_id,
                analysis_id,
            )

            if (
                analysis is None
                or analysis["provider_address"]
                != attempt["wallet_address"]
                or analysis_scope(analysis["api_id"])
                != attempt["operation_scope"]
            ):
                raise IdempotencyError(
                    "Analysis requester or scope mismatch"
                )

            response = AttestationRepository(
                self.connection
            ).response(
                deployment_id,
                attestation_id,
                include_analysis=True,
            )

            if response["analysisId"] != analysis_id:
                raise IdempotencyError(
                    "Analysis and attestation mismatch"
                )

        cursor = self.connection.execute(
            """
            UPDATE idempotency_requests
            SET status = 'COMPLETED',
                preparation_id = ?,
                analysis_id = ?,
                attestation_id = ?,
                http_status = 201,
                response_json = ?,
                updated_at = ?
            WHERE request_id = ?
              AND deployment_id = ?
              AND status = 'IN_PROGRESS'
              AND attempt_token = ?
            """,
            (
                preparation_id,
                analysis_id,
                attestation_id,
                json_object(response),
                utc_now(),
                reservation.request_id,
                deployment_id,
                reservation.attempt_token,
            ),
        )

        if cursor.rowcount != 1:
            raise StaleAttemptError(
                "Unable to publish request result"
            )

        return response

    def fail(self, reservation: IdempotencyReservation) -> bool:

        require_transaction(self.connection)

        if reservation.replay:
            return False

        cursor = self.connection.execute(
            """
            UPDATE idempotency_requests
            SET status = 'FAILED',
                http_status = NULL,
                response_json = NULL,
                updated_at = ?
            WHERE request_id = ?
              AND deployment_id = ?
              AND status = 'IN_PROGRESS'
              AND attempt_token = ?
            """,
            (
                utc_now(),
                reservation.request_id,
                reservation.deployment_id,
                reservation.attempt_token,
            ),
        )

        return cursor.rowcount == 1

    def recover_interrupted(self, deployment_id: str, *, previous_process_stopped: bool) -> int:

        require_transaction(self.connection)

        if previous_process_stopped is not True:
            raise IdempotencyError(
                "Previous process termination is not confirmed"
            )

        cursor = self.connection.execute(
            """
            UPDATE idempotency_requests
            SET status = 'FAILED',
                http_status = NULL,
                response_json = NULL,
                updated_at = ?
            WHERE deployment_id = ?
              AND status = 'IN_PROGRESS'
            """,
            (
                utc_now(),
                normalize_uuid(deployment_id),
            ),
        )

        return cursor.rowcount


def persist_baseline_result(
    database,
    *,
    reservation: IdempotencyReservation,
    provider: str,
    api_name: str,
    artifact: StoredArtifact,
) -> dict:

    api_id = compute_api_id(
        provider,
        api_name,
    )

    with database.transaction() as connection:

        idempotency = IdempotencyRepository(
            connection
        )

        attempt = idempotency.require_attempt(
            reservation
        )

        if attempt["operation_scope"] != BASELINE_SCOPE:
            raise IdempotencyError(
                "Invalid baseline operation scope"
            )

        if (
            artifact.deployment_id
            != reservation.deployment_id
            or artifact.artifact_type != "OPENAPI"
        ):
            raise AnalysisPersistenceError(
                "Invalid baseline artifact"
            )

        artifact_row = ArtifactRepository(
            connection
        ).register(artifact)

        preparation = BaselinePreparationRepository(
            connection
        ).create(
            deployment_id=reservation.deployment_id,
            prepared_by=attempt["wallet_address"],
            provider=provider,
            api_name=api_name,
            api_id=api_id,
            baseline_artifact_id=artifact_row["artifact_id"],
            baseline_hash=artifact.sha256,
        )

        response = idempotency.complete(
            reservation,
            preparation_id=preparation["preparation_id"],
        )

    return response


def persist_analysis_result(
    database,
    *,
    reservation: IdempotencyReservation,
    prepared: PreparedAnalysis,
) -> dict:

    with database.transaction() as connection:

        idempotency = IdempotencyRepository(
            connection
        )

        attempt = idempotency.require_attempt(
            reservation
        )

        if (
            reservation.deployment_id
            != prepared.deployment_id
            or attempt["wallet_address"]
            != prepared.provider_address
            or attempt["operation_scope"]
            != analysis_scope(prepared.api_id)
        ):
            raise IdempotencyError(
                "Analysis reservation mismatch"
            )

        artifacts = ArtifactRepository(
            connection
        )

        baseline = artifacts.register(
            prepared.baseline_artifact
        )

        candidate = artifacts.register(
            prepared.candidate_artifact
        )

        report = artifacts.register(
            prepared.report_artifact
        )

        analysis = AnalysisRepository(
            connection
        ).create(
            prepared,
            baseline_artifact_id=baseline["artifact_id"],
            candidate_artifact_id=candidate["artifact_id"],
            report_artifact_id=report["artifact_id"],
        )

        attestation = AttestationRepository(
            connection
        ).create(
            prepared,
            analysis_id=analysis["analysis_id"],
        )

        response = idempotency.complete(
            reservation,
            analysis_id=analysis["analysis_id"],
            attestation_id=attestation["attestation_id"],
        )

    return response
