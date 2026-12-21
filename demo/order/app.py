from __future__ import annotations

import os
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field


class OrderRequestV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    orderId: str = Field(..., min_length=1)
    amount: float = Field(..., gt=0)


class OrderRequestV2(OrderRequestV1):
    currency: str = Field(..., min_length=3, max_length=3)


def _get_payment_base_url() -> str:
    return os.getenv("PAYMENT_BASE_URL", "http://127.0.0.1:8080").rstrip("/")


def _get_timeout_seconds() -> float:
    return float(os.getenv("PAYMENT_TIMEOUT_SECONDS", "5.0"))


def create_order_app(
    *,
    payment_base_url: str | None = None,
    timeout_seconds: float | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    base_url = (payment_base_url if payment_base_url is not None else _get_payment_base_url()).rstrip("/")
    timeout = timeout_seconds if timeout_seconds is not None else _get_timeout_seconds()

    app = FastAPI(title="ContractChain Order Service", version="1.0.0")
    app.state.payment_base_url = base_url

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "order", "paymentBaseUrl": base_url}

    async def _forward_payment(payload: dict[str, Any], target_path: str = "/payments") -> dict[str, Any]:
        url = f"{base_url}{target_path}"
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
                response = await client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=504,
                detail={"error": "payment_timeout", "url": url, "message": str(exc)},
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=502,
                detail={"error": "payment_unreachable", "url": url, "message": str(exc)},
            ) from exc

        if response.status_code >= 400:
            try:
                upstream_detail: Any = response.json()
            except ValueError:
                upstream_detail = response.text
            raise HTTPException(
                status_code=response.status_code,
                detail={"error": "payment_rejected", "upstreamStatus": response.status_code, "upstream": upstream_detail},
            )

        return response.json()

    @app.post("/orders/v1", tags=["orders"])
    async def submit_order_v1(order: OrderRequestV1) -> dict[str, Any]:
        payment = await _forward_payment(order.model_dump())
        return {"order": order.model_dump(), "payment": payment}

    @app.post("/orders/v2", tags=["orders"])
    async def submit_order_v2(order: OrderRequestV2) -> dict[str, Any]:
        payment = await _forward_payment(order.model_dump())
        return {"order": order.model_dump(), "payment": payment}

    return app


app = create_order_app()
