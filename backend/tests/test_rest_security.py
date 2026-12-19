import re
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from backend.app.main import create_app
from backend.app.api.security import (
    RestSecurityLimits,
    RestSecurityMiddleware,
)


EXPECTED_OPERATIONS = {
    ("GET", "/api/v1/auth/me"),
    ("POST", "/api/v1/baselines/prepare"),
    ("GET", "/api/v1/apis"),
    ("GET", "/api/v1/apis/{apiId}"),
    ("GET", "/api/v1/apis/{apiId}/baseline"),
    ("GET", "/api/v1/apis/{apiId}/consumers"),
    ("GET", "/api/v1/apis/{apiId}/proposals"),
    ("GET", "/api/v1/apis/{apiId}/releases"),
    ("GET", "/api/v1/apis/{apiId}/versions/{version}/specification"),
    ("POST", "/api/v1/apis/{apiId}/analyses"),
    ("GET", "/api/v1/analyses/{analysisId}"),
    ("GET", "/api/v1/analyses/{analysisId}/report"),
    ("GET", "/api/v1/analyses/{analysisId}/candidate"),
    ("GET", "/api/v1/attestations/{attestationId}"),
    ("GET", "/api/v1/proposals/{proposalId}"),
    ("GET", "/api/v1/proposals/{proposalId}/consumers"),
    ("GET", "/api/v1/proposals/{proposalId}/objections"),
    ("GET", "/api/v1/proposals/{proposalId}/report"),
    ("GET", "/api/v1/proposals/{proposalId}/specification"),
    ("GET", "/api/v1/proposals/{proposalId}/publication"),
    ("GET", "/api/v1/proposals/{proposalId}/notifications"),
    ("GET", "/api/v1/governance/policy"),
    ("GET", "/api/v1/governance/notaries"),
}


def normalize_path(path: str) -> str:
    names = {
        "api_id": "apiId",
        "analysis_id": "analysisId",
        "attestation_id": "attestationId",
        "proposal_id": "proposalId",
    }

    for original, public in names.items():
        path = path.replace(
            "{" + original + "}",
            "{" + public + "}",
        )

    return path


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("REST_CREATION_REQUESTS_PER_MINUTE", "100")
    monkeypatch.setenv("REST_AUTH_REQUESTS_PER_MINUTE", "100")

    return create_app(
        runtime=SimpleNamespace()
    )


def test_exactly_23_application_operations(app):
    with TestClient(app) as client:
        schema = client.get("/openapi.json").json()

    operations = {
        (method.upper(), normalize_path(path))
        for path, methods in schema["paths"].items()
        if path.startswith("/api/v1/")
        for method in methods
        if method.lower() in {
            "get", "post", "put", "patch", "delete"
        }
    }

    assert len(EXPECTED_OPERATIONS) == 23
    assert operations == EXPECTED_OPERATIONS


def test_bearer_authentication_is_documented(app):
    with TestClient(app) as client:
        schema = client.get("/openapi.json").json()

    scheme = schema["components"]["securitySchemes"][
        "ContractChainBearer"
    ]

    assert scheme["type"] == "http"
    assert scheme["scheme"].lower() == "bearer"

    operation = schema["paths"]["/api/v1/auth/me"]["get"]

    assert any(
        "ContractChainBearer" in requirement
        for requirement in operation["security"]
    )


@pytest.mark.parametrize(
    "path",
    ["/docs", "/redoc", "/openapi.json"],
)
def test_documentation_routes(app, path):
    with TestClient(app) as client:
        response = client.get(path)

    assert response.status_code == 200


def test_raw_artifact_response_has_hash_header(app):
    with TestClient(app) as client:
        schema = client.get("/openapi.json").json()

    operation = schema["paths"][
        "/api/v1/analyses/{analysis_id}/report"
    ]["get"]

    response = operation["responses"]["200"]

    assert "application/json" in response["content"]
    assert "X-Artifact-SHA256" in response["headers"]


def test_errors_are_documented(app):
    with TestClient(app) as client:
        schema = client.get("/openapi.json").json()

    operation = schema["paths"][
        "/api/v1/baselines/prepare"
    ]["post"]

    for code in ("401", "403", "409", "413", "422", "429", "503"):
        assert code in operation["responses"]


def test_unknown_route_returns_uniform_error(app):
    with TestClient(app) as client:
        response = client.get("/api/v1/not-existing")

    assert response.status_code == 404

    error = response.json()["error"]

    assert set(error) == {
        "code", "message", "details", "requestId"
    }
    assert error["requestId"]
    assert response.headers["Cache-Control"] == "no-store"


def test_method_not_allowed_returns_uniform_error(app):
    with TestClient(app) as client:
        response = client.put("/api/v1/auth/me")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == (
        "METHOD_NOT_ALLOWED"
    )
    assert "GET" in response.headers["Allow"]


def limited_app(
    *,
    upload_limit=128,
    overhead=64,
    creation_rate=3,
    auth_rate=3,
    concurrency=2,
):
    async def endpoint(request):
        return JSONResponse({"ok": True})

    app = Starlette(routes=[
        Route(
            "/api/v1/auth/me",
            endpoint,
            methods=["GET"],
        ),
        Route(
            "/api/v1/baselines/prepare",
            endpoint,
            methods=["POST"],
        ),
    ])

    app.add_middleware(
        RestSecurityMiddleware,
        limits=RestSecurityLimits(
            max_upload_bytes=upload_limit,
            multipart_overhead_bytes=overhead,
            max_concurrent_creations=concurrency,
            creation_requests_per_minute=creation_rate,
            authentication_requests_per_minute=auth_rate,
        ),
    )

    return app


def test_authentication_rate_limit():
    app = limited_app(auth_rate=2)

    with TestClient(app) as client:
        assert client.get("/api/v1/auth/me").status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 200

        response = client.get("/api/v1/auth/me")

    assert response.status_code == 429
    assert response.json()["error"]["code"] == (
        "RATE_LIMIT_EXCEEDED"
    )
    assert int(response.headers["Retry-After"]) >= 1


def test_actual_multipart_body_limit():
    app = limited_app(
        upload_limit=64,
        overhead=32,
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/baselines/prepare",
            files={
                "file": (
                    "api.json",
                    b"x" * 256,
                    "application/json",
                )
            },
        )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_non_multipart_creation_rejected():
    app = limited_app()

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/baselines/prepare",
            json={"provider": "not-multipart"},
        )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == (
        "UNSUPPORTED_MEDIA_TYPE"
    )


def test_concurrency_limit():
    limits = RestSecurityLimits(
        max_concurrent_creations=2
    )

    assert limits.acquire_creation()
    assert limits.acquire_creation()
    assert not limits.acquire_creation()

    limits.release_creation()

    assert limits.acquire_creation()

    limits.release_creation()
    limits.release_creation()


def test_invalid_security_configuration(monkeypatch):
    monkeypatch.setenv(
        "REST_CREATION_REQUESTS_PER_MINUTE",
        "not-a-number",
    )

    with pytest.raises(ValueError):
        RestSecurityLimits.from_environment()
