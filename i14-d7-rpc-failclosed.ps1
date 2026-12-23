$ErrorActionPreference = 'Continue'
$PSNativeCommandUseErrorActionPreference = $false

$root = (Get-Location).Path
$manifest = Join-Path $root 'blockchain/deployments/localhost'
$manifestFile = Join-Path $manifest 'governance.manifest.json'
$evidence = Join-Path $root 'docs/evidence/i14'
$network = 'contractchain-i14-validation_governance'
$image = 'contractchain-payment:dev'
$id = [guid]::NewGuid().ToString('N').Substring(0,12)
$slug = 'd7-' + $id
$prefix = 'i14d7-' + $id
$v1 = $prefix + '-v1'
$proxy = $prefix + '-nginx'
$candidate = $prefix + '-v2'
$traffic = $prefix + '-traffic'
$retry = $prefix + '-retry'
$temp = Join-Path $root ('.i14-d7-temp-' + $id)
$containers = @($retry, $traffic, $candidate, $proxy, $v1)

function Assert-LastExit([string]$step) {
    if ($LASTEXITCODE -ne 0) { throw "$step fallito (exit code $LASTEXITCODE)" }
}
function Wait-Marker([string]$filename, [int]$seconds=35) {
    $path = Join-Path $temp $filename
    for ($i=0; $i -lt ($seconds * 4); $i++) {
        if (Test-Path $path) { return }
        Start-Sleep -Milliseconds 250
    }
    throw "Timeout attesa $filename. Log traffic: $(docker logs $traffic 2>&1 | Select-Object -Last 8 | Out-String)"
}
function Get-ExitCode([string]$name) {
    $raw = & docker wait $name 2>&1
    Assert-LastExit "Attesa del container $name"
    return [int](($raw | Select-Object -Last 1).ToString().Trim())
}

if (-not (Test-Path $manifestFile)) { throw "Manifest isolato non trovato: $manifestFile" }
if (-not (Test-Path (Join-Path $root 'compose.i14.isolated.yaml'))) { throw 'Eseguire dalla worktree I-14 isolata.' }
$branch = (& git branch --show-current).Trim()
if ($branch -ne 'test/i14-validation') { throw "Branch non isolato: $branch" }
$null = & docker network inspect $network 2>&1
Assert-LastExit 'Rete Docker isolata non trovata'
$null = & docker image inspect $image 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "Immagine $image non disponibile. Il test non tenta build o pull che potrebbero alterare la demo."
}
New-Item -ItemType Directory -Force $evidence, $temp | Out-Null

$bootstrap = @'
import json, os
from eth_account import Account
from web3 import Web3
from demo.payment.app import create_payment_app
from contractchain_gate import extract_app_openapi_hash, derive_api_id_hex

rpc = Web3(Web3.HTTPProvider('http://hardhat:8545', request_kwargs={'timeout':5}))
assert rpc.is_connected(), 'Isolated Hardhat RPC unreachable'
assert rpc.eth.chain_id == 31337, 'Unexpected chain id'
with open('/app/blockchain/deployments/localhost/governance.manifest.json', encoding='utf-8') as f:
    manifest = json.load(f)
address = Web3.to_checksum_address(manifest['contracts']['apiGovernance']['address'])
with open('/app/blockchain/deployments/localhost/abi/APIGovernance.json', encoding='utf-8') as f:
    abi = json.load(f)
contract = rpc.eth.contract(address=address,abi=abi)
Account.enable_unaudited_hdwallet_features()
account = Account.from_mnemonic('test test test test test test test test test test test junk', account_path="m/44'/60'/0'/0/0")
assert contract.functions.hasRole(contract.functions.DEFAULT_ADMIN_ROLE().call(), account.address).call(), 'Fixture account is not governance admin'
slug = os.environ['D7_API_SLUG']
app = create_payment_app(variant='v1', enable_gate=False)
runtime_hash = extract_app_openapi_hash(app)
nonce = rpc.eth.get_transaction_count(account.address)
tx = contract.functions.registerBaseline(account.address, slug, bytes.fromhex(runtime_hash[2:])).build_transaction({
    'from':account.address,'nonce':nonce,'chainId':31337,'gas':500000,'gasPrice':rpc.eth.gas_price
})
signed = account.sign_transaction(tx)
receipt = rpc.eth.wait_for_transaction_receipt(rpc.eth.send_raw_transaction(signed.raw_transaction), timeout=20)
assert receipt.status == 1, 'On-chain baseline registration reverted'
assert contract.functions.isReleaseAuthorized(bytes.fromhex(derive_api_id_hex(account.address, slug)[2:]),1,bytes.fromhex(runtime_hash[2:])).call(), 'v1 not authorized'
with open('/work/bootstrap.json','w',encoding='utf-8') as f:
    json.dump({'slug':slug,'provider':account.address,'runtimeHash':runtime_hash,'registrationTx':receipt.transactionHash.hex(),'chainId':31337},f,indent=2)
print('PASS - baseline v1 registrata e autorizzata nella blockchain isolata')
'@

$trafficPy = @'
import json, os, time, urllib.request
from pathlib import Path
work = Path('/work')
url = 'http://' + os.environ['D7_NGINX'] + ':80/payments'
results=[]

def check(phase, n):
    for i in range(n):
        payload=json.dumps({'orderId':f'd7-{phase}-{i}','amount':10.0}).encode()
        req=urllib.request.Request(url,method='POST',data=payload,headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=4) as resp:
                code=resp.status; result=json.loads(resp.read())
            good=(code==201 and result.get('variant')=='v1' and result.get('orderId')==f'd7-{phase}-{i}')
            results.append({'phase':phase,'ok':good,'status':code,'variant':result.get('variant')})
        except Exception as exc:
            results.append({'phase':phase,'ok':False,'error':str(exc)})
        time.sleep(0.055)

def await_signal(name):
    for i in range(240):
        if (work/name).exists():return
        time.sleep(0.1)
    raise TimeoutError(name)

try:
    check('before',20)
    (work/'before_done').write_text('ok')
    await_signal('start_during')
    check('during',40)
    (work/'during_done').write_text('ok')
    await_signal('start_after')
    check('after',20)
finally:
    phases={x:{'requests':sum(r['phase']==x for r in results),'passed':sum(r['phase']==x and r['ok'] for r in results)} for x in ['before','during','after']}
    summary={'total':len(results),'passed':sum(r['ok'] for r in results),'successRate':round(sum(r['ok'] for r in results)/len(results),4) if results else 0,'phases':phases,'failures':[r for r in results if not r['ok']]}
    (work/'traffic-results.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary))
assert len(results)==80 and all(r['ok'] for r in results), 'v1 traffic discontinuity'
'@

$waitPy = @'
import os,time,urllib.request
url='http://'+os.environ['D7_V1']+':8000/readyz'
for _ in range(120):
    try:
        with urllib.request.urlopen(url,timeout=1) as r:
            if r.status==200:
                print('PASS - v1 readyz 200');break
    except Exception:time.sleep(.25)
else:raise RuntimeError('v1 readiness timeout')
'@

$nginxConf = @"
server {
    listen 80;
    location / {
        proxy_pass http://${v1}:8000;
        proxy_set_header Host `$host;
        proxy_connect_timeout 2s;
        proxy_read_timeout 5s;
    }
}
"@

try {
    [System.IO.File]::WriteAllText((Join-Path $temp 'bootstrap.py'),$bootstrap)
    [System.IO.File]::WriteAllText((Join-Path $temp 'traffic.py'),$trafficPy)
    [System.IO.File]::WriteAllText((Join-Path $temp 'wait.py'),$waitPy)
    [System.IO.File]::WriteAllText((Join-Path $temp 'default.conf'),$nginxConf)
    $mountWork = "type=bind,source=$temp,target=/work"
    $mountManifest = "type=bind,source=$manifest,target=/app/blockchain/deployments/localhost,readonly"

    Write-Host 'D.7 - preparazione baseline autorizzata su Hardhat isolato'
    & docker run --rm --network $network --env "D7_API_SLUG=$slug" --mount $mountWork --mount $mountManifest $image python /work/bootstrap.py
    Assert-LastExit 'Bootstrap on-chain'
    $bootstrapData = Get-Content (Join-Path $temp 'bootstrap.json') -Raw | ConvertFrom-Json

    & docker run -d --name $v1 --network $network --env 'PAYMENT_VARIANT=v1' --env "GATE_PROVIDER_ADDRESS=$($bootstrapData.provider)" --env "GATE_API_SLUG=$slug" --env 'GATE_VERSION=1' --env 'GATE_RPC_URL=http://hardhat:8545' --env 'GATE_EXPECTED_CHAIN_ID=31337' --env 'GATE_MANIFEST_PATH=/app/blockchain/deployments/localhost/governance.manifest.json' --mount $mountManifest $image | Out-Null
    Assert-LastExit 'Avvio Payment v1'
    & docker run --rm --network $network --env "D7_V1=$v1" --mount $mountWork $image python /work/wait.py
    Assert-LastExit 'Readiness Payment v1'

    & docker run -d --name $proxy --network $network --mount "type=bind,source=$(Join-Path $temp 'default.conf'),target=/etc/nginx/conf.d/default.conf,readonly" nginx:1.28-alpine | Out-Null
    Assert-LastExit 'Avvio proxy Nginx temporaneo'

    & docker run -d --name $traffic --network $network --env "D7_NGINX=$proxy" --mount $mountWork $image python /work/traffic.py | Out-Null
    Assert-LastExit 'Avvio traffico controllato'
    Wait-Marker 'before_done'
    Write-Host 'PASS - 20 richieste prima del tentativo v2'

    'start' | Set-Content (Join-Path $temp 'start_during')
    & docker run -d --name $candidate --network $network --env 'PAYMENT_VARIANT=v2a' --env "GATE_PROVIDER_ADDRESS=$($bootstrapData.provider)" --env "GATE_API_SLUG=$slug" --env 'GATE_VERSION=2' --env 'GATE_RPC_URL=http://127.0.0.1:18545' --env 'GATE_RPC_TIMEOUT_SECONDS=1' --env 'GATE_TOTAL_BUDGET_SECONDS=5' --env 'GATE_EXPECTED_CHAIN_ID=31337' --env 'GATE_MANIFEST_PATH=/app/blockchain/deployments/localhost/governance.manifest.json' --mount $mountManifest $image sh -c 'sleep 1; exec python -m uvicorn demo.payment.app:app --host 0.0.0.0 --port 8000 --lifespan on' | Out-Null
    Assert-LastExit 'Avvio candidata v2a'
    Wait-Marker 'during_done'
    $v2Exit = Get-ExitCode $candidate
    $v2Log = @(& docker logs $candidate 2>&1 | ForEach-Object { "$_" })
    if ($v2Exit -eq 0) { throw 'La candidata v2 non autorizzata è terminata con exit code 0' }
    if (-not (($v2Log -join "`n") -match 'Errore lettura chainId RPC|RPC unreachable|Connection refused|Max retries exceeded|Failed to establish a new connection')) {
        throw 'Candidata non avviata, ma manca evidenza di indisponibilita RPC'
    }
    if (($v2Log -join "`n") -match 'Release non autorizzata on-chain') { throw 'Il rifiuto dipende dalla policy e non dal guasto RPC' }
    Write-Host "PASS - candidata v2 bloccata dal Gate per RPC non raggiungibile (exit code $v2Exit)"

    # Tentativo esplicito dopo il ripristino della connettivita: nuova istanza v1 autorizzata.
    & docker run -d --name $retry --network $network --env 'PAYMENT_VARIANT=v1' --env "GATE_PROVIDER_ADDRESS=$($bootstrapData.provider)" --env "GATE_API_SLUG=$slug" --env 'GATE_VERSION=1' --env 'GATE_RPC_URL=http://hardhat:8545' --env 'GATE_EXPECTED_CHAIN_ID=31337' --env 'GATE_MANIFEST_PATH=/app/blockchain/deployments/localhost/governance.manifest.json' --mount $mountManifest $image | Out-Null
    Assert-LastExit 'Avvio esplicito dopo recupero RPC'
    & docker run --rm --network $network --env "D7_V1=$retry" --mount $mountWork $image python /work/wait.py
    Assert-LastExit 'Readiness tentativo esplicito dopo ripristino RPC'
    Write-Host 'PASS - nuova istanza autorizzata avviata solo dopo RPC funzionante'

    'start' | Set-Content (Join-Path $temp 'start_after')
    $trafficExit = Get-ExitCode $traffic
    $result = Get-Content (Join-Path $temp 'traffic-results.json') -Raw | ConvertFrom-Json
    $nginxConfig = & docker exec $proxy cat /etc/nginx/conf.d/default.conf
    Assert-LastExit 'Lettura configurazione Nginx'
    if (($nginxConfig -join "`n") -notmatch [regex]::Escape($v1)) { throw 'Nginx non punta più a v1' }
    if ($trafficExit -ne 0 -or $result.total -ne 80 -or $result.passed -ne 80) { throw "Traffico v1 non continuo: $($result.passed)/$($result.total)" }

    $final = [ordered]@{
        test='I-14 D.7 NFR-09 RPC outage fail-closed'; environment='isolated Docker network and local Hardhat';
        baseline=$bootstrapData; candidateVariant='v2a'; candidateExitCode=$v2Exit;
        candidateGateDenied=$true; rpcFailureSimulatedBy='container loopback 127.0.0.1:18545; Hardhat not stopped'; recoveredStartup=$true; recoveryRequiresExplicitRestart=$true; nginxTarget=$v1;
        totalRequests=80; successfulResponses=80; successRate=1.0;
        phases=$result.phases; pass=$true
    }
    $final | ConvertTo-Json -Depth 10 | Set-Content (Join-Path $evidence 'd7-rpc-failclosed.json') -Encoding utf8
    $v2Log | Set-Content (Join-Path $evidence 'd7-candidate-rpc.log') -Encoding utf8
    Write-Host 'PASS - Nginx instradato a v1, invariato; nessun bypass del Gate'
    Write-Host 'PASS - 80/80 risposte Payment v1 (20 prima, 40 durante, 20 dopo)'
    Write-Host 'PASS - D.7 NFR-09 completato'
    Write-Host 'Evidenza: docs/evidence/i14/d7-rpc-failclosed.json'
}
finally {
    foreach ($name in $containers) {
        $null = & docker rm -f $name 2>&1
    }
    if (Test-Path $temp) { Remove-Item -Recurse -Force $temp }
}
