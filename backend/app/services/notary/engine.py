import json
import os
import re

from collections.abc import Callable
from dataclasses import dataclass

from eth_account import Account
from eth_account.messages import encode_typed_data
from eth_utils import keccak, to_checksum_address

from ...schemas.attestation import (
    Attestation,
    MAX_UINT256,
)

from ...schemas.compatibility import CompatibilityReport

from ..compatibility.policy import (
    compute_strategy_id,
    select_compatibility_policy,
)

from ..compatibility.report import (
    ReportArtifact,
    serialize_report,
)

from .eip712 import (
    EIP712Domain,
    build_typed_data,
)

from .issuance import (
    DEFAULT_ATTESTATION_TTL_SECONDS,
    generate_nonce,
    calculate_expiration,
)


NOTARY_PRIVATE_KEY_ENV = "NOTARY_PRIVATE_KEY"
ATTESTATION_TTL_ENV = "ATTESTATION_TTL_SECONDS"

ZERO_ADDRESS = "0x" + "00" * 20

SECP256K1_N = (0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141)

class NotarizationError(RuntimeError):
    """Base error for notarization failures."""


class NotaryConfigurationError(NotarizationError):
    """Invalid or missing notary configuration."""


class NotaryVerificationError(NotarizationError):
    """Local signer cannot be verified against blockchain state."""


class NotaryInputError(NotarizationError):
    """Invalid attestation input or compatibility report."""


class NotarySignatureError(NotarizationError):
    """Attestation signing or signature verification failed."""


@dataclass(frozen=True, slots=True)
class SignedAttestation:

    attestation: Attestation
    domain: EIP712Domain
    signature: bytes
    digest: bytes
    signer: str

    @property
    def signature_hex(self) -> str:
        return "0x" + self.signature.hex()

    @property
    def digest_hex(self) -> str:
        return "0x" + self.digest.hex()


def _normalize_address(value: str) -> str:

    if not isinstance(value, str) or not re.fullmatch(
        r"0x[0-9a-fA-F]{40}", value
    ):
        raise ValueError("Invalid Ethereum address")

    return to_checksum_address(value)


def _validate_signature(signature: bytes) -> None:

    if type(signature) is not bytes or len(signature) != 65:
        raise NotarySignatureError(
            "Expected a 65-byte Ethereum signature"
        )

    r = int.from_bytes(signature[:32], "big")
    s = int.from_bytes(signature[32:64], "big")
    v = signature[64]

    if not 1 <= r < SECP256K1_N:
        raise NotarySignatureError("Invalid signature r")

    if not 1 <= s <= SECP256K1_N // 2:
        raise NotarySignatureError("Invalid signature s")

    if v not in (27, 28):
        raise NotarySignatureError("Invalid signature v")


def calculate_attestation_digest(
    *,
    domain: EIP712Domain,
    attestation: Attestation,
) -> bytes:

    try:
        typed_data = build_typed_data(
            domain=domain,
            attestation=attestation,
        )

        message = encode_typed_data(
            full_message=typed_data
        )

        return bytes(keccak(
            b"\x19"
            + message.version
            + message.header
            + message.body
        ))

    except Exception:
        raise NotaryInputError(
            "Unable to calculate EIP-712 digest"
        ) from None


def recover_signer(
    *,
    domain: EIP712Domain,
    attestation: Attestation,
    signature: bytes,
) -> str:

    _validate_signature(signature)

    try:
        typed_data = build_typed_data(
            domain=domain,
            attestation=attestation,
        )

        message = encode_typed_data(
            full_message=typed_data
        )

        signer = Account.recover_message(
            message,
            signature=signature,
        )

        return _normalize_address(signer)

    except Exception:
        raise NotarySignatureError(
            "Unable to recover attestation signer"
        ) from None


class NotaryEngine:

    def __init__(
        self,
        *,
        read_active_notary: Callable[[], str],
    ):

        if not callable(read_active_notary):
            raise TypeError("Expected an active notary reader")

        self._read_active_notary = read_active_notary
        self._account = self._load_account()
        self._ttl_seconds = self._load_ttl()

    @staticmethod
    def _load_account():

        private_key = os.environ.get(
            NOTARY_PRIVATE_KEY_ENV
        )

        if private_key is None or private_key == "":
            raise NotaryConfigurationError(
                "Notary private key is missing"
            )

        if not re.fullmatch(
            r"0x[0-9a-fA-F]{64}",
            private_key,
        ):
            raise NotaryConfigurationError(
                "Invalid notary private key format"
            )

        try:
            return Account.from_key(private_key)

        except Exception:
            raise NotaryConfigurationError(
                "Invalid notary private key"
            ) from None

    @staticmethod
    def _load_ttl() -> int:

        raw = os.environ.get(
            ATTESTATION_TTL_ENV,
            str(DEFAULT_ATTESTATION_TTL_SECONDS),
        )

        if (
            len(raw) > 78
            or not re.fullmatch(r"[1-9][0-9]*", raw)
        ):
            raise NotaryConfigurationError(
                "Invalid attestation TTL configuration"
            )

        ttl = int(raw)

        if ttl > MAX_UINT256:
            raise NotaryConfigurationError(
                "Attestation TTL exceeds uint256"
            )

        return ttl

    @property
    def signer_address(self) -> str:
        return self._account.address

    def verify_active_notary(self) -> str:

        try:
            active_notary = self._read_active_notary()

        except Exception:
            raise NotaryVerificationError(
                "Unable to retrieve active notary"
            ) from None

        try:
            active_notary = _normalize_address(
                active_notary
            )

        except ValueError:
            raise NotaryVerificationError(
                "Invalid active notary address"
            ) from None

        if active_notary == ZERO_ADDRESS:
            raise NotaryVerificationError(
                "No active notary configured on-chain"
            )

        if active_notary != self.signer_address:
            raise NotaryVerificationError(
                "Local signer does not match active notary"
            )

        return active_notary

    def validate_startup(self) -> None:

        self.verify_active_notary()

    @staticmethod
    def _validate_report(
        artifact: ReportArtifact,
    ) -> CompatibilityReport:

        if not isinstance(artifact, ReportArtifact):
            raise NotaryInputError(
                "Expected a finalized compatibility report"
            )

        try:
            report = CompatibilityReport.model_validate(
                json.loads(artifact.canonical_bytes)
            )

            reconstructed = serialize_report(report)

            if (
                reconstructed.canonical_bytes
                != artifact.canonical_bytes
                or reconstructed.report_hash
                != artifact.report_hash
            ):
                raise ValueError(
                    "Inconsistent report artifact"
                )

            return report

        except Exception:
            raise NotaryInputError(
                "Invalid compatibility report artifact"
            ) from None

    def issue_attestation(
        self,
        *,
        artifact: ReportArtifact,
        provider: str,
        domain: EIP712Domain,
        blockchain_timestamp: int,
    ) -> SignedAttestation:

        try:
            report = self._validate_report(artifact)

            domain = EIP712Domain.model_validate(domain)

            strategy_id = compute_strategy_id(
                report.analysis.strategy
            )

            policy_version = int(
                report.analysis.policyVersion
            )

            selected = select_compatibility_policy(
                strategy_id,
                policy_version,
            )

            if selected.strategy.name != report.analysis.strategy:
                raise ValueError(
                    "Inconsistent compatibility policy"
                )

            expires_at = calculate_expiration(
                blockchain_timestamp,
                self._ttl_seconds,
            )

            attestation = Attestation(
                apiId=bytes.fromhex(
                    report.identity.apiId[2:]
                ),
                provider=_normalize_address(provider),
                baselineVersion=int(
                    report.baseline.version
                ),
                baselineHash=bytes.fromhex(
                    report.baseline.openApiHash[2:]
                ),
                candidateVersion=int(
                    report.candidate.version
                ),
                openApiHash=bytes.fromhex(
                    report.candidate.openApiHash[2:]
                ),
                reportHash=artifact.report_hash,
                hasBreaking=report.analysis.hasBreaking,
                strategyId=strategy_id,
                policyVersion=policy_version,
                nonce=generate_nonce(),
                expiresAt=expires_at,
            )

        except NotarizationError:
            raise

        except Exception:
            raise NotaryInputError(
                "Unable to construct attestation"
            ) from None

        return self._sign(
            domain=domain,
            attestation=attestation,
        )

    def _sign(
        self,
        *,
        domain: EIP712Domain,
        attestation: Attestation,
    ) -> SignedAttestation:

        try:
            typed_data = build_typed_data(
                domain=domain,
                attestation=attestation,
            )

            digest = calculate_attestation_digest(
                domain=domain,
                attestation=attestation,
            )

            # Never rely exclusively on startup verification.
            active_notary = self.verify_active_notary()

            signed = Account.sign_typed_data(
                self._account.key,
                full_message=typed_data,
            )

            signature = bytes(signed.signature)

            _validate_signature(signature)

            if bytes(signed.message_hash) != digest:
                raise NotarySignatureError(
                    "Signed digest does not match expected digest"
                )

            signer = recover_signer(
                domain=domain,
                attestation=attestation,
                signature=signature,
            )

            if (
                signer != self.signer_address
                or signer != active_notary
            ):
                raise NotarySignatureError(
                    "Recovered signer does not match active notary"
                )

            return SignedAttestation(
                attestation=attestation,
                domain=domain,
                signature=signature,
                digest=digest,
                signer=signer,
            )

        except NotarizationError:
            raise

        except Exception:
            raise NotarySignatureError(
                "Attestation signing failed"
            ) from None

    def __repr__(self) -> str:

        return (
            f"NotaryEngine("
            f"signer_address={self.signer_address!r})"
        )
