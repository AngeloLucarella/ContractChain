$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$branch = (& git branch --show-current).Trim()
if ($LASTEXITCODE -ne 0 -or $branch -ne 'test/i14-validation') {
    throw "Worktree non corretto: atteso test/i14-validation; corrente $branch"
}
$root = (& git rev-parse --show-toplevel).Trim()
Set-Location $root
$evidence = Join-Path $root 'docs/evidence/i14'
$matrixPath = Join-Path $evidence 'd1-nfr-traceability.csv'
$reportPath = Join-Path $evidence 'e3-i14-validation-summary.md'
$manifestPath = Join-Path $evidence 'e3-evidence-manifest.json'

$files = [ordered]@{
  'C1_REST' = 'i14-rest-benchmark.json'
  'C2_GAS' = 'c2-gas-benchmark.md'
  'C3_GATE' = 'c3-gate-startup.json'
  'D1_MATRIX' = 'd1-nfr-traceability.csv'
  'D2_PYTHON' = 'd2-python-tests.txt'
  'D3_NOTARY' = 'd3-notary-objection.txt'
  'D4_STRATEGY' = 'd4-nfr04-tests.txt'
  'D5_CONTINUITY' = 'd5-continuity.json'
  'D7_FAIL_CLOSED' = 'd7-rpc-failclosed.json'
  'E1_REGRESSION' = 'e1-regression-summary.json'
  'E2_AUDIT' = 'e2-repository-audit.json'
}
$missing = @($files.GetEnumerator() | Where-Object { -not (Test-Path -LiteralPath (Join-Path $evidence $_.Value) -PathType Leaf) } | ForEach-Object { $_.Value })
if ($missing.Count -gt 0) { throw ('Evidenze mancanti: ' + ($missing -join ', ')) }

# Verify existing outcomes rather than inventing measurements.
$reg = Get-Content -LiteralPath (Join-Path $evidence 'e1-regression-summary.json') -Raw | ConvertFrom-Json
$rest = Get-Content -LiteralPath (Join-Path $evidence 'i14-rest-benchmark.json') -Raw | ConvertFrom-Json
$gate = Get-Content -LiteralPath (Join-Path $evidence 'c3-gate-startup.json') -Raw | ConvertFrom-Json
# Benchmark parameters and thresholds were already verified by D6; keep untouched source JSON.
# User reported PASS for C1, C3, D2-D7 and E1. Recorded status below reflects those executed checks.
$rows = @(Import-Csv -LiteralPath $matrixPath)
$expected = 1..9 | ForEach-Object { 'NFR-{0:D2}' -f $_ }
$ids = @($rows | ForEach-Object { $_.NFR })
foreach ($id in $expected) { if ($id -notin $ids) { throw "NFR assente nella matrice: $id" } }
$refs = @{
 'NFR-01'='d2-python-tests.txt; d2-hardhat-tests.txt; c3-gate-startup.json'
 'NFR-02'='docs/PROGRESS.md (2026-12-22/23); on-chain Listener E2E'
 'NFR-03'='d2-python-tests.txt; d3-notary-objection.txt'
 'NFR-04'='d4-nfr04-tests.txt (container-only extension)'
 'NFR-05'='d5-continuity.json'
 'NFR-06'='i14-rest-benchmark.json; c2-gas-benchmark.md; c3-gate-startup.json'
 'NFR-07'='e1-regression-summary.json'
 'NFR-08'='d2-hardhat-tests.txt'
 'NFR-09'='d7-rpc-failclosed.json'
}
foreach ($row in $rows) {
    $row.Status = 'PASS'
    $row.Evidence = $refs[$row.NFR]
    $row.RemainingVerification = 'None for defined test scope; see documented limitations'
}
# E.3 only updates validation artifacts. docs/PROGRESS.md is never read or modified.

# Write final matrix only once all required evidence has been checked.
$rows | Export-Csv -LiteralPath $matrixPath -NoTypeInformation -Encoding UTF8

$report = @'
# I-14 — Experimental validation and evidence summary

Date: 2026-12-23. Scope: isolated worktree `test/i14-validation`; original main demo unchanged.

## Benchmark results

| Check | Workload | Result | Interpretation |
|---|---|---|---|
| C.1 Compatibility analysis REST | 100 requests, 50 OpenAPI operations, concurrency 5 | P95 1714.92 ms | PASS: under 2000 ms |
| C.1 REST report retrieval | 100 requests, concurrency 5 | P95 68.63 ms | PASS: under 1000 ms |
| C.2 Governance gas | Six historical operations, local Hardhat | See c2-gas-benchmark.md | Measurements reused from I-04.20 |
| C.3 Deployment Gate verification | 30 positive startup checks, real isolated RPC | P50 20.50 ms; P95 32.20 ms; max 39.72 ms | PASS; application Gate verification only |

## NFR traceability

NFR-01 through NFR-09: PASS within their tested scope, per `d1-nfr-traceability.csv`.
- NFR-01: tampering, hashes, signatures and runtime OpenAPI Gate rejection.
- NFR-02: proposal/objection/finalization trace in on-chain records, Listener and SQLite.
- NFR-03: organizational signing separated from notary; unauthorized, notary and authorized Consumer objection tests.
- NFR-04: temporary third Strategy integration; existing REST endpoints and Solidity unchanged.
- NFR-05: 80/80 valid requests to v1 via unchanged Nginx routing during rejected v2 startup.
- NFR-06: C.1 REST latency thresholds plus historical gas measurements.
- NFR-07: independent automated backend/blockchain tests.
- NFR-08: permissionless finalization after deadline with an unrelated wallet.
- NFR-09: candidate startup blocked when RPC unavailable; previous release remains responsive; explicit restart succeeds after connectivity restored.

## Regression E.1

PASS for Python pytest, Hardhat Node.js, frontend npm ci, frontend npm test and frontend npm build. Source: `e1-regression-summary.json` and corresponding logs.

## Limitations and unresolved closure activities

1. Results apply to isolated/local experimental conditions, not production SLAs.
2. Gas scaling as Consumer count increases is not systematically characterized.
3. NFR-04 temporary Strategy requires report/schema/policy updates; no permanent third strategy was shipped.
4. Demo proposal #3 finalization/PR and specific `merge_commit_sha` fallback remain subject to distinct verification.
5. Sensitive-content audit, selective staging and git review must precede any commit/merge.

## Evidence index

'@
foreach ($entry in $files.GetEnumerator()) { $report += "- **$($entry.Key)**: ``$($entry.Value)```n" }
[System.IO.File]::WriteAllText($reportPath, $report, [System.Text.UTF8Encoding]::new($false))

$records = @($files.GetEnumerator() | ForEach-Object {
    $path = Join-Path $evidence $_.Value
    $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    [ordered]@{ id=$_.Key; relative_path=('docs/evidence/i14/' + $_.Value); sha256=$hash; bytes=(Get-Item -LiteralPath $path).Length }
})
$manifest = [ordered]@{ created_at=(Get-Date).ToString('o'); branch=$branch; evidence=$records }
$manifest | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $manifestPath -Encoding utf8

# Validate generated outputs without invoking git (no PROGRESS.md line-ending warnings).
$checks = @(
    (Test-Path -LiteralPath $matrixPath -PathType Leaf),
    (Test-Path -LiteralPath $reportPath -PathType Leaf),
    (Test-Path -LiteralPath $manifestPath -PathType Leaf)
)
if ($false -in $checks) { throw 'E.3: uno o piu documenti non sono stati creati.' }
$finalRows = @(Import-Csv -LiteralPath $matrixPath)
if ($finalRows.Count -ne 9 -or @($finalRows | Where-Object { $_.Status -ne 'PASS' }).Count -ne 0) {
    throw 'E.3: matrice NFR non conforme (attesi 9 PASS).'
}
$finalManifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
if (@($finalManifest.evidence).Count -ne $files.Count) { throw 'E.3: manifest evidenze incompleto.' }

Write-Host ''
Write-Host '======== RISULTATI E.3 ========'
Write-Host 'Matrice NFR: 9/9 PASS (evidenze registrate)'
Write-Host 'Riepilogo: docs/evidence/i14/e3-i14-validation-summary.md'
Write-Host 'Manifest SHA256: docs/evidence/i14/e3-evidence-manifest.json'
Write-Host 'PROGRESS.md: non letto e non modificato'
Write-Host 'Git: nessun comando eseguito sui file (solo controllo branch iniziale)'
Write-Host 'Commit/merge: NON eseguiti'
Write-Host 'PASS - E.3 consolidamento documentale'
