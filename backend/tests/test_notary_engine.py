import pytest
from eth_account import Account
from unittest.mock import Mock
import json
from pathlib import Path
from eth_account.messages import encode_typed_data
from eth_utils import keccak
from backend.app.schemas.attestation import Attestation
from backend.app.services.notary import (
    NotaryEngine,
    NotarizationError,
    NotaryConfigurationError,
    NotaryVerificationError,
)
from dataclasses import FrozenInstanceError
from backend.app.schemas.compatibility import (
    ReportIdentity,
    SpecificationIdentity,
    TechnicalChange,
)
from backend.app.services.compatibility.report import (
    ReportArtifact,
    serialize_report,
)
from backend.app.services.compatibility.strategies import (
    BackwardCompatibilityStrategy,
    StrictCompatibilityStrategy,
)
from backend.app.services.compatibility.policy import (
    compute_strategy_id,
)
from backend.app.services.notary import (
    EIP712Domain,
    SignedAttestation,
    NotaryInputError,
    NotarySignatureError,
    calculate_attestation_digest,
    recover_signer,
)
from backend.app.services.notary import (
    ATTESTATION_TYPE,
    DOMAIN_TYPE,
    build_typed_data,
)

TEST_KEY = "0x" + "00" * 31 + "01"
SECOND_TEST_KEY = "0x" + "00" * 31 + "02"

TEST_ADDRESS = (
    "0x7E5F4552091A69125d5DfCb7b8C2659029395Bdf"
)

SECOND_ADDRESS = Account.from_key(
    SECOND_TEST_KEY
).address

ZERO_ADDRESS = "0x" + "00" * 20


@pytest.fixture
def engine(monkeypatch):

    monkeypatch.setenv(
        "NOTARY_PRIVATE_KEY",
        TEST_KEY,
    )

    monkeypatch.setenv(
        "ATTESTATION_TTL_SECONDS",
        "3600",
        )
        

    reader = Mock(
        return_value=TEST_ADDRESS
    )

    instance = NotaryEngine(
        read_active_notary=reader
    )

    return instance, reader


def test_local_signer_derivation(engine):

    instance, _ = engine

    assert instance.signer_address == TEST_ADDRESS


def test_missing_private_key(monkeypatch):

    monkeypatch.delenv(
        "NOTARY_PRIVATE_KEY",
        raising=False,
    )

    with pytest.raises(NotaryConfigurationError):

        NotaryEngine(
            read_active_notary=lambda: TEST_ADDRESS
        )


@pytest.mark.parametrize("private_key", [
    "",
    "invalid",
    "0x" + "11" * 31,
    "0x" + "11" * 33,
    "0x" + "gg" * 32,
    "0x" + "00" * 32,
    "0x" + "ff" * 32,
])
def test_invalid_private_key(monkeypatch, private_key):

    monkeypatch.setenv(
        "NOTARY_PRIVATE_KEY",
        private_key,
    )

    with pytest.raises(NotaryConfigurationError):

        NotaryEngine(
            read_active_notary=lambda: TEST_ADDRESS
        )


def test_successful_startup(engine):

    instance, reader = engine

    instance.validate_startup()

    reader.assert_called_once_with()


def test_case_insensitive_address_comparison(engine):

    instance, reader = engine

    reader.return_value = TEST_ADDRESS.lower()

    assert instance.verify_active_notary() == TEST_ADDRESS


def test_signer_mismatch(engine):

    instance, reader = engine

    reader.return_value = SECOND_ADDRESS

    with pytest.raises(
        NotaryVerificationError,
        match="does not match",
    ):
        instance.validate_startup()


def test_revoked_active_notary(engine):

    instance, reader = engine

    reader.return_value = ZERO_ADDRESS

    with pytest.raises(
        NotaryVerificationError,
        match="No active notary",
    ):
        instance.verify_active_notary()


@pytest.mark.parametrize("address", [
    None,
    "",
    "invalid",
    "0x1234",
    123,
])
def test_invalid_blockchain_response(engine, address):

    instance, reader = engine

    reader.return_value = address

    with pytest.raises(
        NotaryVerificationError,
        match="Invalid active notary address",
    ):
        instance.verify_active_notary()


def test_rpc_failure(engine):

    instance, reader = engine

    reader.side_effect = TimeoutError(
        "RPC unavailable"
    )

    with pytest.raises(
        NotaryVerificationError,
        match="Unable to retrieve active notary",
    ):
        instance.verify_active_notary()


def test_rotation_detected_after_startup(engine):

    instance, reader = engine

    instance.validate_startup()

    reader.return_value = SECOND_ADDRESS

    with pytest.raises(NotaryVerificationError):

        instance.verify_active_notary()

    assert reader.call_count == 2


def test_recovery_after_configuration_update(
    engine,
    monkeypatch,
):

    instance, reader = engine

    reader.return_value = SECOND_ADDRESS

    with pytest.raises(NotaryVerificationError):

        instance.verify_active_notary()

    monkeypatch.setenv(
        "NOTARY_PRIVATE_KEY",
        SECOND_TEST_KEY,
    )

    updated = NotaryEngine(
        read_active_notary=reader
    )

    updated.validate_startup()

    assert updated.signer_address == SECOND_ADDRESS


def test_revocation_detected_after_startup(engine):

    instance, reader = engine

    instance.validate_startup()

    reader.return_value = ZERO_ADDRESS

    with pytest.raises(NotaryVerificationError):

        instance.verify_active_notary()


def test_no_cached_active_notary(engine):

    instance, reader = engine

    for _ in range(3):

        instance.verify_active_notary()

    assert reader.call_count == 3


def test_private_key_not_exposed_in_repr(engine):

    instance, _ = engine

    assert TEST_KEY not in repr(instance)

    assert TEST_KEY[2:] not in repr(instance)


def test_private_key_not_exposed_in_error(monkeypatch):

    invalid_key = "0x" + "ff" * 32

    monkeypatch.setenv(
        "NOTARY_PRIVATE_KEY",
        invalid_key,
    )

    with pytest.raises(
        NotaryConfigurationError
    ) as error:

        NotaryEngine(
            read_active_notary=lambda: TEST_ADDRESS
        )

    assert invalid_key not in str(error.value)

    assert error.value.__suppress_context__ is True


def test_invalid_reader(monkeypatch):

    monkeypatch.setenv(
        "NOTARY_PRIVATE_KEY",
        TEST_KEY,
    )

    with pytest.raises(TypeError):

        NotaryEngine(
            read_active_notary=None
        )


def test_common_error_hierarchy():

    assert issubclass(
        NotaryConfigurationError,
        NotarizationError,
    )

    assert issubclass(
        NotaryVerificationError,
        NotarizationError,
    )

@pytest.fixture
def domain():

    return EIP712Domain(
        chainId=31337,
        verifyingContract="0x" + "ab" * 20,
    )


def make_artifact(
    *,
    strict=False,
    changes=(),
    policy_version=None,
):

    strategy = (
        StrictCompatibilityStrategy()
        if strict
        else BackwardCompatibilityStrategy()
    )

    if policy_version is None:
        policy_version = "2" if strict else "1"

    report = strategy.evaluate(
        identity=ReportIdentity(
            reportVersion="1",
            apiId="0x" + "11" * 32,
        ),
        baseline=SpecificationIdentity(
            version="1",
            openApiHash="0x" + "22" * 32,
        ),
        candidate=SpecificationIdentity(
            version="2",
            openApiHash="0x" + "33" * 32,
        ),
        policy_version=policy_version,
        changes=changes,
    )

    return serialize_report(report)


def issue(instance, domain, artifact=None):

    if artifact is None:
        artifact = make_artifact()

    return instance.issue_attestation(
        artifact=artifact,
        provider="0x" + "12" * 20,
        domain=domain,
        blockchain_timestamp=1800000000,
    )


def test_successful_attestation_issuance(engine, domain):

    instance, reader = engine

    artifact = make_artifact()

    result = issue(instance, domain, artifact)

    assert isinstance(result, SignedAttestation)

    assert result.domain == domain

    assert result.signer == TEST_ADDRESS

    assert len(result.signature) == 65

    assert len(result.digest) == 32

    assert result.signature[-1] in (27, 28)

    assert result.attestation.reportHash == (
        artifact.report_hash
    )

    assert result.attestation.baselineVersion == 1

    assert result.attestation.candidateVersion == 2

    assert result.attestation.expiresAt == 1800003600

    assert result.attestation.hasBreaking is False

    reader.assert_called_once_with()


def test_digest_and_signer_recovery(engine, domain):

    instance, _ = engine

    result = issue(instance, domain)

    digest = calculate_attestation_digest(
        domain=result.domain,
        attestation=result.attestation,
    )

    signer = recover_signer(
        domain=result.domain,
        attestation=result.attestation,
        signature=result.signature,
    )

    assert digest == result.digest

    assert signer == result.signer

    assert signer == TEST_ADDRESS


def test_signed_attestation_hex_representation(
    engine,
    domain,
):

    instance, _ = engine

    result = issue(instance, domain)

    assert len(result.signature_hex) == 132

    assert len(result.digest_hex) == 66

    assert bytes.fromhex(
        result.signature_hex[2:]
    ) == result.signature

    assert bytes.fromhex(
        result.digest_hex[2:]
    ) == result.digest


def test_signed_attestation_is_immutable(engine, domain):

    instance, _ = engine

    result = issue(instance, domain)

    with pytest.raises(FrozenInstanceError):

        result.digest = b"\x00" * 32


@pytest.mark.parametrize(
    "classification,rule_id,strict,expected",
    [
        ("BREAKING", "BC-01", False, True),
        ("UNKNOWN", "UNKNOWN", False, True),
        ("NON_BREAKING", "NBC-01", False, False),
        ("NON_BREAKING", "NBC-01", True, True),
        ("NON_BREAKING", "NBC-12", True, False),
    ],
)
def test_policy_result_preserved(
    engine,
    domain,
    classification,
    rule_id,
    strict,
    expected,
):

    instance, _ = engine

    change = TechnicalChange(
        ruleId=rule_id,
        type="modified",
        classification=classification,
        location="/paths/~1orders",
        description="Technical evidence.",
    )

    artifact = make_artifact(
        strict=strict,
        changes=[change],
    )

    result = issue(instance, domain, artifact)

    assert result.attestation.hasBreaking is expected

    assert result.attestation.reportHash == (
        artifact.report_hash
    )

    expected_strategy = (
        "StrictCompatibilityStrategy"
        if strict
        else "BackwardCompatibilityStrategy"
    )

    assert result.attestation.strategyId == (
        compute_strategy_id(expected_strategy)
    )

    assert result.attestation.policyVersion == (
        2 if strict else 1
    )


def test_new_emission_uses_new_nonce(engine, domain):

    instance, _ = engine

    artifact = make_artifact()

    first = issue(instance, domain, artifact)

    second = issue(instance, domain, artifact)

    assert first.attestation.reportHash == (
        second.attestation.reportHash
    )

    assert first.attestation.nonce != (
        second.attestation.nonce
    )

    assert first.digest != second.digest


def test_modified_attestation_changes_digest(
    engine,
    domain,
):

    instance, _ = engine

    result = issue(instance, domain)

    modified = result.attestation.model_copy(
        update={"hasBreaking": True}
    )

    modified_digest = calculate_attestation_digest(
        domain=domain,
        attestation=modified,
    )

    assert modified_digest != result.digest

    recovered = recover_signer(
        domain=domain,
        attestation=modified,
        signature=result.signature,
    )

    assert recovered != result.signer


@pytest.mark.parametrize(
    "updates",
    [
        {"chainId": 1},
        {"verifyingContract": "0x" + "cd" * 20},
    ],
)
def test_signature_bound_to_domain(
    engine,
    domain,
    updates,
):

    instance, _ = engine

    result = issue(instance, domain)

    different_domain = domain.model_copy(
        update=updates
    )

    assert calculate_attestation_digest(
        domain=different_domain,
        attestation=result.attestation,
    ) != result.digest

    assert recover_signer(
        domain=different_domain,
        attestation=result.attestation,
        signature=result.signature,
    ) != result.signer


@pytest.mark.parametrize(
    "signature",
    [
        b"",
        b"\x00" * 64,
        b"\x00" * 66,
    ],
)
def test_invalid_signature_length(
    engine,
    domain,
    signature,
):

    instance, _ = engine

    result = issue(instance, domain)

    with pytest.raises(NotarySignatureError):

        recover_signer(
            domain=domain,
            attestation=result.attestation,
            signature=signature,
        )


def test_invalid_recovery_identifier(engine, domain):

    instance, _ = engine

    result = issue(instance, domain)

    invalid = result.signature[:64] + b"\x00"

    with pytest.raises(NotarySignatureError):

        recover_signer(
            domain=domain,
            attestation=result.attestation,
            signature=invalid,
        )


def test_high_s_signature_rejected(engine, domain):

    instance, _ = engine

    result = issue(instance, domain)

    curve_order = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141

    s = int.from_bytes(
        result.signature[32:64],
        "big",
    )

    high_s = curve_order - s

    alternative_v = (
        28 if result.signature[64] == 27 else 27
    )

    malleable_signature = (
        result.signature[:32]
        + high_s.to_bytes(32, "big")
        + bytes([alternative_v])
    )

    with pytest.raises(
        NotarySignatureError,
        match="Invalid signature s",
    ):

        recover_signer(
            domain=domain,
            attestation=result.attestation,
            signature=malleable_signature,
        )


@pytest.mark.parametrize(
    "ttl",
    ["0", "-1", "invalid", "1.5", str(2**256)],
)
def test_invalid_ttl_configuration(monkeypatch, ttl):

    monkeypatch.setenv(
        "NOTARY_PRIVATE_KEY",
        TEST_KEY,
    )

    monkeypatch.setenv(
        "ATTESTATION_TTL_SECONDS",
        ttl,
    )

    with pytest.raises(NotaryConfigurationError):

        NotaryEngine(
            read_active_notary=lambda: TEST_ADDRESS
        )


def test_custom_ttl_configuration(
    monkeypatch,
    domain,
):

    monkeypatch.setenv(
        "NOTARY_PRIVATE_KEY",
        TEST_KEY,
    )

    monkeypatch.setenv(
        "ATTESTATION_TTL_SECONDS",
        "120",
    )

    instance = NotaryEngine(
        read_active_notary=lambda: TEST_ADDRESS
    )

    result = issue(instance, domain)

    assert result.attestation.expiresAt == 1800000120


def test_rotation_blocks_new_signature(
    engine,
    domain,
    monkeypatch,
):

    instance, reader = engine

    instance.validate_startup()

    reader.return_value = SECOND_ADDRESS

    signing = Mock()

    monkeypatch.setattr(
        Account,
        "sign_typed_data",
        signing,
    )

    with pytest.raises(NotaryVerificationError):

        issue(instance, domain)

    signing.assert_not_called()


def test_rpc_failure_blocks_signature(
    engine,
    domain,
    monkeypatch,
):

    instance, reader = engine

    reader.side_effect = TimeoutError()

    signing = Mock()

    monkeypatch.setattr(
        Account,
        "sign_typed_data",
        signing,
    )

    with pytest.raises(NotaryVerificationError):

        issue(instance, domain)

    signing.assert_not_called()


def test_invalid_timestamp_blocks_signature(
    engine,
    domain,
):

    instance, _ = engine

    with pytest.raises(NotaryInputError):

        instance.issue_attestation(
            artifact=make_artifact(),
            provider="0x" + "12" * 20,
            domain=domain,
            blockchain_timestamp=None,
        )


def test_invalid_report_rejected(engine, domain):

    instance, _ = engine

    artifact = ReportArtifact(
        canonical_bytes=b'{"invalid":true}'
    )

    with pytest.raises(NotaryInputError):

        issue(instance, domain, artifact)


def test_noncanonical_report_rejected(engine, domain):

    instance, _ = engine

    original = make_artifact()

    artifact = ReportArtifact(
        canonical_bytes=original.canonical_bytes + b"\n"
    )

    with pytest.raises(NotaryInputError):

        issue(instance, domain, artifact)


def test_unsupported_policy_blocks_signing(
    engine,
    domain,
):

    instance, _ = engine

    artifact = make_artifact(
        policy_version="99"
    )

    with pytest.raises(NotaryInputError):

        issue(instance, domain, artifact)


def test_signing_failure_is_sanitized(
    engine,
    domain,
    monkeypatch,
):

    instance, _ = engine

    monkeypatch.setattr(
        Account,
        "sign_typed_data",
        Mock(
            side_effect=RuntimeError(
                TEST_KEY
            )
        ),
    )

    with pytest.raises(
        NotarySignatureError
    ) as error:

        issue(instance, domain)

    assert TEST_KEY not in str(error.value)

    assert error.value.__suppress_context__ is True


def test_inconsistent_signed_digest_rejected(
    engine,
    domain,
    monkeypatch,
):

    instance, _ = engine

    original_sign = Account.sign_typed_data

    def invalid_sign(*args, **kwargs):

        signed = original_sign(*args, **kwargs)

        return Mock(
            signature=signed.signature,
            message_hash=b"\x00" * 32,
        )

    monkeypatch.setattr(
        Account,
        "sign_typed_data",
        invalid_sign,
    )

    with pytest.raises(
        NotarySignatureError,
        match="Signed digest does not match",
    ):

        issue(instance, domain)

@pytest.fixture
def golden_vector():

    path = (
        Path(__file__).resolve().parents[2]
        / "test-vectors"
        / "attestation_eip712.json"
    )

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def decode_hex(value: str) -> bytes:

    return bytes.fromhex(value[2:])


@pytest.fixture
def golden_models(golden_vector):

    domain_data = dict(golden_vector["domain"])
    message_data = dict(golden_vector["message"])

    domain_data["chainId"] = int(
        domain_data["chainId"]
    )

    for field in (
        "apiId",
        "baselineHash",
        "openApiHash",
        "reportHash",
        "strategyId",
        "nonce",
    ):
        message_data[field] = decode_hex(
            message_data[field]
        )

    for field in (
        "baselineVersion",
        "candidateVersion",
        "policyVersion",
        "expiresAt",
    ):
        message_data[field] = int(
            message_data[field]
        )

    return (
        EIP712Domain(**domain_data),
        Attestation(**message_data),
    )


def test_golden_type_hashes(golden_vector):

    assert keccak(
        text=ATTESTATION_TYPE
    ) == decode_hex(golden_vector["typeHash"])

    assert keccak(
        text=DOMAIN_TYPE
    ) == decode_hex(golden_vector["domainTypeHash"])


def test_golden_eip712_encoding(
    golden_vector,
    golden_models,
):

    domain, attestation = golden_models

    typed_data = build_typed_data(
        domain=domain,
        attestation=attestation,
    )

    encoded = encode_typed_data(
        full_message=typed_data
    )

    assert encoded.version == b"\x01"

    assert encoded.header == decode_hex(
        golden_vector["domainSeparator"]
    )

    assert encoded.body == decode_hex(
        golden_vector["structHash"]
    )


def test_golden_digest(
    golden_vector,
    golden_models,
):

    domain, attestation = golden_models

    digest = calculate_attestation_digest(
        domain=domain,
        attestation=attestation,
    )

    assert digest == decode_hex(
        golden_vector["digest"]
    )


def test_golden_signature_recovery(
    golden_vector,
    golden_models,
):

    domain, attestation = golden_models

    signer = recover_signer(
        domain=domain,
        attestation=attestation,
        signature=decode_hex(
            golden_vector["signature"]
        ),
    )

    assert signer.lower() == golden_vector["signer"].lower()


def test_golden_signing(
    golden_vector,
    golden_models,
    monkeypatch,
):

    domain, attestation = golden_models

    monkeypatch.setenv(
        "NOTARY_PRIVATE_KEY",
        golden_vector["testPrivateKey"],
    )

    monkeypatch.setenv(
        "ATTESTATION_TTL_SECONDS",
        "3600",
    )

    instance = NotaryEngine(
        read_active_notary=lambda: golden_vector["signer"]
    )

    instance.validate_startup()

    result = instance._sign(
        domain=domain,
        attestation=attestation,
    )

    assert result.digest == decode_hex(
        golden_vector["digest"]
    )

    assert result.signer.lower() == golden_vector["signer"].lower()

    assert len(result.signature) == 65

    assert recover_signer(
        domain=domain,
        attestation=attestation,
        signature=result.signature,
    ) == result.signer


@pytest.mark.parametrize(
    "field,value",
    [
        ("apiId", b"\x99" * 32),
        ("provider", "0x" + "34" * 20),
        ("baselineHash", b"\x99" * 32),
        ("openApiHash", b"\x99" * 32),
        ("reportHash", b"\x99" * 32),
        ("hasBreaking", True),
        ("strategyId", b"\x99" * 32),
        ("policyVersion", 2),
        ("nonce", b"\x99" * 32),
        ("expiresAt", 1800003601),
    ],
)
def test_golden_field_tampering(
    golden_vector,
    golden_models,
    field,
    value,
):

    domain, attestation = golden_models

    modified = attestation.model_copy(
        update={field: value}
    )

    digest = calculate_attestation_digest(
        domain=domain,
        attestation=modified,
    )

    assert digest != decode_hex(
        golden_vector["digest"]
    )

    recovered = recover_signer(
        domain=domain,
        attestation=modified,
        signature=decode_hex(
            golden_vector["signature"]
        ),
    )

    assert recovered.lower() != golden_vector["signer"].lower()


@pytest.mark.parametrize(
    "field,value",
    [
        ("baselineVersion", 2),
        ("candidateVersion", 3),
    ],
)
def test_golden_version_tampering_rejected(
    golden_models,
    field,
    value,
):

    domain, attestation = golden_models

    modified = attestation.model_copy(
        update={field: value}
    )

    with pytest.raises(NotaryInputError):

        calculate_attestation_digest(
            domain=domain,
            attestation=modified,
        )


@pytest.mark.parametrize(
    "updates",
    [
        {"chainId": 1},
        {"verifyingContract": "0x" + "cd" * 20},
    ],
)
def test_golden_domain_tampering(
    golden_vector,
    golden_models,
    updates,
):

    domain, attestation = golden_models

    modified_domain = domain.model_copy(
        update=updates
    )

    digest = calculate_attestation_digest(
        domain=modified_domain,
        attestation=attestation,
    )

    assert digest != decode_hex(
        golden_vector["digest"]
    )

    signer = recover_signer(
        domain=modified_domain,
        attestation=attestation,
        signature=decode_hex(
            golden_vector["signature"]
        ),
    )

    assert signer.lower() != golden_vector["signer"].lower()


@pytest.mark.parametrize(
    "updates",
    [
        {"name": "OtherProtocol"},
        {"version": "2"},
    ],
)
def test_invalid_protocol_domain_rejected(
    golden_models,
    updates,
):

    domain, attestation = golden_models

    modified_domain = domain.model_copy(
        update=updates
    )

    with pytest.raises(NotaryInputError):

        calculate_attestation_digest(
            domain=modified_domain,
            attestation=attestation,
        )
