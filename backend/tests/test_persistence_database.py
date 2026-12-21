import shutil
import sqlite3
from pathlib import Path
from uuid import uuid4
import pytest
from backend.app.infrastructure.persistence import (
    Database,
    DeploymentRepository,
    PersistenceError,
    MigrationError,
    DeploymentContextError,
    normalize_uint256,
    normalize_uuid,
    normalize_address,
    normalize_bytes32,
)
from backend.app.infrastructure.persistence.database import (
    MIGRATIONS_PATH,
    MAX_UINT256,
)


@pytest.fixture
def database(tmp_path):

    db = Database(
        tmp_path / "contractchain.db"
    )

    db.initialize()

    return db


def deployment_data():

    return {
        "deployment_id": str(uuid4()),
        "chain_id": 31337,
        "governance_address": "0x" + "ab" * 20,
        "registry_address": "0x" + "cd" * 20,
        "governance_deployment_block": 2,
        "registry_deployment_block": 1,
        "governance_deployment_tx_hash": b"\x11" * 32,
        "registry_deployment_tx_hash": b"\x22" * 32,
        "governance_deployment_block_hash": b"\x33" * 32,
        "registry_deployment_block_hash": b"\x44" * 32,
    }


def create_context(database):

    with database.transaction() as connection:

        repository = DeploymentRepository(connection)

        row = repository.create(
            **deployment_data()
        )

        return row["deployment_id"]


def test_database_configuration(database):

    with database.connection() as connection:

        assert connection.execute(
            "PRAGMA journal_mode"
        ).fetchone()[0] == "wal"

        assert connection.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0] == 1

        assert connection.execute(
            "PRAGMA synchronous"
        ).fetchone()[0] == 2

        assert connection.execute(
            "PRAGMA busy_timeout"
        ).fetchone()[0] == 5000


def test_initial_schema(database):

    expected_tables = {
        "schema_migrations",
        "deployment_contexts",
        "organizations",
        "api_credentials",
        "organization_contacts",
        "artifacts",
        "baseline_preparations",
        "analyses",
        "attestations",
        "apis",
        "consumer_dependencies",
        "proposals",
        "authorized_releases",
        "objections",
        "proposal_attestations",
        "blockchain_events",
        "event_checkpoints",
        "idempotency_requests",
        "outbox_tasks",
        "git_publications",
        "notifications",
    }

    with database.connection() as connection:

        tables = {
            row["name"]
            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                  AND name NOT LIKE 'sqlite_%'
                """
            )
        }

        assert tables == expected_tables


def test_migration_registered(database):

    with database.connection() as connection:

        rows = connection.execute(
            "SELECT * FROM schema_migrations"
        ).fetchall()

        assert len(rows) == 1

        assert rows[0]["version"] == 1

        assert rows[0]["name"] == (
            "001_initial_schema.sql"
        )

        assert len(rows[0]["script_sha256"]) == 66


def test_repeated_initialization(database):

    deployment_id = create_context(database)

    database.initialize()

    with database.connection() as connection:

        repository = DeploymentRepository(connection)

        assert repository.get(deployment_id) is not None

        assert connection.execute(
            "SELECT COUNT(*) FROM schema_migrations"
        ).fetchone()[0] == 1


def test_modified_migration_rejected(tmp_path):

    migrations = tmp_path / "migrations"

    shutil.copytree(
        MIGRATIONS_PATH,
        migrations,
    )

    db = Database(
        tmp_path / "database.db",
        migrations_path=migrations,
    )

    db.initialize()

    path = migrations / "001_initial_schema.sql"

    with path.open("ab") as file:
        file.write(b"\n-- Modified migration\n")

    with pytest.raises(
        MigrationError,
        match="has changed",
    ):
        db.initialize()


def test_failed_migration_rolls_back(tmp_path):

    migrations = tmp_path / "migrations"
    migrations.mkdir()

    path = migrations / "001_initial_schema.sql"

    source = (
        MIGRATIONS_PATH
        / "001_initial_schema.sql"
    )

    path.write_bytes(
        source.read_bytes()
        + b"\nINVALID SQL STATEMENT;"
    )

    db = Database(
        tmp_path / "database.db",
        migrations_path=migrations,
    )

    with pytest.raises(sqlite3.Error):
        db.initialize()

    connection = sqlite3.connect(db.path)

    try:
        tables = connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            """
        ).fetchall()

        assert tables == []

    finally:
        connection.close()


def test_database_integrity(database):

    with database.connection() as connection:

        assert connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []


def test_transaction_commit(database):

    deployment_id = create_context(database)

    with database.connection() as connection:

        assert DeploymentRepository(
            connection
        ).get(deployment_id) is not None


def test_transaction_rollback(database):

    data = deployment_data()

    with pytest.raises(RuntimeError):

        with database.transaction() as connection:

            DeploymentRepository(connection).create(
                **data
            )

            raise RuntimeError("Simulated failure")

    with database.connection() as connection:

        assert DeploymentRepository(connection).get(
            data["deployment_id"]
        ) is None


def test_repository_requires_transaction(database):

    with database.connection() as connection:

        repository = DeploymentRepository(connection)

        with pytest.raises(PersistenceError):

            repository.create(
                **deployment_data()
            )


def test_foreign_keys_enforced(database):

    with pytest.raises(sqlite3.IntegrityError):

        with database.transaction() as connection:

            connection.execute(
                """
                INSERT INTO api_credentials (
                    credential_id,
                    wallet_address,
                    api_key_hash,
                    is_active,
                    created_at
                )
                VALUES (?, ?, ?, 1, ?)
                """,
                (
                    str(uuid4()),
                    "0x" + "ab" * 20,
                    "0x" + "11" * 32,
                    "2026-12-19T10:00:00.000000Z",
                ),
            )


def test_deployment_creation(database):

    data = deployment_data()

    with database.transaction() as connection:

        repository = DeploymentRepository(connection)

        row = repository.create(**data)

        assert row["deployment_id"] == (
            data["deployment_id"]
        )

        assert row["chain_id"] == "31337"

        assert row["status"] == "ACTIVE"

        assert row["governance_deployment_block"] == "2"

        assert row["governance_deployment_tx_hash"] == (
            "0x" + "11" * 32
        )


def test_only_one_live_context(database):

    create_context(database)

    with pytest.raises(sqlite3.IntegrityError):

        with database.transaction() as connection:

            DeploymentRepository(connection).create(
                **deployment_data()
            )


def test_deployment_lifecycle(database):

    deployment_id = create_context(database)

    with database.transaction() as connection:

        repository = DeploymentRepository(connection)

        repository.suspend(deployment_id)

        assert repository.get(
            deployment_id
        )["status"] == "SUSPENDED"

        with pytest.raises(DeploymentContextError):
            repository.require_active()

        repository.resume(deployment_id)

        assert repository.require_active()[
            "deployment_id"
        ] == deployment_id

        repository.archive(deployment_id)

        assert repository.get_current() is None

        assert repository.get(
            deployment_id
        )["status"] == "ARCHIVED"


def test_suspended_context_blocks_new_context(database):

    deployment_id = create_context(database)

    with database.transaction() as connection:

        DeploymentRepository(connection).suspend(
            deployment_id
        )

    with pytest.raises(sqlite3.IntegrityError):

        with database.transaction() as connection:

            DeploymentRepository(connection).create(
                **deployment_data()
            )


def test_archived_context_cannot_resume(database):

    deployment_id = create_context(database)

    with database.transaction() as connection:

        repository = DeploymentRepository(connection)

        repository.archive(deployment_id)

        with pytest.raises(DeploymentContextError):

            repository.resume(deployment_id)


def test_new_context_after_archive(database):

    previous_id = create_context(database)

    with database.transaction() as connection:

        repository = DeploymentRepository(connection)

        repository.archive(previous_id)

        new_context = repository.create(
            **deployment_data()
        )

        assert new_context["deployment_id"] != previous_id

        assert repository.get(
            previous_id
        )["status"] == "ARCHIVED"

        assert repository.require_active()[
            "deployment_id"
        ] == new_context["deployment_id"]


def test_deployment_transition_rollback(database):

    deployment_id = create_context(database)

    with pytest.raises(RuntimeError):

        with database.transaction() as connection:

            DeploymentRepository(connection).archive(
                deployment_id
            )

            raise RuntimeError("Simulated failure")

    with database.connection() as connection:

        repository = DeploymentRepository(connection)

        assert repository.require_active()[
            "deployment_id"
        ] == deployment_id


@pytest.mark.parametrize("value", [
    -1,
    True,
    1.0,
    "01",
    "+1",
    "",
    "1.0",
    MAX_UINT256 + 1,
    str(MAX_UINT256 + 1),
])
def test_invalid_uint256(value):

    with pytest.raises(ValueError):

        normalize_uint256(value)


def test_uint256_precision():

    assert normalize_uint256(0) == "0"

    assert normalize_uint256(
        MAX_UINT256
    ) == str(MAX_UINT256)

    assert normalize_uint256(
        str(2**200)
    ) == str(2**200)

    with pytest.raises(ValueError):

        normalize_uint256(0, positive=True)


def test_address_normalization():

    assert normalize_address(
        "0x" + "AB" * 20
    ) == "0x" + "ab" * 20

    with pytest.raises(ValueError):

        normalize_address("0x" + "00" * 20)


def test_bytes32_normalization():

    assert normalize_bytes32(
        b"\x00" * 31 + b"\x01"
    ) == "0x" + "00" * 31 + "01"

    assert normalize_bytes32(
        "0x" + "AB" * 32
    ) == "0x" + "ab" * 32

    with pytest.raises(ValueError):

        normalize_bytes32(b"\x00")


def test_uuid_normalization():

    value = str(uuid4())

    assert normalize_uuid(value) == value

    with pytest.raises(ValueError):

        normalize_uuid("invalid-uuid")
