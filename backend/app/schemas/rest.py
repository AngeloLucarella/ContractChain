import re
from typing import Annotated, Generic, TypeVar, Literal
from uuid import UUID
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
)


MAX_UINT256 = 2**256 - 1


def ethereum_address(value: str) -> str:
    if type(value) is not str or not re.fullmatch(
        r"0x[0-9a-fA-F]{40}", value
    ):
        raise ValueError("Invalid Ethereum address")

    if int(value[2:], 16) == 0:
        raise ValueError("Zero address is not allowed")

    return value.lower()


def bytes32_hex(value: str) -> str:
    if type(value) is not str or not re.fullmatch(
        r"0x[0-9a-fA-F]{64}", value
    ):
        raise ValueError("Invalid bytes32 value")

    return value.lower()


def uint256_string(value: str) -> str:
    if type(value) is not str or not re.fullmatch(
        r"0|[1-9][0-9]*", value
    ):
        raise ValueError("Invalid uint256 string")

    if len(value) > 78 or int(value) > MAX_UINT256:
        raise ValueError("uint256 overflow")

    return value


def positive_uint256_string(value: str) -> str:
    value = uint256_string(value)

    if value == "0":
        raise ValueError("Expected positive uint256")

    return value


def api_name(value: str) -> str:
    if type(value) is not str or not re.fullmatch(
        r"[a-z0-9]+(?:-[a-z0-9]+)*", value
    ):
        raise ValueError("Invalid API name")

    if len(value) > 64:
        raise ValueError("API name exceeds 64 characters")

    return value


def canonical_uuid(value: str) -> str:
    if type(value) is not str:
        raise ValueError("Expected UUID string")

    try:
        normalized = str(UUID(value))
    except ValueError as exc:
        raise ValueError("Invalid UUID") from exc

    if normalized != value:
        raise ValueError("Expected canonical UUID")

    return normalized


EthereumAddress = Annotated[
    str, AfterValidator(ethereum_address)
]

Bytes32Hex = Annotated[
    str, AfterValidator(bytes32_hex)
]

Uint256String = Annotated[
    str, AfterValidator(uint256_string)
]

PositiveUint256String = Annotated[
    str, AfterValidator(positive_uint256_string)
]

ApiName = Annotated[
    str, AfterValidator(api_name)
]

UUIDString = Annotated[
    str, AfterValidator(canonical_uuid)
]


class RestModel(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        populate_by_name=True,
    )


class IdentityResponse(RestModel):
    walletAddress: EthereumAddress
    isGovernanceAdmin: bool
    isRegistryAdmin: bool


class PaginationQuery(RestModel):
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=20, ge=1, le=100)


class PaginationMetadata(RestModel):
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    total: int = Field(ge=0)


class SyncMetadata(RestModel):
    lastProcessedBlock: Uint256String | None = None
    latestObservedBlock: Uint256String | None = None
    synchronized: bool = False


T = TypeVar("T")


class PaginatedResponse(RestModel, Generic[T]):
    items: list[T]
    pagination: PaginationMetadata
    sync: SyncMetadata | None = None


class ErrorDetail(RestModel):
    code: str
    message: str
    details: dict | None = None
    requestId: str


class ErrorResponse(RestModel):
    error: ErrorDetail


from typing import Literal


class BaselinePreparationResponse(RestModel):
    preparationId: UUIDString
    apiId: Bytes32Hex
    provider: EthereumAddress
    apiName: ApiName
    baselineVersion: PositiveUint256String
    baselineHash: Bytes32Hex


class AnalysisMetadata(RestModel):
    strategy: str
    policyVersion: PositiveUint256String
    status: Literal["COMPATIBLE", "REQUIRES_REVIEW"]
    hasBreaking: bool


class CompatibilitySummaryResponse(RestModel):
    totalChanges: int = Field(ge=0)
    breakingChanges: int = Field(ge=0)
    nonBreakingChanges: int = Field(ge=0)
    unknownChanges: int = Field(ge=0)


class AttestationPayloadResponse(RestModel):
    apiId: Bytes32Hex
    provider: EthereumAddress
    baselineVersion: PositiveUint256String
    baselineHash: Bytes32Hex
    candidateVersion: PositiveUint256String
    openApiHash: Bytes32Hex
    reportHash: Bytes32Hex
    hasBreaking: bool
    strategyId: Bytes32Hex
    policyVersion: PositiveUint256String
    nonce: Bytes32Hex
    expiresAt: Uint256String


class EIP712DomainResponse(RestModel):
    name: Literal["ContractChain"]
    version: Literal["1"]
    chainId: Uint256String
    verifyingContract: EthereumAddress


class AttestationResponse(RestModel):
    analysisId: UUIDString
    attestationId: UUIDString
    attestation: AttestationPayloadResponse
    domain: EIP712DomainResponse
    signature: str = Field(
        pattern=r"^0x[0-9a-f]{130}$"
    )
    attestationDigest: Bytes32Hex
    notarySigner: EthereumAddress


class AnalysisResponse(AttestationResponse):
    analysis: AnalysisMetadata
    summary: CompatibilitySummaryResponse




class ApiResponse(RestModel):
    apiId: Bytes32Hex
    provider: EthereumAddress
    apiName: ApiName
    latestApprovedVersion: PositiveUint256String
    latestApprovedHash: Bytes32Hex
    pendingProposalId: Uint256String


class ConsumerResponse(RestModel):
    consumer: EthereumAddress


class ReleaseResponse(RestModel):
    apiId: Bytes32Hex
    version: PositiveUint256String
    openApiHash: Bytes32Hex


class ProposalResponse(RestModel):
    proposalId: PositiveUint256String
    apiId: Bytes32Hex
    provider: EthereumAddress
    baselineVersion: PositiveUint256String
    candidateVersion: PositiveUint256String
    baselineHash: Bytes32Hex
    openApiHash: Bytes32Hex
    reportHash: Bytes32Hex
    hasBreaking: bool
    strategyId: Bytes32Hex
    policyVersion: PositiveUint256String
    attestationDigest: Bytes32Hex
    notarySigner: EthereumAddress
    state: Literal["Pending", "Approved", "Rejected"]
    createdAt: Uint256String
    deadline: Uint256String
    finalizedAt: Uint256String
    eligibleConsumerCount: Uint256String
    objectionThreshold: Uint256String
    objectionCount: Uint256String


class ObjectionResponse(RestModel):
    proposalId: PositiveUint256String
    consumer: EthereumAddress
    objectionCount: Uint256String
    blockNumber: Uint256String
    transactionHash: Bytes32Hex
    logIndex: Uint256String


class CompatibilityPolicyResponse(RestModel):
    strategyId: Bytes32Hex
    policyVersion: PositiveUint256String


class NotaryConfigurationResponse(RestModel):
    activeNotary: EthereumAddress | None
    standbyNotaries: list[EthereumAddress]


class PublicationResponse(RestModel):
    proposalId: PositiveUint256String
    status: Literal[
        "UNAVAILABLE", "PENDING", "PUBLISHED", "FAILED"
    ]
    commitSha: str | None
    pullRequestUrl: str | None


class NotificationCounts(RestModel):
    total: int | None = Field(default=None, ge=0)
    sent: int | None = Field(default=None, ge=0)
    pending: int | None = Field(default=None, ge=0)
    failed: int | None = Field(default=None, ge=0)
    cancelled: int | None = Field(default=None, ge=0)


class NotificationByType(RestModel):
    opening: NotificationCounts
    reminder: NotificationCounts


class NotificationStatusResponse(NotificationCounts):
    proposalId: PositiveUint256String
    scope: Literal["ALL", "SELF"]
    status: Literal[
        "UNAVAILABLE", "NOT_APPLICABLE", "TRACKED"
    ]
    byType: NotificationByType
