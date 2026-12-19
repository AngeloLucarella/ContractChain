
from dataclasses import dataclass
from typing import Protocol
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from web3 import Web3
from ..infrastructure.persistence import (
    Database,
    DeploymentRepository,
    IdentityRepository,
    normalize_address,
    normalize_bytes32,
    normalize_uint256,
)


class BlockchainReader(Protocol):
    def get_api(self, api_id: str): ...
    def get_proposal(self, proposal_id: int): ...
    def is_consumer(self, api_id: str, consumer: str) -> bool: ...
    def is_eligible_consumer(
        self, proposal_id: int, consumer: str
    ) -> bool: ...
    def get_proposal_consumers(
        self, proposal_id: int
    ) -> tuple[str, ...]: ...


class RoleReader(Protocol):
    def is_admin(self, contract: str, wallet: str) -> bool: ...


class ContractRoleReader:

    DEFAULT_ADMIN_ROLE = bytes(32)

    def __init__(self, web3: Web3, manifest):
        self.contracts = {
            "governance": web3.eth.contract(
                address=manifest.governance.address,
                abi=list(manifest.governance.abi),
            ),
            "registry": web3.eth.contract(
                address=manifest.registry.address,
                abi=list(manifest.registry.abi),
            ),
        }

    def is_admin(self, contract: str, wallet: str) -> bool:
        if contract not in self.contracts:
            raise ValueError("Unknown contract")

        return bool(
            self.contracts[contract]
            .functions.hasRole(
                self.DEFAULT_ADMIN_ROLE,
                Web3.to_checksum_address(wallet),
            )
            .call()
        )


@dataclass(frozen=True)
class RestRuntime:
    database: Database
    blockchain: BlockchainReader
    roles: RoleReader
    deployment_id: str


@dataclass(frozen=True)
class AuthenticatedIdentity:
    credential_id: str
    wallet_address: str


bearer = HTTPBearer(
    scheme_name="ContractChainBearer",
    auto_error=False,
)


def api_error(
    status_code: int,
    code: str,
    message: str,
) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={
            "code": code,
            "message": message,
            "details": None,
        },
    )


def get_runtime(request: Request) -> RestRuntime:
    runtime = getattr(
        request.app.state,
        "runtime",
        None,
    )

    if runtime is None:
        raise api_error(
            503,
            "BLOCKCHAIN_CONTEXT_UNAVAILABLE",
            "Backend context is unavailable.",
        )

    return runtime


def require_active_context(
    runtime: RestRuntime = Depends(get_runtime),
) -> RestRuntime:
    try:
        with runtime.database.connection() as connection:
            context = DeploymentRepository(
                connection
            ).require_active()

            if context["deployment_id"] != runtime.deployment_id:
                raise RuntimeError("Deployment context mismatch")

    except Exception as exc:
        raise api_error(
            503,
            "BLOCKCHAIN_CONTEXT_UNAVAILABLE",
            "Deployment context cannot be verified.",
        ) from exc

    return runtime


def get_identity(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer
    ),
    runtime: RestRuntime = Depends(require_active_context),
) -> AuthenticatedIdentity:
    unauthorized = api_error(
        status.HTTP_401_UNAUTHORIZED,
        "AUTHENTICATION_REQUIRED",
        "A valid Bearer API key is required.",
    )

    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise unauthorized

    try:
        with runtime.database.connection() as connection:
            record = IdentityRepository(
                connection
            ).authenticate(credentials.credentials)

    except Exception as exc:
        raise api_error(
            500,
            "PERSISTENCE_ERROR",
            "Authentication storage is unavailable.",
        ) from exc

    if record is None:
        raise unauthorized

    return AuthenticatedIdentity(
        credential_id=record["credential_id"],
        wallet_address=normalize_address(
            record["wallet_address"]
        ),
    )


def has_admin_role(
    runtime: RestRuntime,
    identity: AuthenticatedIdentity,
    contract: str,
) -> bool:
    try:
        return runtime.roles.is_admin(
            contract,
            identity.wallet_address,
        )
    except Exception as exc:
        raise api_error(
            503,
            "BLOCKCHAIN_UNAVAILABLE",
            "Unable to verify blockchain permissions.",
        ) from exc


def require_governance_admin(
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
) -> AuthenticatedIdentity:
    if not has_admin_role(runtime, identity, "governance"):
        raise api_error(
            403,
            "INSUFFICIENT_PERMISSIONS",
            "Governance administrator permission required.",
        )

    return identity


def require_registry_admin(
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
) -> AuthenticatedIdentity:
    if not has_admin_role(runtime, identity, "registry"):
        raise api_error(
            403,
            "INSUFFICIENT_PERMISSIONS",
            "Registry administrator permission required.",
        )

    return identity


def _get_api(runtime: RestRuntime, api_id: str):
    try:
        api_id = normalize_bytes32(api_id)
        api = runtime.blockchain.get_api(api_id)
    except ValueError as exc:
        raise api_error(
            422, "VALIDATION_ERROR", "Invalid API identifier."
        ) from exc
    except Exception as exc:
        raise api_error(
            503,
            "BLOCKCHAIN_UNAVAILABLE",
            "Cannot retrieve the API from the blockchain.",
        ) from exc

    if not api.exists:
        raise api_error(
            404, "API_NOT_FOUND", "API not found."
        )

    return api


def authorize_api(
    runtime: RestRuntime,
    identity: AuthenticatedIdentity,
    api_id: str,
    *,
    provider_only: bool = False,
):
    
    api = _get_api(runtime, api_id)

    wallet = identity.wallet_address

    if normalize_address(api.provider) == wallet:
        return api

    if provider_only:
        raise api_error(
            403,
            "INSUFFICIENT_PERMISSIONS",
            "Only the API provider can perform this operation.",
        )

    if has_admin_role(runtime, identity, "governance"):
        return api

    try:
        consumer = runtime.blockchain.is_consumer(
            api_id, wallet
        )
    except Exception as exc:
        raise api_error(
            503,
            "BLOCKCHAIN_UNAVAILABLE",
            "Consumer membership cannot be verified.",
        ) from exc

    if consumer:
        return api

    raise api_error(
        403,
        "INSUFFICIENT_PERMISSIONS",
        "Access to this API is not permitted.",
    )


def authorize_analysis(
    runtime: RestRuntime,
    identity: AuthenticatedIdentity,
    *,
    api_id: str,
    provider_address: str,
) -> None:
    
    if normalize_address(provider_address) == identity.wallet_address:
        return

    if has_admin_role(runtime, identity, "governance"):
        return

    raise api_error(
        404,
        "ANALYSIS_NOT_FOUND",
        "Analysis not found.",
    )


def authorize_proposal(
    runtime: RestRuntime,
    identity: AuthenticatedIdentity,
    proposal_id: str,
):
    try:
        proposal_number = int(
            normalize_uint256(proposal_id, positive=True)
        )
    except ValueError as exc:
        raise api_error(
            422, "VALIDATION_ERROR", "Invalid proposal identifier."
        ) from exc

    try:
        proposal = runtime.blockchain.get_proposal(
            proposal_number
        )
    except Exception as exc:
        raise api_error(
            503,
            "BLOCKCHAIN_UNAVAILABLE",
            "Proposal state cannot be verified.",
        ) from exc

    if not proposal.exists:
        raise api_error(
            404, "PROPOSAL_NOT_FOUND", "Proposal not found."
        )

    wallet = identity.wallet_address

    if normalize_address(proposal.provider) == wallet:
        return proposal

    if has_admin_role(runtime, identity, "governance"):
        return proposal

    try:
        if runtime.blockchain.is_consumer(
            proposal.api_id, wallet
        ):
            return proposal

        if runtime.blockchain.is_eligible_consumer(
            proposal_number, wallet
        ):
            return proposal

    except Exception as exc:
        raise api_error(
            503,
            "BLOCKCHAIN_UNAVAILABLE",
            "Proposal access cannot be verified.",
        ) from exc

    raise api_error(
        403,
        "INSUFFICIENT_PERMISSIONS",
        "Access to this proposal is not permitted.",
    )
