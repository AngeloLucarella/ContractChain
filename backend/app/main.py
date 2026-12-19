import os
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from web3 import Web3
from .api.dependencies import (
    AuthenticatedIdentity,
    ContractRoleReader,
    RestRuntime,
    get_identity,
    get_runtime,
    has_admin_role,
    api_error,
)
from .schemas.rest import IdentityResponse
from .infrastructure.persistence import (
    Database,
    DeploymentRepository,
    normalize_address,
)
from .api.contracts import router as contracts_router
from .api.retrieval import router as retrieval_router
from .api.governance import router as governance_router
from fastapi.openapi.utils import get_openapi
from starlette.exceptions import HTTPException as StarletteHTTPException
from .api.security import (
    RestSecurityLimits,
    RestSecurityMiddleware,
)
from .schemas.rest import ErrorResponse


def build_runtime() -> RestRuntime:
    from .infrastructure.blockchain import (
        BlockchainAdapter,
        load_deployment_manifest,
    )

    manifest_path = os.environ.get(
        "BLOCKCHAIN_DEPLOYMENT_MANIFEST"
    )
    rpc_url = os.environ.get("BLOCKCHAIN_RPC_URL")

    if not manifest_path or not rpc_url:
        raise RuntimeError(
            "Blockchain manifest and RPC URL are required"
        )

    manifest = load_deployment_manifest(
        Path(manifest_path).resolve()
    )

    web3 = Web3(
        Web3.HTTPProvider(
            rpc_url,
            request_kwargs={"timeout": 10},
        )
    )

    adapter = BlockchainAdapter(web3, manifest)
    adapter.verify_context()

    database = Database(
        os.environ.get(
            "DATABASE_PATH",
            "backend/data/contractchain.db",
        ),
        busy_timeout_ms=int(
            os.environ.get(
                "SQLITE_BUSY_TIMEOUT_MS", "5000"
            )
        ),
    )

    database.initialize()

    with database.connection() as connection:
        context = DeploymentRepository(
            connection
        ).require_active()

        if context["chain_id"] != str(manifest.chain_id):
            raise RuntimeError("Deployment chain ID mismatch")

        if context["governance_address"] != normalize_address(
            manifest.governance.address
        ):
            raise RuntimeError("Governance address mismatch")

        if context["registry_address"] != normalize_address(
            manifest.registry.address
        ):
            raise RuntimeError("Registry address mismatch")

        deployment_id = context["deployment_id"]

    roles = ContractRoleReader(web3, manifest)

    return RestRuntime(
        database=database,
        blockchain=adapter,
        roles=roles,
        deployment_id=deployment_id,
    )


def create_app(runtime: RestRuntime | None = None) -> FastAPI:

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runtime = (
            runtime if runtime is not None
            else build_runtime()
        )

        yield

        app.state.runtime = None
        
    app = FastAPI(
        title="ContractChain REST API",
        description=(
            "Off-chain contract analysis, attestation "
            "and blockchain governance consultation."
        ),
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    origins = [
        origin.strip()
        for origin in os.environ.get(
            "CORS_ALLOWED_ORIGINS",
            "http://localhost:5173",
        ).split(",")
        if origin.strip()
    ]

    if "*" in origins:
        raise RuntimeError("Wildcard CORS is not permitted")

    app.add_middleware(
        RestSecurityMiddleware,
        limits=RestSecurityLimits.from_environment(),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
        ],
        expose_headers=[
            "X-Artifact-SHA256",
            "X-Request-ID",
        ],
    )
    
    app.add_middleware(
        RestSecurityMiddleware,
        limits=RestSecurityLimits.from_environment(),
    )

    @app.middleware("http")
    async def request_metadata(request: Request, call_next):
        request_id = str(uuid4())
        request.state.request_id = request_id

        response = await call_next(request)

        response.headers["X-Request-ID"] = request_id
        response.headers["Cache-Control"] = "no-store"

        return response

    def error_response(
        request: Request,
        status_code: int,
        code: str,
        message: str,
        details: dict | None = None,
    ) -> JSONResponse:
        headers = {}

        if status_code == 401:
            headers["WWW-Authenticate"] = "Bearer"

        return JSONResponse(
            status_code=status_code,
            headers=headers,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "details": details,
                    "requestId": getattr(
                        request.state,
                        "request_id",
                        str(uuid4()),
                    ),
                }
            },
        )

    
    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        request: Request,
        exc: StarletteHTTPException,
    ):
        codes = {
            400: "INVALID_REQUEST",
            401: "AUTHENTICATION_REQUIRED",
            403: "INSUFFICIENT_PERMISSIONS",
            404: "RESOURCE_NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            413: "FILE_TOO_LARGE",
            415: "UNSUPPORTED_MEDIA_TYPE",
            422: "VALIDATION_ERROR",
            429: "RATE_LIMIT_EXCEEDED",
            503: "BLOCKCHAIN_UNAVAILABLE",
        }

        detail = (
            exc.detail
            if isinstance(exc.detail, dict)
            else {}
        )

        result = error_response(
            request,
            exc.status_code,
            detail.get(
                "code",
                codes.get(exc.status_code, "INVALID_REQUEST"),
            ),
            detail.get("message", "Request failed."),
            detail.get("details"),
        )

        if exc.status_code == 401:
            result.headers["WWW-Authenticate"] = "Bearer"

        if exc.status_code == 405 and exc.headers:
            if "Allow" in exc.headers:
                result.headers["Allow"] = exc.headers["Allow"]

        if exc.status_code in (429, 503) and exc.headers:
            retry_after = exc.headers.get("Retry-After")
            if retry_after is not None:
                result.headers["Retry-After"] = retry_after

        return result


    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ):
        violations = [
            {
                "location": "/" + "/".join(
                    str(part) for part in error["loc"]
                ),
                "reason": error["type"],
            }
            for error in exc.errors()
        ]

        return error_response(
            request,
            422,
            "VALIDATION_ERROR",
            "Request validation failed.",
            {"violations": violations},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(
        request: Request,
        exc: Exception,
    ):
        return error_response(
            request,
            500,
            "INTERNAL_ERROR",
            "Unexpected server error.",
        )

    @app.get(
        "/api/v1/auth/me",
        response_model=IdentityResponse,
        tags=["Authentication"],
    )
    def get_current_identity(
        identity: AuthenticatedIdentity = Depends(
            get_identity
        ),
        runtime: RestRuntime = Depends(get_runtime),
    ):
        governance_admin = has_admin_role(
            runtime, identity, "governance"
        )

        registry_admin = has_admin_role(
            runtime, identity, "registry"
        )

        return IdentityResponse(
            walletAddress=identity.wallet_address,
            isGovernanceAdmin=governance_admin,
            isRegistryAdmin=registry_admin,
        )

    app.include_router(contracts_router)
    app.include_router(retrieval_router)
    app.include_router(governance_router)


    def contractchain_openapi():
        if app.openapi_schema is not None:
            return app.openapi_schema

        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )

        error_schema = {
            "type": "object",
            "required": ["error"],
            "properties": {
                "error": {
                    "type": "object",
                    "required": [
                        "code", "message", "details", "requestId"
                    ],
                    "properties": {
                        "code": {"type": "string"},
                        "message": {"type": "string"},
                        "details": {
                            "anyOf": [
                                {"type": "object"},
                                {"type": "null"},
                            ]
                        },
                        "requestId": {"type": "string"},
                    },
                }
            },
        }

        raw_suffixes = (
            "/baseline",
            "/report",
            "/candidate",
            "/specification",
        )

        error_codes = {
            "400": "Malformed request",
            "401": "Authentication required",
            "403": "Insufficient permissions",
            "404": "Resource not found",
            "409": "Conflict",
            "413": "File too large",
            "415": "Unsupported media type",
            "422": "Validation error",
            "429": "Rate limit exceeded",
            "500": "Server or integrity error",
            "503": "Dependency unavailable",
        }

        for path, methods in schema["paths"].items():
            if not path.startswith("/api/v1/"):
                continue

            for method, operation in methods.items():
                if method not in {
                    "get", "post", "put", "patch", "delete"
                }:
                    continue

                responses = operation.setdefault("responses", {})

                for code, description in error_codes.items():
                    responses.setdefault(code, {
                        "description": description,
                        "content": {
                            "application/json": {
                                "schema": error_schema,
                            }
                        },
                    })

                if (
                    method == "get"
                    and path.endswith(raw_suffixes)
                ):
                    responses["200"] = {
                        "description": (
                            "Original canonical JSON bytes, "
                            "verified using SHA-256."
                        ),
                        "headers": {
                            "X-Artifact-SHA256": {
                                "description": (
                                    "Verified canonical artifact digest."
                                ),
                                "schema": {
                                    "type": "string",
                                    "pattern": (
                                        "^0x[0-9a-f]{64}$"
                                    ),
                                },
                            }
                        },
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "additionalProperties": True,
                                },
                            },
                        },
                    }

        app.openapi_schema = schema
        return schema

    app.openapi = contractchain_openapi

    return app


app = create_app()
