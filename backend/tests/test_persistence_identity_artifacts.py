import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4
import pytest
from backend.app.infrastructure.persistence import (
    Database,
    DeploymentRepository,
    IdentityRepository,
    IdentityError,
    ArtifactStorage,
    ArtifactRepository,
    ArtifactIntegrityError,
    ArtifactUnavailableError,
    PersistenceError,
)


WALLET = "0x" + "12" * 20

CANONICAL_BYTES = b'{"openapi":"3.1.0"}'

ARTIFACT_HASH = (
    "0x" + hashlib.sha256(
        CANONICAL_BYTES
    ).hexdigest()
)


@pytest.fixture
def environment(tmp_path):

    database = Database(
        tmp_path / "contractchain.db"
    )

    database.initialize()

    storage = ArtifactStorage(
        tmp_path / "artifacts"
    )

    deployment_id = str(uuid4())

    with database.transaction() as connection:

        DeploymentRepository(connection).create(
            deployment_id=deployment_id,
            chain_id=31337,
            governance_address="0x" + "ab" * 20,
            registry_address="0x" + "cd" * 20,
            governance_deployment_block=2,
            registry_deployment_block=1,
            governance_deployment_tx_hash=b"\x11" * 32,
            registry_deployment_tx_hash=b"\x22" * 32,
            governance_deployment_block_hash=b"\x33" * 32,
            registry_deployment_block_hash=b"\x44" * 32,
        )

        IdentityRepository(
            connection
        ).create_organization(
            WALLET,
            "Test Organization",
        )

    return database, storage, deployment_id


def store_artifact(
    environment,
    artifact_type="OPENAPI",
):

    _, storage, deployment_id = environment

    return storage.store(
        deployment_id=deployment_id,
        artifact_type=artifact_type,
        canonical_bytes=CANONICAL_BYTES,
        expected_sha256=ARTIFACT_HASH,
    )


def test_organization_identity(environment):

    database, _, _ = environment

    with database.connection() as connection:

        row = IdentityRepository(
            connection
        ).get_organization(WALLET)

        assert row["wallet_address"] == WALLET

        assert row["display_name"] == (
            "Test Organization"
        )

        assert "role" not in row.keys()


def test_duplicate_organization_rejected(environment):

    database, _, _ = environment

    with pytest.raises(sqlite3.IntegrityError):

        with database.transaction() as connection:

            IdentityRepository(
                connection
            ).create_organization(
                WALLET,
                "Duplicate",
            )


def test_credential_hash_only(environment):

    database, _, _ = environment

    with database.transaction() as connection:

        credential = IdentityRepository(
            connection
        ).issue_credential(WALLET)

    assert len(credential.api_key) == 43

    assert credential.api_key not in repr(
        credential
    )

    with database.connection() as connection:

        row = connection.execute(
            "SELECT * FROM api_credentials"
        ).fetchone()

        expected_hash = (
            "0x" + hashlib.sha256(
                credential.api_key.encode("ascii")
            ).hexdigest()
        )

        assert row["api_key_hash"] == expected_hash

        assert credential.api_key not in str(
            tuple(row)
        )


def test_multiple_credentials_and_selective_revocation(
    environment,
):

    database, _, _ = environment

    with database.transaction() as connection:

        repository = IdentityRepository(connection)

        first = repository.issue_credential(WALLET)

        second = repository.issue_credential(WALLET)

    assert first.api_key != second.api_key

    with database.connection() as connection:

        repository = IdentityRepository(connection)

        assert repository.authenticate(
            first.api_key
        )["wallet_address"] == WALLET

        assert repository.authenticate(
            second.api_key
        )["wallet_address"] == WALLET

    with database.transaction() as connection:

        repository = IdentityRepository(connection)

        assert repository.revoke_credential(
            first.credential_id
        ) is True

        assert repository.revoke_credential(
            first.credential_id
        ) is False

    with database.connection() as connection:

        repository = IdentityRepository(connection)

        assert repository.authenticate(
            first.api_key
        ) is None

        assert repository.authenticate(
            second.api_key
        ) is not None


@pytest.mark.parametrize("api_key", [
    "",
    None,
    "invalid",
    "A" * 43,
])
def test_invalid_or_unknown_credential(
    environment,
    api_key,
):

    database, _, _ = environment

    with database.connection() as connection:

        assert IdentityRepository(
            connection
        ).authenticate(api_key) is None


def test_credential_rollback(environment):

    database, _, _ = environment

    with pytest.raises(RuntimeError):

        with database.transaction() as connection:

            credential = IdentityRepository(
                connection
            ).issue_credential(WALLET)

            raise RuntimeError("Simulated failure")

    with database.connection() as connection:

        assert IdentityRepository(
            connection
        ).authenticate(
            credential.api_key
        ) is None


def test_contact_replacement_preserves_history(
    environment,
):

    database, _, _ = environment

    with database.transaction() as connection:

        repository = IdentityRepository(connection)

        first = repository.replace_contact(
            WALLET,
            "first@example.com",
        )

        second = repository.replace_contact(
            WALLET,
            "second@example.com",
        )

        assert first["contact_id"] != second["contact_id"]

        active = repository.get_active_contact(
            WALLET
        )

        assert active["email"] == "second@example.com"

        rows = connection.execute(
            """
            SELECT *
            FROM organization_contacts
            WHERE wallet_address = ?
            """,
            (WALLET,),
        ).fetchall()

        assert len(rows) == 2

        assert sum(
            row["is_active"] for row in rows
        ) == 1


def test_contact_replacement_rollback(environment):

    database, _, _ = environment

    with database.transaction() as connection:

        IdentityRepository(
            connection
        ).replace_contact(
            WALLET,
            "original@example.com",
        )

    with pytest.raises(RuntimeError):

        with database.transaction() as connection:

            IdentityRepository(
                connection
            ).replace_contact(
                WALLET,
                "replacement@example.com",
            )

            raise RuntimeError("Simulated failure")

    with database.connection() as connection:

        contact = IdentityRepository(
            connection
        ).get_active_contact(WALLET)

        assert contact["email"] == (
            "original@example.com"
        )


def test_contact_deactivation(environment):

    database, _, _ = environment

    with database.transaction() as connection:

        repository = IdentityRepository(connection)

        repository.replace_contact(
            WALLET,
            "contact@example.com",
        )

        assert repository.deactivate_contact(
            WALLET
        ) is True

        assert repository.get_active_contact(
            WALLET
        ) is None


@pytest.mark.parametrize("email", [
    "",
    "invalid",
    "a@example.com\nBcc: other@example.com",
    "a@@example.com",
])
def test_invalid_contact_rejected(environment, email):

    database, _, _ = environment

    with pytest.raises(IdentityError):

        with database.transaction() as connection:

            IdentityRepository(
                connection
            ).replace_contact(
                WALLET,
                email,
            )


def test_artifact_roundtrip(environment):

    _, storage, deployment_id = environment

    artifact = store_artifact(environment)

    assert artifact.relative_path == (
        f"{deployment_id}/openapi/"
        f"{ARTIFACT_HASH[2:]}.json"
    )

    assert artifact.size_bytes == len(
        CANONICAL_BYTES
    )

    assert storage.read(
        artifact,
        expected_sha256=ARTIFACT_HASH,
    ) == CANONICAL_BYTES


def test_artifact_deduplication(environment):

    database, storage, _ = environment

    first = store_artifact(environment)

    second = store_artifact(environment)

    assert first == second

    with database.transaction() as connection:

        repository = ArtifactRepository(connection)

        first_row = repository.register(first)

        second_row = repository.register(second)

        assert first_row["artifact_id"] == (
            second_row["artifact_id"]
        )

        assert connection.execute(
            "SELECT COUNT(*) FROM artifacts"
        ).fetchone()[0] == 1

    assert len(
        list(storage.root.rglob("*.json"))
    ) == 1


def test_artifact_types_are_separate(environment):

    first = store_artifact(
        environment,
        "OPENAPI",
    )

    second = store_artifact(
        environment,
        "REPORT",
    )

    assert first.sha256 == second.sha256

    assert first.relative_path != second.relative_path


def test_concurrent_artifact_publication(environment):

    _, storage, _ = environment

    with ThreadPoolExecutor(max_workers=5) as executor:

        artifacts = list(
            executor.map(
                lambda _: store_artifact(environment),
                range(20),
            )
        )

    assert all(
        item == artifacts[0]
        for item in artifacts
    )

    assert len(
        list(storage.root.rglob("*.json"))
    ) == 1

    assert list(
        storage.root.rglob("*.tmp")
    ) == []


def test_wrong_expected_hash_rejected(environment):

    _, storage, deployment_id = environment

    with pytest.raises(ArtifactIntegrityError):

        storage.store(
            deployment_id=deployment_id,
            artifact_type="OPENAPI",
            canonical_bytes=CANONICAL_BYTES,
            expected_sha256="0x" + "00" * 32,
        )


def test_missing_artifact(environment):

    _, storage, _ = environment

    artifact = store_artifact(environment)

    path = storage.root / artifact.relative_path

    path.unlink()

    with pytest.raises(ArtifactUnavailableError):

        storage.read(
            artifact,
            expected_sha256=ARTIFACT_HASH,
        )


def test_corrupted_artifact_rejected_without_overwrite(
    environment,
):

    _, storage, _ = environment

    artifact = store_artifact(environment)

    path = storage.root / artifact.relative_path

    corrupted = b"X" * artifact.size_bytes

    path.write_bytes(corrupted)

    with pytest.raises(ArtifactIntegrityError):

        storage.read(
            artifact,
            expected_sha256=ARTIFACT_HASH,
        )

    with pytest.raises(ArtifactIntegrityError):

        store_artifact(environment)

    assert path.read_bytes() == corrupted


def test_artifact_path_traversal_rejected(environment):

    artifact = store_artifact(environment)

    with pytest.raises(ArtifactIntegrityError):

        replace(
            artifact,
            relative_path="../../outside.json",
        )


def test_artifact_symlink_rejected(environment, tmp_path):

    _, storage, _ = environment

    artifact = store_artifact(environment)

    path = storage.root / artifact.relative_path

    outside = tmp_path / "outside.json"

    outside.write_bytes(CANONICAL_BYTES)

    path.unlink()

    try:
        path.symlink_to(outside)

    except OSError:

        pytest.skip(
            "Symbolic link creation unavailable"
        )

    with pytest.raises(ArtifactIntegrityError):

        storage.read(
            artifact,
            expected_sha256=ARTIFACT_HASH,
        )


def test_artifact_registration_requires_transaction(
    environment,
):

    database, _, _ = environment

    artifact = store_artifact(environment)

    with database.connection() as connection:

        with pytest.raises(PersistenceError):

            ArtifactRepository(
                connection
            ).register(artifact)


def test_artifact_rollback_leaves_only_orphan_file(
    environment,
):

    database, storage, _ = environment

    artifact = store_artifact(environment)

    with pytest.raises(RuntimeError):

        with database.transaction() as connection:

            ArtifactRepository(
                connection
            ).register(artifact)

            raise RuntimeError("Simulated failure")

    with database.connection() as connection:

        assert connection.execute(
            "SELECT COUNT(*) FROM artifacts"
        ).fetchone()[0] == 0

    assert storage.read(
        artifact,
        expected_sha256=ARTIFACT_HASH,
    ) == CANONICAL_BYTES


def test_cross_deployment_artifact_rejected(environment):

    database, storage, _ = environment

    artifact = storage.store(
        deployment_id=str(uuid4()),
        artifact_type="OPENAPI",
        canonical_bytes=CANONICAL_BYTES,
        expected_sha256=ARTIFACT_HASH,
    )

    with pytest.raises(ArtifactIntegrityError):

        with database.transaction() as connection:

            ArtifactRepository(
                connection
            ).register(artifact)


def test_artifact_metadata_lookup(environment):

    database, _, deployment_id = environment

    artifact = store_artifact(environment)

    with database.transaction() as connection:

        row = ArtifactRepository(
            connection
        ).register(artifact)

        artifact_id = row["artifact_id"]

    with database.connection() as connection:

        repository = ArtifactRepository(connection)

        assert repository.get(
            deployment_id=deployment_id,
            artifact_id=artifact_id,
        )["sha256"] == ARTIFACT_HASH

        assert repository.get(
            deployment_id=str(uuid4()),
            artifact_id=artifact_id,
        ) is None
