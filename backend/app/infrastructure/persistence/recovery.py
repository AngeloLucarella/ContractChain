import hashlib
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path

from .artifacts import ArtifactStorage, StoredArtifact
from .database import (
    Database,
    PersistenceError,
    normalize_uuid,
    utc_now,
)
from .repositories.analysis import IdempotencyRepository
from .repositories.outbox import OutboxRepository


class RecoveryError(PersistenceError):
    """Unsafe backup, restore or interrupted-operation recovery."""


def _digest(data: bytes) -> str:
    return "0x" + hashlib.sha256(data).hexdigest()


def _require_quiescence(confirmed: bool) -> None:
    if confirmed is not True:
        raise RecoveryError(
            "Verified application quiescence is required"
        )


def _read_manifest(root: Path) -> dict:
    path = root / "manifest.json"

    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RecoveryError("Invalid backup manifest") from exc

    if type(manifest) is not dict or manifest.get("format") != 1:
        raise RecoveryError("Unsupported backup format")

    return manifest


def _check_database(connection: sqlite3.Connection) -> None:
    result = connection.execute(
        "PRAGMA integrity_check"
    ).fetchone()

    if result is None or result[0] != "ok":
        raise RecoveryError("SQLite integrity check failed")

    if connection.execute(
        "PRAGMA foreign_key_check"
    ).fetchall():
        raise RecoveryError("SQLite foreign key violations detected")


def _metadata(connection: sqlite3.Connection) -> dict:
    deployments = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM deployment_contexts "
            "ORDER BY deployment_id"
        )
    ]

    checkpoints = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM event_checkpoints "
            "ORDER BY deployment_id"
        )
    ]

    migrations = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM schema_migrations ORDER BY version"
        )
    ]

    artifacts = [
        dict(row)
        for row in connection.execute(
            "SELECT deployment_id, artifact_type, sha256, "
            "relative_path, size_bytes FROM artifacts "
            "ORDER BY relative_path"
        )
    ]

    return {
        "deployments": deployments,
        "checkpoints": checkpoints,
        "migrations": migrations,
        "artifacts": artifacts,
    }


def _verified_artifacts(
    connection: sqlite3.Connection,
    storage: ArtifactStorage,
) -> list[dict]:
    result = []

    for row in connection.execute(
        "SELECT * FROM artifacts ORDER BY relative_path"
    ):
        artifact = StoredArtifact.from_row(row)

        data = storage.read(
            artifact,
            expected_sha256=artifact.sha256,
        )

        if len(data) != artifact.size_bytes:
            raise RecoveryError("Artifact size mismatch")

        result.append({
            "artifact": artifact,
            "data": data,
        })

    return result


def verify_live(database: Database, storage: ArtifactStorage) -> dict:
    with database.connection() as connection:
        _check_database(connection)
        artifacts = _verified_artifacts(connection, storage)
        metadata = _metadata(connection)

    return {
        "integrity": "ok",
        "artifact_count": len(artifacts),
        "deployment_count": len(metadata["deployments"]),
        "migration_count": len(metadata["migrations"]),
    }


def create_backup(
    database: Database,
    storage: ArtifactStorage,
    destination: str | Path,
    *,
    quiesced: bool,
) -> dict:

    _require_quiescence(quiesced)

    destination = Path(destination).resolve()

    if destination.exists():
        raise RecoveryError("Backup destination already exists")

    destination.parent.mkdir(parents=True, exist_ok=True)

    temporary = Path(tempfile.mkdtemp(
        prefix=".contractchain-backup-",
        dir=destination.parent,
    ))

    try:
        database_copy = temporary / "database.sqlite3"
        artifacts_root = temporary / "artifacts"

        artifacts_root.mkdir()

        with database.connection() as source:
            target = sqlite3.connect(database_copy)

            try:
                source.backup(target)
            finally:
                target.close()

        snapshot = sqlite3.connect(database_copy)
        snapshot.row_factory = sqlite3.Row

        try:
            snapshot.execute("PRAGMA foreign_keys=ON")
            _check_database(snapshot)
            metadata = _metadata(snapshot)

            for item in _verified_artifacts(snapshot, storage):
                artifact = item["artifact"]

                target_path = (
                    artifacts_root / artifact.relative_path
                )

                target_path.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                target_path.write_bytes(item["data"])

        finally:
            snapshot.close()

        manifest = {
            "format": 1,
            "created_at": utc_now(),
            "database_sha256": _digest(
                database_copy.read_bytes()
            ),
            **metadata,
        }

        (temporary / "manifest.json").write_text(
            json.dumps(
                manifest,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        verify_backup(temporary)
        temporary.rename(destination)

        return manifest

    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise


def verify_backup(directory: str | Path) -> dict:
    
    root = Path(directory).resolve()
    manifest = _read_manifest(root)

    database_path = root / "database.sqlite3"

    if not database_path.is_file() or database_path.is_symlink():
        raise RecoveryError("Backup database is unavailable")

    if _digest(database_path.read_bytes()) != manifest.get(
        "database_sha256"
    ):
        raise RecoveryError("Database backup checksum mismatch")

    uri = database_path.as_uri() + "?mode=ro"

    try:
        connection = sqlite3.connect(uri, uri=True)
        connection.row_factory = sqlite3.Row

        try:
            connection.execute("PRAGMA foreign_keys=ON")
            _check_database(connection)
            actual = _metadata(connection)
        finally:
            connection.close()

    except sqlite3.DatabaseError as exc:
        raise RecoveryError("Invalid SQLite backup") from exc

    for key in (
        "deployments",
        "checkpoints",
        "migrations",
        "artifacts",
    ):
        if actual[key] != manifest.get(key):
            raise RecoveryError(
                f"Backup metadata mismatch: {key}"
            )

    storage = ArtifactStorage(root / "artifacts")

    for item in actual["artifacts"]:
        artifact = StoredArtifact(
            deployment_id=item["deployment_id"],
            artifact_type=item["artifact_type"],
            sha256=item["sha256"],
            relative_path=item["relative_path"],
            size_bytes=item["size_bytes"],
        )

        data = storage.read(
            artifact,
            expected_sha256=artifact.sha256,
        )

        if len(data) != artifact.size_bytes:
            raise RecoveryError("Backup artifact size mismatch")

    return manifest


def restore_backup(
    source: str | Path,
    destination: str | Path,
    *,
    quiesced: bool,
) -> dict:

    _require_quiescence(quiesced)

    source = Path(source).resolve()
    destination = Path(destination).resolve()

    if destination.exists():
        raise RecoveryError(
            "Restore destination must not exist"
        )

    manifest = verify_backup(source)

    destination.parent.mkdir(parents=True, exist_ok=True)

    staging = Path(tempfile.mkdtemp(
        prefix=".contractchain-restore-",
        dir=destination.parent,
    ))

    try:
        shutil.rmtree(staging)
        shutil.copytree(source, staging, symlinks=False)

        verify_backup(staging)
        staging.rename(destination)

        return manifest

    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def recover_interrupted(
    database: Database,
    deployment_id: str,
    *,
    previous_process_stopped: bool,
) -> dict:
    
    _require_quiescence(previous_process_stopped)

    deployment_id = normalize_uuid(deployment_id)

    with database.transaction() as connection:
        idempotency = IdempotencyRepository(connection)
        outbox = OutboxRepository(connection)

        requests = idempotency.recover_interrupted(
            deployment_id,
            previous_process_stopped=True,
        )

        tasks = outbox.recover_tasks(
            deployment_id=deployment_id,
            previous_worker_stopped=True,
        )

        notifications = outbox.recover_notifications(
            deployment_id=deployment_id,
            previous_worker_stopped=True,
        )

    return {
        "recovered_requests": requests,
        "blocked_tasks": tasks,
        "uncertain_notifications": notifications,
    }
