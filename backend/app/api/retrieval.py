import os
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Response
from .dependencies import (
    AuthenticatedIdentity,
    RestRuntime,
    api_error,
    authorize_analysis,
    authorize_api,
    authorize_proposal,
    get_identity,
    get_runtime,
)
from ..schemas.rest import (
    AnalysisResponse,
    AttestationResponse,
    bytes32_hex,
    canonical_uuid,
    positive_uint256_string,
)
from ..infrastructure.persistence import (
    AnalysisRepository,
    AttestationRepository,
    ArtifactRepository,
    ArtifactStorage,
    StoredArtifact,
    ArtifactIntegrityError,
    ArtifactUnavailableError,
    PersistenceError,
)


router = APIRouter(prefix="/api/v1")


def _uuid(value: str) -> str:
    try:
        return canonical_uuid(value)
    except ValueError as exc:
        raise api_error(
            422, "VALIDATION_ERROR", "Invalid UUID."
        ) from exc


def _api_id(value: str) -> str:
    try:
        return bytes32_hex(value)
    except ValueError as exc:
        raise api_error(
            422, "VALIDATION_ERROR", "Invalid API identifier."
        ) from exc


def _positive_uint(value: str) -> int:
    try:
        return int(positive_uint256_string(value))
    except ValueError as exc:
        raise api_error(
            422, "VALIDATION_ERROR", "Invalid uint256 identifier."
        ) from exc


def _storage() -> ArtifactStorage:
    return ArtifactStorage(
        Path(os.environ.get(
            "ARTIFACTS_PATH",
            "backend/data/artifacts",
        ))
    )


def _chain_read(operation):
    try:
        return operation()
    except HTTPException:
        raise
    except Exception as exc:
        raise api_error(
            503,
            "BLOCKCHAIN_UNAVAILABLE",
            "Authoritative blockchain data is unavailable.",
        ) from exc



def _analysis_record(
    runtime: RestRuntime,
    identity: AuthenticatedIdentity,
    analysis_id: str,
    *,
    not_found_code: str = "ANALYSIS_NOT_FOUND",
):
    analysis_id = _uuid(analysis_id)

    with runtime.database.connection() as connection:
        analysis = AnalysisRepository(connection).get(
            runtime.deployment_id,
            analysis_id,
        )

    if analysis is None:
        raise api_error(
            404, not_found_code, "Resource not found."
        )

    try:
        authorize_analysis(
            runtime,
            identity,
            api_id=analysis["api_id"],
            provider_address=analysis["provider_address"],
        )
    except HTTPException as exc:
        if exc.status_code == 404:
            raise api_error(
                404, not_found_code, "Resource not found."
            ) from exc
        raise

    return analysis



def _attestation_response(
    runtime: RestRuntime,
    analysis_id: str,
    *,
    include_analysis: bool,
) -> dict:
    with runtime.database.connection() as connection:
        repository = AttestationRepository(connection)

        row = repository.find_by_analysis(
            runtime.deployment_id,
            analysis_id,
        )

        if row is None:
            raise api_error(
                500,
                "PERSISTENCE_ERROR",
                "Completed analysis is missing its attestation.",
            )

        return repository.response(
            runtime.deployment_id,
            row["attestation_id"],
            include_analysis=include_analysis,
        )


def _artifact_response(
    runtime: RestRuntime,
    *,
    artifact_type: str,
    expected_hash: str,
    artifact_id: str | None = None,
) -> Response:
    """Return original verified bytes, never regenerated JSON."""
    try:
        expected_hash = bytes32_hex(expected_hash)

        with runtime.database.connection() as connection:
            repository = ArtifactRepository(connection)

            if artifact_id is None:
                row = repository.find(
                    deployment_id=runtime.deployment_id,
                    artifact_type=artifact_type,
                    sha256=expected_hash,
                )
            else:
                row = repository.get(
                    deployment_id=runtime.deployment_id,
                    artifact_id=artifact_id,
                )

        if row is None:
            raise ArtifactUnavailableError(
                "Artifact metadata does not exist"
            )

        if (
            row["artifact_type"] != artifact_type
            or row["sha256"] != expected_hash
        ):
            raise ArtifactIntegrityError(
                "Artifact reference does not match expected identity"
            )

        artifact = StoredArtifact.from_row(row)

        raw = _storage().read(
            artifact,
            expected_sha256=expected_hash,
        )

        return Response(
            content=raw,
            media_type="application/json",
            headers={
                "X-Artifact-SHA256": expected_hash,
                "Cache-Control": "no-store",
            },
        )

    except HTTPException:
        raise

    except ArtifactUnavailableError as exc:
        raise api_error(
            503,
            "ARTIFACT_UNAVAILABLE",
            "Required artifact is unavailable.",
        ) from exc

    except ArtifactIntegrityError as exc:
        raise api_error(
            500,
            "ARTIFACT_INTEGRITY_ERROR",
            "Artifact integrity verification failed.",
        ) from exc

    except PersistenceError as exc:
        raise api_error(
            500,
            "PERSISTENCE_ERROR",
            "Unable to retrieve artifact metadata.",
        ) from exc


@router.get(
    "/analyses/{analysis_id}",
    response_model=AnalysisResponse,
    tags=["Analyses"],
)
def get_analysis(
    analysis_id: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    analysis = _analysis_record(runtime, identity, analysis_id)

    return _attestation_response(
        runtime,
        analysis["analysis_id"],
        include_analysis=True,
    )


@router.get(
    "/attestations/{attestation_id}",
    response_model=AttestationResponse,
    tags=["Attestations"],
)
def get_attestation(
    attestation_id: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    attestation_id = _uuid(attestation_id)

    with runtime.database.connection() as connection:
        attestation = AttestationRepository(connection).get(
            runtime.deployment_id,
            attestation_id,
        )

    if attestation is None:
        raise api_error(
            404, "ATTESTATION_NOT_FOUND",
            "Attestation not found.",
        )

    analysis = _analysis_record(
        runtime,
        identity,
        attestation["analysis_id"],
        not_found_code="ATTESTATION_NOT_FOUND",
    )

    with runtime.database.connection() as connection:
        return AttestationRepository(connection).response(
            runtime.deployment_id,
            attestation_id,
            include_analysis=False,
        )


@router.get(
    "/analyses/{analysis_id}/report",
    tags=["Analyses"],
    response_class=Response,
)
def get_analysis_report(
    analysis_id: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    analysis = _analysis_record(runtime, identity, analysis_id)

    attestation = _attestation_response(
        runtime,
        analysis["analysis_id"],
        include_analysis=False,
    )

    return _artifact_response(
        runtime,
        artifact_type="REPORT",
        artifact_id=analysis["report_artifact_id"],
        expected_hash=attestation["attestation"]["reportHash"],
    )


@router.get(
    "/analyses/{analysis_id}/candidate",
    tags=["Analyses"],
    response_class=Response,
)
def get_analysis_candidate(
    analysis_id: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    analysis = _analysis_record(runtime, identity, analysis_id)

    attestation = _attestation_response(
        runtime,
        analysis["analysis_id"],
        include_analysis=False,
    )

    return _artifact_response(
        runtime,
        artifact_type="OPENAPI",
        artifact_id=analysis["candidate_artifact_id"],
        expected_hash=attestation["attestation"]["openApiHash"],
    )


@router.get(
    "/apis/{api_id}/baseline",
    tags=["API Artifacts"],
    response_class=Response,
)
def get_api_baseline(
    api_id: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    api_id = _api_id(api_id)
    authorize_api(runtime, identity, api_id)

    baseline = _chain_read(
        lambda: runtime.blockchain.get_baseline(api_id)
    )

    if baseline.version < 1:
        raise api_error(
            503,
            "BLOCKCHAIN_CONTEXT_UNAVAILABLE",
            "Registered API has no valid baseline.",
        )

    return _artifact_response(
        runtime,
        artifact_type="OPENAPI",
        expected_hash=baseline.open_api_hash,
    )


@router.get(
    "/apis/{api_id}/versions/{version}/specification",
    tags=["API Artifacts"],
    response_class=Response,
)
def get_release_specification(
    api_id: str,
    version: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    api_id = _api_id(api_id)
    version_number = _positive_uint(version)

    authorize_api(runtime, identity, api_id)

    release = _chain_read(
        lambda: runtime.blockchain.get_authorized_release(
            api_id, version_number
        )
    )

    if not release.authorized:
        raise api_error(
            404,
            "RELEASE_NOT_FOUND",
            "Authorized release not found.",
        )

    return _artifact_response(
        runtime,
        artifact_type="OPENAPI",
        expected_hash=release.open_api_hash,
    )


@router.get(
    "/proposals/{proposal_id}/report",
    tags=["Proposal Artifacts"],
    response_class=Response,
)
def get_proposal_report(
    proposal_id: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    proposal_id = str(_positive_uint(proposal_id))

    proposal = authorize_proposal(
        runtime, identity, proposal_id
    )

    return _artifact_response(
        runtime,
        artifact_type="REPORT",
        expected_hash=proposal.report_hash,
    )


@router.get(
    "/proposals/{proposal_id}/specification",
    tags=["Proposal Artifacts"],
    response_class=Response,
)
def get_proposal_specification(
    proposal_id: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    proposal_id = str(_positive_uint(proposal_id))

    proposal = authorize_proposal(
        runtime, identity, proposal_id
    )

    return _artifact_response(
        runtime,
        artifact_type="OPENAPI",
        expected_hash=proposal.open_api_hash,
    )
