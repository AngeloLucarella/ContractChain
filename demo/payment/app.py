from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

from contractchain_gate import (
    DeploymentGate,
    GateConfig,
    GovernanceReader,
    create_readyz_router,
    gate_lifespan,
)

PaymentVariant = Literal["v1", "v2a", "v2b"]

VARIANT_VERSIONS: dict[PaymentVariant, str] = {
    "v1": "1.0.0",
    "v2a": "2.0.0-alpha",
    "v2b": "2.0.0",
}

DEFAULT_GATE_VERSION: dict[PaymentVariant, int] = {
    "v1": 1,
    "v2a": 2,
    "v2b": 2,
}


class PaymentRequestV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    orderId: str = Field(..., min_length=1, description="Identificativo dell'ordine.")
    amount: float = Field(..., gt=0, description="Importo positivo del pagamento.")


class PaymentRequestV2A(PaymentRequestV1):
    currency: str = Field(..., min_length=3, max_length=3, description="Codice valuta ISO 4217 obbligatorio.")


class PaymentRequestV2B(PaymentRequestV1):
    currency: str = Field(
        default="EUR",
        min_length=3,
        max_length=3,
        description="Codice valuta ISO 4217 opzionale (default EUR).",
    )


class PaymentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paymentId: str
    orderId: str
    amount: float
    currency: str
    status: Literal["accepted"] = "accepted"
    variant: PaymentVariant


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def resolve_variant(variant: str | None = None) -> PaymentVariant:
    value = (variant if variant is not None else os.getenv("PAYMENT_VARIANT", "v1")).strip().lower()
    if value not in VARIANT_VERSIONS:
        raise ValueError(f"PAYMENT_VARIANT non valida: {value!r}. Valori ammessi: v1, v2a, v2b.")
    return value  # type: ignore[return-value]


def load_gate_config_from_env(variant: PaymentVariant) -> GateConfig:
    provider_address = os.getenv("GATE_PROVIDER_ADDRESS", "").strip()
    api_slug = os.getenv("GATE_API_SLUG", "payment-api").strip()
    version_raw = os.getenv("GATE_VERSION")
    version = int(version_raw) if version_raw is not None else DEFAULT_GATE_VERSION[variant]
    manifest_raw = os.getenv("GATE_MANIFEST_PATH", "").strip()
    rpc_url = os.getenv("GATE_RPC_URL", "").strip()
    expected_chain_raw = os.getenv("GATE_EXPECTED_CHAIN_ID")
    expected_chain_id = int(expected_chain_raw) if expected_chain_raw else None

    return GateConfig(
        provider_address=provider_address,
        api_slug=api_slug,
        version=version,
        manifest_path=Path(manifest_raw),
        rpc_url=rpc_url,
        rpc_timeout_seconds=float(os.getenv("GATE_RPC_TIMEOUT_SECONDS", "5.0")),
        total_budget_seconds=float(os.getenv("GATE_TOTAL_BUDGET_SECONDS", "15.0")),
        expected_chain_id=expected_chain_id,
        require_bytecode=_parse_bool_env("GATE_REQUIRE_BYTECODE", True),
    )


def _register_payment_route(app: FastAPI, variant: PaymentVariant) -> None:
    if variant == "v1":
        @app.post("/payments", response_model=PaymentResponse, status_code=201, tags=["payments"])
        async def create_payment_v1(payload: PaymentRequestV1) -> PaymentResponse:
            return PaymentResponse(
                paymentId=f"pay_{uuid4().hex[:12]}",
                orderId=payload.orderId,
                amount=payload.amount,
                currency="EUR",
                variant="v1",
            )
    elif variant == "v2a":
        @app.post("/payments", response_model=PaymentResponse, status_code=201, tags=["payments"])
        async def create_payment_v2a(payload: PaymentRequestV2A) -> PaymentResponse:
            return PaymentResponse(
                paymentId=f"pay_{uuid4().hex[:12]}",
                orderId=payload.orderId,
                amount=payload.amount,
                currency=payload.currency.upper(),
                variant="v2a",
            )
    else:
        @app.post("/payments", response_model=PaymentResponse, status_code=201, tags=["payments"])
        async def create_payment_v2b(payload: PaymentRequestV2B) -> PaymentResponse:
            return PaymentResponse(
                paymentId=f"pay_{uuid4().hex[:12]}",
                orderId=payload.orderId,
                amount=payload.amount,
                currency=payload.currency.upper(),
                variant="v2b",
            )


def create_payment_app(
    *,
    variant: str | None = None,
    gate_config: GateConfig | None = None,
    reader_factory: Callable[[GateConfig, Any], GovernanceReader] | None = None,
    enable_gate: bool = True,
) -> FastAPI:
    selected = resolve_variant(variant)
    gate: DeploymentGate | None = None
    lifespan = None
    if enable_gate:
        config = gate_config if gate_config is not None else load_gate_config_from_env(selected)
        gate = DeploymentGate(config, reader_factory=reader_factory)
        lifespan = gate_lifespan(gate)

    app = FastAPI(
        title="ContractChain Payment Service",
        version=VARIANT_VERSIONS[selected],
        lifespan=lifespan,
    )
    app.state.payment_variant = selected

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "payment", "variant": selected}

    if gate is not None:
        app.include_router(create_readyz_router(gate))

    _register_payment_route(app, selected)
    return app


def _create_default_app() -> FastAPI:
    return create_payment_app(enable_gate=True)


if __name__ != "__main__" and os.getenv("PAYMENT_SKIP_DEFAULT_APP", "0") != "1":
    if os.getenv("GATE_PROVIDER_ADDRESS") and os.getenv("GATE_MANIFEST_PATH") and os.getenv("GATE_RPC_URL"):
        app = _create_default_app()
