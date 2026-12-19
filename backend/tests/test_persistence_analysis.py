import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4
import pytest
from eth_account import Account
from backend.app.schemas.compatibility import (
    ReportIdentity,
    SpecificationIdentity,
)
from backend.app.services.compatibility.report import (
    build_report,
    serialize_report,
)
from backend.app.services.notary import (
    EIP712Domain,
    NotaryEngine,
)
from backend.app.infrastructure.persistence import (
    Database,
    DeploymentRepository,
    IdentityRepository,
    ArtifactStorage,
    BaselinePreparationRepository,
    AnalysisRepository,
    AttestationRepository,
    IdempotencyRepository,
    AnalysisPersistenceError,
    IdempotencyError,
    IdempotencyKeyReusedError,
    RequestInProgressError,
    StaleAttemptError,
    BASELINE_SCOPE,
    compute_api_id,
    analysis_scope,
    request_fingerprint,
    prepare_signed_analysis,
    persist_baseline_result,
    persist_analysis_result,
)


PROVIDER = "0x" + "12" * 20
ADMIN = "0x" + "34" * 20

GOVERNANCE = "0x" + "ab" * 20

API_NAME = "payments-api"

API_ID = compute_api_id(
    PROVIDER,
    API_NAME,
)

TEST_KEY = "0x" + "00" * 31 + "01"

BASELINE = b'{"openapi":"3.1.0","paths":{}}'

CANDIDATE = (
    b'{"openapi":"3.1.0",'
    b'"paths":{},"servers":[]}'
)


def digest(data):

    return "0x" + hashlib.sha256(
        data
    ).hexdigest()


@pytest.fixture
def environment(tmp_path, monkeypatch):

    monkeypatch.setenv(
        "NOTARY_PRIVATE_KEY",
        TEST_KEY,
    )

    monkeypatch.setenv(
        "ATTESTATION_TTL_SECONDS",
        "3600",
    )

    database = Database(
        tmp_path / "contractchain.db"
    )

    database.initialize()

    deployment_id = str(uuid4())

    storage = ArtifactStorage(
        tmp_path / "artifacts"
    )

    with database.transaction() as connection:

        DeploymentRepository(connection).create(
            deployment_id=deployment_id,
            chain_id=31337,
            governance_address=GOVERNANCE,
            registry_address="0x" + "cd" * 20,
            governance_deployment_block=2,
            registry_deployment_block=1,
            governance_deployment_tx_hash=b"\x11" * 32,
            registry_deployment_tx_hash=b"\x22" * 32,
            governance_deployment_block_hash=b"\x33" * 32,
            registry_deployment_block_hash=b"\x44" * 32,
        )

        identities = IdentityRepository(
            connection
        )

        identities.create_organization(
            PROVIDER,
            "Provider",
        )

        identities.create_organization(
            ADMIN,
            "Administrator",
        )

    return database, storage, deployment_id


def reserve_analysis(
    environment,
    *,
    key=None,
    raw_file=CANDIDATE,
):

    database, _, deployment_id = environment

    scope = analysis_scope(API_ID)

    fingerprint = request_fingerprint(
        scope=scope,
        fields={
            "apiId": API_ID,
            "candidateVersion": "2",
        },
        raw_file=raw_file,
    )

    with database.transaction() as connection:

        return IdempotencyRepository(
            connection
        ).reserve(
            deployment_id=deployment_id,
            wallet_address=PROVIDER,
            scope=scope,
            idempotency_key=key or str(uuid4()),
            fingerprint=fingerprint,
        )


def reserve_baseline(environment, key):

    database, _, deployment_id = environment

    fingerprint = request_fingerprint(
        scope=BASELINE_SCOPE,
        fields={
            "provider": PROVIDER,
            "apiName": API_NAME,
        },
        raw_file=BASELINE,
    )

    with database.transaction() as connection:

        return IdempotencyRepository(
            connection
        ).reserve(
            deployment_id=deployment_id,
            wallet_address=ADMIN,
            scope=BASELINE_SCOPE,
            idempotency_key=key,
            fingerprint=fingerprint,
        )


def make_signed_artifacts(environment):

    _, storage, deployment_id = environment

    model = build_report(
        identity=ReportIdentity(
            reportVersion="1",
            apiId=API_ID,
        ),
        baseline=SpecificationIdentity(
            version="1",
            openApiHash=digest(BASELINE),
        ),
        candidate=SpecificationIdentity(
            version="2",
            openApiHash=digest(CANDIDATE),
        ),
        strategy="BackwardCompatibilityStrategy",
        policy_version="1",
        changes=[],
    )

    report_artifact = serialize_report(model)

    signer = Account.from_key(
        TEST_KEY
    ).address

    engine = NotaryEngine(
        read_active_notary=lambda: signer
    )

    signed = engine.issue_attestation(
        artifact=report_artifact,
        provider=PROVIDER,
        domain=EIP712Domain(
            chainId=31337,
            verifyingContract=GOVERNANCE,
        ),
        blockchain_timestamp=1800000000,
    )

    baseline = storage.store(
        deployment_id=deployment_id,
        artifact_type="OPENAPI",
        canonical_bytes=BASELINE,
        expected_sha256=digest(BASELINE),
    )

    candidate = storage.store(
        deployment_id=deployment_id,
        artifact_type="OPENAPI",
        canonical_bytes=CANDIDATE,
        expected_sha256=digest(CANDIDATE),
    )

    report = storage.store(
        deployment_id=deployment_id,
        artifact_type="REPORT",
        canonical_bytes=report_artifact.canonical_bytes,
        expected_sha256=report_artifact.report_hash,
    )

    return {
        "report_artifact": report_artifact,
        "signed": signed,
        "baseline": baseline,
        "candidate": candidate,
        "report": report,
    }


@pytest.fixture
def prepared(environment):

    return prepare_signed_analysis(
        **make_signed_artifacts(environment)
    )

def test_baseline_preparation_without_registered_api(
    environment,
):

    database, storage, deployment_id = environment

    key = str(uuid4())

    reservation = reserve_baseline(
        environment,
        key,
    )

    artifact = storage.store(
        deployment_id=deployment_id,
        artifact_type="OPENAPI",
        canonical_bytes=BASELINE,
        expected_sha256=digest(BASELINE),
    )

    response = persist_baseline_result(
        database,
        reservation=reservation,
        provider=PROVIDER,
        api_name=API_NAME,
        artifact=artifact,
    )

    assert response["apiId"] == API_ID

    assert response["baselineVersion"] == "1"

    assert response["baselineHash"] == digest(
        BASELINE
    )

    with database.connection() as connection:

        assert connection.execute(
            "SELECT COUNT(*) FROM apis"
        ).fetchone()[0] == 0

        row = BaselinePreparationRepository(
            connection
        ).get(
            deployment_id,
            response["preparationId"],
        )

        assert row["prepared_by"] == ADMIN

    replay = reserve_baseline(
        environment,
        key,
    )

    assert replay.replay is True

    assert replay.response() == response


def test_atomic_analysis_publication(
    environment,
    prepared,
):

    database, _, deployment_id = environment

    reservation = reserve_analysis(environment)

    response = persist_analysis_result(
        database,
        reservation=reservation,
        prepared=prepared,
    )

    with database.connection() as connection:

        analysis = AnalysisRepository(
            connection
        ).get(
            deployment_id,
            response["analysisId"],
        )

        attestation = AttestationRepository(
            connection
        ).get(
            deployment_id,
            response["attestationId"],
        )

        assert analysis is not None

        assert attestation["analysis_id"] == (
            analysis["analysis_id"]
        )

        assert attestation["attestation_digest"] == (
            prepared.attestation_digest
        )

        assert connection.execute(
            "SELECT COUNT(*) FROM artifacts"
        ).fetchone()[0] == 3

        assert connection.execute(
            """
            SELECT status
            FROM idempotency_requests
            """
        ).fetchone()[0] == "COMPLETED"

        assert connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


def test_exact_attestation_representation(
    environment,
    prepared,
):

    database, _, deployment_id = environment

    response = persist_analysis_result(
        database,
        reservation=reserve_analysis(environment),
        prepared=prepared,
    )

    assert len(response["attestation"]) == 12

    assert len(response["domain"]) == 4

    assert response["attestation"]["candidateVersion"] == "2"

    assert response["domain"]["chainId"] == "31337"

    assert len(response["signature"]) == 132

    assert len(response["attestationDigest"]) == 66

    with database.connection() as connection:

        repository = AttestationRepository(
            connection
        )

        historical = repository.response(
            deployment_id,
            response["attestationId"],
            include_analysis=True,
        )

        assert historical == response

        assert repository.find_by_digest(
            deployment_id,
            prepared.attestation_digest,
        )["attestation_id"] == response["attestationId"]


@pytest.mark.parametrize(
    "change",
    [
        "wrong_digest",
        "wrong_signer",
        "wrong_artifact_type",
        "cross_deployment",
        "modified_payload",
    ],
)
def test_inconsistent_signed_analysis_rejected(
    environment,
    change,
):

    data = make_signed_artifacts(
        environment
    )

    signed = data["signed"]

    if change == "wrong_digest":

        data["signed"] = replace(
            signed,
            digest=b"\x00" * 32,
        )

    elif change == "wrong_signer":

        data["signed"] = replace(
            signed,
            signer=ADMIN,
        )

    elif change == "wrong_artifact_type":

        data["report"] = data["baseline"]

    elif change == "cross_deployment":

        data["candidate"] = replace(
            data["candidate"],
            deployment_id=(
                new_id := str(uuid4())
            ),
            relative_path=(
                f"{new_id}/openapi/"
                f"{data['candidate'].sha256[2:]}.json"
            ),
        )

    else:

        data["signed"] = replace(
            signed,
            attestation=signed.attestation.model_copy(
                update={"hasBreaking": True}
            ),
        )

    with pytest.raises(AnalysisPersistenceError):

        prepare_signed_analysis(**data)


def test_second_attestation_for_same_analysis_rejected(
    environment,
    prepared,
):

    database, _, _ = environment

    response = persist_analysis_result(
        database,
        reservation=reserve_analysis(environment),
        prepared=prepared,
    )

    second = prepare_signed_analysis(
        **make_signed_artifacts(environment)
    )

    with pytest.raises(sqlite3.IntegrityError):

        with database.transaction() as connection:

            AttestationRepository(connection).create(
                second,
                analysis_id=response["analysisId"],
            )


def test_duplicate_nonce_rolls_back_analysis(
    environment,
    prepared,
):

    database, _, _ = environment

    persist_analysis_result(
        database,
        reservation=reserve_analysis(environment),
        prepared=prepared,
    )

    second = reserve_analysis(environment)

    with pytest.raises(sqlite3.IntegrityError):

        persist_analysis_result(
            database,
            reservation=second,
            prepared=prepared,
        )

    with database.connection() as connection:

        for table in ("analyses", "attestations"):

            assert connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0] == 1

    with database.transaction() as connection:

        assert IdempotencyRepository(
            connection
        ).fail(second) is True


def test_distinct_analyses_share_report(
    environment,
    prepared,
):

    database, _, _ = environment

    first = persist_analysis_result(
        database,
        reservation=reserve_analysis(environment),
        prepared=prepared,
    )

    second_prepared = prepare_signed_analysis(
        **make_signed_artifacts(environment)
    )

    second = persist_analysis_result(
        database,
        reservation=reserve_analysis(environment),
        prepared=second_prepared,
    )

    assert first["analysisId"] != second["analysisId"]

    assert first["attestationId"] != second["attestationId"]

    assert (
        first["attestation"]["nonce"]
        != second["attestation"]["nonce"]
    )

    assert (
        first["attestation"]["reportHash"]
        == second["attestation"]["reportHash"]
    )

    with database.connection() as connection:

        assert connection.execute(
            "SELECT COUNT(*) FROM artifacts"
        ).fetchone()[0] == 3

def test_fingerprint_is_deterministic():

    scope = analysis_scope(API_ID)

    first = request_fingerprint(
        scope=scope,
        fields={
            "apiId": API_ID,
            "candidateVersion": "2",
        },
        raw_file=CANDIDATE,
    )

    second = request_fingerprint(
        scope=scope,
        fields={
            "candidateVersion": 2,
            "apiId": API_ID,
        },
        raw_file=CANDIDATE,
    )

    assert first == second


def test_fingerprint_depends_on_original_bytes():

    fields = {
        "apiId": API_ID,
        "candidateVersion": "2",
    }

    scope = analysis_scope(API_ID)

    assert request_fingerprint(
        scope=scope,
        fields=fields,
        raw_file=CANDIDATE,
    ) != request_fingerprint(
        scope=scope,
        fields=fields,
        raw_file=CANDIDATE + b"\n",
    )


def test_idempotency_key_reuse_conflict(environment):

    key = str(uuid4())

    reserve_analysis(
        environment,
        key=key,
    )

    with pytest.raises(IdempotencyKeyReusedError):

        reserve_analysis(
            environment,
            key=key,
            raw_file=b"different input",
        )


def test_active_request_cannot_be_reserved_twice(
    environment,
):

    key = str(uuid4())

    reserve_analysis(
        environment,
        key=key,
    )

    with pytest.raises(RequestInProgressError):

        reserve_analysis(
            environment,
            key=key,
        )


def test_completed_request_replays_original_response(
    environment,
    prepared,
):

    database, _, _ = environment

    key = str(uuid4())

    reservation = reserve_analysis(
        environment,
        key=key,
    )

    original = persist_analysis_result(
        database,
        reservation=reservation,
        prepared=prepared,
    )

    replay = reserve_analysis(
        environment,
        key=key,
    )

    assert replay.replay is True

    assert replay.attempt_token is None

    assert replay.response() == original

    with database.connection() as connection:

        assert connection.execute(
            "SELECT COUNT(*) FROM analyses"
        ).fetchone()[0] == 1

        assert connection.execute(
            "SELECT COUNT(*) FROM attestations"
        ).fetchone()[0] == 1


def test_failed_attempt_receives_new_token(
    environment,
):

    database, _, _ = environment

    key = str(uuid4())

    first = reserve_analysis(
        environment,
        key=key,
    )

    with database.transaction() as connection:

        repository = IdempotencyRepository(
            connection
        )

        assert repository.fail(first) is True

    second = reserve_analysis(
        environment,
        key=key,
    )

    assert first.request_id == second.request_id

    assert first.attempt_token != second.attempt_token

    with database.transaction() as connection:

        repository = IdempotencyRepository(
            connection
        )

        assert repository.fail(first) is False

        with pytest.raises(StaleAttemptError):

            repository.require_attempt(first)


def test_stale_attempt_cannot_publish(
    environment,
    prepared,
):

    database, _, _ = environment

    key = str(uuid4())

    first = reserve_analysis(
        environment,
        key=key,
    )

    with database.transaction() as connection:

        IdempotencyRepository(connection).fail(
            first
        )

    second = reserve_analysis(
        environment,
        key=key,
    )

    with pytest.raises(StaleAttemptError):

        persist_analysis_result(
            database,
            reservation=first,
            prepared=prepared,
        )

    persist_analysis_result(
        database,
        reservation=second,
        prepared=prepared,
    )

    with database.connection() as connection:

        assert connection.execute(
            "SELECT COUNT(*) FROM analyses"
        ).fetchone()[0] == 1


def test_completed_attempt_cannot_fail(
    environment,
    prepared,
):

    database, _, _ = environment

    reservation = reserve_analysis(environment)

    persist_analysis_result(
        database,
        reservation=reservation,
        prepared=prepared,
    )

    with database.transaction() as connection:

        assert IdempotencyRepository(
            connection
        ).fail(reservation) is False


def test_interrupted_request_recovery(environment):

    database, _, deployment_id = environment

    key = str(uuid4())

    first = reserve_analysis(
        environment,
        key=key,
    )

    with database.transaction() as connection:

        repository = IdempotencyRepository(
            connection
        )

        with pytest.raises(IdempotencyError):

            repository.recover_interrupted(
                deployment_id,
                previous_process_stopped=False,
            )

        assert repository.recover_interrupted(
            deployment_id,
            previous_process_stopped=True,
        ) == 1

    second = reserve_analysis(
        environment,
        key=key,
    )

    assert first.request_id == second.request_id

    assert first.attempt_token != second.attempt_token


def test_concurrent_reservations(environment):

    key = str(uuid4())

    def attempt(_):

        try:

            reserve_analysis(
                environment,
                key=key,
            )

            return "ACQUIRED"

        except RequestInProgressError:

            return "IN_PROGRESS"

    with ThreadPoolExecutor(max_workers=5) as executor:

        results = list(
            executor.map(attempt, range(5))
        )

    assert results.count("ACQUIRED") == 1

    assert results.count("IN_PROGRESS") == 4


def test_publication_failure_rolls_back_all_rows(
    environment,
    prepared,
    monkeypatch,
):

    database, _, _ = environment

    reservation = reserve_analysis(environment)

    def simulate_failure(*args, **kwargs):

        raise RuntimeError(
            "Simulated completion failure"
        )

    monkeypatch.setattr(
        IdempotencyRepository,
        "complete",
        simulate_failure,
    )

    with pytest.raises(RuntimeError):

        persist_analysis_result(
            database,
            reservation=reservation,
            prepared=prepared,
        )

    with database.connection() as connection:

        for table in (
            "analyses",
            "attestations",
            "artifacts",
        ):

            assert connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0] == 0

        assert connection.execute(
            """
            SELECT status
            FROM idempotency_requests
            """
        ).fetchone()[0] == "IN_PROGRESS"
