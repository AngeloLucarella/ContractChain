import assert from "node:assert/strict";
import { beforeEach, describe, it } from "node:test";
import { network } from "hardhat";
import {
  BaseError,
  ContractFunctionRevertedError,
  encodeAbiParameters,
  getAddress,
  keccak256,
  parseAbiParameters,
  zeroAddress,
  type Hex,
} from "viem";

function computeApiId(provider: `0x${string}`, apiName: string): `0x${string}` {
  return keccak256(
    encodeAbiParameters(parseAbiParameters("address, string"), [provider, apiName]),
  );
}

function sortedAddresses(addresses: readonly `0x${string}`[]): string[] {
  return [...addresses].map((addr) => getAddress(addr)).sort();
}

async function assertDeployRevertsWithCustomError(
  promise: Promise<unknown>,
  expectedErrorName: string,
): Promise<void> {
  let caught: unknown;
  try {
    await promise;
  } catch (err) {
    caught = err;
  }

  assert.ok(
    caught !== undefined,
    `Expected deployment to revert with ${expectedErrorName}, but it succeeded.`,
  );

  const reverted =
    caught instanceof BaseError
      ? caught.walk((node) => node instanceof ContractFunctionRevertedError)
      : null;

  if (reverted instanceof ContractFunctionRevertedError) {
    assert.equal(reverted.data?.errorName, expectedErrorName);
    return;
  }

  const errorText =
    caught instanceof BaseError
      ? `${caught.details ?? ""} ${caught.shortMessage ?? ""} ${caught.message}`
      : String(caught);

  assert.ok(
    errorText.includes(`reverted with custom error '${expectedErrorName}(`),
    `Expected custom error '${expectedErrorName}()', received: ${String(caught)}`,
  );
}

describe("ConsumerDependencyRegistry", async () => {
  const { viem } = await network.connect();
  const [
    admin,
    provider1,
    provider2,
    consumer1,
    consumer2,
    consumer3,
    unauthorized,
  ] = await viem.getWalletClients();

  const apiId1 = computeApiId(provider1.account.address, "payments-api");
  const apiId2 = computeApiId(provider2.account.address, "orders-api");
  const unknownApiId = computeApiId(provider1.account.address, "missing-api");

  type RegistryContract = Awaited<
    ReturnType<typeof deployRegistry>
  >;
  type MockGovernanceContract = Awaited<
    ReturnType<typeof deployMockGovernance>
  >;

  async function deployRegistry() {
    return viem.deployContract("ConsumerDependencyRegistry", [
      admin.account.address,
    ]);
  }

  async function deployMockGovernance(registryAddress: `0x${string}`) {
    return viem.deployContract("MockAPIGovernance", [registryAddress]);
  }

  let registry: RegistryContract;
  let mockGov: MockGovernanceContract;
  let defaultAdminRole: `0x${string}`;

  beforeEach(async () => {
    registry = await deployRegistry();
    mockGov = await deployMockGovernance(registry.address);
    await mockGov.write.setApi([apiId1, provider1.account.address]);
    await mockGov.write.setApi([apiId2, provider2.account.address]);
    defaultAdminRole = await registry.read.DEFAULT_ADMIN_ROLE();
  });

  // ---------------------------------------------------------------------------
  // A — Deployment e Access Control (T-01 – T-07)
  // ---------------------------------------------------------------------------
  describe("A — Deployment e Access Control", () => {
    it("T-01: deployment con amministratore valido", async () => {
      const deployed = await viem.deployContract("ConsumerDependencyRegistry", [
        admin.account.address,
      ]);
      assert.notEqual(getAddress(deployed.address), zeroAddress);
    });

    it("T-02: deployment con amministratore nullo fa revert con ZeroAddress", async () => {
      await assertDeployRevertsWithCustomError(
        viem.deployContract("ConsumerDependencyRegistry", [zeroAddress]),
        "ZeroAddress",
      );
    });

    it("T-03: verifica del ruolo amministrativo assegnato al deployer/admin", async () => {
      assert.equal(
        await registry.read.hasRole([defaultAdminRole, admin.account.address]),
        true,
      );
      assert.equal(
        await registry.read.hasRole([
          defaultAdminRole,
          unauthorized.account.address,
        ]),
        false,
      );
    });

    it("T-04: indirizzo Governance iniziale è zeroAddress", async () => {
      assert.equal(await registry.read.getGovernanceAddress(), zeroAddress);
    });

    it("T-05: binding da account non autorizzato fa revert con AccessControlUnauthorizedAccount", async () => {
      await viem.assertions.revertWithCustomErrorWithArgs(
        registry.write.bindGovernance([mockGov.address], {
          account: unauthorized.account,
        }),
        registry,
        "AccessControlUnauthorizedAccount",
        [getAddress(unauthorized.account.address), defaultAdminRole],
      );
    });

    it("T-06: registrazione da account non autorizzato fa revert con AccessControlUnauthorizedAccount", async () => {
      await registry.write.bindGovernance([mockGov.address]);
      await viem.assertions.revertWithCustomErrorWithArgs(
        registry.write.registerConsumer([apiId1, consumer1.account.address], {
          account: unauthorized.account,
        }),
        registry,
        "AccessControlUnauthorizedAccount",
        [getAddress(unauthorized.account.address), defaultAdminRole],
      );
    });

    it("T-07: rimozione da account non autorizzato fa revert con AccessControlUnauthorizedAccount", async () => {
      await registry.write.bindGovernance([mockGov.address]);
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await viem.assertions.revertWithCustomErrorWithArgs(
        registry.write.removeConsumer([apiId1, consumer1.account.address], {
          account: unauthorized.account,
        }),
        registry,
        "AccessControlUnauthorizedAccount",
        [getAddress(unauthorized.account.address), defaultAdminRole],
      );
    });
  });

  // ---------------------------------------------------------------------------
  // B — One-Time Binding (T-08 – T-16)
  // ---------------------------------------------------------------------------
  describe("B — One-Time Binding", () => {
    it("T-08: binding con Governance valido riesce", async () => {
      await registry.write.bindGovernance([mockGov.address]);
      assert.equal(
        getAddress(await registry.read.getGovernanceAddress()),
        getAddress(mockGov.address),
      );
    });

    it("T-09: binding con indirizzo nullo fa revert con ZeroAddress", async () => {
      await viem.assertions.revertWithCustomError(
        registry.write.bindGovernance([zeroAddress]),
        registry,
        "ZeroAddress",
      );
    });

    it("T-10: binding con indirizzo EOA privo di codice fa revert con InvalidBinding", async () => {
      await viem.assertions.revertWithCustomError(
        registry.write.bindGovernance([unauthorized.account.address]),
        registry,
        "InvalidBinding",
      );
    });

    it("T-11: binding con contratto privo del getter richiesto fa revert con InvalidBinding", async () => {
      const noGetter = await viem.deployContract("MockNoGetter");
      await viem.assertions.revertWithCustomError(
        registry.write.bindGovernance([noGetter.address]),
        registry,
        "InvalidBinding",
      );
    });

    it("T-12: Governance associato a un Registry differente fa revert con InvalidBinding", async () => {
      const wrongGov = await deployMockGovernance(unauthorized.account.address);
      await viem.assertions.revertWithCustomError(
        registry.write.bindGovernance([wrongGov.address]),
        registry,
        "InvalidBinding",
      );
    });

    it("T-13: getter che restituisce dati ABI non validi fa revert con InvalidBinding", async () => {
      const invalidGov = await viem.deployContract(
        "MockInvalidReturnGovernance",
      );

      const dirtyWord = BigInt(registry.address) | (1n << 200n);
      const dirtyWordHex: Hex = `0x${dirtyWord.toString(16).padStart(64, "0")}`;
      const oversizedHex: Hex = `0x${"00".repeat(64)}`;

      const malformedPayloads: Hex[] = [
        "0x",
        "0x1234",
        oversizedHex,
        dirtyWordHex,
      ];

      for (const payload of malformedPayloads) {
        await invalidGov.write.setRawReturnData([payload]);
        await viem.assertions.revertWithCustomError(
          registry.write.bindGovernance([invalidGov.address]),
          registry,
          "InvalidBinding",
        );
      }
    });

    it("T-14: secondo tentativo di binding dopo un successo fa revert con AlreadyBound", async () => {
      await registry.write.bindGovernance([mockGov.address]);
      const secondMockGov = await deployMockGovernance(registry.address);
      await viem.assertions.revertWithCustomError(
        registry.write.bindGovernance([secondMockGov.address]),
        registry,
        "AlreadyBound",
      );
    });

    it("T-15: verifica dell'evento GovernanceBound e del suo argomento", async () => {
      await viem.assertions.emitWithArgs(
        registry.write.bindGovernance([mockGov.address]),
        registry,
        "GovernanceBound",
        [getAddress(mockGov.address)],
      );
    });

    it("T-16: tentativo di binding valido dopo un binding fallito riesce", async () => {
      await viem.assertions.revertWithCustomError(
        registry.write.bindGovernance([zeroAddress]),
        registry,
        "ZeroAddress",
      );
      await registry.write.bindGovernance([mockGov.address]);
      assert.equal(
        getAddress(await registry.read.getGovernanceAddress()),
        getAddress(mockGov.address),
      );
    });
  });

  // ---------------------------------------------------------------------------
  // C — Operazioni prima del binding (T-17 – T-21)
  // ---------------------------------------------------------------------------
  describe("C — Operazioni prima del binding", () => {
    it("T-17: registrazione Consumer prima del binding fa revert con NotBound", async () => {
      await viem.assertions.revertWithCustomError(
        registry.write.registerConsumer([apiId1, consumer1.account.address]),
        registry,
        "NotBound",
      );
    });

    it("T-18: rimozione Consumer prima del binding fa revert con NotBound", async () => {
      await viem.assertions.revertWithCustomError(
        registry.write.removeConsumer([apiId1, consumer1.account.address]),
        registry,
        "NotBound",
      );
    });

    it("T-19: enumerazione Consumer prima del binding fa revert con NotBound", async () => {
      await viem.assertions.revertWithCustomError(
        registry.read.getConsumers([apiId1]),
        registry,
        "NotBound",
      );
    });

    it("T-20: consultazione cardinalità prima del binding fa revert con NotBound", async () => {
      await viem.assertions.revertWithCustomError(
        registry.read.getConsumerCount([apiId1]),
        registry,
        "NotBound",
      );
    });

    it("T-21: consultazione membership prima del binding restituisce false", async () => {
      assert.equal(
        await registry.read.isConsumer([apiId1, consumer1.account.address]),
        false,
      );
    });
  });

  // ---------------------------------------------------------------------------
  // D — Registrazione delle dipendenze (T-22 – T-29)
  // ---------------------------------------------------------------------------
  describe("D — Registrazione delle dipendenze", () => {
    beforeEach(async () => {
      await registry.write.bindGovernance([mockGov.address]);
    });

    it("T-22: registrazione Consumer valido riesce", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      assert.equal(
        await registry.read.isConsumer([apiId1, consumer1.account.address]),
        true,
      );
      assert.equal(await registry.read.getConsumerCount([apiId1]), 1n);
    });

    it("T-23: registrazione di più Consumer riesce", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await registry.write.registerConsumer([apiId1, consumer2.account.address]);
      await registry.write.registerConsumer([apiId1, consumer3.account.address]);
      assert.equal(await registry.read.getConsumerCount([apiId1]), 3n);
      assert.deepEqual(
        sortedAddresses(await registry.read.getConsumers([apiId1])),
        sortedAddresses([
          consumer1.account.address,
          consumer2.account.address,
          consumer3.account.address,
        ]),
      );
    });

    it("T-24: registrazione duplicata fa revert con DuplicateConsumer", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await viem.assertions.revertWithCustomError(
        registry.write.registerConsumer([apiId1, consumer1.account.address]),
        registry,
        "DuplicateConsumer",
      );
    });

    it("T-25: registrazione per API inesistente fa revert con ApiNotFound", async () => {
      await viem.assertions.revertWithCustomErrorWithArgs(
        registry.write.registerConsumer([
          unknownApiId,
          consumer1.account.address,
        ]),
        registry,
        "ApiNotFound",
        [unknownApiId],
      );
    });

    it("T-26: registrazione indirizzo nullo fa revert con ZeroAddress", async () => {
      await viem.assertions.revertWithCustomError(
        registry.write.registerConsumer([apiId1, zeroAddress]),
        registry,
        "ZeroAddress",
      );
    });

    it("T-27: Provider registrato come proprio Consumer fa revert con ProviderAsConsumer", async () => {
      await viem.assertions.revertWithCustomError(
        registry.write.registerConsumer([apiId1, provider1.account.address]),
        registry,
        "ProviderAsConsumer",
      );
    });

    it("T-28: Provider di un'altra API può essere registrato come Consumer", async () => {
      await registry.write.registerConsumer([apiId1, provider2.account.address]);
      assert.equal(
        await registry.read.isConsumer([apiId1, provider2.account.address]),
        true,
      );
    });

    it("T-29: verifica evento ConsumerRegistered e argomenti", async () => {
      await viem.assertions.emitWithArgs(
        registry.write.registerConsumer([apiId1, consumer1.account.address]),
        registry,
        "ConsumerRegistered",
        [apiId1, getAddress(consumer1.account.address)],
      );
    });
  });

  // ---------------------------------------------------------------------------
  // E — Rimozione delle dipendenze (T-30 – T-36)
  // ---------------------------------------------------------------------------
  describe("E — Rimozione delle dipendenze", () => {
    beforeEach(async () => {
      await registry.write.bindGovernance([mockGov.address]);
    });

    it("T-30: rimozione Consumer esistente riesce", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await registry.write.removeConsumer([apiId1, consumer1.account.address]);
      assert.equal(
        await registry.read.isConsumer([apiId1, consumer1.account.address]),
        false,
      );
      assert.equal(await registry.read.getConsumerCount([apiId1]), 0n);
    });

    it("T-31: rimozione Consumer inesistente fa revert con DependencyNotFound", async () => {
      await viem.assertions.revertWithCustomError(
        registry.write.removeConsumer([apiId1, consumer1.account.address]),
        registry,
        "DependencyNotFound",
      );
    });

    it("T-32: rimozione per API inesistente fa revert con ApiNotFound", async () => {
      await viem.assertions.revertWithCustomErrorWithArgs(
        registry.write.removeConsumer([
          unknownApiId,
          consumer1.account.address,
        ]),
        registry,
        "ApiNotFound",
        [unknownApiId],
      );
    });

    it("T-33: seconda rimozione dello stesso Consumer fa revert con DependencyNotFound", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await registry.write.removeConsumer([apiId1, consumer1.account.address]);
      await viem.assertions.revertWithCustomError(
        registry.write.removeConsumer([apiId1, consumer1.account.address]),
        registry,
        "DependencyNotFound",
      );
    });

    it("T-34: nuova registrazione dopo la rimozione riesce", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await registry.write.removeConsumer([apiId1, consumer1.account.address]);
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      assert.equal(
        await registry.read.isConsumer([apiId1, consumer1.account.address]),
        true,
      );
      assert.equal(await registry.read.getConsumerCount([apiId1]), 1n);
    });

    it("T-35: rimozione dell'ultimo Consumer lascia l'insieme vuoto", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await registry.write.removeConsumer([apiId1, consumer1.account.address]);
      assert.deepEqual(await registry.read.getConsumers([apiId1]), []);
      assert.equal(await registry.read.getConsumerCount([apiId1]), 0n);
    });

    it("T-36: verifica evento ConsumerRemoved e argomenti", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await viem.assertions.emitWithArgs(
        registry.write.removeConsumer([apiId1, consumer1.account.address]),
        registry,
        "ConsumerRemoved",
        [apiId1, getAddress(consumer1.account.address)],
      );
    });
  });

  // ---------------------------------------------------------------------------
  // F — Membership, enumerazione e cardinalità (T-37 – T-47)
  // ---------------------------------------------------------------------------
  describe("F — Membership, enumerazione e cardinalità", () => {
    beforeEach(async () => {
      await registry.write.bindGovernance([mockGov.address]);
    });

    it("T-37: membership di un Consumer registrato restituisce true", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      assert.equal(
        await registry.read.isConsumer([apiId1, consumer1.account.address]),
        true,
      );
    });

    it("T-38: membership di un Consumer non registrato restituisce false", async () => {
      assert.equal(
        await registry.read.isConsumer([apiId1, consumer1.account.address]),
        false,
      );
    });

    it("T-39: membership di un Consumer rimosso restituisce false", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await registry.write.removeConsumer([apiId1, consumer1.account.address]);
      assert.equal(
        await registry.read.isConsumer([apiId1, consumer1.account.address]),
        false,
      );
    });

    it("T-40: membership per API inesistente restituisce false", async () => {
      assert.equal(
        await registry.read.isConsumer([
          unknownApiId,
          consumer1.account.address,
        ]),
        false,
      );
    });

    it("T-41: enumerazione per API senza Consumer restituisce array vuoto", async () => {
      assert.deepEqual(await registry.read.getConsumers([apiId1]), []);
    });

    it("T-42: enumerazione con più Consumer restituisce l'insieme corretto (indipendente dall'ordine)", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await registry.write.registerConsumer([apiId1, consumer2.account.address]);
      await registry.write.registerConsumer([apiId1, consumer3.account.address]);
      await registry.write.removeConsumer([apiId1, consumer1.account.address]);

      assert.deepEqual(
        sortedAddresses(await registry.read.getConsumers([apiId1])),
        sortedAddresses([consumer2.account.address, consumer3.account.address]),
      );
    });

    it("T-43: cardinalità iniziale è 0", async () => {
      assert.equal(await registry.read.getConsumerCount([apiId1]), 0n);
    });

    it("T-44: cardinalità viene incrementata dopo ogni registrazione", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      assert.equal(await registry.read.getConsumerCount([apiId1]), 1n);
      await registry.write.registerConsumer([apiId1, consumer2.account.address]);
      assert.equal(await registry.read.getConsumerCount([apiId1]), 2n);
    });

    it("T-45: cardinalità viene decrementata dopo ogni rimozione", async () => {
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await registry.write.registerConsumer([apiId1, consumer2.account.address]);
      await registry.write.removeConsumer([apiId1, consumer1.account.address]);
      assert.equal(await registry.read.getConsumerCount([apiId1]), 1n);
    });

    it("T-46: enumerazione per API inesistente fa revert con ApiNotFound", async () => {
      await viem.assertions.revertWithCustomErrorWithArgs(
        registry.read.getConsumers([unknownApiId]),
        registry,
        "ApiNotFound",
        [unknownApiId],
      );
    });

    it("T-47: cardinalità per API inesistente fa revert con ApiNotFound", async () => {
      await viem.assertions.revertWithCustomErrorWithArgs(
        registry.read.getConsumerCount([unknownApiId]),
        registry,
        "ApiNotFound",
        [unknownApiId],
      );
    });
  });

  // ---------------------------------------------------------------------------
  // G — Isolamento e consistenza dello stato (T-48 – T-53)
  // ---------------------------------------------------------------------------
  describe("G — Isolamento e consistenza dello stato", () => {
    it("T-48: stesso Consumer registrato per due API diverse riesce", async () => {
      await registry.write.bindGovernance([mockGov.address]);
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await registry.write.registerConsumer([apiId2, consumer1.account.address]);
      assert.equal(
        await registry.read.isConsumer([apiId1, consumer1.account.address]),
        true,
      );
      assert.equal(
        await registry.read.isConsumer([apiId2, consumer1.account.address]),
        true,
      );
    });

    it("T-49: rimozione da una API lascia l'altra API invariata", async () => {
      await registry.write.bindGovernance([mockGov.address]);
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);
      await registry.write.registerConsumer([apiId2, consumer1.account.address]);
      await registry.write.removeConsumer([apiId1, consumer1.account.address]);

      assert.equal(
        await registry.read.isConsumer([apiId1, consumer1.account.address]),
        false,
      );
      assert.equal(await registry.read.getConsumerCount([apiId1]), 0n);
      assert.equal(
        await registry.read.isConsumer([apiId2, consumer1.account.address]),
        true,
      );
      assert.equal(await registry.read.getConsumerCount([apiId2]), 1n);
    });

    it("T-50: registrazione fallita lascia lo stato invariato", async () => {
      await registry.write.bindGovernance([mockGov.address]);
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);

      await viem.assertions.revertWithCustomError(
        registry.write.registerConsumer([apiId1, consumer1.account.address]),
        registry,
        "DuplicateConsumer",
      );
      await viem.assertions.revertWithCustomError(
        registry.write.registerConsumer([apiId1, provider1.account.address]),
        registry,
        "ProviderAsConsumer",
      );

      assert.equal(await registry.read.getConsumerCount([apiId1]), 1n);
      assert.deepEqual(
        sortedAddresses(await registry.read.getConsumers([apiId1])),
        sortedAddresses([consumer1.account.address]),
      );
    });

    it("T-51: rimozione fallita lascia lo stato invariato", async () => {
      await registry.write.bindGovernance([mockGov.address]);
      await registry.write.registerConsumer([apiId1, consumer1.account.address]);

      await viem.assertions.revertWithCustomError(
        registry.write.removeConsumer([apiId1, consumer2.account.address]),
        registry,
        "DependencyNotFound",
      );

      assert.equal(await registry.read.getConsumerCount([apiId1]), 1n);
      assert.equal(
        await registry.read.isConsumer([apiId1, consumer1.account.address]),
        true,
      );
    });

    it("T-52: binding fallito lascia l'indirizzo Governance invariato (zeroAddress)", async () => {
      const noGetter = await viem.deployContract("MockNoGetter");
      await viem.assertions.revertWithCustomError(
        registry.write.bindGovernance([noGetter.address]),
        registry,
        "InvalidBinding",
      );
      assert.equal(await registry.read.getGovernanceAddress(), zeroAddress);
    });

    it("T-53: binding ripetuto fallito conserva il collegamento originale", async () => {
      await registry.write.bindGovernance([mockGov.address]);
      const otherValidGov = await deployMockGovernance(registry.address);

      await viem.assertions.revertWithCustomError(
        registry.write.bindGovernance([otherValidGov.address]),
        registry,
        "AlreadyBound",
      );

      assert.equal(
        getAddress(await registry.read.getGovernanceAddress()),
        getAddress(mockGov.address),
      );
    });
  });
});