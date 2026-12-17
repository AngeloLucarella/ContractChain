import hashlib
import re


def sha256_digest(data: bytes) -> bytes:
    """Compute the SHA-256 digest of the supplied artifact bytes."""
    if not isinstance(data, bytes):
        raise TypeError("Artifact data must be bytes")

    return hashlib.sha256(data).digest()


def digest_to_hex(digest: bytes) -> str:
    """Convert a 32-byte digest to the canonical REST representation."""
    if not isinstance(digest, bytes):
        raise TypeError("Digest must be bytes")

    if len(digest) != 32:
        raise ValueError("Digest must contain exactly 32 bytes")

    return "0x" + digest.hex()


def digest_from_hex(value: str) -> bytes:
    """Decode the canonical REST representation into a 32-byte digest."""
    if not isinstance(value, str):
        raise TypeError("Hexadecimal digest must be a string")

    if re.fullmatch(r"0x[0-9a-f]{64}", value) is None:
        raise ValueError("Invalid SHA-256 hexadecimal representation")

    return bytes.fromhex(value[2:])
