from typing import Literal
from pydantic import BaseModel, ConfigDict
from ...schemas.attestation import (
    Attestation,
    EthereumAddress,
    PositiveUInt256,
)


DOMAIN_NAME = "ContractChain"
DOMAIN_VERSION = "1"
PRIMARY_TYPE = "Attestation"


DOMAIN_FIELDS: tuple[tuple[str, str], ...] = (
    ("name", "string"),
    ("version", "string"),
    ("chainId", "uint256"),
    ("verifyingContract", "address"),
)


ATTESTATION_FIELDS: tuple[tuple[str, str], ...] = (
    ("apiId", "bytes32"),
    ("provider", "address"),
    ("baselineVersion", "uint256"),
    ("baselineHash", "bytes32"),
    ("candidateVersion", "uint256"),
    ("openApiHash", "bytes32"),
    ("reportHash", "bytes32"),
    ("hasBreaking", "bool"),
    ("strategyId", "bytes32"),
    ("policyVersion", "uint256"),
    ("nonce", "bytes32"),
    ("expiresAt", "uint256"),
)


def _canonical_type(name: str, fields: tuple[tuple[str, str], ...]) -> str:

    members = ",".join(
        f"{field_type} {field_name}"
        for field_name, field_type in fields
    )

    return f"{name}({members})"


DOMAIN_TYPE = _canonical_type(
    "EIP712Domain",
    DOMAIN_FIELDS,
)


ATTESTATION_TYPE = _canonical_type(
    PRIMARY_TYPE,
    ATTESTATION_FIELDS,
)


class EIP712Domain(BaseModel):

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        revalidate_instances="always",
        validate_default=True,
    )

    name: Literal["ContractChain"] = DOMAIN_NAME

    version: Literal["1"] = DOMAIN_VERSION

    chainId: PositiveUInt256

    verifyingContract: EthereumAddress


def _typed_fields(fields: tuple[tuple[str, str], ...]) -> list[dict[str, str]]:

    return [
        {
            "name": field_name,
            "type": field_type,
        }
        for field_name, field_type in fields
    ]


def build_typed_data(*, domain: EIP712Domain, attestation: Attestation) -> dict:

    if not isinstance(domain, EIP712Domain):
        raise TypeError(
            "Expected EIP712Domain"
        )

    if not isinstance(attestation, Attestation):
        raise TypeError(
            "Expected Attestation"
        )

    validated_domain = EIP712Domain.model_validate(
        domain
    )

    validated_attestation = Attestation.model_validate(
        attestation
    )

    message = validated_attestation.model_dump(
        mode="python"
    )

    domain_data = validated_domain.model_dump(
        mode="python"
    )

    expected_fields = tuple(
        name for name, _ in ATTESTATION_FIELDS
    )

    if tuple(message) != expected_fields:
        raise RuntimeError(
            "Attestation model does not match EIP-712 fields"
        )

    return {
        "types": {
            "EIP712Domain": _typed_fields(
                DOMAIN_FIELDS
            ),
            PRIMARY_TYPE: _typed_fields(
                ATTESTATION_FIELDS
            ),
        },
        "primaryType": PRIMARY_TYPE,
        "domain": domain_data,
        "message": message,
    }
