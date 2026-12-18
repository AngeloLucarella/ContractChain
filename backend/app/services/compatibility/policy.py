from dataclasses import dataclass
from types import MappingProxyType
from web3 import Web3
from ...schemas.compatibility import MAX_UINT256
from .strategies import (
    CompatibilityStrategy,
    BackwardCompatibilityStrategy,
    StrictCompatibilityStrategy,
)


class UnsupportedCompatibilityPolicyError(RuntimeError):
    """The authorized policy has no supported implementation."""


def compute_strategy_id(name: str) -> bytes:
    return bytes(Web3.keccak(text=name))


BACKWARD_STRATEGY_ID = compute_strategy_id(
    "BackwardCompatibilityStrategy"
)

STRICT_STRATEGY_ID = compute_strategy_id(
    "StrictCompatibilityStrategy"
)


@dataclass(frozen=True, slots=True)
class SelectedPolicy:
    strategy_id: bytes
    policy_version: str
    strategy: CompatibilityStrategy


_SUPPORTED_POLICIES = MappingProxyType({
    (BACKWARD_STRATEGY_ID, 1): BackwardCompatibilityStrategy,
    (STRICT_STRATEGY_ID, 2): StrictCompatibilityStrategy,
})


def select_compatibility_policy(
    strategy_id: bytes,
    policy_version: int,
) -> SelectedPolicy:

    if not isinstance(strategy_id, bytes) or len(strategy_id) != 32:
        raise UnsupportedCompatibilityPolicyError(
            "Invalid strategy identifier"
        )

    if (
        type(policy_version) is not int
        or not 1 <= policy_version <= MAX_UINT256
    ):
        raise UnsupportedCompatibilityPolicyError(
            "Invalid policy version"
        )

    strategy_class = _SUPPORTED_POLICIES.get(
        (strategy_id, policy_version)
    )

    if strategy_class is None:
        raise UnsupportedCompatibilityPolicyError(
            f"Unsupported compatibility policy: "
            f"0x{strategy_id.hex()}, version {policy_version}"
        )

    return SelectedPolicy(
        strategy_id=bytes(strategy_id),
        policy_version=str(policy_version),
        strategy=strategy_class(),
    )
