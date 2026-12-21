import pytest
from pydantic import ValidationError
from backend.app.schemas.attestation import (
    Attestation,
    MAX_UINT256,
)


EXPECTED_FIELDS = (
    "apiId",
    "provider",
    "baselineVersion",
    "baselineHash",
    "candidateVersion",
    "openApiHash",
    "reportHash",
    "hasBreaking",
    "strategyId",
    "policyVersion",
    "nonce",
    "expiresAt",
)


BYTES32_FIELDS = (
    "apiId",
    "baselineHash",
    "openApiHash",
    "reportHash",
    "strategyId",
    "nonce",
)


UINT256_FIELDS = (
    "baselineVersion",
    "candidateVersion",
    "policyVersion",
    "expiresAt",
)


def valid_data():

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
        "nonce": b"\x66" * 32,
        "expiresAt": 1800000000,
    }


def test_valid_attestation():

    data = valid_data()

    attestation = Attestation(**data)

    assert attestation.model_dump(
        mode="python"
    ) == data


def test_exact_field_order():

    assert tuple(
        Attestation.model_fields
    ) == EXPECTED_FIELDS


def test_exact_field_count():

    assert len(Attestation.model_fields) == 12


@pytest.mark.parametrize(
    "field",
    EXPECTED_FIELDS,
)
def test_missing_field_rejected(field):

    data = valid_data()

    del data[field]

    with pytest.raises(ValidationError):

        Attestation(**data)


@pytest.mark.parametrize(
    "field",
    BYTES32_FIELDS,
)
@pytest.mark.parametrize(
    "value",
    [
        b"",
        b"\x00" * 31,
        b"\x00" * 33,
        "0x" + "11" * 32,
        bytearray(b"\x11" * 32),
        None,
    ],
)
def test_invalid_bytes32_rejected(field, value):

    data = valid_data()

    data[field] = value

    with pytest.raises(ValidationError):

        Attestation(**data)


@pytest.mark.parametrize(
    "field",
    BYTES32_FIELDS,
)
def test_bytes32_preserves_leading_zeros(field):

    data = valid_data()

    value = b"\x00" * 31 + b"\x01"

    data[field] = value

    attestation = Attestation(**data)

    assert getattr(attestation, field) == value

    assert len(
        getattr(attestation, field)
    ) == 32


@pytest.mark.parametrize("field", BYTES32_FIELDS)

def test_zero_bytes32_representation(field):

    data = valid_data()

    data[field] = b"\x00" * 32

    attestation = Attestation(**data)

    assert getattr(
        attestation,
        field,
    ) == b"\x00" * 32


@pytest.mark.parametrize(
    "address",
    [
        "0x" + "ab" * 20,
        "0x" + "AB" * 20,
        "0x" + "aB" * 20,
    ],
)
def test_valid_provider_address(address):

    data = valid_data()

    data["provider"] = address

    attestation = Attestation(**data)

    assert attestation.provider == address


@pytest.mark.parametrize(
    "address",
    [
        "",
        "ab" * 20,
        "0x" + "ab" * 19,
        "0x" + "ab" * 21,
        "0x" + "gg" * 20,
        "0x" + "00" * 20,
        " 0x" + "ab" * 20,
        "0x" + "ab" * 20 + " ",
        "0x" + "ab" * 20 + "\n",
        b"\x11" * 20,
        123,
        None,
    ],
)
def test_invalid_provider_address(address):

    data = valid_data()

    data["provider"] = address

    with pytest.raises(ValidationError):

        Attestation(**data)


@pytest.mark.parametrize("field", UINT256_FIELDS)

@pytest.mark.parametrize(
    "value",
    [
        -1,
        0,
        MAX_UINT256 + 1,
        "2",
        2.0,
        True,
        False,
        None,
    ],
)

def test_invalid_uint256_rejected(field, value):

    data = valid_data()

    data[field] = value

    with pytest.raises(ValidationError):

        Attestation(**data)


@pytest.mark.parametrize(
    "field",
    [
        "policyVersion",
        "expiresAt",
    ],
)

def test_uint256_upper_boundary(field):

    data = valid_data()

    data[field] = MAX_UINT256

    attestation = Attestation(**data)

    assert getattr(
        attestation,
        field,
    ) == MAX_UINT256


def test_maximum_candidate_version():

    data = valid_data()

    data["baselineVersion"] = MAX_UINT256 - 1

    data["candidateVersion"] = MAX_UINT256

    attestation = Attestation(**data)

    assert attestation.candidateVersion == MAX_UINT256


def test_baseline_version_overflow_rejected():

    data = valid_data()

    data["baselineVersion"] = MAX_UINT256

    data["candidateVersion"] = MAX_UINT256 + 1

    with pytest.raises(ValidationError):

        Attestation(**data)


@pytest.mark.parametrize(
    "baseline,candidate",
    [
        (1, 1),
        (1, 3),
        (2, 1),
        (5, 10),
    ],
)
def test_invalid_version_sequence(
    baseline,
    candidate,
):

    data = valid_data()

    data["baselineVersion"] = baseline

    data["candidateVersion"] = candidate

    with pytest.raises(
        ValidationError,
        match="Candidate version must follow baseline version",
    ):

        Attestation(**data)


def test_valid_version_sequence():

    data = valid_data()

    data["baselineVersion"] = 10

    data["candidateVersion"] = 11

    attestation = Attestation(**data)

    assert attestation.baselineVersion == 10

    assert attestation.candidateVersion == 11


@pytest.mark.parametrize(
    "value",
    [True, False],
)
def test_valid_has_breaking(value):

    data = valid_data()

    data["hasBreaking"] = value

    attestation = Attestation(**data)

    assert attestation.hasBreaking is value


@pytest.mark.parametrize(
    "value",
    [
        0,
        1,
        "true",
        "false",
        "1",
        None,
    ],
)
def test_invalid_has_breaking_rejected(value):

    data = valid_data()

    data["hasBreaking"] = value

    with pytest.raises(ValidationError):

        Attestation(**data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("proposalId", 1),
        ("analysisId", "analysis-1"),
        ("attestationId", "attestation-1"),
        ("signature", b"\x00" * 65),
        ("attestationDigest", b"\x00" * 32),
        ("signer", "0x" + "ab" * 20),
        ("chainId", 31337),
        ("verifyingContract", "0x" + "ab" * 20),
        ("reportVersion", "1"),
        ("status", "COMPATIBLE"),
    ],
)
def test_extra_fields_rejected(field, value):

    data = valid_data()

    data[field] = value

    with pytest.raises(ValidationError):

        Attestation(**data)


def test_attestation_is_immutable():

    attestation = Attestation(**valid_data())

    with pytest.raises(ValidationError):

        attestation.hasBreaking = True


def test_valid_attestation_revalidation():

    attestation = Attestation(**valid_data())

    validated = Attestation.model_validate(
        attestation
    )

    assert validated == attestation


def test_invalid_constructed_instance_rejected():

    data = valid_data()

    data["reportHash"] = b"\x00"

    unvalidated = Attestation.model_construct(
        **data
    )

    with pytest.raises(ValidationError):

        Attestation.model_validate(
            unvalidated
        )


def test_invalid_copied_instance_rejected():

    attestation = Attestation(**valid_data())

    modified = attestation.model_copy(
        update={
            "candidateVersion": 99,
        }
    )

    with pytest.raises(ValidationError):

        Attestation.model_validate(modified)


def test_python_dump_preserves_types():

    attestation = Attestation(**valid_data())

    data = attestation.model_dump(
        mode="python"
    )

    for field in BYTES32_FIELDS:

        assert type(data[field]) is bytes

    for field in UINT256_FIELDS:

        assert type(data[field]) is int

    assert type(data["hasBreaking"]) is bool

    assert type(data["provider"]) is str


def test_large_integers_preserve_precision():

    data = valid_data()

    data["baselineVersion"] = 2**200

    data["candidateVersion"] = 2**200 + 1

    data["policyVersion"] = 2**150

    attestation = Attestation(**data)

    dumped = attestation.model_dump(
        mode="python"
    )

    assert dumped["baselineVersion"] == 2**200

    assert dumped["candidateVersion"] == 2**200 + 1

    assert dumped["policyVersion"] == 2**150


def test_model_dump_does_not_modify_attestation():

    attestation = Attestation(**valid_data())

    data = attestation.model_dump(
        mode="python"
    )

    data["hasBreaking"] = True

    data["candidateVersion"] = 100

    assert attestation.hasBreaking is False

    assert attestation.candidateVersion == 2
