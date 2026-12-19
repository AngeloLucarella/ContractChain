import os
from uuid import UUID
from contractchain_openapi import ParseError
from contractchain_openapi import ValidationError as OpenAPIValidationError
from fastapi import (
    APIRouter, Depends, File, Form, Header,
    Request, UploadFile,
)
from starlette.concurrency import run_in_threadpool
from .dependencies import (
    AuthenticatedIdentity, RestRuntime,
    authorize_api, get_identity, get_runtime,
    require_governance_admin, api_error,
)
from ..schemas.rest import (
    AnalysisResponse, BaselinePreparationResponse,
    api_name, bytes32_hex, ethereum_address,
    positive_uint256_string,
)
from ..services.contract_manager import (
    ContractManager, ContractWorkflowError,
)
from ..infrastructure.persistence import (
    IdempotencyKeyReusedError,
    RequestInProgressError,
    ArtifactIntegrityError,
    ArtifactUnavailableError,
    PersistenceError,
)
from ..services.notary import (
    NotaryVerificationError,
    NotaryConfigurationError,
)


router = APIRouter(prefix="/api/v1")
MAX_UPLOAD_BYTES = int(
    os.environ.get("REST_MAX_UPLOAD_BYTES", str(5 * 1024 * 1024))
)

def idempotency_key_dependency(
    key: str = Header(..., alias="Idempotency-Key"),
) -> str:
    try:
        if str(UUID(key)) != key:
            raise ValueError()
    except (TypeError, ValueError) as exc:
        raise api_error(
            422, "VALIDATION_ERROR",
            "Idempotency-Key must be a canonical UUID.",
        ) from exc
    return key


async def read_upload(
    request: Request,
    file: UploadFile,
    expected_fields: set[str],
) -> tuple[bytes, str]:
    form = await request.form()

    if set(form.keys()) != expected_fields:
        raise api_error(
            422, "VALIDATION_ERROR",
            "Unexpected or missing multipart fields.",
        )

    if any(
        len(form.getlist(key)) != 1
        for key in expected_fields
    ):
        raise api_error(
            422, "VALIDATION_ERROR",
            "Duplicate multipart fields are forbidden.",
        )

    filename = file.filename or ""
    if not filename.lower().endswith(
        (".json", ".yaml", ".yml")
    ):
        raise api_error(
            415, "UNSUPPORTED_MEDIA_TYPE",
            "Expected an OpenAPI JSON or YAML file.",
        )

    if file.content_type not in {
        "application/json",
        "application/yaml",
        "application/x-yaml",
        "text/yaml",
        "text/plain",
        "application/octet-stream",
    }:
        raise api_error(
            415, "UNSUPPORTED_MEDIA_TYPE",
            "Unsupported OpenAPI media type.",
        )

    for field_name in expected_fields - {"file"}:
        value = form.get(field_name)

        if not isinstance(value, str) or len(value) > 256:
            raise api_error(
                422,
                "VALIDATION_ERROR",
                "Invalid multipart text field.",
            )

    raw = await file.read(MAX_UPLOAD_BYTES + 1)

    if len(raw) > MAX_UPLOAD_BYTES:
        raise api_error(
            413, "FILE_TOO_LARGE",
            f"OpenAPI file exceeds {MAX_UPLOAD_BYTES / (1024 * 1024):.1f} MiB.",
        )

    if not raw:
        raise api_error(
            422, "INVALID_OPENAPI_DOCUMENT",
            "OpenAPI document is empty.",
        )

    return raw, filename


def execute(operation):
    try:
        return operation()

    except ContractWorkflowError as exc:
        raise api_error(
            exc.status_code, exc.code, str(exc)
        ) from exc

    except IdempotencyKeyReusedError as exc:
        raise api_error(
            409, "IDEMPOTENCY_KEY_REUSED",
            "Key reused with different request data.",
        ) from exc

    except RequestInProgressError as exc:
        raise api_error(
            409, "REQUEST_IN_PROGRESS",
            "The same request is already in progress.",
        ) from exc

    except (ParseError, OpenAPIValidationError) as exc:
        raise api_error(
            422, "INVALID_OPENAPI_DOCUMENT",
            "Invalid OpenAPI document.",
        ) from exc

    except ArtifactUnavailableError as exc:
        raise api_error(
            503, "ARTIFACT_UNAVAILABLE",
            "Required artifact unavailable.",
        ) from exc

    except ArtifactIntegrityError as exc:
        raise api_error(
            500, "ARTIFACT_INTEGRITY_ERROR",
            "Artifact integrity check failed.",
        ) from exc

    except (
        NotaryVerificationError,
        NotaryConfigurationError,
    ) as exc:
        raise api_error(
            503, "NOTARY_UNAVAILABLE",
            "Notary is unavailable.",
        ) from exc

    except PersistenceError as exc:
        raise api_error(
            500, "PERSISTENCE_ERROR",
            "Operation could not be persisted.",
        ) from exc


@router.post(
    "/baselines/prepare",
    status_code=201,
    response_model=BaselinePreparationResponse,
    tags=["Baselines"],
)
async def prepare_baseline_endpoint(
    request: Request,
    provider: str = Form(...),
    api_name_value: str = Form(..., alias="apiName"),
    file: UploadFile = File(...),
    key: str = Depends(idempotency_key_dependency),
    identity: AuthenticatedIdentity = Depends(
        require_governance_admin
    ),
    runtime: RestRuntime = Depends(get_runtime),
):
    try:
        provider = ethereum_address(provider)
        api_name_value = api_name(api_name_value)
    except ValueError as exc:
        raise api_error(
            422, "VALIDATION_ERROR",
            "Invalid provider or API name.",
        ) from exc

    raw, filename = await read_upload(
        request,
        file,
        {"provider", "apiName", "file"},
    )

    manager = ContractManager(runtime)

    return await run_in_threadpool(
        execute,
        lambda: manager.prepare_baseline(
            administrator=identity.wallet_address,
            provider=provider,
            api_name=api_name_value,
            raw_file=raw,
            filename=filename,
            idempotency_key=key,
        ),
    )


@router.post(
    "/apis/{api_id}/analyses",
    status_code=201,
    response_model=AnalysisResponse,
    tags=["Analyses"],
)
async def analyze_candidate_endpoint(
    request: Request,
    api_id: str,
    candidate_version: str = Form(
        ..., alias="candidateVersion"
    ),
    file: UploadFile = File(...),
    key: str = Depends(idempotency_key_dependency),
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    try:
        api_id = bytes32_hex(api_id)
        candidate_version = positive_uint256_string(
            candidate_version
        )
    except ValueError as exc:
        raise api_error(
            422, "VALIDATION_ERROR",
            "Invalid API ID or candidate version.",
        ) from exc

    await run_in_threadpool(
        lambda: authorize_api(
            runtime,
            identity,
            api_id,
            provider_only=True,
        )
    )

    raw, filename = await read_upload(
        request,
        file,
        {"candidateVersion", "file"},
    )

    manager = ContractManager(runtime)

    return await run_in_threadpool(
        execute,
        lambda: manager.analyze_candidate(
            provider=identity.wallet_address,
            api_id=api_id,
            candidate_version=candidate_version,
            raw_file=raw,
            filename=filename,
            idempotency_key=key,
        ),
    )
