import secrets
from ...schemas.attestation import MAX_UINT256

NONCE_SIZE_BYTES = 32
DEFAULT_ATTESTATION_TTL_SECONDS = 3600


class NonceGenerationError(RuntimeError):
    """A valid cryptographic nonce could not be generated."""


class AttestationExpirationError(RuntimeError):
    """A valid attestation expiration could not be calculated."""


def generate_nonce() -> bytes:

    try:
        nonce = secrets.token_bytes(NONCE_SIZE_BYTES)

    except Exception as exc:
        raise NonceGenerationError(
            "Cryptographic nonce generation failed"
        ) from exc

    if type(nonce) is not bytes:
        raise NonceGenerationError(
            "Nonce generator returned an invalid type"
        )

    if len(nonce) != NONCE_SIZE_BYTES:
        raise NonceGenerationError(
            "Nonce generator returned an invalid length"
        )

    return nonce


def calculate_expiration(
    blockchain_timestamp: int,
    ttl_seconds: int = DEFAULT_ATTESTATION_TTL_SECONDS,
) -> int:

    if (
        type(blockchain_timestamp) is not int
        or not 0 <= blockchain_timestamp <= MAX_UINT256
    ):
        raise AttestationExpirationError(
            "Invalid blockchain timestamp"
        )

    if (
        type(ttl_seconds) is not int
        or not 1 <= ttl_seconds <= MAX_UINT256
    ):
        raise AttestationExpirationError(
            "Invalid attestation TTL"
        )

    expires_at = blockchain_timestamp + ttl_seconds

    if expires_at > MAX_UINT256:
        raise AttestationExpirationError(
            "Attestation expiration exceeds uint256"
        )

    return expires_at
