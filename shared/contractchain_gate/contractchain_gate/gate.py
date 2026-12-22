from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI

from .blockchain_client import (
    GovernanceReader,
    Web3GovernanceReader,
    load_gate_manifest,
    verify_release_authorization,
)
from .config import GateConfig
from .errors import DeploymentGateError
from .identity import derive_api_id, derive_api_id_hex
from .openapi_guard import extract_app_openapi_hash

logger = logging.getLogger("contractchain.gate")


@dataclass(frozen=True)
class GateVerificationResult:
    api_id_hex: str
    version: int
    runtime_hash_hex: str
    chain_id: int
    governance_address: str
    authorized: bool


class DeploymentGate:
    def __init__(
        self,
        config: GateConfig,
        *,
        reader_factory: Callable[[GateConfig, Any], GovernanceReader] | None = None,
    ) -> None:
        self.config = config
        self._reader_factory = reader_factory
        self._ready = False
        self._last_result: GateVerificationResult | None = None

    @property
    def is_ready(self) -> bool:
        return self._ready

    @property
    def last_result(self) -> GateVerificationResult | None:
        return self._last_result

    def verify_app(self, app: Any) -> GateVerificationResult:
        started = time.monotonic()
        self._ready = False
        try:
            manifest = load_gate_manifest(self.config.manifest_path)
            api_id = derive_api_id(self.config.provider_address, self.config.api_slug)
            runtime_hash_hex = extract_app_openapi_hash(app)

            reader = (
                self._reader_factory(self.config, manifest)
                if self._reader_factory is not None
                else Web3GovernanceReader(
                    rpc_url=self.config.rpc_url,
                    manifest=manifest,
                    timeout_seconds=self.config.rpc_timeout_seconds,
                )
            )

            verify_release_authorization(
                manifest=manifest,
                reader=reader,
                api_id=api_id,
                version=self.config.version,
                runtime_hash_hex=runtime_hash_hex,
                expected_chain_id=self.config.expected_chain_id,
                require_bytecode=self.config.require_bytecode,
                total_budget_seconds=self.config.total_budget_seconds,
                started_monotonic=started,
            )

            result = GateVerificationResult(
                api_id_hex=derive_api_id_hex(self.config.provider_address, self.config.api_slug),
                version=self.config.version,
                runtime_hash_hex=runtime_hash_hex,
                chain_id=manifest.chain_id,
                governance_address=manifest.governance_address,
                authorized=True,
            )
            self._last_result = result
            self._ready = True
            logger.info(format_gate_event("startup_verification", status="approved", gate=self))
            return result
        except DeploymentGateError as exc:
            self._ready = False
            logger.error(format_gate_event("startup_verification", status="denied", gate=self, detail=str(exc)))
            raise


def gate_lifespan(gate: DeploymentGate):
    @asynccontextmanager
    async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
        gate.verify_app(app)
        app.state.deployment_gate = gate
        app.state.gate_ready = gate.is_ready
        yield

    return _lifespan


def gate_ready_payload(gate: DeploymentGate) -> dict[str, object]:
    """Payload minimo e non sensibile per endpoint di readiness (/readyz)."""
    res = gate.last_result
    return {
        "ready": gate.is_ready,
        "api_id": res.api_id_hex if res else None,
        "version": res.version if res else None,
        "runtime_hash": res.runtime_hash_hex if res else None,
        "chain_id": res.chain_id if res else None,
    }


import json as _json
from fastapi import APIRouter as _APIRouter
from fastapi.responses import JSONResponse as _JSONResponse


def format_gate_event(
    event: str,
    *,
    status: str,
    gate: DeploymentGate,
    detail: str | None = None,
) -> str:
    """Formatta un evento del Deployment Gate in JSON strutturato."""
    res = gate.last_result
    payload: dict[str, object] = {
        "event": event,
        "status": status,
        "ready": gate.is_ready,
        "api_id": res.api_id_hex if res else None,
        "version": res.version if res else gate.config.version,
        "runtime_hash": res.runtime_hash_hex if res else None,
        "chain_id": res.chain_id if res else None,
        "governance_address": res.governance_address if res else None,
    }
    if detail is not None:
        payload["detail"] = detail
    return _json.dumps(payload, sort_keys=True, ensure_ascii=False)


def create_readyz_router(gate: DeploymentGate) -> _APIRouter:
    """Crea un router FastAPI con endpoint /readyz coerente con Fail-Closed."""
    router = _APIRouter()

    @_APIRouter.get(router, "/readyz", include_in_schema=False)
    async def readyz() -> _JSONResponse:
        payload = gate_ready_payload(gate)
        code = 200 if gate.is_ready else 503
        return _JSONResponse(status_code=code, content=payload)

    return router
