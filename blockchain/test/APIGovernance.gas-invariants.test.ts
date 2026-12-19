import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { network } from "hardhat";
import {
  keccak256,
  stringToBytes,
  encodeAbiParameters,
  parseAbiParameters,
  zeroAddress,
  type Hex,
} from "viem";

const DOMAIN_NAME = "ContractChain";
const DOMAIN_VERSION = "1";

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

describe("APIGovernance — I-04.20 gas benchmark & invariants", function () {
  async function setupFixture() {
    const { viem } = await network.connect();
    const publicClient = await viem.getPublicClient();
    const [
      admin,
      provider,
      other,
      consumer1,
      consumer2,
      consumer3,
      notary,
      standby1,
      standby2,
    ] = await viem.getWalletClients();

    const registry = await viem.deployContract("ConsumerDependencyRegistry", [
      admin.account.address,
    ]);
    const windowDuration = 3600n;
    const governance = await viem.deployContract("APIGovernance", [
      admin.account.address,
      registry.address,
      windowDuration,
      notary.account.address,
      [standby1.account.address, standby2.account.address],
    ]);

    const bindTx = await registry.write.bindGovernance([governance.address], {
      account: admin.account,
    });
    await publicClient.waitForTransactionReceipt({ hash: bindTx });

    const apiName = "billing-api";
    const apiId = keccak256(
      encodeAbiParameters(parseAbiParameters("address, string"), [
        provider.account.address,
        apiName,
      ])
    );
    const baselineHash = keccak256(stringToBytes("v1"));

    const regTx = await governance.write.registerBaseline(
      [provider.account.address, apiName, baselineHash],
      { account: admin.account }
    );
    const regReceipt = await publicClient.waitForTransactionReceipt({ hash: regTx });

    const block = await publicClient.getBlock();
    const chainId = await publicClient.getChainId();

    const signAttestation = async (
      overrides: Partial<{
        apiId: Hex;
        provider: `0x${string}`;
        baselineVersion: bigint;
        baselineHash: Hex;
        candidateVersion: bigint;
        openApiHash: Hex;
        reportHash: Hex;
        hasBreaking: boolean;
        strategyId: Hex;
        policyVersion: bigint;
        nonce: Hex;
        expiresAt: bigint;
      }> = {},
      signer = notary
    ) => {
      const strategyId = keccak256(
        stringToBytes("BackwardCompatibilityStrategy")
      );
      const attestation = {
        apiId,
        provider: provider.account.address,
        baselineVersion: 1n,
        baselineHash,
        candidateVersion: 2n,
        openApiHash: keccak256(stringToBytes("v2")),
        reportHash: keccak256(stringToBytes("report-v2")),
        hasBreaking: true,
        strategyId,
        policyVersion: 1n,
        nonce: keccak256(stringToBytes(String(Math.random()))),
        expiresAt: block.timestamp + 7200n,
        ...overrides,
      };

      const signature = await signer.signTypedData({
        domain: {
          name: DOMAIN_NAME,
          version: DOMAIN_VERSION,
          chainId,
          verifyingContract: governance.address,
        },
        types: ATTESTATION_TYPES,
        primaryType: "Attestation",
        message: attestation,
      });

      return { attestation, signature };
    };

    return {
      publicClient,
      admin,
      provider,
      other,
      consumer1,
      consumer2,
      consumer3,
      notary,
      standby1,
      standby2,
      registry,
      governance,
      apiId,
      baselineHash,
      windowDuration,
      regGasUsed: regReceipt.gasUsed,
      signAttestation,
    };
  }

  it("benchmarks core governance operations and asserts gas ceilings", async () => {
    const {
      publicClient,
      admin,
      provider,
      other,
      consumer1,
      consumer2,
      consumer3,
      registry,
      governance,
      apiId,
      baselineHash,
      windowDuration,
      regGasUsed,
      signAttestation,
    } = await setupFixture();

    for (const c of [consumer1, consumer2, consumer3]) {
      await registry.write.registerConsumer([apiId, c.account.address], {
        account: admin.account,
      });
    }

    const fastHashV2 = keccak256(stringToBytes("v2-fast"));
    const fast = await signAttestation({
      hasBreaking: false,
      candidateVersion: 2n,
      openApiHash: fastHashV2,
      nonce: keccak256(stringToBytes("gas-fast")),
    });
    const fastTx = await governance.write.createProposal(
      [fast.attestation, fast.signature],
      { account: provider.account }
    );
    const fastReceipt = await publicClient.waitForTransactionReceipt({ hash: fastTx });

    const breaking = await signAttestation({
      hasBreaking: true,
      baselineVersion: 2n,
      baselineHash: fastHashV2,
      candidateVersion: 3n,
      nonce: keccak256(stringToBytes("gas-breaking")),
    });
    const propTx = await governance.write.createProposal(
      [breaking.attestation, breaking.signature],
      { account: provider.account }
    );
    const propReceipt = await publicClient.waitForTransactionReceipt({ hash: propTx });
    const proposalId = await governance.read.getPendingProposalId([apiId]);

    const objTx = await governance.write.submitObjection([proposalId], {
      account: consumer1.account,
    });
    const objReceipt = await publicClient.waitForTransactionReceipt({ hash: objTx });

    await publicClient.transport.request({
      method: "evm_increaseTime",
      params: [Number(windowDuration) + 1],
    });
    await publicClient.transport.request({ method: "evm_mine", params: [] });

    const finTx = await governance.write.finalizeProposal([proposalId], {
      account: other.account,
    });
    const finReceipt = await publicClient.waitForTransactionReceipt({ hash: finTx });

    const polTx = await governance.write.setCompatibilityPolicy(
      [keccak256(stringToBytes("StrictPolicy"))],
      { account: admin.account }
    );
    const polReceipt = await publicClient.waitForTransactionReceipt({ hash: polTx });

    console.log("[GAS BENCHMARK I-04.20]", {
      registerBaseline: regGasUsed.toString(),
      createProposalFastTrack: fastReceipt.gasUsed.toString(),
      createProposalBreaking: propReceipt.gasUsed.toString(),
      submitObjection: objReceipt.gasUsed.toString(),
      finalizeProposal: finReceipt.gasUsed.toString(),
      setCompatibilityPolicy: polReceipt.gasUsed.toString(),
    });

    assert.ok(regGasUsed < 500_000n);
    assert.ok(fastReceipt.gasUsed < 1_000_000n);
    assert.ok(propReceipt.gasUsed < 1_000_000n);
    assert.ok(objReceipt.gasUsed < 300_000n);
    assert.ok(finReceipt.gasUsed < 500_000n);
    assert.ok(polReceipt.gasUsed < 200_000n);
    assert.ok(baselineHash !== fastHashV2);
  });

  it("verifies protocol invariants across lifecycle, policy updates, and notary rotation", async () => {
    const {
      governance,
      admin,
      provider,
      standby1,
      standby2,
      apiId,
      signAttestation,
    } = await setupFixture();

    const [initialPolicy, initialVersion] = await governance.read.getCompatibilityPolicy();
    const nextPolicy = keccak256(stringToBytes("PolicyV2"));
    await governance.write.setCompatibilityPolicy([nextPolicy], {
      account: admin.account,
    });
    const [updatedPolicy, updatedVersion] = await governance.read.getCompatibilityPolicy();
    assert.equal(updatedPolicy, nextPolicy);
    assert.equal(updatedVersion, initialVersion + 1n);
    assert.notEqual(nextPolicy, initialPolicy);

    const p1 = await signAttestation({
      hasBreaking: false,
      policyVersion: updatedVersion,
      strategyId: nextPolicy,
      nonce: keccak256(stringToBytes("inv-1")),
    });
    await governance.write.createProposal([p1.attestation, p1.signature], {
      account: provider.account,
    });
    assert.equal(await governance.read.getPendingProposalId([apiId]), 0n);

    await governance.write.revokeActiveNotary({ account: admin.account });
    assert.equal(await governance.read.activeNotary(), zeroAddress);

    await governance.write.activateStandbyNotary([standby2.account.address], {
      account: admin.account,
    });
    assert.equal(
      (await governance.read.activeNotary()).toLowerCase(),
      standby2.account.address.toLowerCase()
    );
    assert.equal(await governance.read.getStandbyCount(), 1n);

    const standby1Status = await governance.read.getNotaryKeyStatus([
      standby1.account.address,
    ]);
    assert.ok(standby1Status === 1 || standby1Status === 2);
  });
});
