$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
if (-not (Test-Path 'compose.i14.isolated.yaml') -or -not (Test-Path 'blockchain/test')) { throw 'Eseguire dalla directory ContractChain-I14-Validation.' }
$branch = (git branch --show-current).Trim()
if ($branch -ne 'test/i14-validation') { throw "Branch inatteso: $branch. Nessuna modifica effettuata." }
$test = Join-Path $root 'blockchain/test/i14-nfr03-notary-objection.test.ts'
if (Test-Path $test) { throw "File già presente: $test" }
$evidence = Join-Path $root 'docs/evidence/i14'
New-Item -ItemType Directory -Force $evidence | Out-Null
$source = @'
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { network } from "hardhat";
import { keccak256, stringToBytes, encodeAbiParameters, parseAbiParameters } from "viem";

const ATTESTATION_TYPES = {
  Attestation: [
    { name: "apiId", type: "bytes32" },
    { name: "provider", type: "address" },
    { name: "baselineVersion", type: "uint256" },
    { name: "baselineHash", type: "bytes32" },
    { name: "candidateVersion", type: "uint256" },
    { name: "openApiHash", type: "bytes32" },
    { name: "reportHash", type: "bytes32" },
    { name: "hasBreaking", type: "bool" },
    { name: "strategyId", type: "bytes32" },
    { name: "policyVersion", type: "uint256" },
    { name: "nonce", type: "bytes32" },
    { name: "expiresAt", type: "uint256" },
  ],
} as const;

describe("I-14 NFR-03: Notary cannot object as a non-consumer", () => {
  it("rejects notary and outsider, but accepts eligible Consumer", async () => {
    const { viem } = await network.connect();
    const client = await viem.getPublicClient();
    const [admin, provider, consumer, notary, outsider, standby] = await viem.getWalletClients();
    const registry = await viem.deployContract("ConsumerDependencyRegistry", [admin.account.address]);
    const governance = await viem.deployContract("APIGovernance", [
      admin.account.address, registry.address, 3600n,
      notary.account.address, [standby.account.address],
    ]);
    await registry.write.bindGovernance([governance.address], { account: admin.account });
    const apiName = "nfr03-test-api";
    const apiId = keccak256(encodeAbiParameters(parseAbiParameters("address, string"), [
      provider.account.address, apiName,
    ]));
    const baselineHash = keccak256(stringToBytes("nfr03-baseline"));
    await governance.write.registerBaseline(
      [provider.account.address, apiName, baselineHash],
      { account: admin.account },
    );
    await registry.write.registerConsumer(
      [apiId, consumer.account.address],
      { account: admin.account },
    );
    const latestBlock = await client.getBlock();
    const message = {
      apiId,
      provider: provider.account.address,
      baselineVersion: 1n,
      baselineHash,
      candidateVersion: 2n,
      openApiHash: keccak256(stringToBytes("nfr03-candidate")),
      reportHash: keccak256(stringToBytes("nfr03-report")),
      hasBreaking: true,
      strategyId: keccak256(stringToBytes("BackwardCompatibilityStrategy")),
      policyVersion: 1n,
      nonce: keccak256(stringToBytes("nfr03-nonce")),
      expiresAt: latestBlock.timestamp + 7200n,
    };
    const signature = await notary.signTypedData({
      domain: {
        name: "ContractChain", version: "1",
        chainId: await client.getChainId(),
        verifyingContract: governance.address,
      },
      types: ATTESTATION_TYPES,
      primaryType: "Attestation",
      message,
    });
    await governance.write.createProposal([message, signature], { account: provider.account });
    const proposalId = await governance.read.getPendingProposalId([apiId]);
    assert.notEqual(proposalId, 0n);
    assert.equal(await governance.read.isEligibleConsumer([proposalId, notary.account.address]), false);
    assert.equal(await governance.read.isEligibleConsumer([proposalId, outsider.account.address]), false);
    assert.equal(await governance.read.isEligibleConsumer([proposalId, consumer.account.address]), true);
    await assert.rejects(
      governance.write.submitObjection([proposalId], { account: notary.account }),
      /ConsumerNotEligible/,
    );
    await assert.rejects(
      governance.write.submitObjection([proposalId], { account: outsider.account }),
      /ConsumerNotEligible/,
    );
    assert.equal(await governance.read.hasObjected([proposalId, notary.account.address]), false);
    assert.equal(await governance.read.hasObjected([proposalId, outsider.account.address]), false);
    await governance.write.submitObjection([proposalId], { account: consumer.account });
    assert.equal(await governance.read.hasObjected([proposalId, consumer.account.address]), true);
  });
});
'@
try {
    [System.IO.File]::WriteAllText($test, $source, [System.Text.UTF8Encoding]::new($false))
    $run = 'npx hardhat test nodejs test/i14-nfr03-notary-objection.test.ts > /tmp/i14-d3-notary.log 2>&1; result=$?; tail -n 25 /tmp/i14-d3-notary.log; exit $result'
    $output = & docker compose -p contractchain-i14-validation -f compose.i14.isolated.yaml exec -T hardhat sh -c $run 2>&1
    $exitCode = $LASTEXITCODE
    $output | Out-File (Join-Path $evidence 'd3-notary-objection.txt') -Encoding utf8
    Write-Host '=== D.3 Notary Objection ==='
    $output | Select-Object -Last 22 | ForEach-Object { Write-Host $_ }
    if ($exitCode -ne 0) { throw "FAIL - D.3 (exit code $exitCode). Log: docs/evidence/i14/d3-notary-objection.txt" }
    Write-Host 'PASS - D.3 NFR-03: Notary and outsider rejected; Consumer accepted.' -ForegroundColor Green
    Write-Host 'Evidence: docs/evidence/i14/d3-notary-objection.txt'
}
finally {
    if (Test-Path $test) { Remove-Item -LiteralPath $test -Force }
}
