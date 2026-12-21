from __future__ import annotations

from eth_abi import encode
from web3 import Web3


def normalize_provider_address(provider_address: str) -> str:
    return Web3.to_checksum_address(provider_address.strip())


def derive_api_id(provider_address: str, api_slug: str) -> bytes:
    """Deriva apiId = keccak256(abi.encode(address, string)) come da D-02 / D-48."""
    checksum_provider = normalize_provider_address(provider_address)
    encoded = encode(["address", "string"], [checksum_provider, api_slug.strip()])
    return bytes(Web3.keccak(encoded))


def derive_api_id_hex(provider_address: str, api_slug: str) -> str:
    return "0x" + derive_api_id(provider_address, api_slug).hex()
