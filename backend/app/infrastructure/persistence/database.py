import hashlib
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID


MAX_UINT256 = 2**256 - 1

DEFAULT_BUSY_TIMEOUT_MS = 5000

DEFAULT_DATABASE_PATH = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "contractchain.db"
)

MIGRATIONS_PATH = (
    Path(__file__).resolve().parent
    / "migrations"
)


class PersistenceError(RuntimeError):
    """Base persistence error."""


class MigrationError(PersistenceError):
    """Invalid or unsuccessful database migration."""


class DeploymentContextError(PersistenceError):
    """Invalid deployment context or lifecycle transition."""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )


def normalize_uuid(value: str) -> str:
    if type(value) is not str:
        raise ValueError("Expected UUID string")

    normalized = str(UUID(value))

    if value != normalized:
        raise ValueError("Expected canonical UUID")

    return normalized


def normalize_address(value: str) -> str:
    if type(value) is not str or not re.fullmatch(
        r"0x[0-9a-fA-F]{40}", value
    ):
        raise ValueError("Invalid Ethereum address")

    if int(value[2:], 16) == 0:
        raise ValueError("Ethereum address cannot be zero")

    return value.lower()


def normalize_bytes32(value: bytes | str) -> str:
    if type(value) is bytes:
        if len(value) != 32:
            raise ValueError("Expected 32 bytes")

        return "0x" + value.hex()

    if type(value) is str and re.fullmatch(
        r"0x[0-9a-fA-F]{64}", value
    ):
        return value.lower()

    raise ValueError("Invalid bytes32 value")


def normalize_uint256(value: int | str, *, positive: bool = False) -> str:

    if type(value) is str:
        if not re.fullmatch(
            r"(0|[1-9][0-9]{0,77})", value
        ):
            raise ValueError("Invalid uint256 string")

        value = int(value)

    if type(value) is not int:
        raise ValueError("Expected uint256 integer")

    if not 0 <= value <= MAX_UINT256:
        raise ValueError("Value outside uint256 range")

    if positive and value == 0:
        raise ValueError("Expected positive uint256")

    return str(value)


class Database:

    def __init__(
        self,
        path: str | Path = DEFAULT_DATABASE_PATH,
        *,
        migrations_path: str | Path = MIGRATIONS_PATH,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
    ):

        if (
            type(busy_timeout_ms) is not int
            or not 1 <= busy_timeout_ms <= 2**31 - 1
        ):
            raise ValueError("Invalid SQLite busy timeout")

        self.path = Path(path).resolve()
        self.migrations_path = Path(migrations_path).resolve()
        self.busy_timeout_ms = busy_timeout_ms

    def _connect(self) -> sqlite3.Connection:

        connection = sqlite3.connect(
            self.path,
            timeout=self.busy_timeout_ms / 1000,
            isolation_level=None,
        )

        connection.row_factory = sqlite3.Row

        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA synchronous = FULL")
            connection.execute(
                f"PRAGMA busy_timeout = {self.busy_timeout_ms}"
            )

            if connection.execute(
                "PRAGMA foreign_keys"
            ).fetchone()[0] != 1:
                raise PersistenceError(
                    "SQLite foreign keys are disabled"
                )

            if connection.execute(
                "PRAGMA synchronous"
            ).fetchone()[0] != 2:
                raise PersistenceError(
                    "SQLite synchronous mode is not FULL"
                )

            return connection

        except BaseException:
            connection.close()
            raise

    @contextmanager
    def connection(self):

        connection = self._connect()

        try:
            mode = connection.execute(
                "PRAGMA journal_mode"
            ).fetchone()[0]

            if mode.lower() != "wal":
                raise PersistenceError(
                    "Database is not initialized in WAL mode"
                )

            yield connection

        finally:
            connection.close()

    @contextmanager
    def transaction(self, *, immediate: bool = True):

        with self.connection() as connection:

            connection.execute(
                "BEGIN IMMEDIATE" if immediate else "BEGIN"
            )

            try:
                yield connection

                connection.execute("COMMIT")

            except BaseException:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")

                raise

    def initialize(self) -> None:

        if sqlite3.sqlite_version_info < (3, 38, 0):
            raise PersistenceError(
                "SQLite version 3.38 or newer is required"
            )

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        connection = self._connect()

        try:
            json_support = connection.execute(
                """
                SELECT json_valid('{}'),
                       json_type('{}')
                """
            ).fetchone()

            if tuple(json_support) != (1, "object"):
                raise PersistenceError(
                    "SQLite JSON support is unavailable"
                )

            mode = connection.execute(
                "PRAGMA journal_mode = WAL"
            ).fetchone()[0]

            if mode.lower() != "wal":
                raise PersistenceError(
                    "Unable to enable SQLite WAL mode"
                )

            self._apply_migrations(connection)

        finally:
            connection.close()


    def _discover_migrations(self):

        migrations = []

        for path in self.migrations_path.glob("*.sql"):

            match = re.fullmatch(
                r"([0-9]{3})_[a-z0-9_]+\.sql",
                path.name,
            )

            if match is None:
                raise MigrationError(
                    f"Invalid migration filename: {path.name}"
                )

            version = int(match.group(1))

            migrations.append((version, path))

        migrations.sort(key=lambda item: item[0])

        versions = [
            version for version, _ in migrations
        ]

        if not versions or versions != list(
            range(1, len(versions) + 1)
        ):
            raise MigrationError(
                "Invalid migration sequence"
            )

        return migrations

    @staticmethod
    def _execute_script(connection: sqlite3.Connection, script: str) -> None:

        statement = ""

        for character in script:
            statement += character

            if (
                character == ";"
                and sqlite3.complete_statement(statement)
            ):
                connection.execute(statement)
                statement = ""

        remaining = "\n".join(
            line
            for line in statement.splitlines()
            if not line.strip().startswith("--")
        ).strip()

        if remaining:
            raise MigrationError(
                "Incomplete SQL migration statement"
            )

    def _apply_migrations(self, connection: sqlite3.Connection) -> None:

        migrations = self._discover_migrations()

        connection.execute("BEGIN IMMEDIATE")

        try:
            migration_table_exists = connection.execute(
                """
                SELECT 1
                FROM sqlite_master
                WHERE type = 'table'
                  AND name = 'schema_migrations'
                """
            ).fetchone()

            if migration_table_exists:
                applied = {
                    row["version"]: row
                    for row in connection.execute(
                        """
                        SELECT version, name, script_sha256
                        FROM schema_migrations
                        ORDER BY version
                        """
                    )
                }

                if not applied:
                    raise MigrationError(
                        "Migration history is empty"
                    )

                if list(applied) != list(
                    range(1, len(applied) + 1)
                ):
                    raise MigrationError(
                        "Migration history is inconsistent"
                    )

            else:
                existing_tables = connection.execute(
                    """
                    SELECT name
                    FROM sqlite_master
                    WHERE type = 'table'
                      AND name NOT LIKE 'sqlite_%'
                    """
                ).fetchall()

                if existing_tables:
                    raise MigrationError(
                        "Existing database has no migration history"
                    )

                applied = {}

            available_versions = {
                version for version, _ in migrations
            }

            if not set(applied).issubset(available_versions):
                raise MigrationError(
                    "Applied migration is missing from filesystem"
                )

            for version, path in migrations:

                raw_script = path.read_bytes()

                digest = "0x" + hashlib.sha256(
                    raw_script
                ).hexdigest()

                if version in applied:

                    previous = applied[version]

                    if (
                        previous["script_sha256"] != digest
                        or previous["name"] != path.name
                    ):
                        raise MigrationError(
                            f"Migration {version} has changed"
                        )

                    continue

                self._execute_script(
                    connection,
                    raw_script.decode("utf-8"),
                )

                connection.execute(
                    """
                    INSERT INTO schema_migrations (
                        version,
                        name,
                        script_sha256,
                        applied_at
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        version,
                        path.name,
                        digest,
                        utc_now(),
                    ),
                )

            violations = connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            if violations:
                raise MigrationError(
                    "Foreign key violations detected"
                )

            connection.execute("COMMIT")

        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")

            raise


class DeploymentRepository:

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def _require_transaction(self) -> None:

        if not self.connection.in_transaction:
            raise PersistenceError(
                "Deployment writes require a transaction"
            )

    def create(
        self,
        *,
        deployment_id: str,
        chain_id: int | str,
        governance_address: str,
        registry_address: str,
        governance_deployment_block: int | str,
        registry_deployment_block: int | str,
        governance_deployment_tx_hash: bytes | str,
        registry_deployment_tx_hash: bytes | str,
        governance_deployment_block_hash: bytes | str,
        registry_deployment_block_hash: bytes | str,
    ) -> sqlite3.Row:

        self._require_transaction()

        deployment_id = normalize_uuid(deployment_id)

        governance_address = normalize_address(
            governance_address
        )

        registry_address = normalize_address(
            registry_address
        )

        if governance_address == registry_address:
            raise DeploymentContextError(
                "Governance and Registry must be distinct"
            )

        self.connection.execute(
            """
            INSERT INTO deployment_contexts (
                deployment_id,
                chain_id,
                governance_address,
                registry_address,
                governance_deployment_block,
                registry_deployment_block,
                governance_deployment_tx_hash,
                registry_deployment_tx_hash,
                governance_deployment_block_hash,
                registry_deployment_block_hash,
                created_at,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE')
            """,
            (
                deployment_id,
                normalize_uint256(chain_id),
                governance_address,
                registry_address,
                normalize_uint256(
                    governance_deployment_block
                ),
                normalize_uint256(
                    registry_deployment_block
                ),
                normalize_bytes32(
                    governance_deployment_tx_hash
                ),
                normalize_bytes32(
                    registry_deployment_tx_hash
                ),
                normalize_bytes32(
                    governance_deployment_block_hash
                ),
                normalize_bytes32(
                    registry_deployment_block_hash
                ),
                utc_now(),
            ),
        )

        return self.get(deployment_id)

    def get(self, deployment_id: str) -> sqlite3.Row | None:

        return self.connection.execute(
            """
            SELECT *
            FROM deployment_contexts
            WHERE deployment_id = ?
            """,
            (normalize_uuid(deployment_id),),
        ).fetchone()

    def get_current(self) -> sqlite3.Row | None:

        return self.connection.execute(
            """
            SELECT *
            FROM deployment_contexts
            WHERE status <> 'ARCHIVED'
            """
        ).fetchone()

    def require_active(self) -> sqlite3.Row:

        context = self.get_current()

        if context is None or context["status"] != "ACTIVE":
            raise DeploymentContextError(
                "No active deployment context"
            )

        return context

    def _transition(self, deployment_id: str, source: str, target: str) -> None:

        self._require_transaction()

        cursor = self.connection.execute(
            """
            UPDATE deployment_contexts
            SET status = ?
            WHERE deployment_id = ?
              AND status = ?
            """,
            (
                target,
                normalize_uuid(deployment_id),
                source,
            ),
        )

        if cursor.rowcount != 1:
            raise DeploymentContextError(
                "Invalid deployment context transition"
            )

    def suspend(self, deployment_id: str) -> None:

        self._transition(
            deployment_id,
            "ACTIVE",
            "SUSPENDED",
        )

    def resume(self, deployment_id: str) -> None:

        self._transition(
            deployment_id,
            "SUSPENDED",
            "ACTIVE",
        )

    def archive(self, deployment_id: str) -> None:

        self._require_transaction()

        cursor = self.connection.execute(
            """
            UPDATE deployment_contexts
            SET status = 'ARCHIVED'
            WHERE deployment_id = ?
              AND status IN ('ACTIVE', 'SUSPENDED')
            """,
            (normalize_uuid(deployment_id),),
        )

        if cursor.rowcount != 1:
            raise DeploymentContextError(
                "Deployment cannot be archived"
            )
