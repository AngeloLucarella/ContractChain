from __future__ import annotations

import json
import httpx
from fastapi.testclient import TestClient

from demo.order.app import create_order_app


def test_order_v1_and_v2_forward_to_payment() -> None:
    seen: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        seen.append((str(request.url), payload))
        return httpx.Response(
            201,
            json={
                "paymentId": "pay_test123",
                "orderId": payload["orderId"],
                "amount": payload["amount"],
                "currency": payload.get("currency", "EUR"),
                "status": "accepted",
                "variant": "v2b" if "currency" in payload else "v1",
            },
        )

    app = create_order_app(
        payment_base_url="http://nginx:80",
        timeout_seconds=2.0,
        transport=httpx.MockTransport(handler),
    )

    with TestClient(app) as client:
        r1 = client.post("/orders/v1", json={"orderId": "o-1", "amount": 25.0})
        assert r1.status_code == 200
        assert r1.json()["payment"]["currency"] == "EUR"

        r2 = client.post("/orders/v2", json={"orderId": "o-2", "amount": 50.0, "currency": "USD"})
        assert r2.status_code == 200
        assert r2.json()["payment"]["currency"] == "USD"

    assert seen[0][0] == "http://nginx/payments"
    assert seen[1][0] == "http://nginx/payments"


def test_order_handles_http_error_and_timeout() -> None:
    def reject_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"detail": "currency required"})

    app_reject = create_order_app(
        payment_base_url="http://127.0.0.1:8080",
        timeout_seconds=1.0,
        transport=httpx.MockTransport(reject_handler),
    )
    with TestClient(app_reject) as client:
        resp = client.post("/orders/v1", json={"orderId": "o-3", "amount": 10.0})
        assert resp.status_code == 422
        assert resp.json()["detail"]["error"] == "payment_rejected"

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    app_timeout = create_order_app(
        payment_base_url="http://127.0.0.1:8080",
        timeout_seconds=0.5,
        transport=httpx.MockTransport(timeout_handler),
    )
    with TestClient(app_timeout) as client:
        resp = client.post("/orders/v1", json={"orderId": "o-4", "amount": 10.0})
        assert resp.status_code == 504
        assert resp.json()["detail"]["error"] == "payment_timeout"
