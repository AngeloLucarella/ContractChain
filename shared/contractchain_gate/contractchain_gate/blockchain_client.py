from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from web3 import Web3

from .errors import GateAuthorizationError, GateManifestError, GateRpcError


@dataclass(frozen=True)
class GateManifest:
    network_name: str
    chain_id: int
    governance_address: str
    governance_abi: tuple[dict[str, Any], ...]


class GovernanceReader(Protocol):
    def get_chain_id(self) -> int: ...
    def get_code(self, address: str) -> bytes: ...
    def is_release_authorized(self, api_id: bytes, version: int, openapi_hash_hex: str) -> bool: ...


def load_gate_manifest(manifest_path: Path) -> GateManifest:
    if not manifest_path.is_file():
        raise GateManifestError(f"Manifest non trovato: {manifest_path}")
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GateManifestError(f"Errore lettura manifest: {exc}") from exc

    if not isinstance(raw, dict):
        raise GateManifestError("Il manifest deve essere un oggetto JSON.")

    try:
        chain_id = int(raw["chainId"])
        network_name = str(raw["networkName"])
        gov_raw = raw.get("contracts", {}).get("apiGovernance")
        if gov_raw is None:
            gov_raw = raw["governance"]
        gov_address = Web3.to_checksum_address(str(gov_raw["address"]))
        abi_rel = gov_raw.get("abiPath") or gov_raw.get("abi")
        if isinstance(abi_rel, list):
            abi = tuple(abi_rel)
        elif isinstance(abi_rel, str):
            abi_path = (manifest_path.parent / abi_rel).resolve()
            if not abi_path.is_file():
                raise GateManifestError(f"File ABI non trovato: {abi_path}")
            abi_data = json.loads(abi_path.read_text(encoding="utf-8"))
            if not isinstance(abi_data, list):
                raise GateManifestError("Formato ABI non valido.")
            abi = tuple(abi_data)
        else:
            # Fallback convenzionale del deploy I-04.19
            default_abi = manifest_path.parent / "abi" / "APIGovernance.json"
            if not default_abi.is_file():
                raise GateManifestError("ABI APIGovernance non specificata nel manifest.")
            abi_data = json.loads(default_abi.read_text(encoding="utf-8"))
            abi = tuple(abi_data)
    except GateManifestError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise GateManifestError(f"Manifest incompleto o non valido: {exc}") from exc

    return GateManifest(
        network_name=network_name,
        chain_id=chain_id,
        governance_address=gov_address,
        governance_abi=abi,
    )


class Web3GovernanceReader:
    def __init__(self, rpc_url: str, manifest: GateManifest, timeout_seconds: float) -> None:
        self._manifest = manifest
        self._w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": timeout_seconds}))
        self._contract = self._w3.eth.contract(
            address=Web3.to_checksum_address(manifest.governance_address),
            abi=list(manifest.governance_abi),
        )

    def get_chain_id(self) -> int:
        try:
            return int(self._w3.eth.chain_id)
        except Exception as exc:
            raise GateRpcError(f"Errore lettura chainId RPC: {exc}") from exc

    def get_code(self, address: str) -> bytes:
        try:
            return bytes(self._w3.eth.get_code(Web3.to_checksum_address(address)))
        except Exception as exc:
            raise GateRpcError(f"Errore lettura bytecode RPC: {exc}") from exc

    def is_release_authorized(self, api_id: bytes, version: int, openapi_hash_hex: str) -> bool:
        digest_bytes = bytes.fromhex(openapi_hash_hex.removeprefix("0x"))
        try:
            return bool(
                self._contract.functions.isReleaseAuthorized(api_id, version, digest_bytes).call()
            )
        except Exception as exc:
            raise GateRpcError(f"Errore chiamata isReleaseAuthorized RPC: {exc}") from exc


def verify_release_authorization(
    *,
    manifest: GateManifest,
    reader: GovernanceReader,
    api_id: bytes,
    version: int,
    runtime_hash_hex: str,
    expected_chain_id: int | None,
    require_bytecode: bool,
    total_budget_seconds: float,
    started_monotonic: float | None = None,
) -> None:
    start = time.monotonic() if started_monotonic is None else started_monotonic

    def _check_budget(step: str) -> None:
        if (time.monotonic() - start) > total_budget_seconds:
            raise GateRpcError(f"Budget complessivo del Deployment Gate superato durante '{step}'.")

    chain_id = reader.get_chain_id()
    _check_budget("chain_id")
    if chain_id != manifest.chain_id:
        raise GateAuthorizationError(
            f"Mismatch chainId: RPC={chain_id} != manifest={manifest.chain_id}"
        )
    if expected_chain_id is not None and chain_id != expected_chain_id:
        raise GateAuthorizationError(
            f"Mismatch chainId atteso: RPC={chain_id} != expected={expected_chain_id}"
        )

    if require_bytecode:
        code = reader.get_code(manifest.governance_address)
        _check_budget("bytecode")
        if not code or code == b"\x00":
            raise GateAuthorizationError(
                f"Nessun bytecode deployato su APIGovernance ({manifest.governance_address})."
            )

    authorized = reader.is_release_authorized(api_id, version, runtime_hash_hex)
    _check_budget("isReleaseAuthorized")
    if not authorized:
        raise GateAuthorizationError(
            f"Release non autorizzata on-chain: apiId=0x{api_id.hex()} version={version} hash={runtime_hash_hex}"
        )
