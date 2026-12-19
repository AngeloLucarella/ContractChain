from __future__ import annotations

from enum import IntEnum
from pydantic import BaseModel, ConfigDict


class ProposalState(IntEnum):
    PENDING = 0
    APPROVED = 1
    REJECTED = 2


class NotaryKeyStatus(IntEnum):
    UNREGISTERED = 0
    STANDBY = 1
    ACTIVE = 2
    RETIRED = 3


class BlockInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    number: int
    block_hash: str
    timestamp: int


class BaselineRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    api_id: str
    version: int
    open_api_hash: str


class AuthorizedReleaseRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    api_id: str
    version: int
    authorized: bool
    open_api_hash: str


class ApiRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    api_id: str
    exists: bool
    provider: str
    api_name: str
    latest_approved_version: int
    latest_approved_hash: str
    pending_proposal_id: int


class ProposalRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    exists: bool
    proposal_id: int
    api_id: str
    provider: str
    baseline_version: int
    baseline_hash: str
    candidate_version: int
    open_api_hash: str
    report_hash: str
    has_breaking: bool
    strategy_id: str
    policy_version: int
    attestation_digest: str
    notary_signer: str
    state: ProposalState
    created_at: int
    deadline: int
    finalized_at: int
    eligible_consumer_count: int
    objection_threshold: int
    objection_count: int


class CompatibilityPolicyRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    strategy_id: str
    policy_version: int


class NotaryConfigRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    active_notary: str
    standby_notaries: tuple[str, ...]
    standby_count: int
    max_standby_notaries: int


class RawLogEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    chain_id: int
    contract_address: str
    contract_name: str
    event_name: str
    block_number: int
    block_hash: str
    transaction_hash: str
    transaction_index: int
    log_index: int
    args: dict[str, object]
