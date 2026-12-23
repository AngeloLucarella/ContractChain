# ContractChain I-14 E.1: regression only in the isolated worktree.
# No persistent container restart, no live external integrations, no volume cleanup.
$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
$evidence = Join-Path $root 'docs/evidence/i14'
New-Item -ItemType Directory -Force -Path $evidence | Out-Null

if (-not (Test-Path 'compose.i14.isolated.yaml') -or -not (Test-Path 'backend/tests') -or -not (Test-Path 'frontend/package.json')) {
    throw 'Avviare dalla directory ContractChain-I14-Validation.'
}
$branch = (& git branch --show-current).Trim()
if ($LASTEXITCODE -ne 0 -or $branch -ne 'test/i14-validation') {
    throw "Branch inatteso: '$branch'. Atteso test/i14-validation; non eseguo sul main."
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker non disponibile.' }

# Keep all combined stdout+stderr as evidence. Native stderr is not a PowerShell test failure.
function Invoke-Logged {
    param([string]$Name,[scriptblock]$Command,[string]$Path)
    Write-Host "Esecuzione: $Name"
    $savedPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = @(& $Command 2>&1 | ForEach-Object { $_.ToString() })
        $code = $LASTEXITCODE
    } finally { $ErrorActionPreference = $savedPreference }
    if ($null -eq $code) { $code = 1 }
    $output | Set-Content -Path $Path -Encoding UTF8
    $tail = @($output | Select-Object -Last 8)
    return [pscustomobject]@{ Name=$Name; ExitCode=[int]$code; Log=$Path; Tail=$tail }
}

$results = New-Object System.Collections.Generic.List[object]
$testsPath = Join-Path $root 'backend/tests'
$vectorsPath = Join-Path $root 'test-vectors'
$sharedPath = Join-Path $root 'shared'
if (-not (Test-Path $vectorsPath) -or -not (Test-Path $sharedPath)) {throw 'Mancano test-vectors o shared.'}

# No SQLite data volume mounted; pytest uses its own temporary fixtures.
$py = Invoke-Logged -Name 'Python pytest complessivo' -Path (Join-Path $evidence 'e1-python-regression.txt') -Command {
    & docker run --rm --network none `
      --env 'PYTHONPATH=/app:/app/backend:/app/shared/contractchain_gate' `
      --mount "type=bind,source=$testsPath,target=/app/backend/tests,readonly" `
      --mount "type=bind,source=$vectorsPath,target=/app/test-vectors,readonly" `
      --mount "type=bind,source=$sharedPath,target=/app/shared,readonly" `
      contractchain-backend:i14-validation `
      python -m pytest backend/tests -q --tb=short
}
$results.Add($py)

# Existing isolated Hardhat container. Its nodejs test runner uses an independent in-memory EVM.
$hh = Invoke-Logged -Name 'Hardhat suite nodejs' -Path (Join-Path $evidence 'e1-hardhat-regression.txt') -Command {
    & docker compose -p contractchain-i14-validation -f compose.i14.isolated.yaml `
      exec -T hardhat npx hardhat test nodejs
}
$results.Add($hh)

# Frontend tests/build; isolated worktree only. Install if node_modules aren't present.
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    $results.Add([pscustomobject]@{Name='Frontend';ExitCode=2;Log='';Tail=@('npm.cmd non disponibile: NON ESEGUITO')})
} else {
    Push-Location (Join-Path $root 'frontend')
    try {
        if (-not (Test-Path 'node_modules/.bin/vite.cmd')) {
            $install = Invoke-Logged -Name 'Frontend npm ci (solo worktree)' -Path (Join-Path $evidence 'e1-frontend-install.txt') -Command { & npm.cmd ci --no-audit --no-fund }
            $results.Add($install)
        }
        if (Test-Path 'node_modules/.bin/vite.cmd') {
            $results.Add((Invoke-Logged -Name 'Frontend npm test' -Path (Join-Path $evidence 'e1-frontend-tests.txt') -Command { & npm.cmd run test }))
            $results.Add((Invoke-Logged -Name 'Frontend npm build' -Path (Join-Path $evidence 'e1-frontend-build.txt') -Command { & npm.cmd run build }))
        } else {
            $results.Add([pscustomobject]@{Name='Frontend test/build';ExitCode=2;Log='';Tail=@('Dipendenze npm mancanti: NON ESEGUITO')})
        }
    } finally { Pop-Location }
}

$summaryPath = Join-Path $evidence 'e1-regression-summary.json'
$results | ConvertTo-Json -Depth 5 | Set-Content -Path $summaryPath -Encoding UTF8
Write-Host "`n======== RISULTATI E.1 ========"
foreach ($r in $results) {
    $state = if ($r.ExitCode -eq 0) {'PASS'} elseif ($r.ExitCode -eq 2) {'NOT RUN'} else {'FAIL'}
    Write-Host ("{0}: {1} (exit code {2})" -f $r.Name,$state,$r.ExitCode)
    if ($r.ExitCode -ne 0) { $r.Tail | Select-Object -Last 5 | ForEach-Object { Write-Host $_ } }
}
Write-Host "Evidenze: docs/evidence/i14/e1-*"
if (@($results | Where-Object { $_.ExitCode -ne 0 }).Count -eq 0) {
    Write-Host 'PASS - E.1 regressione complessiva' -ForegroundColor Green
} else {
    Write-Host 'E.1 da verificare: vedere i log delle verifiche non PASS' -ForegroundColor Yellow
}
