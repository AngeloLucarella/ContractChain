import secrets
from concurrent.futures import ThreadPoolExecutor
import pytest
from backend.app.schemas.attestation import Attestation
from backend.app.services.notary import (
    EIP712Domain,
    build_typed_data,
    NONCE_SIZE_BYTES,
    NonceGenerationError,
    generate_nonce,
)
from backend.app.schemas.attestation import MAX_UINT256
from backend.app.services.notary import (
    DEFAULT_ATTESTATION_TTL_SECONDS,
    AttestationExpirationError,
    calculate_expiration,
)


def valid_attestation_data():

    return {
        "apiId": b"\x11" * 32,
        "provider": "0x" + "12" * 20,
        "baselineVersion": 1,
        "baselineHash": b"\x22" * 32,
        "candidateVersion": 2,
        "openApiHash": b"\x33" * 32,
        "reportHash": b"\x44" * 32,
        "hasBreaking": False,
        "strategyId": b"\x55" * 32,
        "policyVersion": 1,
        "nonce": generate_nonce(),
        "expiresAt": 1800000000,
    }


def test_nonce_size_constant():

    assert NONCE_SIZE_BYTES == 32


def test_nonce_is_bytes():

    nonce = generate_nonce()

    assert type(nonce) is bytes


def test_nonce_has_correct_length():

    nonce = generate_nonce()

    assert len(nonce) == 32


def test_nonce_hex_representation():

    nonce = generate_nonce()

    encoded = "0x" + nonce.hex()

    assert len(encoded) == 66

    assert encoded.startswith("0x")

    assert bytes.fromhex(encoded[2:]) == nonce


def test_uses_secrets_token_bytes(monkeypatch):

    calls = []

    expected = b"\xab" * 32

    def fake_token_bytes(size):

        calls.append(size)

        return expected

    monkeypatch.setattr(
        secrets,
        "token_bytes",
        fake_token_bytes,
    )

    assert generate_nonce() == expected

    assert calls == [32]


def test_fresh_generation_for_each_call(monkeypatch):

    expected = [
        b"\x11" * 32,
        b"\x22" * 32,
        b"\x33" * 32,
    ]

    generated = iter(expected)

    monkeypatch.setattr(
        secrets,
        "token_bytes",
        lambda size: next(generated),
    )

    actual = [
        generate_nonce()
        for _ in range(3)
    ]

    assert actual == expected


def test_no_observed_duplicates_in_sample():

    nonces = [
        generate_nonce()
        for _ in range(1000)
    ]

    assert len(set(nonces)) == 1000


def test_concurrent_nonce_generation():

    with ThreadPoolExecutor(
        max_workers=5
    ) as executor:

        nonces = list(
            executor.map(
                lambda _: generate_nonce(),
                range(1000),
            )
        )

    assert len(nonces) == 1000

    assert len(set(nonces)) == 1000

    assert all(
        type(nonce) is bytes
        and len(nonce) == 32
        for nonce in nonces
    )


def test_leading_zeros_preserved(monkeypatch):

    expected = b"\x00" * 31 + b"\x01"

    monkeypatch.setattr(
        secrets,
        "token_bytes",
        lambda size: expected,
    )

    nonce = generate_nonce()

    assert nonce == expected

    assert len(nonce) == 32


def test_zero_nonce_representation(monkeypatch):

    expected = b"\x00" * 32

    monkeypatch.setattr(
        secrets,
        "token_bytes",
        lambda size: expected,
    )

    assert generate_nonce() == expected


@pytest.mark.parametrize(
    "value",
    [
        b"",
        b"\x11" * 1,
        b"\x11" * 16,
        b"\x11" * 31,
        b"\x11" * 33,
        b"\x11" * 64,
    ],
)
def test_invalid_nonce_length_rejected(
    monkeypatch,
    value,
):

    monkeypatch.setattr(
        secrets,
        "token_bytes",
        lambda size: value,
    )

    with pytest.raises(
        NonceGenerationError,
        match="invalid length",
    ):

        generate_nonce()


@pytest.mark.parametrize(
    "value",
    [
        None,
        "0x" + "ab" * 32,
        bytearray(b"\xab" * 32),
        memoryview(b"\xab" * 32),
        123,
        True,
    ],
)
def test_invalid_nonce_type_rejected(
    monkeypatch,
    value,
):

    monkeypatch.setattr(
        secrets,
        "token_bytes",
        lambda size: value,
    )

    with pytest.raises(
        NonceGenerationError,
        match="invalid type",
    ):

        generate_nonce()


def test_entropy_source_failure(monkeypatch):

    original_error = OSError(
        "Entropy source unavailable"
    )

    def failing_generator(size):

        raise original_error

    monkeypatch.setattr(
        secrets,
        "token_bytes",
        failing_generator,
    )

    with pytest.raises(
        NonceGenerationError,
        match="Cryptographic nonce generation failed",
    ) as error:

        generate_nonce()

    assert error.value.__cause__ is original_error


def test_no_fallback_after_failure(monkeypatch):

    calls = []

    def failing_generator(size):

        calls.append(size)

        raise RuntimeError(
            "Generator unavailable"
        )

    monkeypatch.setattr(
        secrets,
        "token_bytes",
        failing_generator,
    )

    with pytest.raises(NonceGenerationError):

        generate_nonce()

    assert calls == [32]


def test_caller_cannot_choose_nonce_size():

    with pytest.raises(TypeError):

        generate_nonce(16)


def test_nonce_is_accepted_by_attestation():

    data = valid_attestation_data()

    attestation = Attestation(**data)

    assert attestation.nonce == data["nonce"]

    assert len(attestation.nonce) == 32


def test_same_analysis_can_have_distinct_nonces(
    monkeypatch,
):

    expected = iter([
        b"\x11" * 32,
        b"\x22" * 32,
    ])

    monkeypatch.setattr(
        secrets,
        "token_bytes",
        lambda size: next(expected),
    )

    data = valid_attestation_data()

    first = Attestation(**data)

    data["nonce"] = generate_nonce()

    second = Attestation(**data)

    assert first.apiId == second.apiId

    assert first.reportHash == second.reportHash

    assert first.candidateVersion == (
        second.candidateVersion
    )

    assert first.nonce != second.nonce


def test_only_nonce_differs_between_emissions():

    data = valid_attestation_data()

    data["nonce"] = b"\x11" * 32

    first = Attestation(**data)

    data["nonce"] = b"\x22" * 32

    second = Attestation(**data)

    first_data = first.model_dump(
        mode="python"
    )

    second_data = second.model_dump(
        mode="python"
    )

    assert first_data.pop("nonce") != (
        second_data.pop("nonce")
    )

    assert first_data == second_data


def test_nonce_included_in_typed_message():

    attestation = Attestation(
        **valid_attestation_data()
    )

    domain = EIP712Domain(
        chainId=31337,
        verifyingContract="0x" + "ab" * 20,
    )

    typed_data = build_typed_data(
        domain=domain,
        attestation=attestation,
    )

    assert typed_data["message"]["nonce"] == (
        attestation.nonce
    )

    assert type(
        typed_data["message"]["nonce"]
    ) is bytes


def test_nonce_declared_as_bytes32():

    attestation = Attestation(
        **valid_attestation_data()
    )

    domain = EIP712Domain(
        chainId=31337,
        verifyingContract="0x" + "ab" * 20,
    )

    typed_data = build_typed_data(
        domain=domain,
        attestation=attestation,
    )

    nonce_fields = [
        field
        for field in typed_data["types"]["Attestation"]
        if field["name"] == "nonce"
    ]

    assert nonce_fields == [
        {
            "name": "nonce",
            "type": "bytes32",
        }
    ]


def test_distinct_nonce_changes_typed_message():

    data = valid_attestation_data()

    domain = EIP712Domain(
        chainId=31337,
        verifyingContract="0x" + "ab" * 20,
    )

    data["nonce"] = b"\x11" * 32

    first = build_typed_data(
        domain=domain,
        attestation=Attestation(**data),
    )

    data["nonce"] = b"\x22" * 32

    second = build_typed_data(
        domain=domain,
        attestation=Attestation(**data),
    )

    assert first["domain"] == second["domain"]

    assert first["types"] == second["types"]

    assert first["message"] != second["message"]


def test_default_expiration():

    assert DEFAULT_ATTESTATION_TTL_SECONDS == 3600

    assert calculate_expiration(
        1800000000
    ) == 1800003600


def test_custom_ttl():

    assert calculate_expiration(
        1800000000,
        ttl_seconds=120,
    ) == 1800000120


@pytest.mark.parametrize("timestamp", [
    -1,
    MAX_UINT256 + 1,
    None,
    True,
    "1800000000",
    1800000000.0,
])
def test_invalid_blockchain_timestamp(timestamp):

    with pytest.raises(
        AttestationExpirationError,
        match="Invalid blockchain timestamp",
    ):
        calculate_expiration(timestamp)


@pytest.mark.parametrize("ttl", [
    -1,
    0,
    MAX_UINT256 + 1,
    None,
    True,
    "3600",
    3600.0,
])
def test_invalid_attestation_ttl(ttl):

    with pytest.raises(
        AttestationExpirationError,
        match="Invalid attestation TTL",
    ):
        calculate_expiration(
            1800000000,
            ttl_seconds=ttl,
        )


def test_expiration_uint256_boundary():

    assert calculate_expiration(
        MAX_UINT256 - 1,
        ttl_seconds=1,
    ) == MAX_UINT256

    assert calculate_expiration(
        0,
        ttl_seconds=1,
    ) == 1


def test_expiration_overflow():

    with pytest.raises(
        AttestationExpirationError,
        match="exceeds uint256",
    ):
        calculate_expiration(
            MAX_UINT256,
            ttl_seconds=1,
        )


def test_expiration_included_in_typed_message():

    data = valid_attestation_data()

    data["expiresAt"] = calculate_expiration(
        1800000000
    )

    attestation = Attestation(**data)

    domain = EIP712Domain(
        chainId=31337,
        verifyingContract="0x" + "ab" * 20,
    )

    typed_data = build_typed_data(
        domain=domain,
        attestation=attestation,
    )

    assert typed_data["message"]["expiresAt"] == 1800003600
