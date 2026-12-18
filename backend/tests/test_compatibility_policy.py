import pytest
from web3 import Web3
from backend.app.services.compatibility.policy import (
    BACKWARD_STRATEGY_ID,
    STRICT_STRATEGY_ID,
    UnsupportedCompatibilityPolicyError,
    compute_strategy_id,
    select_compatibility_policy,
)
from backend.app.services.compatibility.strategies import (
    BackwardCompatibilityStrategy,
    StrictCompatibilityStrategy,
)


@pytest.mark.parametrize("name", [
    "BackwardCompatibilityStrategy",
    "StrictCompatibilityStrategy",
])

def test_strategy_id_matches_solidity(name):

    expected = Web3.solidity_keccak(
        ["string"],
        [name],
    )

    assert compute_strategy_id(name) == bytes(expected)


def test_strategy_ids_are_distinct():

    assert len(BACKWARD_STRATEGY_ID) == 32
    assert len(STRICT_STRATEGY_ID) == 32

    assert BACKWARD_STRATEGY_ID != STRICT_STRATEGY_ID


def test_select_backward_revision_one():

    policy = select_compatibility_policy(
        BACKWARD_STRATEGY_ID,
        1,
    )

    assert isinstance(
        policy.strategy,
        BackwardCompatibilityStrategy,
    )

    assert policy.policy_version == "1"
    assert policy.strategy_id == BACKWARD_STRATEGY_ID


def test_select_strict_revision_two():

    policy = select_compatibility_policy(
        STRICT_STRATEGY_ID,
        2,
    )

    assert isinstance(
        policy.strategy,
        StrictCompatibilityStrategy,
    )

    assert policy.policy_version == "2"


@pytest.mark.parametrize("strategy_id,version", [
    (BACKWARD_STRATEGY_ID, 2),
    (BACKWARD_STRATEGY_ID, 3),
    (STRICT_STRATEGY_ID, 1),
    (STRICT_STRATEGY_ID, 3),
    (b"\xff" * 32, 1),
])

def test_unsupported_policy_has_no_fallback(
    strategy_id,
    version,
):

    with pytest.raises(
        UnsupportedCompatibilityPolicyError
    ):
        select_compatibility_policy(
            strategy_id,
            version,
        )


@pytest.mark.parametrize("version", [
    0,
    -1,
    True,
    "1",
    1.0,
    2**256,
])

def test_invalid_policy_version(version):

    with pytest.raises(
        UnsupportedCompatibilityPolicyError
    ):
        select_compatibility_policy(
            BACKWARD_STRATEGY_ID,
            version,
        )


@pytest.mark.parametrize("strategy_id", [
    b"",
    b"\x00" * 31,
    b"\x00" * 33,
    "0x" + "ab" * 32,
    None,
])

def test_invalid_strategy_id(strategy_id):

    with pytest.raises(
        UnsupportedCompatibilityPolicyError
    ):
        select_compatibility_policy(
            strategy_id,
            1,
        )


def test_policy_can_change_without_restart():

    before = select_compatibility_policy(
        BACKWARD_STRATEGY_ID,
        1,
    )

    after = select_compatibility_policy(
        STRICT_STRATEGY_ID,
        2,
    )

    assert isinstance(
        before.strategy,
        BackwardCompatibilityStrategy,
    )

    assert isinstance(
        after.strategy,
        StrictCompatibilityStrategy,
    )

    assert before.policy_version == "1"
    assert after.policy_version == "2"
