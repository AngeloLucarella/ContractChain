import json
import os
from pathlib import Path
from uuid import uuid4

from web3 import Web3
from app.infrastructure.persistence import (
    Database, DeploymentRepository, IdentityRepository,
)

RPC = "http://hardhat:8545"
DATA = Path("/app/backend/data")
MANIFEST = Path(
    "/app/blockchain/deployments/localhost/governance.manifest.json"
)

w3 = Web3(Web3.HTTPProvider(RPC, request_kwargs={"timeout": 10}))
assert w3.is_connected(), "RPC isolato non raggiungibile"

manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
chain_id = w3.eth.chain_id
assert chain_id == manifest["chainId"] == 31337

addresses = {
    "governance": Web3.to_checksum_address(
        manifest["contracts"]["apiGovernance"]["address"]
    ),
    "registry": Web3.to_checksum_address(
        manifest["contracts"]["consumerDependencyRegistry"]["address"]
    ),
}

# Ricostruzione delle transazioni di deployment reali.
deployments = {}

for number in range(1, w3.eth.block_number + 1):
    block = w3.eth.get_block(number, full_transactions=True)

    for tx in block.transactions:
        if tx["to"] is not None:
            continue

        receipt = w3.eth.get_transaction_receipt(tx["hash"])
        contract = receipt["contractAddress"]

        if contract is None or receipt["status"] != 1:
            continue

        for name, address in addresses.items():
            if contract.lower() == address.lower():
                assert name not in deployments
                deployments[name] = {
                    "number": receipt["blockNumber"],
                    "tx": Web3.to_hex(tx["hash"]),
                    "block_hash": Web3.to_hex(block["hash"]),
                }

assert set(deployments) == set(addresses), (
    "Transazioni di deployment non trovate"
)

for address in addresses.values():
    assert len(w3.eth.get_code(address)) > 0

accounts = list(w3.eth.accounts)
admin = Web3.to_checksum_address(manifest["config"]["admin"])
notary = Web3.to_checksum_address(manifest["config"]["initialNotary"])

assert admin in accounts and notary in accounts
assert admin != notary

available = [
    address for address in accounts
    if address.lower() not in {admin.lower(), notary.lower()}
]
assert len(available) >= 2

provider, consumer = available[:2]

DATA.mkdir(parents=True, exist_ok=True)
db = Database(DATA / "contractchain.db")
db.initialize()

credentials_path = DATA / "demo_credentials.json"

with db.connection() as conn:
    current = DeploymentRepository(conn).get_current()

if current is not None:
    assert current["status"] == "ACTIVE"
    assert current["chain_id"] == str(chain_id)
    assert current["governance_address"] == addresses["governance"].lower()
    assert current["registry_address"] == addresses["registry"].lower()
    assert credentials_path.exists(), (
        "Credenziali assenti: bootstrap parziale da verificare"
    )
    print("PASS - Bootstrap precedente coerente")
else:
    assert not credentials_path.exists(), (
        "Credenziali già presenti senza deployment attivo"
    )

    with db.transaction() as conn:
        deployment = DeploymentRepository(conn)
        deployment.create(
            deployment_id=str(uuid4()),
            chain_id=chain_id,
            governance_address=addresses["governance"],
            registry_address=addresses["registry"],
            governance_deployment_block=deployments["governance"]["number"],
            registry_deployment_block=deployments["registry"]["number"],
            governance_deployment_tx_hash=deployments["governance"]["tx"],
            registry_deployment_tx_hash=deployments["registry"]["tx"],
            governance_deployment_block_hash=deployments["governance"]["block_hash"],
            registry_deployment_block_hash=deployments["registry"]["block_hash"],
        )

        identity = IdentityRepository(conn)
        credentials = {}

        for role, wallet in (
            ("admin", admin),
            ("provider", provider),
            ("consumer", consumer),
        ):
            identity.create_organization(wallet, f"I14 Test {role}")
            issued = identity.issue_credential(wallet)
            credentials[role] = {
                "wallet": wallet,
                "api_key": issued.api_key,
            }

    # Credenziali nel volume, mai nei log o nel repository.
    fd = os.open(
        credentials_path,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump(credentials, file, indent=2)

# Il backend utilizza l'utente Docker 10001.
for path in DATA.rglob("*"):
    os.chown(path, 10001, 10001)
os.chown(DATA, 10001, 10001)

with db.connection() as conn:
    context = DeploymentRepository(conn).require_active()

assert context["governance_deployment_tx_hash"] == (
    deployments["governance"]["tx"].lower()
)
assert context["registry_deployment_tx_hash"] == (
    deployments["registry"]["tx"].lower()
)

print("PASS - RPC e manifest coerenti")
print("PASS - Deployment Context ACTIVE")
print("PASS - Hash transazioni e blocchi reali")
print("PASS - Migrazioni SQLite")
print("PASS - Organizzazioni e API Key demo")
print("PASS - Volume accessibile al backend")
print("PASS - Bootstrap SQLite completato")
