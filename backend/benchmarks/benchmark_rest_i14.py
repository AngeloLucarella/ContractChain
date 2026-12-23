import json
import math
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
from web3 import Web3

RPC = "http://hardhat:8545"
API = "http://backend:8000"
DATA = Path("/app/backend/data")
MANIFEST = Path("/app/blockchain/deployments/localhost/governance.manifest.json")
OUT = Path("/output/i14-rest-benchmark.json")
BATCHES = 20
CONCURRENCY = 5
OPS = 50


def check(response, expected):
    if response.status_code != expected:
        raise RuntimeError(f"HTTP {response.status_code}, atteso {expected}; body={response.text[:400]}")
    return response.json()


def percentile(data, q):
    values = sorted(data)
    return values[max(0, math.ceil(len(values) * q) - 1)]


def metric(data, threshold):
    p95 = percentile(data, 0.95)
    return {
        "samples": len(data),
        "mean_ms": round(statistics.mean(data), 2),
        "p50_ms": round(percentile(data, 0.5), 2),
        "p95_ms": round(p95, 2),
        "max_ms": round(max(data), 2),
        "threshold_ms": threshold,
        "pass": p95 < threshold,
    }


def specification(name, extra=False):
    paths = {}
    for i in range(OPS):
        properties = {"id": {"type": "integer"}}
        if extra:
            properties["optionalTag"] = {"type": "string"}
        paths[f"/resource-{i}"] = {
            "get": {
                "operationId": f"getResource{i}",
                "responses": {
                    "200": {
                        "description": "OK",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": properties,
                                    "required": ["id"],
                                },
                            }
                        },
                    }
                },
            }
        }
    return {"openapi": "3.1.0", "info": {"title": name, "version": "1"}, "paths": paths}


def timed_request(method, path, *, headers, data=None, document=None):
    start = time.perf_counter()
    with httpx.Client(timeout=40) as c:
        if document is None:
            result = c.request(method, API + path, headers=headers)
        else:
            result = c.request(
                method,
                API + path,
                headers=headers,
                data=data,
                files={"file": ("spec.json", json.dumps(document).encode(), "application/json")},
            )
    elapsed = (time.perf_counter() - start) * 1000
    return elapsed, result


def main():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    w3 = Web3(Web3.HTTPProvider(RPC, request_kwargs={"timeout": 10}))
    assert w3.is_connected() and w3.eth.chain_id == manifest["chainId"] == 31337
    credentials = json.loads((DATA / "demo_credentials.json").read_text())
    admin = Web3.to_checksum_address(credentials["admin"]["wallet"])
    provider = Web3.to_checksum_address(credentials["provider"]["wallet"])
    admin_headers = {"Authorization": "Bearer " + credentials["admin"]["api_key"]}
    provider_headers = {"Authorization": "Bearer " + credentials["provider"]["api_key"]}
    name = "bench-i14-" + uuid4().hex[:12]
    baseline_doc = specification(name)
    candidate_doc = specification(name, extra=True)

    ready = httpx.get(API + "/openapi.json", timeout=10)
    assert ready.status_code == 200, "Backend non raggiungibile"
    with httpx.Client(timeout=30) as c:
        r = c.post(
            API + "/api/v1/baselines/prepare",
            headers={**admin_headers, "Idempotency-Key": str(uuid4())},
            data={"provider": provider, "apiName": name},
            files={"file": ("baseline.json", json.dumps(baseline_doc).encode(), "application/json")},
        )
        prepared = check(r, 201)

    governance = w3.eth.contract(
        address=Web3.to_checksum_address(manifest["contracts"]["apiGovernance"]["address"]),
        abi=json.loads((MANIFEST.parent / "abi/APIGovernance.json").read_text()),
    )
    api_id = prepared["apiId"]
    baseline_hash = bytes.fromhex(prepared["baselineHash"][2:])
    transaction = governance.functions.registerBaseline(provider, name, baseline_hash).transact({"from": admin})
    receipt = w3.eth.wait_for_transaction_receipt(transaction, timeout=30)
    assert receipt["status"] == 1, "Registrazione baseline fallita"
    assert governance.functions.apiExists(bytes.fromhex(api_id[2:])).call()

    # Un warmup separato verifica l'intero flusso REST + firma EIP-712.
    data = {"candidateVersion": "2"}
    _, warmup = timed_request(
        "POST", f"/api/v1/apis/{api_id}/analyses",
        headers={**provider_headers, "Idempotency-Key": str(uuid4())},
        data=data, document=candidate_doc,
    )
    warmup_result = check(warmup, 201)
    analysis_id = warmup_result["analysisId"]
    assert warmup_result["attestationDigest"].startswith("0x")

    analysis_ms = []
    ids = [analysis_id]
    def analyze(_):
        elapsed, response = timed_request(
            "POST", f"/api/v1/apis/{api_id}/analyses",
            headers={**provider_headers, "Idempotency-Key": str(uuid4())},
            data=data, document=candidate_doc,
        )
        return elapsed, check(response, 201)["analysisId"]

    with ThreadPoolExecutor(max_workers=CONCURRENCY) as executor:
        for _ in range(BATCHES):
            batch = list(executor.map(analyze, range(CONCURRENCY)))
            analysis_ms.extend(item[0] for item in batch)
            ids.extend(item[1] for item in batch)

    report_ms = []
    def retrieve(i):
        elapsed, response = timed_request(
            "GET", f"/api/v1/analyses/{ids[i % len(ids)]}/report",
            headers=provider_headers,
        )
        if response.status_code != 200:
            raise RuntimeError(f"Report HTTP {response.status_code}: {response.text[:400]}")
        assert len(response.content) > 0, "Report vuoto"
        return elapsed

    with ThreadPoolExecutor(max_workers=CONCURRENCY) as executor:
        for b in range(BATCHES):
            report_ms.extend(executor.map(retrieve, range(b * CONCURRENCY, (b + 1) * CONCURRENCY)))

    results = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "target": "REST real backend on isolated Hardhat 31337 + SQLite + EIP712 notary",
        "operations_per_document": OPS,
        "concurrency": CONCURRENCY,
        "analysis": metric(analysis_ms, 2000),
        "report_retrieval": metric(report_ms, 1000),
        "rate_limits": "raised to 1000/min for isolated benchmark only",
        "scope": "HTTP + authentication + blockchain reads + OpenAPI checker + EIP712 + SQLite + artifact persistence",
        "sample_api_id": api_id,
        "baseline_registration_tx": Web3.to_hex(transaction),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print("Analisi: %d richieste, P95 %.2f ms (%s)" % (
        len(analysis_ms), results["analysis"]["p95_ms"],
        "PASS" if results["analysis"]["pass"] else "FAIL"))
    print("Report: %d richieste, P95 %.2f ms (%s)" % (
        len(report_ms), results["report_retrieval"]["p95_ms"],
        "PASS" if results["report_retrieval"]["pass"] else "FAIL"))
    print("Evidenza:", OUT)
    if not results["analysis"]["pass"] or not results["report_retrieval"]["pass"]:
        raise SystemExit(2)
    print("PASS - Blocco C.1 completato")


if __name__ == "__main__":
    main()
