import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { network } from "hardhat";
import { keccak256, stringToHex, type Address, type Hex } from "viem";

const OBJECTION_WINDOW = 7n * 24n * 60n * 60n; // 7 giorni
const INITIAL_STRATEGY_ID = keccak256(stringToHex("BackwardCompatibilityStrategy"));
const HASH_V1 = keccak256(stringToHex("openapi-v1"));
const HASH_V2 = keccak256(stringToHex("openapi-v2"));
const HASH_V3 = keccak256(stringToHex("openapi-v3"));
const REPORT_HASH = keccak256(stringToHex("diff-report"));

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

type AttestationInput = {
  apiId: Hex;
  provider: Address;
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
};

describe("APIGovernance", async function () {
  const { viem, networkHelpers } = await network.connect();
  const publicClient = await viem.getPublicClient();
  const [admin, provider, consumer1, consumer2, consumer3, notary1, notary2, standby1, standby2, outsider] =
    await viem.getWalletClients();

  async function deployFixture(bindRegistry = true, standbyNotaries: Address[] = [standby1.account.address]) {
    const registry = await viem.deployContract("ConsumerDependencyRegistry", [admin.account.address]);
    const governance = await viem.deployContract("APIGovernance", [
      admin.account.address,
      registry.address,
      OBJECTION_WINDOW,
      notary1.account.address,
      standbyNotaries,
    ]);

    if (bindRegistry) {
      await registry.write.bindGovernance([governance.address], { account: admin.account });
    }

    const chainId = await publicClient.getChainId();
    const domain = {
      name: "ContractChain",
      version: "1",
      chainId,
      verifyingContract: governance.address,
    } as const;

    async function signAttestation(
      attestation: AttestationInput,
      signer = notary1
    ): Promise<Hex> {
      return signer.signTypedData({
        domain,
        types: ATTESTATION_TYPES,
        primaryType: "Attestation",
        message: attestation,
      });
    }

    async function makeAttestation(overrides: Partial<AttestationInput> & { apiId: Hex }): Promise<AttestationInput> {
      const block = await publicClient.getBlock();
      return {
        provider: provider.account.address,
        baselineVersion: 1n,
        baselineHash: HASH_V1,
        candidateVersion: 2n,
        openApiHash: HASH_V2,
        reportHash: REPORT_HASH,
        hasBreaking: false,
        strategyId: INITIAL_STRATEGY_ID,
        policyVersion: 1n,
        nonce: keccak256(stringToHex(`nonce-${Math.random()}`)),
        expiresAt: block.timestamp + 3600n,
        ...overrides,
      };
    }

    return { registry, governance, domain, signAttestation, makeAttestation };
  }

  async function registerApi(governance: Awaited<ReturnType<typeof deployFixture>>["governance"], apiName = "orders-api") {
    const apiId = await governance.read.computeApiId([provider.account.address, apiName]);
    await governance.write.registerBaseline([provider.account.address, apiName, HASH_V1], {
      account: admin.account,
    });
    return apiId;
  }

  it("deploya correttamente e inizializza policy e notaio attivo", async function () {
    const { governance } = await deployFixture();
    assert.equal((await governance.read.activeNotary()).toLowerCase(), notary1.account.address.toLowerCase());
    assert.equal(await governance.read.getStandbyCount(), 1n);

    const [strategyId, policyVersion] = await governance.read.getCompatibilityPolicy();
    assert.equal(strategyId, INITIAL_STRATEGY_ID);
    assert.equal(policyVersion, 1n);
  });

  it("rifiuta registerBaseline se il registry non è collegato (NotBound)", async function () {
    const { governance } = await deployFixture(false);
    await assert.rejects(
      governance.write.registerBaseline([provider.account.address, "orders-api", HASH_V1], {
        account: admin.account,
      }),
      /NotBound/
    );
  });

  it("registra una baseline e valida il nome API", async function () {
    const { governance } = await deployFixture();
    const apiId = await registerApi(governance, "payments-v1");

    assert.equal(await governance.read.apiExists([apiId]), true);
    assert.equal(await governance.read.isReleaseAuthorized([apiId, 1n, HASH_V1]), true);

    await assert.rejects(
      governance.write.registerBaseline([provider.account.address, "-invalid", HASH_V1], {
        account: admin.account,
      }),
      /InvalidApiName/
    );
  });

  it("approva immediatamente una proposta fast-track (hasBreaking = false)", async function () {
    const { governance, makeAttestation, signAttestation } = await deployFixture();
    const apiId = await registerApi(governance);

    const attestation = await makeAttestation({ apiId, hasBreaking: false });
    const sig = await signAttestation(attestation);

    await governance.write.createProposal([attestation, sig], { account: provider.account });

    const proposal = await governance.read.getProposal([1n]);
    assert.equal(proposal.state, 1); // Approved
    assert.equal(proposal.hasBreaking, false);
    assert.equal(await governance.read.isReleaseAuthorized([apiId, 2n, HASH_V2]), true);

    const [version, hash] = await governance.read.getBaseline([apiId]);
    assert.equal(version, 2n);
    assert.equal(hash, HASH_V2);
  });

  it("blocca nonce riusato, firma non valida e attestation scaduta", async function () {
    const { governance, makeAttestation, signAttestation } = await deployFixture();
    const apiId = await registerApi(governance);

    const fixedNonce = keccak256(stringToHex("fixed-nonce"));
    const att1 = await makeAttestation({ apiId, nonce: fixedNonce });
    const sig1 = await signAttestation(att1);
    await governance.write.createProposal([att1, sig1], { account: provider.account });

    // Stesso nonce
    const attReplay = await makeAttestation({
      apiId,
      baselineVersion: 2n,
      baselineHash: HASH_V2,
      candidateVersion: 3n,
      openApiHash: HASH_V3,
      nonce: fixedNonce,
    });
    const sigReplay = await signAttestation(attReplay);
    await assert.rejects(
      governance.write.createProposal([attReplay, sigReplay], { account: provider.account }),
      /NonceAlreadyUsed/
    );

    // Firma di un notaio non attivo
    const attBadSig = await makeAttestation({
      apiId,
      baselineVersion: 2n,
      baselineHash: HASH_V2,
      candidateVersion: 3n,
      openApiHash: HASH_V3,
    });
    const badSig = await signAttestation(attBadSig, outsider);
    await assert.rejects(
      governance.write.createProposal([attBadSig, badSig], { account: provider.account }),
      /InvalidNotarySignature/
    );

    // Scaduta
    const block = await publicClient.getBlock();
    const attExpired = await makeAttestation({
      apiId,
      baselineVersion: 2n,
      baselineHash: HASH_V2,
      candidateVersion: 3n,
      openApiHash: HASH_V3,
      expiresAt: block.timestamp - 1n,
    });
    const sigExpired = await signAttestation(attExpired);
    await assert.rejects(
      governance.write.createProposal([attExpired, sigExpired], { account: provider.account }),
      /AttestationExpired/
    );
  });

  it("gestisce finestra di obiezione e rifiuta la breaking change al raggiungimento della soglia", async function () {
    const { governance, registry, makeAttestation, signAttestation } = await deployFixture();
    const apiId = await registerApi(governance);

    // Registra 3 consumer (soglia maggioranza = (3 / 2) + 1 = 2)
    await registry.write.registerConsumer([apiId, consumer1.account.address], { account: admin.account });
    await registry.write.registerConsumer([apiId, consumer2.account.address], { account: admin.account });
    await registry.write.registerConsumer([apiId, consumer3.account.address], { account: admin.account });

    const att = await makeAttestation({ apiId, hasBreaking: true });
    const sig = await signAttestation(att);
    await governance.write.createProposal([att, sig], { account: provider.account });

    const proposal = await governance.read.getProposal([1n]);
    assert.equal(proposal.state, 0); // Pending
    assert.equal(proposal.eligibleConsumerCount, 3n);
    assert.equal(proposal.objectionThreshold, 2n);

    // Outsider non eleggibile
    await assert.rejects(
      governance.write.submitObjection([1n], { account: outsider.account }),
      /ConsumerNotEligible/
    );

    // Due obiezioni valide + blocco duplicato
    await governance.write.submitObjection([1n], { account: consumer1.account });
    await assert.rejects(
      governance.write.submitObjection([1n], { account: consumer1.account }),
      /DuplicateObjection/
    );
    await governance.write.submitObjection([1n], { account: consumer2.account });

    // Non si può finalizzare prima della scadenza
    await assert.rejects(governance.write.finalizeProposal([1n]), /ObjectionWindowStillOpen/);

    // Avanza oltre la deadline e finalizza
    await networkHelpers.time.increase(OBJECTION_WINDOW + 1n);
    await governance.write.finalizeProposal([1n]);

    const finalized = await governance.read.getProposal([1n]);
    assert.equal(finalized.state, 2); // Rejected
    assert.equal(await governance.read.isReleaseAuthorized([apiId, 2n, HASH_V2]), false);
    assert.equal(await governance.read.getPendingProposalId([apiId]), 0n);
  });

  it("approva una breaking change se le obiezioni sono sotto la soglia", async function () {
    const { governance, registry, makeAttestation, signAttestation } = await deployFixture();
    const apiId = await registerApi(governance);

    await registry.write.registerConsumer([apiId, consumer1.account.address], { account: admin.account });
    await registry.write.registerConsumer([apiId, consumer2.account.address], { account: admin.account });
    await registry.write.registerConsumer([apiId, consumer3.account.address], { account: admin.account });

    const att = await makeAttestation({ apiId, hasBreaking: true });
    const sig = await signAttestation(att);
    await governance.write.createProposal([att, sig], { account: provider.account });

    // Solo 1 obiezione su soglia 2
    await governance.write.submitObjection([1n], { account: consumer1.account });

    await networkHelpers.time.increase(OBJECTION_WINDOW + 1n);
    await governance.write.finalizeProposal([1n]);

    const finalized = await governance.read.getProposal([1n]);
    assert.equal(finalized.state, 1); // Approved
    assert.equal(await governance.read.isReleaseAuthorized([apiId, 2n, HASH_V2]), true);
  });

  it("aggiorna la compatibility policy e incrementa policyVersion", async function () {
    const { governance } = await deployFixture();
    const newStrategy = keccak256(stringToHex("StrictCompatibilityStrategy"));

    await governance.write.setCompatibilityPolicy([newStrategy], { account: admin.account });
    const [strategyId, policyVersion] = await governance.read.getCompatibilityPolicy();
    assert.equal(strategyId, newStrategy);
    assert.equal(policyVersion, 2n);
  });

  it("gestisce rotazione, revoca e attivazione standby del notaio", async function () {
    const { governance } = await deployFixture(true, [standby1.account.address]);

    await governance.write.registerStandbyNotary([standby2.account.address], { account: admin.account });
    assert.equal(await governance.read.getStandbyCount(), 2n);

    // Oltre MAX_STANDBY_NOTARIES (2)
    await assert.rejects(
      governance.write.registerStandbyNotary([notary2.account.address], { account: admin.account }),
      /StandbyLimitReached/
    );

    // Rotazione su standby1
    await governance.write.rotateNotary([standby1.account.address], { account: admin.account });
    assert.equal((await governance.read.activeNotary()).toLowerCase(), standby1.account.address.toLowerCase());
    assert.equal(await governance.read.getNotaryKeyStatus([notary1.account.address]), 3); // Retired

    // Revoca attivo e attivazione standby2
    await governance.write.revokeActiveNotary({ account: admin.account });
    assert.equal(await governance.read.activeNotary(), "0x0000000000000000000000000000000000000000");

    await governance.write.activateStandbyNotary([standby2.account.address], { account: admin.account });
    assert.equal((await governance.read.activeNotary()).toLowerCase(), standby2.account.address.toLowerCase());
  });
});