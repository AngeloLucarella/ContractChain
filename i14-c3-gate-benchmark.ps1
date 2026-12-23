$ErrorActionPreference = 'Stop'
$project = 'contractchain-i14-validation'
$volume = "${project}_backend_data"
$dir = Join-Path (Get-Location).Path 'docs/evidence/i14'
New-Item -ItemType Directory -Force $dir | Out-Null
$scriptPath = Join-Path (Get-Location).Path 'backend/benchmarks/benchmark_gate_startup_i14.py'
$gateSource = Join-Path (Get-Location).Path 'shared/contractchain_gate'
$manifestDir = Join-Path (Get-Location).Path 'blockchain/deployments'
if (-not (Test-Path $gateSource)) { throw 'FAIL - Pacchetto Deployment Gate non trovato' }
@'
import copy
import json
import math
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from web3 import Web3
from contractchain_gate import DeploymentGate, GateConfig, GateAuthorizationError, gate_lifespan
from contractchain_gate.openapi_guard import compute_runtime_openapi_hash
from contractchain_gate.blockchain_client import load_gate_manifest

ROOT = Path('/app/backend/data')
MANIFEST = Path('/app/blockchain/deployments/localhost/governance.manifest.json')
OUTPUT = Path('/output/c3-gate-startup.json')
RPC = 'http://hardhat:8545'
SAMPLES = 30
WARMUP = 3

manifest = load_gate_manifest(MANIFEST)
assert manifest.chain_id == 31337, 'Unexpected chain ID'
w3 = Web3(Web3.HTTPProvider(RPC, request_kwargs={'timeout': 5}))
assert w3.is_connected() and w3.eth.chain_id == 31337, 'Hardhat isolated RPC unavailable'
contract = w3.eth.contract(address=manifest.governance_address, abi=list(manifest.governance_abi))

# Select a baseline actually stored locally AND authorized on the isolated blockchain.
with sqlite3.connect(f'file:{ROOT / "contractchain.db"}?mode=ro', uri=True) as db:
    db.row_factory = sqlite3.Row
    rows = db.execute('''
        SELECT p.api_id, p.provider_address, p.api_name, a.sha256, a.relative_path
        FROM baseline_preparations AS p
        JOIN artifacts AS a ON a.deployment_id=p.deployment_id
                           AND a.artifact_id=p.baseline_artifact_id
        JOIN deployment_contexts AS d ON d.deployment_id=p.deployment_id
        WHERE d.status='ACTIVE' AND a.artifact_type='OPENAPI'
        ORDER BY p.created_at DESC
    ''').fetchall()

selected = None
for row in rows:
    path = ROOT / 'artifacts' / row['relative_path']
    if not path.is_file():
        continue
    spec = json.loads(path.read_text(encoding='utf-8'))
    runtime_hash = compute_runtime_openapi_hash(spec)
    if runtime_hash.lower() != row['sha256'].lower():
        continue
    api_id_bytes = bytes.fromhex(row['api_id'][2:])
    authorized = contract.functions.isReleaseAuthorized(
        api_id_bytes, 1, bytes.fromhex(runtime_hash[2:])
    ).call()
    if authorized:
        selected = (row, spec, runtime_hash)
        break

if selected is None:
    raise RuntimeError('No stored and on-chain authorized v1 baseline available. No metric recorded.')
row, spec, expected_hash = selected

config = GateConfig(
    provider_address=row['provider_address'],
    api_slug=row['api_name'],
    version=1,
    manifest_path=MANIFEST,
    rpc_url=RPC,
    expected_chain_id=31337,
    require_bytecode=True,
    rpc_timeout_seconds=5.0,
    total_budget_seconds=15.0,
)

def startup(specification):
    gate = DeploymentGate(config)
    app = FastAPI(lifespan=gate_lifespan(gate))
    app.openapi = lambda: specification
    start = time.perf_counter()
    with TestClient(app):
        duration_ms = (time.perf_counter() - start) * 1000
        if not gate.is_ready or not gate.last_result or not gate.last_result.authorized:
            raise AssertionError('Gate did not authorize startup')
        if gate.last_result.runtime_hash_hex.lower() != expected_hash:
            raise AssertionError('Verified hash mismatch')
    return duration_ms

for _ in range(WARMUP):
    startup(spec)
samples = [startup(spec) for _ in range(SAMPLES)]

# Fail-closed: altered runtime OpenAPI must reject startup with live RPC.
tampered = copy.deepcopy(spec)
tampered.setdefault('info', {})['title'] = str(tampered.get('info', {}).get('title', 'API')) + '-tampered'
assert compute_runtime_openapi_hash(tampered) != expected_hash
fail_closed = False
try:
    startup(tampered)
except GateAuthorizationError:
    fail_closed = True
assert fail_closed, 'Gate accepted an unauthorized OpenAPI specification'

def percentile(data, frac):
    ordered = sorted(data)
    return round(ordered[max(0, math.ceil(len(ordered) * frac) - 1)], 2)

result = {
    'benchmark': 'I-14.16 Deployment Gate FastAPI lifespan startup',
    'timestamp_utc': datetime.now(timezone.utc).isoformat(),
    'scope': 'FastAPI TestClient lifespan + real isolated RPC; excludes Docker image/container launch',
    'samples': SAMPLES,
    'warmup': WARMUP,
    'chain_id': 31337,
    'api_slug': row['api_name'],
    'api_id': row['api_id'],
    'openapi_sha256': expected_hash,
    'concurrency': 1,
    'p50_ms': percentile(samples, 0.50),
    'p95_ms': percentile(samples, 0.95),
    'max_ms': round(max(samples), 2),
    'min_ms': round(min(samples), 2),
    'samples_ms': [round(x, 2) for x in samples],
    'positive_success_count': len(samples),
    'negative_tampered_spec_fail_closed': fail_closed,
    'threshold_note': 'No explicit numerical startup threshold in NFR-06; reported as measurement, not threshold PASS.'
}
OUTPUT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
print('PASS - 30 avvii FastAPI con Gate autorizzato via RPC reale')
print('PASS - OpenAPI manomessa rifiutata (fail-closed)')
print(f'Gate startup: P50 {result["p50_ms"]:.2f} ms; P95 {result["p95_ms"]:.2f} ms; max {result["max_ms"]:.2f} ms')
print('Evidenza: docs/evidence/i14/c3-gate-startup.json')
print('PASS - Blocco C.3 completato')
'@ | Set-Content -Path $scriptPath -Encoding utf8

Write-Host 'C.3 - Benchmark startup Gate con RPC isolato (30 campioni)...'
$originalPreference = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$output = & docker run --rm `
    --network "${project}_governance" `
    --env 'PYTHONPATH=/app:/app/backend:/tmp/gate_package' `
    --mount "type=volume,source=$volume,target=/app/backend/data" `
    --mount "type=bind,source=$manifestDir,target=/app/blockchain/deployments,readonly" `
    --mount "type=bind,source=$gateSource,target=/tmp/gate_package,readonly" `
    --mount "type=bind,source=$scriptPath,target=/tmp/benchmark_gate_startup_i14.py,readonly" `
    --mount "type=bind,source=$dir,target=/output" `
    contractchain-backend:i14-validation `
    python /tmp/benchmark_gate_startup_i14.py 2>&1
$exit = $LASTEXITCODE
$ErrorActionPreference = $originalPreference
$output | ForEach-Object { Write-Host $_ }
if ($exit -ne 0) { throw "FAIL - Benchmark C.3 (exit code $exit)" }

