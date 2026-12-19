import json
import os
from dataclasses import dataclass
from pathlib import Path
from contractchain_openapi import (
    canonicalize,
    digest_to_hex,
    parse_openapi,
    sha256_digest,
    validate_openapi,
)
from ..infrastructure.persistence import (
    ArtifactRepository,
    ArtifactStorage,
    IdempotencyRepository,
    BASELINE_SCOPE,
    analysis_scope,
    compute_api_id,
    normalize_address,
    normalize_bytes32,
    persist_analysis_result,
    persist_baseline_result,
    prepare_signed_analysis,
    request_fingerprint,
)
from ..services.compatibility.checker import CompatibilityChecker
from ..services.compatibility.policy import (
    select_compatibility_policy,
    UnsupportedCompatibilityPolicyError,
)
from ..services.compatibility.report import serialize_report
from ..services.notary import EIP712Domain, NotaryEngine
from ..schemas.compatibility import ReportIdentity, SpecificationIdentity


class ContractWorkflowError(RuntimeError):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True)
class OpenAPIDocument:
    document: dict
    canonical_bytes: bytes
    sha256: str


def prepare_document(raw: bytes, filename: str) -> OpenAPIDocument:
    document = parse_openapi(raw, filename)
    validate_openapi(document)

    canonical = canonicalize(document)

    return OpenAPIDocument(
        document=document,
        canonical_bytes=canonical,
        sha256=digest_to_hex(sha256_digest(canonical)),
    )


class ContractManager:

    def __init__(self, runtime, *, storage=None):
        self.runtime = runtime
        self.storage = storage or ArtifactStorage(
            Path(os.environ.get(
                "ARTIFACTS_PATH",
                "backend/data/artifacts",
            ))
        )

    def _reserve(
        self,
        *,
        wallet: str,
        scope: str,
        key: str,
        fields: dict,
        raw: bytes,
    ):
        fingerprint = request_fingerprint(
            scope=scope,
            fields=fields,
            raw_file=raw,
        )

        with self.runtime.database.transaction() as connection:
            return IdempotencyRepository(connection).reserve(
                deployment_id=self.runtime.deployment_id,
                wallet_address=wallet,
                scope=scope,
                idempotency_key=key,
                fingerprint=fingerprint,
            )

    def _fail(self, reservation):
        with self.runtime.database.transaction() as connection:
            IdempotencyRepository(connection).fail(reservation)

    def prepare_baseline(
        self,
        *,
        administrator: str,
        provider: str,
        api_name: str,
        raw_file: bytes,
        filename: str,
        idempotency_key: str,
    ) -> dict:
        provider = normalize_address(provider)
        api_id = compute_api_id(provider, api_name)

        reservation = self._reserve(
            wallet=administrator,
            scope=BASELINE_SCOPE,
            key=idempotency_key,
            fields={
                "provider": provider,
                "apiName": api_name,
            },
            raw=raw_file,
        )

        if reservation.replay:
            return reservation.response()

        try:
            if self.runtime.blockchain.api_exists(api_id):
                raise ContractWorkflowError(
                    409,
                    "API_ALREADY_REGISTERED",
                    "API is already registered on-chain.",
                )

            document = prepare_document(raw_file, filename)

            # Recheck the API before publishing the local result.
            if self.runtime.blockchain.api_exists(api_id):
                raise ContractWorkflowError(
                    409,
                    "API_ALREADY_REGISTERED",
                    "API was registered during preparation.",
                )

            artifact = self.storage.store(
                deployment_id=self.runtime.deployment_id,
                artifact_type="OPENAPI",
                canonical_bytes=document.canonical_bytes,
                expected_sha256=document.sha256,
            )

            return persist_baseline_result(
                self.runtime.database,
                reservation=reservation,
                provider=provider,
                api_name=api_name,
                artifact=artifact,
            )

        except BaseException:
            self._fail(reservation)
            raise

    def _read_state(self, api_id: str):
        
        api = self.runtime.blockchain.get_api(api_id)

        if not api.exists:
            raise ContractWorkflowError(
                404, "API_NOT_FOUND", "API not found."
            )

        baseline = self.runtime.blockchain.get_baseline(api_id)
        policy = self.runtime.blockchain.get_compatibility_policy()

        return api, baseline, policy

    @staticmethod
    def _state_identity(state):
        api, baseline, policy = state

        return (
            api.provider.lower(),
            api.latest_approved_version,
            api.latest_approved_hash.lower(),
            api.pending_proposal_id,
            baseline.version,
            baseline.open_api_hash.lower(),
            policy.strategy_id.lower(),
            policy.policy_version,
        )

    def _require_state_unchanged(self, api_id, original):
        current = self._read_state(api_id)

        if self._state_identity(current) != self._state_identity(original):
            raise ContractWorkflowError(
                409,
                "BASELINE_CHANGED",
                "Blockchain state changed during analysis.",
            )

    def _load_baseline(self, baseline) -> OpenAPIDocument:
        with self.runtime.database.connection() as connection:
            row = ArtifactRepository(connection).find(
                deployment_id=self.runtime.deployment_id,
                artifact_type="OPENAPI",
                sha256=baseline.open_api_hash,
            )

        if row is None:
            raise ContractWorkflowError(
                503,
                "ARTIFACT_UNAVAILABLE",
                "Authorized baseline is not stored locally.",
            )

        from ..infrastructure.persistence import StoredArtifact

        artifact = StoredArtifact.from_row(row)

        raw = self.storage.read(
            artifact,
            expected_sha256=baseline.open_api_hash,
        )

        document = prepare_document(raw, "baseline.json")

        if document.sha256 != baseline.open_api_hash.lower():
            raise ContractWorkflowError(
                500,
                "ARTIFACT_INTEGRITY_ERROR",
                "Stored baseline digest mismatch.",
            )

        return document

    def analyze_candidate(
        self,
        *,
        provider: str,
        api_id: str,
        candidate_version: str,
        raw_file: bytes,
        filename: str,
        idempotency_key: str,
    ) -> dict:
        api_id = normalize_bytes32(api_id)
        provider = normalize_address(provider)

        reservation = self._reserve(
            wallet=provider,
            scope=analysis_scope(api_id),
            key=idempotency_key,
            fields={
                "apiId": api_id,
                "candidateVersion": candidate_version,
            },
            raw=raw_file,
        )

        if reservation.replay:
            return reservation.response()

        try:
            initial = self._read_state(api_id)
            api, baseline, policy = initial

            if api.provider.lower() != provider:
                raise ContractWorkflowError(
                    403,
                    "INSUFFICIENT_PERMISSIONS",
                    "API ownership has changed.",
                )

            if api.pending_proposal_id != 0:
                raise ContractWorkflowError(
                    409,
                    "PENDING_PROPOSAL_EXISTS",
                    "A proposal is already pending.",
                )

            if (
                baseline.version != api.latest_approved_version
                or baseline.open_api_hash.lower()
                != api.latest_approved_hash.lower()
            ):
                raise ContractWorkflowError(
                    503,
                    "BLOCKCHAIN_CONTEXT_UNAVAILABLE",
                    "Inconsistent blockchain baseline.",
                )

            if int(candidate_version) != baseline.version + 1:
                raise ContractWorkflowError(
                    409,
                    "INVALID_CANDIDATE_VERSION",
                    "Candidate version must follow the baseline.",
                )

            try:
                selected = select_compatibility_policy(
                    bytes.fromhex(policy.strategy_id[2:]),
                    policy.policy_version,
                )
            except UnsupportedCompatibilityPolicyError as exc:
                raise ContractWorkflowError(
                    503,
                    "UNSUPPORTED_ACTIVE_POLICY",
                    "Active compatibility policy is unsupported.",
                ) from exc

            baseline_doc = self._load_baseline(baseline)
            candidate_doc = prepare_document(raw_file, filename)

            checker = CompatibilityChecker(selected.strategy)

            report = checker.analyze(
                identity=ReportIdentity(
                    reportVersion="1",
                    apiId=api_id,
                ),
                baseline=SpecificationIdentity(
                    version=str(baseline.version),
                    openApiHash=baseline_doc.sha256,
                ),
                candidate=SpecificationIdentity(
                    version=candidate_version,
                    openApiHash=candidate_doc.sha256,
                ),
                baseline_document=baseline_doc.document,
                candidate_document=candidate_doc.document,
                policy_version=selected.policy_version,
            )

            report_artifact = serialize_report(report)

            notary = NotaryEngine(
                read_active_notary=lambda: (
                    self.runtime.blockchain
                    .get_notary_config()
                    .active_notary
                )
            )

            context = self.runtime.blockchain.get_latest_block()

            domain = EIP712Domain(
                chainId=self.runtime.blockchain.get_chain_id(),
                verifyingContract=self._governance_address(),
            )

            signed = notary.issue_attestation(
                artifact=report_artifact,
                provider=provider,
                domain=domain,
                blockchain_timestamp=context.timestamp,
            )

            self._require_state_unchanged(api_id, initial)

            stored_baseline = self._stored_artifact(
                "OPENAPI", baseline_doc
            )
            stored_candidate = self._stored_artifact(
                "OPENAPI", candidate_doc
            )
            stored_report = self.storage.store(
                deployment_id=self.runtime.deployment_id,
                artifact_type="REPORT",
                canonical_bytes=report_artifact.canonical_bytes,
                expected_sha256=report_artifact.report_hash,
            )

            prepared = prepare_signed_analysis(
                report_artifact=report_artifact,
                signed=signed,
                baseline=stored_baseline,
                candidate=stored_candidate,
                report=stored_report,
            )

            return persist_analysis_result(
                self.runtime.database,
                reservation=reservation,
                prepared=prepared,
            )

        except BaseException:
            self._fail(reservation)
            raise

    def _governance_address(self) -> str:
        from ..infrastructure.persistence import DeploymentRepository

        with self.runtime.database.connection() as connection:
            context = DeploymentRepository(connection).require_active()

        if context["deployment_id"] != self.runtime.deployment_id:
            raise ContractWorkflowError(
                503,
                "BLOCKCHAIN_CONTEXT_UNAVAILABLE",
                "Deployment context mismatch.",
            )

        return context["governance_address"]

    def _stored_artifact(
        self, artifact_type: str, document: OpenAPIDocument
    ):
        return self.storage.store(
            deployment_id=self.runtime.deployment_id,
            artifact_type=artifact_type,
            canonical_bytes=document.canonical_bytes,
            expected_sha256=document.sha256,
        )
