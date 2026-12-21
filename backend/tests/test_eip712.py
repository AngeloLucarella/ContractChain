import copy
import pytest
from pydantic import ValidationError
from backend.app.schemas.attestation import (
    Attestation,
    MAX_UINT256,
)
from backend.app.services.notary import (
    EIP712Domain,
    build_typed_data,
    DOMAIN_NAME,
    DOMAIN_VERSION,
    PRIMARY_TYPE,
    DOMAIN_TYPE,
    ATTESTATION_TYPE,
)
from backend.app.services.notary.eip712 import (
    DOMAIN_FIELDS,
    ATTESTATION_FIELDS,
)


EXPECTED_DOMAIN_FIELDS = (
    ("name", "string"),
    ("version", "string"),
    ("chainId", "uint256"),
    ("verifyingContract", "address"),
)


EXPECTED_ATTESTATION_FIELDS = (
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


EXPECTED_DOMAIN_TYPE = (
    "EIP712Domain(string name,string version,"
    "uint256 chainId,address verifyingContract)"
)


EXPECTED_ATTESTATION_TYPE = (
    "Attestation(bytes32 apiId,address provider,"
    "uint256 baselineVersion,bytes32 baselineHash,"
    "uint256 candidateVersion,bytes32 openApiHash,"
    "bytes32 reportHash,bool hasBreaking,"
    "bytes32 strategyId,uint256 policyVersion,"
    "bytes32 nonce,uint256 expiresAt)"
)


def valid_domain_data():

    return {
        "chainId": 31337,
        "verifyingContract": "0x" + "ab" * 20,
    }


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
        "nonce": b"\x66" * 32,
        "expiresAt": 1800000000,
    }


def make_domain():

    return EIP712Domain(
        **valid_domain_data()
    )


def make_attestation():

    return Attestation(
        **valid_attestation_data()
    )


def make_typed_data():

    return build_typed_data(
        domain=make_domain(),
        attestation=make_attestation(),
    )

def test_protocol_constants():

    assert DOMAIN_NAME == "ContractChain"

    assert DOMAIN_VERSION == "1"

    assert PRIMARY_TYPE == "Attestation"


def test_domain_fields():

    assert DOMAIN_FIELDS == EXPECTED_DOMAIN_FIELDS


def test_attestation_fields():

    assert ATTESTATION_FIELDS == (
        EXPECTED_ATTESTATION_FIELDS
    )


def test_canonical_domain_type():

    assert DOMAIN_TYPE == EXPECTED_DOMAIN_TYPE


def test_canonical_attestation_type():

    assert ATTESTATION_TYPE == (
        EXPECTED_ATTESTATION_TYPE
    )


def test_attestation_model_field_order():

    assert tuple(
        Attestation.model_fields
    ) == tuple(
        name
        for name, _ in EXPECTED_ATTESTATION_FIELDS
    )


def test_domain_model_field_order():

    assert tuple(
        EIP712Domain.model_fields
    ) == tuple(
        name
        for name, _ in EXPECTED_DOMAIN_FIELDS
    )


def test_valid_domain():

    domain = make_domain()

    assert domain.name == "ContractChain"

    assert domain.version == "1"

    assert domain.chainId == 31337

    assert domain.verifyingContract == (
        "0x" + "ab" * 20
    )


@pytest.mark.parametrize(
    "name",
    [
        "OtherProtocol",
        "contractchain",
        "",
        123,
        None,
    ],
)
def test_invalid_domain_name(name):

    with pytest.raises(ValidationError):

        EIP712Domain(
            **valid_domain_data(),
            name=name,
        )


@pytest.mark.parametrize(
    "version",
    [
        "2",
        "01",
        "",
        1,
        None,
    ],
)
def test_invalid_domain_version(version):

    with pytest.raises(ValidationError):

        EIP712Domain(
            **valid_domain_data(),
            version=version,
        )


@pytest.mark.parametrize(
    "chain_id",
    [
        -1,
        0,
        MAX_UINT256 + 1,
        "31337",
        31337.0,
        True,
        False,
        None,
    ],
)
def test_invalid_chain_id(chain_id):

    data = valid_domain_data()

    data["chainId"] = chain_id

    with pytest.raises(ValidationError):

        EIP712Domain(**data)


@pytest.mark.parametrize(
    "chain_id",
    [
        1,
        31337,
        MAX_UINT256,
    ],
)
def test_valid_chain_id(chain_id):

    data = valid_domain_data()

    data["chainId"] = chain_id

    domain = EIP712Domain(**data)

    assert domain.chainId == chain_id


@pytest.mark.parametrize(
    "address",
    [
        "",
        "ab" * 20,
        "0x" + "ab" * 19,
        "0x" + "ab" * 21,
        "0x" + "gg" * 20,
        "0x" + "00" * 20,
        b"\x11" * 20,
        None,
    ],
)
def test_invalid_verifying_contract(address):

    data = valid_domain_data()

    data["verifyingContract"] = address

    with pytest.raises(ValidationError):

        EIP712Domain(**data)


@pytest.mark.parametrize(
    "field",
    [
        "chainId",
        "verifyingContract",
    ],
)
def test_required_domain_fields(field):

    data = valid_domain_data()

    del data[field]

    with pytest.raises(ValidationError):

        EIP712Domain(**data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("salt", b"\x00" * 32),
        ("provider", "0x" + "12" * 20),
        ("deploymentId", "deployment-1"),
        ("policyVersion", 1),
    ],
)
def test_extra_domain_fields_rejected(
    field,
    value,
):

    data = valid_domain_data()

    data[field] = value

    with pytest.raises(ValidationError):

        EIP712Domain(**data)


def test_domain_is_immutable():

    domain = make_domain()

    with pytest.raises(ValidationError):

        domain.chainId = 1


def test_complete_typed_data_structure():

    typed_data = make_typed_data()

    assert set(typed_data) == {
        "types",
        "primaryType",
        "domain",
        "message",
    }


def test_primary_type():

    typed_data = make_typed_data()

    assert typed_data["primaryType"] == (
        "Attestation"
    )


def test_only_expected_types():

    typed_data = make_typed_data()

    assert set(typed_data["types"]) == {
        "EIP712Domain",
        "Attestation",
    }


def test_typed_domain_definition():

    typed_data = make_typed_data()

    assert typed_data["types"][
        "EIP712Domain"
    ] == [
        {
            "name": name,
            "type": field_type,
        }
        for name, field_type
        in EXPECTED_DOMAIN_FIELDS
    ]


def test_typed_attestation_definition():

    typed_data = make_typed_data()

    assert typed_data["types"][
        "Attestation"
    ] == [
        {
            "name": name,
            "type": field_type,
        }
        for name, field_type
        in EXPECTED_ATTESTATION_FIELDS
    ]


def test_domain_values():

    typed_data = make_typed_data()

    assert typed_data["domain"] == {
        "name": "ContractChain",
        "version": "1",
        "chainId": 31337,
        "verifyingContract": "0x" + "ab" * 20,
    }


def test_message_values():

    typed_data = make_typed_data()

    assert typed_data["message"] == (
        valid_attestation_data()
    )


def test_binary_values_preserved():

    message = make_typed_data()["message"]

    for field in (
        "apiId",
        "baselineHash",
        "openApiHash",
        "reportHash",
        "strategyId",
        "nonce",
    ):

        assert type(message[field]) is bytes

        assert len(message[field]) == 32


def test_integer_values_preserved():

    message = make_typed_data()["message"]

    for field in (
        "baselineVersion",
        "candidateVersion",
        "policyVersion",
        "expiresAt",
    ):

        assert type(message[field]) is int


@pytest.mark.parametrize(
    "value",
    [True, False],
)
def test_boolean_value_preserved(value):

    data = valid_attestation_data()

    data["hasBreaking"] = value

    typed_data = build_typed_data(
        domain=make_domain(),
        attestation=Attestation(**data),
    )

    assert typed_data["message"][
        "hasBreaking"
    ] is value


def test_large_uint256_preserves_precision():

    data = valid_attestation_data()

    data["baselineVersion"] = 2**200

    data["candidateVersion"] = 2**200 + 1

    data["policyVersion"] = MAX_UINT256

    typed_data = build_typed_data(
        domain=make_domain(),
        attestation=Attestation(**data),
    )

    message = typed_data["message"]

    assert message["baselineVersion"] == 2**200

    assert message["candidateVersion"] == (
        2**200 + 1
    )

    assert message["policyVersion"] == MAX_UINT256


def test_chain_id_changes_domain():

    attestation = make_attestation()

    first = build_typed_data(
        domain=make_domain(),
        attestation=attestation,
    )

    second = build_typed_data(
        domain=EIP712Domain(
            chainId=1,
            verifyingContract="0x" + "ab" * 20,
        ),
        attestation=attestation,
    )

    assert first["domain"] != second["domain"]

    assert first["message"] == second["message"]

    assert first["types"] == second["types"]


def test_contract_address_changes_domain():

    attestation = make_attestation()

    first = build_typed_data(
        domain=make_domain(),
        attestation=attestation,
    )

    second = build_typed_data(
        domain=EIP712Domain(
            chainId=31337,
            verifyingContract="0x" + "cd" * 20,
        ),
        attestation=attestation,
    )

    assert first["domain"] != second["domain"]

    assert first["message"] == second["message"]


def test_invalid_domain_argument():

    with pytest.raises(TypeError):

        build_typed_data(
            domain=valid_domain_data(),
            attestation=make_attestation(),
        )


def test_invalid_attestation_argument():

    with pytest.raises(TypeError):

        build_typed_data(
            domain=make_domain(),
            attestation=valid_attestation_data(),
        )


def test_invalid_constructed_domain_rejected():

    domain = EIP712Domain.model_construct(
        chainId=-1,
        verifyingContract="0x" + "ab" * 20,
    )

    with pytest.raises(ValidationError):

        build_typed_data(
            domain=domain,
            attestation=make_attestation(),
        )


def test_invalid_copied_domain_rejected():

    domain = make_domain().model_copy(
        update={
            "name": "InvalidProtocol",
        }
    )

    with pytest.raises(ValidationError):

        build_typed_data(
            domain=domain,
            attestation=make_attestation(),
        )


def test_invalid_constructed_attestation_rejected():

    data = valid_attestation_data()

    data["nonce"] = b"\x00"

    attestation = Attestation.model_construct(
        **data
    )

    with pytest.raises(ValidationError):

        build_typed_data(
            domain=make_domain(),
            attestation=attestation,
        )


def test_invalid_copied_attestation_rejected():

    attestation = make_attestation().model_copy(
        update={
            "candidateVersion": 99,
        }
    )

    with pytest.raises(ValidationError):

        build_typed_data(
            domain=make_domain(),
            attestation=attestation,
        )


def test_typed_data_is_deterministic():

    assert make_typed_data() == make_typed_data()


def test_type_definition_mutation_isolated():

    first = make_typed_data()

    first["types"]["Attestation"][0][
        "type"
    ] = "string"

    first["types"]["EIP712Domain"].clear()

    second = make_typed_data()

    assert second["types"]["Attestation"][0] == {
        "name": "apiId",
        "type": "bytes32",
    }

    assert len(
        second["types"]["EIP712Domain"]
    ) == 4


def test_message_mutation_isolated():

    attestation = make_attestation()

    typed_data = build_typed_data(
        domain=make_domain(),
        attestation=attestation,
    )

    typed_data["message"][
        "candidateVersion"
    ] = 100

    assert attestation.candidateVersion == 2


def test_domain_mutation_isolated():

    domain = make_domain()

    typed_data = build_typed_data(
        domain=domain,
        attestation=make_attestation(),
    )

    typed_data["domain"]["chainId"] = 1

    assert domain.chainId == 31337


def test_inputs_are_not_modified():

    domain = make_domain()

    attestation = make_attestation()

    domain_before = copy.deepcopy(
        domain.model_dump(mode="python")
    )

    attestation_before = copy.deepcopy(
        attestation.model_dump(mode="python")
    )

    build_typed_data(
        domain=domain,
        attestation=attestation,
    )

    assert domain.model_dump(
        mode="python"
    ) == domain_before

    assert attestation.model_dump(
        mode="python"
    ) == attestation_before
