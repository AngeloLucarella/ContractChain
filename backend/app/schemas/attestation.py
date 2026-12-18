import re
from typing import Annotated, Self
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


MAX_UINT256 = 2**256 - 1


def _validate_bytes32(value: bytes) -> bytes:

    if len(value) != 32:
        raise ValueError(
            "Expected exactly 32 bytes"
        )

    return value


def _validate_address(value: str) -> str:

    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
        raise ValueError(
            "Expected a 20-byte Ethereum address"
        )

    if int(value[2:], 16) == 0:
        raise ValueError(
            "Ethereum address cannot be zero"
        )

    return value


Bytes32 = Annotated[
    bytes,
    AfterValidator(_validate_bytes32),
]

EthereumAddress = Annotated[
    str,
    AfterValidator(_validate_address),
]

PositiveUInt256 = Annotated[
    int,
    Field(ge=1, le=MAX_UINT256),
]


class Attestation(BaseModel):

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        revalidate_instances="always",
    )

    apiId: Bytes32
    provider: EthereumAddress
    baselineVersion: PositiveUInt256
    baselineHash: Bytes32
    candidateVersion: PositiveUInt256
    openApiHash: Bytes32
    reportHash: Bytes32
    hasBreaking: bool
    strategyId: Bytes32
    policyVersion: PositiveUInt256
    nonce: Bytes32
    expiresAt: PositiveUInt256

    @model_validator(mode="after")
    def check_version_sequence(self) -> Self:

        if self.candidateVersion != self.baselineVersion + 1:
            raise ValueError(
                "Candidate version must follow baseline version"
            )

        return self
