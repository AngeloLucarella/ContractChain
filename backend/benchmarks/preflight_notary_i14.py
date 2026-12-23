import os
from pathlib import Path

from eth_account import Account
from web3 import Web3

from app.infrastructure.blockchain.manifest import load_deployment_manifest
from app.services.notary.engine import (
    NotaryEngine,
    NotaryVerificationError,
)

# Mnemonic pubblico predefinito di Hardhat.
# Esclusivamente per blockchain di test locali.
MNEMONIC = "test test test test test test test test test test test junk"

RPC = "http://hardhat:8545"
MANIFEST = Path(
    "/app/blockchain/deployments/localhost/governance.manifest.json"
)

w3 = Web3(Web3.HTTPProvider(RPC, request_kwargs={"timeout": 10}))
assert w3.is_connected(), "FAIL - RPC non raggiungibile"

manifest = load_deployment_manifest(MANIFEST)
assert w3.eth.chain_id == manifest.chain_id == 31337

contract = w3.eth.contract(
    address=manifest.governance.address,
    abi=list(manifest.governance.abi),
)

active_notary = Web3.to_checksum_address(
    contract.functions.activeNotary().call()
)

Account.enable_unaudited_hdwallet_features()

wallets = [
    Account.from_mnemonic(
        MNEMONIC,
        account_path=f"m/44'/60'/0'/0/{i}",
    )
    for i in range(20)
]

matching = next(
    (wallet for wallet in wallets if wallet.address == active_notary),
    None,
)

assert matching is not None, (
    "FAIL - Il notaio attivo non appartiene agli account "
    "predefiniti di Hardhat"
)

reader = lambda: contract.functions.activeNotary().call()

# Test positivo: la chiave corrisponde al notaio on-chain.
os.environ["NOTARY_PRIVATE_KEY"] = Web3.to_hex(matching.key)

engine = NotaryEngine(read_active_notary=reader)
engine.validate_startup()

assert engine.signer_address == active_notary
print("PASS - Notaio attivo e chiave coerenti")

# Test negativo: una chiave diversa deve essere rifiutata.
wrong_wallet = next(
    wallet for wallet in wallets
    if wallet.address != active_notary
)

os.environ["NOTARY_PRIVATE_KEY"] = Web3.to_hex(wrong_wallet.key)

try:
    wrong_engine = NotaryEngine(read_active_notary=reader)
    wrong_engine.validate_startup()
except NotaryVerificationError:
    print("PASS - Chiave non autorizzata rifiutata")
else:
    raise AssertionError(
        "FAIL - Chiave non autorizzata accettata"
    )
finally:
    os.environ.pop("NOTARY_PRIVATE_KEY", None)

print("PASS - Blocco B.3 completato")
