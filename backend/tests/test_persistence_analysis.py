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
    CompatibilityChange,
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
from backend.app.infrastructure.persistence import (
    GovernanceRepository,
)
from backend.app.services.notifier.sources import (
    PublicationSources,
)
from types import SimpleNamespace
from unittest.mock import Mock

from backend.app.infrastructure.persistence import (
    BlockchainEventRepository,
    OutboxRepository,
)

from backend.app.services.notifier.git_publisher import (
    PublicationResult,
)
from backend.app.services.notifier.worker import (
    NotifierWorker,
    WorkerConfig,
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



def make_signed_artifacts(
    environment,
    *,
    changes=(),
    baseline_bytes=BASELINE,
    candidate_bytes=CANDIDATE,
):
    _, storage, deployment_id = environment

    model = build_report(
        identity=ReportIdentity(
            reportVersion="1",
            apiId=API_ID,
        ),
        baseline=SpecificationIdentity(
            version="1",
            openApiHash=digest(baseline_bytes),
        ),
        candidate=SpecificationIdentity(
            version="2",
            openApiHash=digest(candidate_bytes),
        ),
        strategy="BackwardCompatibilityStrategy",
        policy_version="1",
        changes=list(changes),
    )

    report_artifact = serialize_report(model)

    signer = Account.from_key(TEST_KEY).address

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
        canonical_bytes=baseline_bytes,
        expected_sha256=digest(baseline_bytes),
    )

    candidate = storage.store(
        deployment_id=deployment_id,
        artifact_type="OPENAPI",
        canonical_bytes=candidate_bytes,
        expected_sha256=digest(candidate_bytes),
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

def test_i06_analysis_is_readable_by_i10_publication_sources(
    environment,
    prepared,
):
    database, storage, deployment_id = environment

    # The existing I-06 fixture represents a non-breaking
    # compatibility analysis.
    assert prepared.has_breaking is False

    # 1. Persist the real analysis, artifacts and attestation.
    response = persist_analysis_result(
        database,
        reservation=reserve_analysis(environment),
        prepared=prepared,
    )

    # 2. Persist the baseline preparation.
    persist_baseline_result(
        database,
        reservation=reserve_baseline(
            environment,
            str(uuid4()),
        ),
        provider=PROVIDER,
        api_name=API_NAME,
        artifact=prepared.baseline_artifact,
    )

    # 3. Reconstruct the on-chain API and fast-track proposal
    # using the real I-06 repositories.
    creation_tx = digest(b"proposal-created")

    with database.transaction() as conn:
        governance = GovernanceRepository(conn)

        governance.register_api(
            deployment_id=deployment_id,
            api_id=prepared.api_id,
            provider_address=prepared.provider_address,
            api_name=API_NAME,
            latest_approved_version="1",
            latest_approved_hash=prepared.baseline_artifact.sha256,
            registration_tx_hash=digest(b"api-registered"),
            registered_at="1000",
        )

        governance.authorize_release(
            deployment_id=deployment_id,
            api_id=prepared.api_id,
            version="1",
            openapi_hash=prepared.baseline_artifact.sha256,
            proposal_id=None,
            authorization_tx_hash=digest(b"baseline-authorized"),
        )

        # A non-breaking fast-track proposal is already Approved
        # when its creation transaction completes.
        governance.create_proposal(
            deployment_id=deployment_id,
            proposal_id="1",
            api_id=prepared.api_id,
            provider_address=prepared.provider_address,
            baseline_version=prepared.baseline_version,
            baseline_hash=prepared.baseline_artifact.sha256,
            candidate_version=prepared.candidate_version,
            openapi_hash=prepared.candidate_artifact.sha256,
            report_hash=prepared.report_artifact.sha256,
            strategy_id=prepared.strategy_id,
            policy_version=prepared.policy_version,
            has_breaking=False,
            attestation_digest=prepared.attestation_digest,
            notary_signer=prepared.notary_signer,
            correlation_error_code=None,
            state="Approved",
            eligible_consumer_count="0",
            objection_threshold="0",
            objection_count="0",
            created_at_chain="1000",
            deadline="0",
            finalized_at_chain="1000",
            creation_tx_hash=creation_tx,
            finalization_tx_hash=creation_tx,
        )

        governance.correlate_attestation(
            deployment_id=deployment_id,
            proposal_id="1",
            attestation_id=response["attestationId"],
        )

    # 4. I-10 must reconstruct the source from real I-06 data.
    sources = PublicationSources(
        database=database,
        storage=storage,
        deployment_id=deployment_id,
        publisher=None,
        frontend_base_url="http://localhost:5173",
    )

    baseline = sources.baseline(prepared.api_id)
    specification, analysis_id = sources.proposal(1)

    assert analysis_id == response["analysisId"]

    assert baseline.version == 1
    assert baseline.openapi_hash == prepared.baseline_artifact.sha256
    assert baseline.canonical_bytes == BASELINE

    assert specification.proposal_id == 1
    assert specification.version == 2
    assert specification.baseline_version == 1
    assert specification.api_id == prepared.api_id
    assert specification.openapi_hash == (
        prepared.candidate_artifact.sha256
    )
    assert specification.canonical_bytes == CANDIDATE
    assert specification.report_hash == (
        prepared.report_artifact.sha256
    )
    assert specification.attestation_digest == (
        prepared.attestation_digest
    )

    # The I-10 specification must produce the expected Git files.
    files = specification.files()

    assert any(path.endswith("/openapi.json") for path in files)
    assert any(path.endswith("/metadata.json") for path in files)
    assert any(path.endswith("/versions/2.json") for path in files)

    with database.connection() as conn:
        proposal = conn.execute(
            """
            SELECT state, correlation_error_code
            FROM proposals
            WHERE deployment_id = ?
              AND proposal_id = '1'
            """,
            (deployment_id,),
        ).fetchone()

        assert proposal["state"] == "Approved"
        assert proposal["correlation_error_code"] is None

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM proposal_attestations
            WHERE deployment_id = ?
              AND proposal_id = '1'
            """,
            (deployment_id,),
        ).fetchone()[0] == 1

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


    # I-10 requires an already synchronized baseline.
    baseline_commit = "a" * 40
    proposal_commit = "b" * 40

    with database.transaction() as conn:
        outbox = OutboxRepository(conn)

        baseline_publication, inserted = (
            outbox.create_publication(
                deployment_id=deployment_id,
                api_id=prepared.api_id,
                version=1,
                openapi_hash=prepared.baseline_artifact.sha256,
                repository="test/specs",
            )
        )
        assert inserted

        outbox.update_publication(
            deployment_id=deployment_id,
            publication_id=baseline_publication["publication_id"],
            status="BASELINE_PUBLISHED",
            commit_sha=baseline_commit,
        )

        event, inserted = BlockchainEventRepository(
            conn
        ).record(
            deployment_id=deployment_id,
            chain_id=31337,
            contract_address=GOVERNANCE,
            block_number=3,
            block_hash=digest(b"proposal-block"),
            transaction_hash=creation_tx,
            transaction_index=0,
            log_index=0,
            event_name="ProposalCreated",
            event_payload={
                "proposalId": 1,
                "apiId": prepared.api_id,
            },
        )
        assert inserted

        task, inserted = outbox.create_task(
            deployment_id=deployment_id,
            api_id=prepared.api_id,
            proposal_id=1,
            source_event_id=event["event_id"],
            task_type="PUBLISH_PROPOSAL",
        )
        assert inserted
        task_id = task["task_id"]

    # Real SQLite and real PublicationSources.
    # Only the blockchain connection and GitHub are mocked.
    chain = Mock()
    chain.verify_context.return_value = None
    chain.get_chain_id.return_value = 31337
    chain.get_latest_block.return_value = SimpleNamespace(
        timestamp=1000
    )
    chain.manifest = SimpleNamespace(
        chain_id=31337,
        governance=SimpleNamespace(address=GOVERNANCE),
        registry=SimpleNamespace(
            address="0x" + "cd" * 20
        ),
    )

    git = Mock()
    git.git.config.full_name = "test/specs"
    git.publish_proposal.return_value = PublicationResult(
        status="PR_OPEN",
        branch_name=f"proposals/{deployment_id}/1",
        base_commit_sha=baseline_commit,
        commit_sha=proposal_commit,
        pull_request_number=1,
        pull_request_url=(
            "https://github.com/test/specs/pull/1"
        ),
    )

    worker = NotifierWorker(
        database=database,
        chain=chain,
        git=git,
        sources=sources,
        notifications=Mock(),
        smtp=Mock(),
        config=WorkerConfig(
            deployment_id=deployment_id,
        ),
    )

    # Execute the real I-10 worker.
    worker.poll_once()

    # Verify the exact data passed to GitPublisher.
    git.publish_proposal.assert_called_once()

    args, kwargs = git.publish_proposal.call_args

    published_spec = args[0]
    assert published_spec.proposal_id == 1
    assert published_spec.version == 2
    assert published_spec.canonical_bytes == CANDIDATE

    assert kwargs["baseline_commit"] == baseline_commit
    assert kwargs["baseline_spec"].version == 1
    assert kwargs["baseline_spec"].canonical_bytes == BASELINE
    assert "Proposal #1" in kwargs["title"]
    assert "Attestation digest:" in kwargs["body"]

    with database.connection() as conn:
        task = OutboxRepository(conn).get_task(
            deployment_id,
            task_id,
        )

        assert task is not None
        assert task["status"] == "COMPLETED"
        assert task["attempt_count"] == 0
        assert task["last_error_code"] is None

        publication = conn.execute(
            """
            SELECT *
            FROM git_publications
            WHERE deployment_id = ?
              AND proposal_id = '1'
            """,
            (deployment_id,),
        ).fetchone()

        assert publication is not None
        assert publication["status"] == "PR_OPEN"
        assert publication["version"] == "2"
        assert publication["openapi_hash"] == (
            prepared.candidate_artifact.sha256
        )
        assert publication["analysis_id"] == (
            response["analysisId"]
        )
        assert publication["commit_sha"] == proposal_commit
        assert publication["base_commit_sha"] == baseline_commit
        assert publication["pull_request_number"] == 1

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


    # Simulate the finalization event emitted by the
    # same fast-track blockchain transaction.
    with database.transaction() as conn:
        event, inserted = BlockchainEventRepository(
            conn
        ).record(
            deployment_id=deployment_id,
            chain_id=31337,
            contract_address=GOVERNANCE,
            block_number=3,
            block_hash=digest(b"proposal-block"),
            transaction_hash=creation_tx,
            transaction_index=0,
            log_index=2,
            event_name="ProposalFinalized",
            event_payload={
                "proposalId": 1,
                "apiId": prepared.api_id,
                "finalState": 1,
                "objectionCount": 0,
            },
        )

        assert inserted

        finalization_task, inserted = OutboxRepository(
            conn
        ).create_task(
            deployment_id=deployment_id,
            api_id=prepared.api_id,
            proposal_id=1,
            source_event_id=event["event_id"],
            task_type="SYNC_FINALIZATION",
        )

        assert inserted
        finalization_task_id = finalization_task["task_id"]

    merge_commit = "c" * 40

    git.finalize.return_value = PublicationResult(
        status="MERGED",
        branch_name=f"proposals/{deployment_id}/1",
        base_commit_sha=baseline_commit,
        commit_sha=proposal_commit,
        merge_commit_sha=merge_commit,
        pull_request_number=1,
        pull_request_url=(
            "https://github.com/test/specs/pull/1"
        ),
    )

    # The worker must consume the new task.
    worker.poll_once()

    git.finalize.assert_called_once()

    args, kwargs = git.finalize.call_args

    finalized_spec = args[0]
    previous_publication = args[1]

    assert finalized_spec.proposal_id == 1
    assert finalized_spec.version == 2

    assert previous_publication.status == "PR_OPEN"
    assert previous_publication.commit_sha == proposal_commit
    assert previous_publication.base_commit_sha == baseline_commit
    assert previous_publication.pull_request_number == 1

    # No additional proposal publication is allowed.
    git.publish_proposal.assert_called_once()


    with database.connection() as conn:
        task = OutboxRepository(conn).get_task(
            deployment_id,
            finalization_task_id,
        )

        assert task is not None
        assert task["task_type"] == "SYNC_FINALIZATION"
        assert task["status"] == "COMPLETED"
        assert task["attempt_count"] == 0
        assert task["last_error_code"] is None

        publications = conn.execute(
            """
            SELECT *
            FROM git_publications
            WHERE deployment_id = ?
              AND proposal_id = '1'
            """,
            (deployment_id,),
        ).fetchall()

        # The existing publication is updated, not duplicated.
        assert len(publications) == 1

        publication = publications[0]

        assert publication["status"] == "MERGED"
        assert publication["version"] == "2"
        assert publication["commit_sha"] == proposal_commit
        assert publication["merge_commit_sha"] == merge_commit
        assert publication["pull_request_number"] == 1

        tasks = conn.execute(
            """
            SELECT task_type, status
            FROM outbox_tasks
            WHERE deployment_id = ?
            """,
            (deployment_id,),
        ).fetchall()

        assert len(tasks) == 2

        assert {
            (row["task_type"], row["status"])
            for row in tasks
        } == {
            ("PUBLISH_PROPOSAL", "COMPLETED"),
            ("SYNC_FINALIZATION", "COMPLETED"),
        }

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


def test_i06_i10_rejected_closes_pr_real_sqlite(environment):
    database, storage, deployment_id = environment

    breaking_baseline = (
        b'{"openapi":"3.1.0","paths":{'
        b'"/legacy":{"get":{"responses":{'
        b'"200":{"description":"OK"}'
        b'}}}}}'
    )
    breaking_candidate = (
        b'{"openapi":"3.1.0","paths":{}}'
    )

    change = CompatibilityChange(
        ruleId="BC-01",
        type="removed",
        classification="BREAKING",
        location="/paths/~1legacy",
        description="Removed GET /legacy endpoint",
        path="/legacy",
        method="GET",
        requiresReview=True,
    )

    artifacts = make_signed_artifacts(
        environment,
        changes=[change],
        baseline_bytes=breaking_baseline,
        candidate_bytes=breaking_candidate,
    )
    prepared = prepare_signed_analysis(**artifacts)

    assert prepared.has_breaking is True
    assert prepared.breaking_changes == 1

    response = persist_analysis_result(
        database,
        reservation=reserve_analysis(
            environment,
            raw_file=breaking_candidate,
        ),
        prepared=prepared,
    )
    analysis_id = response["analysisId"]

    with database.transaction() as conn:
        governance = GovernanceRepository(conn)

        governance.register_api(
            deployment_id=deployment_id,
            api_id=prepared.api_id,
            provider_address=prepared.provider_address,
            api_name=API_NAME,
            latest_approved_version="1",
            latest_approved_hash=prepared.baseline_artifact.sha256,
            registration_tx_hash=digest(b"rejected-api"),
            registered_at="1000",
        )

        governance.create_proposal(
            deployment_id=deployment_id,
            proposal_id="1",
            api_id=prepared.api_id,
            provider_address=prepared.provider_address,
            baseline_version=prepared.baseline_version,
            baseline_hash=prepared.baseline_artifact.sha256,
            candidate_version=prepared.candidate_version,
            openapi_hash=prepared.candidate_artifact.sha256,
            report_hash=prepared.report_artifact.sha256,
            strategy_id=prepared.strategy_id,
            policy_version=prepared.policy_version,
            has_breaking=True,
            attestation_digest=prepared.attestation_digest,
            notary_signer=prepared.notary_signer,
            correlation_error_code=None,
            state="Pending",
            eligible_consumer_count="1",
            objection_threshold="1",
            objection_count="0",
            created_at_chain="1000",
            deadline="1120",
            finalized_at_chain=None,
            creation_tx_hash=digest(b"rejected-created"),
            finalization_tx_hash=None,
        )

        governance.correlate_attestation(
            deployment_id=deployment_id,
            proposal_id="1",
            attestation_id=response["attestationId"],
        )

    sources = PublicationSources(
        database=database,
        storage=storage,
        deployment_id=deployment_id,
        publisher=None,
        frontend_base_url="http://localhost:5173",
    )

    specification, source_analysis_id = sources.proposal(1)

    assert source_analysis_id == analysis_id
    assert specification.openapi_hash == prepared.candidate_artifact.sha256

    baseline_commit = "a" * 40
    proposal_commit = "b" * 40
    branch = f"proposals/{deployment_id}/1"
    pr_url = "https://github.com/test/specs/pull/1"

    with database.transaction() as conn:
        governance = GovernanceRepository(conn)

        governance.record_objection(
            deployment_id=deployment_id,
            proposal_id="1",
            consumer_address=ADMIN,
            transaction_hash=digest(b"rejected-objection"),
            block_number="4",
            transaction_index=0,
            log_index=0,
            submitted_at_chain="1100",
        )

        governance.update_proposal(
            deployment_id=deployment_id,
            proposal_id="1",
            state="Rejected",
            objection_count="1",
            finalized_at_chain="1200",
            finalization_tx_hash=digest(b"rejected-finalized"),
        )

        outbox = OutboxRepository(conn)

        publication, inserted = outbox.create_publication(
            deployment_id=deployment_id,
            api_id=prepared.api_id,
            proposal_id=1,
            version=2,
            openapi_hash=prepared.candidate_artifact.sha256,
            repository="test/specs",
            analysis_id=analysis_id,
        )
        assert inserted
        publication_id = publication["publication_id"]

        outbox.update_publication(
            deployment_id=deployment_id,
            publication_id=publication_id,
            status="PR_OPEN",
            branch_name=branch,
            base_commit_sha=baseline_commit,
            commit_sha=proposal_commit,
            pull_request_number=1,
            pull_request_url=pr_url,
        )

        event, inserted = BlockchainEventRepository(conn).record(
            deployment_id=deployment_id,
            chain_id=31337,
            contract_address=GOVERNANCE,
            block_number=5,
            block_hash=digest(b"rejected-block"),
            transaction_hash=digest(b"rejected-finalized"),
            transaction_index=0,
            log_index=0,
            event_name="ProposalFinalized",
            event_payload={
                "proposalId": 1,
                "apiId": prepared.api_id,
                "finalState": 2,
                "objectionCount": 1,
            },
        )
        assert inserted

        task, inserted = outbox.create_task(
            deployment_id=deployment_id,
            api_id=prepared.api_id,
            proposal_id=1,
            source_event_id=event["event_id"],
            task_type="SYNC_FINALIZATION",
        )
        assert inserted
        task_id = task["task_id"]

    chain = Mock()
    chain.verify_context.return_value = None
    chain.get_chain_id.return_value = 31337
    chain.get_latest_block.return_value = SimpleNamespace(
        timestamp=1201
    )
    chain.manifest = SimpleNamespace(
        chain_id=31337,
        governance=SimpleNamespace(address=GOVERNANCE),
        registry=SimpleNamespace(address="0x" + "cd" * 20),
    )

    git = Mock()
    git.git.config.full_name = "test/specs"
    git.finalize.return_value = PublicationResult(
        status="CLOSED",
        branch_name=branch,
        base_commit_sha=baseline_commit,
        commit_sha=proposal_commit,
        pull_request_number=1,
        pull_request_url=pr_url,
    )

    worker = NotifierWorker(
        database=database,
        chain=chain,
        git=git,
        sources=sources,
        notifications=Mock(),
        smtp=Mock(),
        config=WorkerConfig(
            deployment_id=deployment_id,
        ),
    )

    worker.poll_once()

    git.finalize.assert_called_once()
    finalized_spec, previous_publication = git.finalize.call_args.args

    assert finalized_spec.proposal_id == 1
    assert previous_publication.status == "PR_OPEN"
    assert previous_publication.commit_sha == proposal_commit
    assert previous_publication.pull_request_number == 1

    git.publish_proposal.assert_not_called()
    git.publish_baseline.assert_not_called()

    with database.connection() as conn:
        task = OutboxRepository(conn).get_task(
            deployment_id,
            task_id,
        )
        assert task["status"] == "COMPLETED"
        assert task["attempt_count"] == 0
        assert task["last_error_code"] is None

        publication = OutboxRepository(conn).get_publication(
            deployment_id,
            publication_id,
        )
        assert publication["status"] == "CLOSED"
        assert publication["analysis_id"] == analysis_id
        assert publication["commit_sha"] == proposal_commit
        assert publication["merge_commit_sha"] is None
        assert publication["pull_request_number"] == 1

        proposal = conn.execute(
            "SELECT state, objection_count FROM proposals "
            "WHERE deployment_id=? AND proposal_id='1'",
            (deployment_id,),
        ).fetchone()
        assert proposal["state"] == "Rejected"
        assert proposal["objection_count"] == "1"

        api = conn.execute(
            "SELECT latest_approved_version, latest_approved_hash "
            "FROM apis WHERE deployment_id=? AND api_id=?",
            (deployment_id, prepared.api_id),
        ).fetchone()
        assert api["latest_approved_version"] == "1"
        assert api["latest_approved_hash"] == prepared.baseline_artifact.sha256

        assert conn.execute(
            "SELECT COUNT(*) FROM authorized_releases "
            "WHERE deployment_id=? AND api_id=? AND version='2'",
            (deployment_id, prepared.api_id),
        ).fetchone()[0] == 0

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []
