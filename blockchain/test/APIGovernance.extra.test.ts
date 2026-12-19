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

describe("APIGovernance — E-02 edge cases & invariants", function () {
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
      consumer4,
      notary,
      standby1,
      standby2,
      standby3,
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

    await registry.write.bindGovernance([governance.address], {
      account: admin.account,
    });

    const apiName = "orders-api";
    const apiId = keccak256(
      encodeAbiParameters(parseAbiParameters("address, string"), [
        provider.account.address,
        apiName,
      ])
    );
    const baselineHash = keccak256(stringToBytes("v1"));

    await governance.write.registerBaseline(
      [provider.account.address, apiName, baselineHash],
      { account: admin.account }
    );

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
      consumer4,
      notary,
      standby1,
      standby2,
      standby3,
      registry,
      governance,
      apiId,
      baselineHash,
      windowDuration,
      signAttestation,
    };
  }

  it("snapshot immutability: removed consumer keeps right, added consumer does not", async () => {
    const {
      governance,
      registry,
      admin,
      provider,
      consumer1,
      consumer2,
      consumer3,
      consumer4,
      apiId,
      signAttestation,
    } = await setupFixture();

    for (const c of [consumer1, consumer2, consumer3]) {
      await registry.write.registerConsumer([apiId, c.account.address], {
        account: admin.account,
      });
    }

    const { attestation, signature } = await signAttestation({
      hasBreaking: true,
    });
    await governance.write.createProposal([attestation, signature], {
      account: provider.account,
    });
    const proposalId = await governance.read.getPendingProposalId([apiId]);

    await registry.write.removeConsumer([apiId, consumer1.account.address], {
      account: admin.account,
    });
    await registry.write.registerConsumer([apiId, consumer4.account.address], {
      account: admin.account,
    });

    assert.equal(
      await governance.read.isEligibleConsumer([
        proposalId,
        consumer1.account.address,
      ]),
      true
    );
    assert.equal(
      await governance.read.isEligibleConsumer([
        proposalId,
        consumer4.account.address,
      ]),
      false
    );

    await governance.write.submitObjection([proposalId], {
      account: consumer1.account,
    });
    assert.equal(
      await governance.read.hasObjected([proposalId, consumer1.account.address]),
      true
    );

    await assert.rejects(
      governance.write.submitObjection([proposalId], {
        account: consumer4.account,
      })
    );
  });

  it("zero consumers + breaking change approves on permissionless finalization", async () => {
    const {
      publicClient,
      governance,
      provider,
      other,
      apiId,
      windowDuration,
      signAttestation,
    } = await setupFixture();

    const { attestation, signature } = await signAttestation({
      hasBreaking: true,
    });
    await governance.write.createProposal([attestation, signature], {
      account: provider.account,
    });
    const proposalId = await governance.read.getPendingProposalId([apiId]);

    await publicClient.transport.request({
      method: "evm_increaseTime",
      params: [Number(windowDuration) + 1],
    });
    await publicClient.transport.request({ method: "evm_mine", params: [] });

    await governance.write.finalizeProposal([proposalId], {
      account: other.account,
    });

    const proposal = await governance.read.getProposal([proposalId]);
    assert.equal(proposal.state, 1);
    assert.equal(
      await governance.read.isReleaseAuthorized([
        apiId,
        2n,
        attestation.openApiHash,
      ]),
      true
    );
    assert.equal(
      await governance.read.isReleaseAuthorized([
        apiId,
        1n,
        attestation.openApiHash,
      ]),
      false
    );
  });

  it("blocks duplicate pending proposal, invalid slugs, unauthorized admin calls, and retired notary reuse", async () => {
    const {
      governance,
      admin,
      provider,
      other,
      notary,
      standby1,
      standby2,
      standby3,
      apiId,
      baselineHash,
      signAttestation,
    } = await setupFixture();

    await assert.rejects(
      governance.write.registerBaseline(
        [provider.account.address, "Bad_Slug", baselineHash],
        { account: admin.account }
      )
    );
    await assert.rejects(
      governance.write.registerBaseline(
        [provider.account.address, "orders-api", baselineHash],
        { account: admin.account }
      )
    );

    await assert.rejects(
      governance.write.setCompatibilityPolicy([keccak256(stringToBytes("Strict"))], {
        account: other.account,
      })
    );

    const first = await signAttestation({
      hasBreaking: true,
      nonce: keccak256(stringToBytes("n1")),
    });
    await governance.write.createProposal([first.attestation, first.signature], {
      account: provider.account,
    });

    const second = await signAttestation({
      hasBreaking: true,
      candidateVersion: 3n,
      nonce: keccak256(stringToBytes("n2")),
    });
    await assert.rejects(
      governance.write.createProposal([second.attestation, second.signature], {
        account: provider.account,
      })
    );

    await governance.write.retireStandbyNotary([standby1.account.address], {
      account: admin.account,
    });
    assert.equal(
      await governance.read.getNotaryKeyStatus([standby1.account.address]),
      3
    );
    await assert.rejects(
      governance.write.registerStandbyNotary([standby1.account.address], {
        account: admin.account,
      })
    );

    await governance.write.registerStandbyNotary([standby3.account.address], {
      account: admin.account,
    });
    assert.equal(await governance.read.getStandbyCount(), 2n);

    await assert.rejects(
      governance.write.registerStandbyNotary([other.account.address], {
        account: admin.account,
      })
    );

    await governance.write.revokeActiveNotary({ account: admin.account });
    assert.equal(await governance.read.activeNotary(), zeroAddress);

    await assert.rejects(
      governance.write.activateStandbyNotary([standby1.account.address], {
        account: admin.account,
      })
    );

    await governance.write.activateStandbyNotary([standby2.account.address], {
      account: admin.account,
    });
    assert.equal(
      (await governance.read.activeNotary()).toLowerCase(),
      standby2.account.address.toLowerCase()
    );

    const stale = await signAttestation(
      { hasBreaking: false, nonce: keccak256(stringToBytes("n3")) },
      notary
    );
    await assert.rejects(
      governance.write.createProposal([stale.attestation, stale.signature], {
        account: provider.account,
      })
    );
  });
});