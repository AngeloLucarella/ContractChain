import os
import sqlite3
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4
from contractchain_openapi import (
    sha256_digest,
    digest_to_hex,
)
from .database import (
    PersistenceError,
    DeploymentRepository,
    normalize_uuid,
    normalize_bytes32,
    utc_now,
)


DEFAULT_ARTIFACTS_PATH = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "artifacts"
)

ARTIFACT_DIRECTORIES = {
    "OPENAPI": "openapi",
    "REPORT": "reports",
}


class ArtifactError(PersistenceError):
    """Base artifact persistence error."""


class ArtifactUnavailableError(ArtifactError):
    """Artifact cannot be accessed or published."""


class ArtifactIntegrityError(ArtifactError):
    """Artifact violates its expected identity or integrity."""


def artifact_relative_path(deployment_id: str, artifact_type: str, sha256: str) -> str:

    deployment_id = normalize_uuid(deployment_id)

    if artifact_type not in ARTIFACT_DIRECTORIES:
        raise ArtifactIntegrityError(
            "Unsupported artifact type"
        )

    digest = normalize_bytes32(sha256)

    return (
        f"{deployment_id}/"
        f"{ARTIFACT_DIRECTORIES[artifact_type]}/"
        f"{digest[2:]}.json"
    )


@dataclass(frozen=True, slots=True)
class StoredArtifact:

    deployment_id: str
    artifact_type: str
    sha256: str
    relative_path: str
    size_bytes: int

    def __post_init__(self):

        expected_path = artifact_relative_path(
            self.deployment_id,
            self.artifact_type,
            self.sha256,
        )

        if self.relative_path != expected_path:
            raise ArtifactIntegrityError(
                "Invalid artifact relative path"
            )

        if self.sha256 != normalize_bytes32(self.sha256):
            raise ArtifactIntegrityError(
                "Noncanonical artifact digest"
            )

        if (
            type(self.size_bytes) is not int
            or not 1 <= self.size_bytes <= 2**63 - 1
        ):
            raise ArtifactIntegrityError(
                "Invalid artifact size"
            )

    @classmethod
    def from_row(cls, row: sqlite3.Row):

        return cls(
            deployment_id=row["deployment_id"],
            artifact_type=row["artifact_type"],
            sha256=row["sha256"],
            relative_path=row["relative_path"],
            size_bytes=row["size_bytes"],
        )


class ArtifactStorage:

    def __init__(self, root: str | Path = DEFAULT_ARTIFACTS_PATH):

        self.root = Path(
            os.path.abspath(root)
        )

    @staticmethod
    def _check_path(path: Path) -> None:

        for entry in (
            *reversed(path.parents),
            path,
        ):

            try:
                metadata = entry.lstat()

            except FileNotFoundError:
                continue

            if (
                stat.S_ISLNK(metadata.st_mode)
                or entry.is_junction()
            ):
                raise ArtifactIntegrityError(
                    "Symbolic links and junctions are forbidden"
                )

    

    def _resolve_path(self, artifact: StoredArtifact) -> Path:

        expected = artifact_relative_path(
            artifact.deployment_id,
            artifact.artifact_type,
            artifact.sha256,
        )

        if artifact.relative_path != expected:
            raise ArtifactIntegrityError(
                "Unexpected artifact path"
            )

        relative = Path(expected)

        if relative.is_absolute() or ".." in relative.parts:
            raise ArtifactIntegrityError(
                "Invalid artifact relative path"
            )

        destination = self.root / relative

        self._check_path(destination)

        if not destination.is_relative_to(self.root):
            raise ArtifactIntegrityError(
                "Artifact path escapes storage root"
            )

        return destination

    @staticmethod
    def _sync_directory(path: Path) -> None:

        if os.name == "posix":

            descriptor = os.open(
                path,
                os.O_RDONLY | os.O_DIRECTORY,
            )

            try:
                os.fsync(descriptor)

            finally:
                os.close(descriptor)

    def _prepare_directory(self, path: Path) -> None:

        self._check_path(path)

        missing = []
        current = path

        while not current.exists():

            missing.append(current)
            current = current.parent

        path.mkdir(
            parents=True,
            exist_ok=True,
        )

        self._check_path(path)

        for created in reversed(missing):

            self._sync_directory(
                created.parent
            )

    def _read_verified(self, path: Path, artifact: StoredArtifact) -> bytes:

        try:
            self._check_path(path)

            metadata = path.lstat()

            if not stat.S_ISREG(metadata.st_mode):
                raise ArtifactIntegrityError(
                    "Artifact is not a regular file"
                )

            if metadata.st_size != artifact.size_bytes:
                raise ArtifactIntegrityError(
                    "Artifact size mismatch"
                )

            flags = os.O_RDONLY

            flags |= getattr(os, "O_NOFOLLOW", 0)
            flags |= getattr(os, "O_BINARY", 0)

            descriptor = os.open(path, flags)

            with os.fdopen(descriptor, "rb") as file:

                if not stat.S_ISREG(
                    os.fstat(file.fileno()).st_mode
                ):
                    raise ArtifactIntegrityError(
                        "Artifact is not a regular file"
                    )

                data = file.read(
                    artifact.size_bytes + 1
                )

        except OSError:
            raise ArtifactUnavailableError(
                "Artifact cannot be read"
            ) from None

        if len(data) != artifact.size_bytes:
            raise ArtifactIntegrityError(
                "Artifact size mismatch"
            )

        actual_digest = digest_to_hex(
            sha256_digest(data)
        )

        if actual_digest != artifact.sha256:
            raise ArtifactIntegrityError(
                "Artifact SHA-256 mismatch"
            )

        return data

    def store(self, *, deployment_id: str, artifact_type: str, canonical_bytes: bytes, expected_sha256: bytes | str) -> StoredArtifact:

        if type(canonical_bytes) is not bytes:
            raise ArtifactIntegrityError(
                "Expected canonical artifact bytes"
            )

        if not canonical_bytes:
            raise ArtifactIntegrityError(
                "Artifact cannot be empty"
            )

        digest = digest_to_hex(
            sha256_digest(canonical_bytes)
        )

        if digest != normalize_bytes32(expected_sha256):
            raise ArtifactIntegrityError(
                "Artifact does not match expected SHA-256"
            )

        artifact = StoredArtifact(
            deployment_id=normalize_uuid(deployment_id),
            artifact_type=artifact_type,
            sha256=digest,
            relative_path=artifact_relative_path(
                deployment_id,
                artifact_type,
                digest,
            ),
            size_bytes=len(canonical_bytes),
        )

        destination = self._resolve_path(artifact)

        temporary = None

        try:
            self._prepare_directory(
                destination.parent
            )

            destination = self._resolve_path(
                artifact
            )

            if destination.exists():

                existing = self._read_verified(
                    destination,
                    artifact,
                )

                if existing != canonical_bytes:
                    raise ArtifactIntegrityError(
                        "Existing artifact content mismatch"
                    )

                self._sync_directory(
                    destination.parent
                )

                return artifact

            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=destination.parent,
                prefix=".artifact-",
                suffix=".tmp",
                delete=False,
            ) as file:

                temporary = Path(file.name)

                file.write(canonical_bytes)
                file.flush()

                os.fsync(file.fileno())

            verified = self._read_verified(
                temporary,
                artifact,
            )

            if verified != canonical_bytes:
                raise ArtifactIntegrityError(
                    "Temporary artifact content mismatch"
                )

            try:

                os.link(temporary, destination)

            except FileExistsError:

                existing = self._read_verified(
                    destination,
                    artifact,
                )

                if existing != canonical_bytes:
                    raise ArtifactIntegrityError(
                        "Concurrent artifact content mismatch"
                    )

            self._sync_directory(
                destination.parent
            )

            return artifact

        except OSError:
            raise ArtifactUnavailableError(
                "Artifact publication failed"
            ) from None

        finally:

            if temporary is not None:

                try:
                    temporary.unlink(missing_ok=True)

                except OSError:
                    pass

    def read(self, artifact: StoredArtifact, *, expected_sha256: bytes | str) -> bytes:

        if artifact.sha256 != normalize_bytes32(
            expected_sha256
        ):
            raise ArtifactIntegrityError(
                "Artifact metadata does not match expected hash"
            )

        path = self._resolve_path(artifact)

        return self._read_verified(
            path,
            artifact,
        )


class ArtifactRepository:

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def register(self, artifact: StoredArtifact) -> sqlite3.Row:

        if not self.connection.in_transaction:
            raise PersistenceError(
                "Artifact registration requires a transaction"
            )

        if not isinstance(artifact, StoredArtifact):
            raise TypeError("Expected StoredArtifact")

        context = DeploymentRepository(
            self.connection
        ).require_active()

        if context["deployment_id"] != artifact.deployment_id:
            raise ArtifactIntegrityError(
                "Artifact belongs to a different deployment"
            )

        self.connection.execute(
            """
            INSERT INTO artifacts (
                artifact_id,
                deployment_id,
                artifact_type,
                sha256,
                relative_path,
                size_bytes,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (
                deployment_id,
                artifact_type,
                sha256
            )
            DO NOTHING
            """,
            (
                str(uuid4()),
                artifact.deployment_id,
                artifact.artifact_type,
                artifact.sha256,
                artifact.relative_path,
                artifact.size_bytes,
                utc_now(),
            ),
        )

        row = self.find(
            deployment_id=artifact.deployment_id,
            artifact_type=artifact.artifact_type,
            sha256=artifact.sha256,
        )

        if row is None:
            raise ArtifactIntegrityError(
                "Artifact registration failed"
            )

        if StoredArtifact.from_row(row) != artifact:
            raise ArtifactIntegrityError(
                "Inconsistent artifact metadata"
            )

        return row

    def get(self, *, deployment_id: str, artifact_id: str) -> sqlite3.Row | None:

        return self.connection.execute(
            """
            SELECT *
            FROM artifacts
            WHERE deployment_id = ?
              AND artifact_id = ?
            """,
            (
                normalize_uuid(deployment_id),
                normalize_uuid(artifact_id),
            ),
        ).fetchone()

    def find(self, *, deployment_id: str, artifact_type: str, sha256: bytes | str) -> sqlite3.Row | None:

        if artifact_type not in ARTIFACT_DIRECTORIES:
            raise ArtifactIntegrityError(
                "Unsupported artifact type"
            )

        return self.connection.execute(
            """
            SELECT *
            FROM artifacts
            WHERE deployment_id = ?
              AND artifact_type = ?
              AND sha256 = ?
            """,
            (
                normalize_uuid(deployment_id),
                artifact_type,
                normalize_bytes32(sha256),
            ),
        ).fetchone()
