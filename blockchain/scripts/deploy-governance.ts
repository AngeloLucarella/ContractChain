import fs from "node:fs";
import path from "node:path";
import { network } from "hardhat";
import { getAddress, zeroAddress, type Address } from "viem";

interface DeployManifest {
  task: string;
  subtask: string;
  networkName: string;
  chainId: number;
  deployedAt: string;
  blockNumber: string;
  eip712Domain: {
    name: string;
    version: string;
    chainId: number;
    verifyingContract: Address;
  };
  config: {
    admin: Address;
    initialNotary: Address;
    standbyNotaries: Address[];
    objectionWindowDurationSeconds: string;
    maxStandbyNotaries: string;
    maxApiNameLength: string;
  };
  contracts: {
    consumerDependencyRegistry: {
      address: Address;
      deployTxHash: string;
    };
    apiGovernance: {
      address: Address;
      deployTxHash: string;
      bindTxHash: string;
    };
  };
  abiFiles: {
    apiGovernance: string;
    consumerDependencyRegistry: string;
  };
}

function parseAddressList(raw: string | undefined): Address[] {
  if (!raw || raw.trim() === "") return [];
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean)
    .map((addr) => getAddress(addr));
}

async function main() {
  const { viem, networkName } = await network.connect();
  const publicClient = await viem.getPublicClient();
  const walletClients = await viem.getWalletClients();
  const deployer = walletClients[0];

  if (!deployer) {
    throw new Error("Nessun wallet client disponibile per il deploy.");
  }

  const admin = process.env.GOVERNANCE_ADMIN
    ? getAddress(process.env.GOVERNANCE_ADMIN)
    : deployer.account.address;

  const initialNotary = process.env.INITIAL_NOTARY
    ? getAddress(process.env.INITIAL_NOTARY)
    : (walletClients[1]?.account.address ?? deployer.account.address);

  const standbyNotaries = parseAddressList(process.env.STANDBY_NOTARIES);
  const windowDuration = BigInt(process.env.OBJECTION_WINDOW_SECONDS ?? "3600");

  if (admin === zeroAddress || initialNotary === zeroAddress) {
    throw new Error("ADMIN e INITIAL_NOTARY non possono essere zeroAddress.");
  }

  const registry = await viem.deployContract("ConsumerDependencyRegistry", [admin]);
  const governance = await viem.deployContract("APIGovernance", [
    admin,
    registry.address,
    windowDuration,
    initialNotary,
    standbyNotaries,
  ]);

  const adminWallet =
    walletClients.find(
      (w) => w.account.address.toLowerCase() === admin.toLowerCase()
    ) ?? deployer;

  const bindTxHash = await registry.write.bindGovernance([governance.address], {
    account: adminWallet.account,
  });
  await publicClient.waitForTransactionReceipt({ hash: bindTxHash });

  const chainId = await publicClient.getChainId();
  const block = await publicClient.getBlock();

  const maxStandbyNotaries = (await governance.read.MAX_STANDBY_NOTARIES()).toString();
  const maxApiNameLength = (await governance.read.MAX_API_NAME_LENGTH()).toString();

  const rootDir = process.cwd();
  const outDir = path.join(rootDir, "deployments", networkName);
  const abiDir = path.join(outDir, "abi");
  fs.mkdirSync(abiDir, { recursive: true });

  const govArtifactPath = path.join(
    rootDir,
    "artifacts",
    "contracts",
    "APIGovernance.sol",
    "APIGovernance.json"
  );
  const regArtifactPath = path.join(
    rootDir,
    "artifacts",
    "contracts",
    "ConsumerDependencyRegistry.sol",
    "ConsumerDependencyRegistry.json"
  );

  if (!fs.existsSync(govArtifactPath) || !fs.existsSync(regArtifactPath)) {
    throw new Error("Artifact mancanti: esegui prima `npx hardhat compile`.");
  }

  const govArtifact = JSON.parse(fs.readFileSync(govArtifactPath, "utf8")) as {
    abi: unknown;
  };
  const regArtifact = JSON.parse(fs.readFileSync(regArtifactPath, "utf8")) as {
    abi: unknown;
  };

  const govAbiRel = path.relative(rootDir, path.join(abiDir, "APIGovernance.json")).replaceAll("\\", "/");
  const regAbiRel = path
    .relative(rootDir, path.join(abiDir, "ConsumerDependencyRegistry.json"))
    .replaceAll("\\", "/");

  fs.writeFileSync(
    path.join(abiDir, "APIGovernance.json"),
    JSON.stringify(govArtifact.abi, null, 2) + "\n",
    "utf8"
  );
  fs.writeFileSync(
    path.join(abiDir, "ConsumerDependencyRegistry.json"),
    JSON.stringify(regArtifact.abi, null, 2) + "\n",
    "utf8"
  );

  const manifest: DeployManifest = {
    task: "I-04",
    subtask: "I-04.19",
    networkName,
    chainId,
    deployedAt: new Date().toISOString(),
    blockNumber: block.number.toString(),
    eip712Domain: {
      name: "ContractChain",
      version: "1",
      chainId,
      verifyingContract: governance.address,
    },
    config: {
      admin,
      initialNotary,
      standbyNotaries,
      objectionWindowDurationSeconds: windowDuration.toString(),
      maxStandbyNotaries,
      maxApiNameLength,
    },
    contracts: {
      consumerDependencyRegistry: {
        address: registry.address,
        deployTxHash: "n/a-viem-deployContract",
      },
      apiGovernance: {
        address: governance.address,
        deployTxHash: "n/a-viem-deployContract",
        bindTxHash,
      },
    },
    abiFiles: {
      apiGovernance: govAbiRel,
      consumerDependencyRegistry: regAbiRel,
    },
  };

  const manifestPath = path.join(outDir, "governance.manifest.json");
  fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2) + "\n", "utf8");

  console.log("Manifest scritto in:", manifestPath);
  console.log("APIGovernance:", governance.address);
  console.log("ConsumerDependencyRegistry:", registry.address);
}

main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});