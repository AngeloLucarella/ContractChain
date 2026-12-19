from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict
from web3 import Web3

from backend.app.infrastructure.blockchain.errors import ManifestError


class EIP712DomainInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    version: str
    chain_id: int
    verifying_contract: str


class ContractArtifact(BaseModel):
    model_config = ConfigDict(frozen=True)

    address: str
    abi: tuple[dict[str, Any], ...]


class DeploymentManifest(BaseModel):
    model_config = ConfigDict(frozen=True)

    network_name: str
    chain_id: int
    block_number: int
    eip712_domain: EIP712DomainInfo
    governance: ContractArtifact
    registry: ContractArtifact
    max_standby_notaries: int
    max_api_name_length: int


def _load_abi_file(abi_path: Path) -> tuple[dict[str, Any], ...]:
    if not abi_path.is_file():
        raise ManifestError(f"File ABI non trovato: {abi_path}")
    try:
        raw = json.loads(abi_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError(f"Errore lettura ABI {abi_path}: {exc}") from exc
    if not isinstance(raw, list) or not all(isinstance(item, dict) for item in raw):
        raise ManifestError(f"Formato ABI non valido in {abi_path}")
    return tuple(raw)


def load_deployment_manifest(
    manifest_path: Path,
    *,
    blockchain_root: Path | None = None,
) -> DeploymentManifest:
    if not manifest_path.is_file():
        raise ManifestError(f"Manifest non trovato: {manifest_path}")

    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError(f"Errore lettura manifest {manifest_path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ManifestError("Il manifest deve essere un oggetto JSON.")

    try:
        chain_id = int(data["chainId"])
        block_number = int(data["blockNumber"])
        network_name = str(data["networkName"])

        domain_raw = data["eip712Domain"]
        domain = EIP712DomainInfo(
            name=str(domain_raw["name"]),
            version=str(domain_raw["version"]),
            chain_id=int(domain_raw["chainId"]),
            verifying_contract=Web3.to_checksum_address(str(domain_raw["verifyingContract"])),
        )

        contracts_raw = data["contracts"]
        gov_addr = Web3.to_checksum_address(str(contracts_raw["apiGovernance"]["address"]))
        reg_addr = Web3.to_checksum_address(
            str(contracts_raw["consumerDependencyRegistry"]["address"])
        )

        abi_files_raw = data["abiFiles"]
        base_dir = blockchain_root or manifest_path.parent.parent.parent
        gov_abi_path = (base_dir / str(abi_files_raw["apiGovernance"])).resolve()
        reg_abi_path = (base_dir / str(abi_files_raw["consumerDependencyRegistry"])).resolve()

        config_raw = data.get("config", {})
        max_standby = int(config_raw.get("maxStandbyNotaries", 2))
        max_api_name = int(config_raw.get("maxApiNameLength", 64))
    except (KeyError, TypeError, ValueError) as exc:
        raise ManifestError(f"Campi manifest non validi o mancanti: {exc}") from exc

    if domain.chain_id != chain_id:
        raise ManifestError(
            f"chainId incoerente tra manifest ({chain_id}) e dominio EIP-712 ({domain.chain_id})."
        )
    if domain.verifying_contract != gov_addr:
        raise ManifestError(
            "verifyingContract del dominio EIP-712 diverso dall'indirizzo di APIGovernance."
        )

    gov_abi = _load_abi_file(gov_abi_path)
    reg_abi = _load_abi_file(reg_abi_path)

    return DeploymentManifest(
        network_name=network_name,
        chain_id=chain_id,
        block_number=block_number,
        eip712_domain=domain,
        governance=ContractArtifact(address=gov_addr, abi=gov_abi),
        registry=ContractArtifact(address=reg_addr, abi=reg_abi),
        max_standby_notaries=max_standby,
        max_api_name_length=max_api_name,
    )
