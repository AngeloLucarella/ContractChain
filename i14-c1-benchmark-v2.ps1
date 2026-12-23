$ErrorActionPreference = 'Stop'
$project = 'contractchain-i14-validation'
$root = (Get-Location).Path
if (-not (Test-Path 'compose.i14.app.yaml') -or -not (Test-Path 'compose.i14.isolated.yaml')) {
    throw 'Eseguire lo script dalla directory ContractChain-I14-Validation.'
}
$branch = (& git branch --show-current).Trim()
if ($branch -ne 'test/i14-validation') { throw 'Branch errato: richiesto test/i14-validation.' }
$manifest = Get-Content 'blockchain/deployments/localhost/governance.manifest.json' -Raw | ConvertFrom-Json
if ([int]$manifest.chainId -ne 31337) { throw 'Manifest isolato non valido.' }
$env:I14_NOTARY_KEY = $null
$override = 'compose.i14.benchmark.yaml'
$benchScript = 'backend/benchmarks/benchmark_rest_i14.py'
$evidence = Join-Path $root 'docs/evidence/i14'
New-Item -ItemType Directory -Force $evidence | Out-Null

# La chiave deriva dal mnemonic PUBBLICO predefinito di Hardhat; non e' una credenziale reale.
$keyExpr = @'
from eth_account import Account
import json
from pathlib import Path
Account.enable_unaudited_hdwallet_features()
m = "test test test test test test test test test test test junk"
manifest = json.loads(Path("/app/blockchain/deployments/localhost/governance.manifest.json").read_text())
active = manifest["config"]["initialNotary"].lower()
matching = []
for i in range(20):
    a = Account.from_mnemonic(m, account_path=f"m/44'/60'/0'/0/{i}")
    if a.address.lower() == active:
        matching.append(a)
assert len(matching) == 1, "Il notaio non usa un account Hardhat predefinito"
print('0x' + matching[0].key.hex())
'@
$deploy = (Resolve-Path 'blockchain/deployments').Path
$keyExprPath = Join-Path $root 'backend/benchmarks/i14_dev_key.py'
$keyExpr | Set-Content $keyExprPath -Encoding utf8
try {
    $key = & docker run --rm --network none `
        --env 'PYTHONPATH=/app:/app/backend' `
        --mount "type=bind,source=$deploy,target=/app/blockchain/deployments,readonly" `
        --mount "type=bind,source=$keyExprPath,target=/tmp/i14_dev_key.py,readonly" `
        contractchain-backend:i14-validation python /tmp/i14_dev_key.py
    if ($LASTEXITCODE -ne 0 -or $key -notmatch '^0x[0-9a-fA-F]{64}$') { throw 'Impossibile derivare chiave Hardhat di test.' }
    $env:I14_NOTARY_KEY = $key.Trim()
} finally {
    Remove-Item $keyExprPath -Force -ErrorAction SilentlyContinue
}

@'
services:
  backend:
    environment:
      NOTARY_PRIVATE_KEY: ${I14_NOTARY_KEY:?Hardhat test key required}
      REST_CREATION_REQUESTS_PER_MINUTE: "1000"
      REST_AUTH_REQUESTS_PER_MINUTE: "1000"
'@ | Set-Content $override -Encoding utf8

@'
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
'@ | Set-Content $benchScript -Encoding utf8

try {
    $env:VITE_GOVERNANCE_ADDRESS = $manifest.contracts.apiGovernance.address
    docker compose -p $project -f compose.i14.isolated.yaml -f compose.i14.app.yaml -f $override config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Compose non valido.' }
    # SOLO backend isolato: Hardhat e Listener restano invariati.
    docker compose -p $project -f compose.i14.isolated.yaml -f compose.i14.app.yaml -f $override up -d --no-deps --force-recreate backend
    if ($LASTEXITCODE -ne 0) { throw 'Riavvio backend isolato fallito.' }

    # Aspetta davvero che il backend isolato abbia completato il bootstrap.
    # Il Compose "up -d" attesta l'avvio del container, non la readiness HTTP.
    $backendReady = $false
    for ($attempt = 1; $attempt -le 60; $attempt++) {
        try {
            $health = Invoke-WebRequest -Uri 'http://127.0.0.1:18000/openapi.json' `
                -UseBasicParsing -TimeoutSec 3
            if ($health.StatusCode -eq 200) {
                $backendReady = $true
                break
            }
        } catch {
            Start-Sleep -Seconds 2
        }
    }
    if (-not $backendReady) {
        Write-Host 'FAIL - Backend isolato non pronto. Ultimi log:' -ForegroundColor Red
        docker compose -p $project -f compose.i14.isolated.yaml -f compose.i14.app.yaml -f $override ps backend
        docker compose -p $project -f compose.i14.isolated.yaml -f compose.i14.app.yaml -f $override logs --tail 45 backend
        throw 'Il backend isolato non e raggiungibile; benchmark non avviato.'
    }
    Write-Host 'PASS - Backend isolato pronto (HTTP 200)'

    $scriptPath = Join-Path $root $benchScript
    $outMount = Join-Path $root 'docs/evidence/i14'
    $volume = "${project}_backend_data"
    $ErrorActionPreference = 'Continue'
    $output = & docker run --rm --network "${project}_governance" `
        --env 'PYTHONPATH=/app:/app/backend' `
        --mount "type=volume,source=$volume,target=/app/backend/data,readonly" `
        --mount "type=bind,source=$deploy,target=/app/blockchain/deployments,readonly" `
        --mount "type=bind,source=$scriptPath,target=/tmp/benchmark_rest_i14.py,readonly" `
        --mount "type=bind,source=$outMount,target=/output" `
        contractchain-backend:i14-validation python /tmp/benchmark_rest_i14.py 2>&1
    $exitCode = $LASTEXITCODE
    $output | Out-File (Join-Path $evidence 'c1-rest-console.log') -Encoding utf8
    $output | Select-Object -Last 20
    if ($exitCode -ne 0) { throw "Benchmark REST terminato con exit code $exitCode." }
} finally {
    $ErrorActionPreference = 'Stop'
    Remove-Item Env:I14_NOTARY_KEY -ErrorAction SilentlyContinue
    Remove-Item Env:VITE_GOVERNANCE_ADDRESS -ErrorAction SilentlyContinue
}
