
import sqlite3
from uuid import uuid4
import pytest
from backend.app.infrastructure.persistence import (
    ArtifactRepository,
    ArtifactStorage,
    Database,
    DeploymentRepository,
)
from backend.app.infrastructure.persistence.recovery import (
    RecoveryError,
    create_backup,
    recover_interrupted,
    restore_backup,
    verify_backup,
    verify_live,
)


GOVERNANCE = "0x" + "ab" * 20
REGISTRY = "0x" + "cd" * 20


def digest(number):
    return "0x" + f"{number:064x}"


@pytest.fixture
def environment(tmp_path):
    database = Database(tmp_path / "live.db")
    database.initialize()

    storage = ArtifactStorage(tmp_path / "artifacts")
    deployment_id = str(uuid4())

    with database.transaction() as connection:
        DeploymentRepository(connection).create(
            deployment_id=deployment_id,
            chain_id=31337,
            governance_address=GOVERNANCE,
            registry_address=REGISTRY,
            governance_deployment_block=2,
            registry_deployment_block=1,
            governance_deployment_tx_hash=digest(1),
            registry_deployment_tx_hash=digest(2),
            governance_deployment_block_hash=digest(3),
            registry_deployment_block_hash=digest(4),
        )

    return database, storage, deployment_id, tmp_path


def test_live_integrity(environment):
    database, storage, _, _ = environment

    result = verify_live(database, storage)

    assert result["integrity"] == "ok"
    assert result["deployment_count"] == 1
    assert result["migration_count"] == 1


def test_backup_and_restore(environment):
    database, storage, deployment_id, root = environment

    backup_path = root / "backup"
    restored_path = root / "restored"

    manifest = create_backup(
        database,
        storage,
        backup_path,
        quiesced=True,
    )

    assert manifest["format"] == 1
    assert len(manifest["deployments"]) == 1
    assert verify_backup(backup_path) == manifest

    restored = restore_backup(
        backup_path,
        restored_path,
        quiesced=True,
    )

    assert restored == manifest

    restored_db = Database(
        restored_path / "database.sqlite3"
    )

    restored_db.initialize()

    restored_storage = ArtifactStorage(
        restored_path / "artifacts"
    )

    result = verify_live(
        restored_db,
        restored_storage,
    )

    assert result["integrity"] == "ok"

    with restored_db.connection() as connection:
        deployment = DeploymentRepository(connection).get(
            deployment_id
        )

        assert deployment is not None
        assert deployment["chain_id"] == "31337"


def test_backup_requires_quiescence(environment):
    database, storage, _, root = environment

    with pytest.raises(RecoveryError):
        create_backup(
            database,
            storage,
            root / "unsafe-backup",
            quiesced=False,
        )

    assert not (root / "unsafe-backup").exists()


def test_backup_cannot_overwrite(environment):
    database, storage, _, root = environment

    path = root / "backup"

    create_backup(
        database,
        storage,
        path,
        quiesced=True,
    )

    with pytest.raises(RecoveryError):
        create_backup(
            database,
            storage,
            path,
            quiesced=True,
        )


def test_backup_detects_database_tampering(environment):
    database, storage, _, root = environment
    path = root / "backup"

    create_backup(
        database,
        storage,
        path,
        quiesced=True,
    )

    with (path / "database.sqlite3").open("ab") as file:
        file.write(b"unauthorized modification")

    with pytest.raises(RecoveryError):
        verify_backup(path)


def test_failed_transaction_does_not_persist(environment):
    database, _, deployment_id, _ = environment

    with pytest.raises(RuntimeError):
        with database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO event_checkpoints (
                    deployment_id,
                    last_processed_block,
                    last_processed_block_hash,
                    updated_at
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    deployment_id,
                    "100",
                    digest(100),
                    "2026-12-19T00:00:00Z",
                ),
            )

            raise RuntimeError("Simulated process failure")

    with database.connection() as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM event_checkpoints"
        ).fetchone()[0]

    assert count == 0


def test_recovery_requires_stopped_process(environment):
    database, _, deployment_id, _ = environment

    with pytest.raises(RecoveryError):
        recover_interrupted(
            database,
            deployment_id,
            previous_process_stopped=False,
        )


def test_recovery_without_interrupted_operations(environment):
    database, _, deployment_id, _ = environment

    result = recover_interrupted(
        database,
        deployment_id,
        previous_process_stopped=True,
    )

    assert result == {
        "recovered_requests": 0,
        "blocked_tasks": 0,
        "uncertain_notifications": 0,
    }


def test_restore_never_overwrites_existing_data(environment):
    database, storage, _, root = environment

    backup = root / "backup"
    destination = root / "existing"

    create_backup(
        database,
        storage,
        backup,
        quiesced=True,
    )

    destination.mkdir()
    original = destination / "important.txt"
    original.write_text("preserve me")

    with pytest.raises(RecoveryError):
        restore_backup(
            backup,
            destination,
            quiesced=True,
        )

    assert original.read_text() == "preserve me"
