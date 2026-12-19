"""SQLite governance projections. Never use these rows to authorize blockchain actions."""
import sqlite3

from ..database import (
    PersistenceError, normalize_address, normalize_bytes32,
    normalize_uint256, normalize_uuid, utc_now,
)
from .analysis import require_transaction, require_deployment


class GovernanceProjectionError(PersistenceError):
    """Invalid or inconsistent local governance projection."""


# Explicit schemas prevent accidental writes to unknown tables or columns.
FIELDS = {
    "apis": ("deployment_id api_id provider_address api_name latest_approved_version "
             "latest_approved_hash registration_tx_hash registered_at"),
    "consumer_dependencies": ("deployment_id api_id consumer_address registration_tx_hash registered_at"),
    "proposals": ("deployment_id proposal_id api_id provider_address baseline_version baseline_hash "
                  "candidate_version openapi_hash report_hash strategy_id policy_version has_breaking "
                  "attestation_digest notary_signer correlation_error_code state eligible_consumer_count "
                  "objection_threshold objection_count created_at_chain deadline finalized_at_chain "
                  "creation_tx_hash finalization_tx_hash"),
    "authorized_releases": ("deployment_id api_id version openapi_hash proposal_id authorization_tx_hash"),
    "objections": ("deployment_id proposal_id consumer_address transaction_hash block_number "
                   "transaction_index log_index submitted_at_chain"),
    "proposal_attestations": ("deployment_id proposal_id attestation_id attestation_digest linked_at"),
}
FIELDS = {name: tuple(columns.split()) for name, columns in FIELDS.items()}
KEYS = {
    "apis": ("api_id",), "consumer_dependencies": ("api_id", "consumer_address"),
    "proposals": ("proposal_id",), "authorized_releases": ("api_id", "version"),
    "objections": ("proposal_id", "consumer_address"),
    "proposal_attestations": ("proposal_id",),
}
HASHES = {
    "api_id", "latest_approved_hash", "registration_tx_hash", "baseline_hash",
    "openapi_hash", "report_hash", "strategy_id", "attestation_digest",
    "creation_tx_hash", "finalization_tx_hash", "authorization_tx_hash", "transaction_hash",
}
ADDRESSES = {"provider_address", "consumer_address", "notary_signer"}
UINTS = {
    "latest_approved_version", "registered_at", "proposal_id", "baseline_version",
    "candidate_version", "policy_version", "eligible_consumer_count",
    "objection_threshold", "objection_count", "created_at_chain", "deadline",
    "finalized_at_chain", "version", "block_number", "submitted_at_chain",
}
POSITIVE = {"latest_approved_version", "proposal_id", "baseline_version", "candidate_version", "policy_version", "version"}


def _normalize(field, value):
    if value is None:
        return None
    if field == "deployment_id":
        return normalize_uuid(value)
    if field in HASHES:
        return normalize_bytes32(value)
    if field in ADDRESSES:
        return normalize_address(value)
    if field in UINTS:
        return normalize_uint256(value, positive=field in POSITIVE)
    if field in ("transaction_index", "log_index"):
        if type(value) is not int or value < 0:
            raise ValueError(f"Invalid {field}")
        return value
    if field == "has_breaking":
        if type(value) is not bool:
            raise ValueError("has_breaking must be boolean")
        return int(value)
    if type(value) is not str:
        raise ValueError(f"Invalid {field}")
    return value


class GovernanceRepository:
    """Insert immutable facts; update only current materialized projections.

    A caller owns the transaction and must validate the complete blockchain
    receipt before committing. These methods do not perform RPC calls.
    """

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def _write(self, deployment_id):
        require_transaction(self.connection)
        require_deployment(self.connection, deployment_id)

    def get(self, table, deployment_id, **key):
        if table not in FIELDS or tuple(key) != KEYS[table]:
            raise ValueError("Unknown governance table or incomplete key")
        deployment_id = normalize_uuid(deployment_id)
        where = " AND ".join(f"{column}=?" for column in KEYS[table])
        return self.connection.execute(
            f"SELECT * FROM {table} WHERE deployment_id=? AND {where}",
            (deployment_id, *(_normalize(k, v) for k, v in key.items())),
        ).fetchone()

    def insert(self, table, *, deployment_id, **values):
        """Strict insert. Duplicate or conflicting events fail closed."""
        if table not in FIELDS:
            raise ValueError("Unknown governance table")
        self._write(deployment_id)
        expected = set(FIELDS[table]) - {"deployment_id"}
        if set(values) != expected:
            raise ValueError(f"Missing/extra {table} fields: {sorted(expected ^ set(values))}")
        record = {"deployment_id": deployment_id, **values}
        fields = FIELDS[table]
        columns = ", ".join(fields)
        placeholders = ", ".join("?" for _ in fields)
        self.connection.execute(
            f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",
            tuple(_normalize(field, record[field]) for field in fields),
        )
        return self.get(table, deployment_id, **{k: values[k] for k in KEYS[table]})

    def register_api(self, *, deployment_id, **data):
        return self.insert("apis", deployment_id=deployment_id, **data)

    def register_consumer(self, *, deployment_id, **data):
        return self.insert("consumer_dependencies", deployment_id=deployment_id, **data)

    def remove_consumer(self, *, deployment_id, api_id, consumer_address):
        self._write(deployment_id)
        cursor = self.connection.execute(
            "DELETE FROM consumer_dependencies WHERE deployment_id=? AND api_id=? AND consumer_address=?",
            (normalize_uuid(deployment_id), normalize_bytes32(api_id), normalize_address(consumer_address)),
        )
        if cursor.rowcount != 1:
            raise GovernanceProjectionError("Consumer dependency was not present")

    def create_proposal(self, *, deployment_id, **data):
        return self.insert("proposals", deployment_id=deployment_id, **data)

    def authorize_release(self, *, deployment_id, **data):
        return self.insert("authorized_releases", deployment_id=deployment_id, **data)

    def record_objection(self, *, deployment_id, **data):
        return self.insert("objections", deployment_id=deployment_id, **data)

    def update_api_baseline(self, *, deployment_id, api_id, version, openapi_hash):
        self._write(deployment_id)
        row = self.get("apis", deployment_id, api_id=api_id)
        if row is None or int(normalize_uint256(version, positive=True)) <= int(row["latest_approved_version"]):
            raise GovernanceProjectionError("Baseline update is not monotonic")
        cursor = self.connection.execute(
            "UPDATE apis SET latest_approved_version=?,latest_approved_hash=? "
            "WHERE deployment_id=? AND api_id=?",
            (normalize_uint256(version, positive=True), normalize_bytes32(openapi_hash),
             normalize_uuid(deployment_id), normalize_bytes32(api_id)),
        )
        if cursor.rowcount != 1:
            raise GovernanceProjectionError("API projection not found")

    def update_proposal(self, *, deployment_id, proposal_id, **changes):
        """Apply verified event fields, including final state and objection counters."""
        allowed = {"state", "objection_count", "finalized_at_chain", "finalization_tx_hash"}
        if not changes or not set(changes) <= allowed:
            raise ValueError("Invalid proposal update fields")
        self._write(deployment_id)
        if self.get("proposals", deployment_id, proposal_id=proposal_id) is None:
            raise GovernanceProjectionError("Proposal not found")
        assignments = ", ".join(f"{key}=?" for key in changes)
        parameters = [_normalize(key, value) for key, value in changes.items()]
        self.connection.execute(
            f"UPDATE proposals SET {assignments} WHERE deployment_id=? AND proposal_id=?",
            (*parameters, normalize_uuid(deployment_id), normalize_uint256(proposal_id, positive=True)),
        )

    def correlate_attestation(self, *, deployment_id, proposal_id, attestation_id):
        """Link only a locally verified digest/signature and identical attested fields."""
        self._write(deployment_id)
        proposal = self.get("proposals", deployment_id, proposal_id=proposal_id)
        if proposal is None:
            raise GovernanceProjectionError("Proposal not found")
        attestation = self.connection.execute(
            "SELECT a.*, x.api_id, x.provider_address, x.baseline_version, x.candidate_version, "
            "x.strategy_id, x.policy_version, x.has_breaking, "
            "b.sha256 AS baseline_hash, c.sha256 AS openapi_hash, r.sha256 AS report_hash "
            "FROM attestations a JOIN analyses x ON x.deployment_id=a.deployment_id "
            "AND x.analysis_id=a.analysis_id "
            "JOIN artifacts b ON b.deployment_id=x.deployment_id AND b.artifact_id=x.baseline_artifact_id "
            "JOIN artifacts c ON c.deployment_id=x.deployment_id AND c.artifact_id=x.candidate_artifact_id "
            "JOIN artifacts r ON r.deployment_id=x.deployment_id AND r.artifact_id=x.report_artifact_id "
            "WHERE a.deployment_id=? AND a.attestation_id=?",
            (normalize_uuid(deployment_id), normalize_uuid(attestation_id)),
        ).fetchone()
        if attestation is None:
            raise GovernanceProjectionError("ATTESTATION_NOT_FOUND")
        fields = ("api_id", "provider_address", "baseline_version", "baseline_hash",
                  "candidate_version", "openapi_hash", "report_hash", "strategy_id",
                  "policy_version", "has_breaking", "attestation_digest", "notary_signer")
        if any(proposal[field] != attestation[field] for field in fields):
            raise GovernanceProjectionError("ATTESTATION_MISMATCH")
        self.connection.execute(
            "INSERT INTO proposal_attestations "
            "(deployment_id,proposal_id,attestation_id,attestation_digest,linked_at) "
            "VALUES (?,?,?,?,?)",
            (normalize_uuid(deployment_id), normalize_uint256(proposal_id, positive=True),
             normalize_uuid(attestation_id), proposal["attestation_digest"], utc_now()),
        )
        self.set_correlation_error(deployment_id=deployment_id, proposal_id=proposal_id, error_code=None)

    def set_correlation_error(self, *, deployment_id, proposal_id, error_code):
        self._write(deployment_id)
        if error_code is not None and error_code not in (
            "ATTESTATION_NOT_FOUND", "ARTIFACT_UNAVAILABLE", "ATTESTATION_MISMATCH"
        ):
            raise ValueError("Unsupported correlation diagnostic")
        cursor = self.connection.execute(
            "UPDATE proposals SET correlation_error_code=? WHERE deployment_id=? AND proposal_id=?",
            (error_code, normalize_uuid(deployment_id), normalize_uint256(proposal_id, positive=True)),
        )
        if cursor.rowcount != 1:
            raise GovernanceProjectionError("Proposal not found")

    def api_overview(self, deployment_id, api_id):
        """A consistent local view: API, pending proposal and last checkpoint."""
        return self.connection.execute(
            "SELECT a.*, COALESCE(("
            " SELECT p.proposal_id FROM proposals p WHERE p.deployment_id=a.deployment_id "
            " AND p.api_id=a.api_id AND p.state='Pending'), '0') AS pending_proposal_id,"
            " c.last_processed_block, c.last_processed_block_hash "
            "FROM apis a LEFT JOIN event_checkpoints c ON c.deployment_id=a.deployment_id "
            "WHERE a.deployment_id=? AND a.api_id=?",
            (normalize_uuid(deployment_id), normalize_bytes32(api_id)),
        ).fetchone()

    def list_rows(self, table, deployment_id, *, limit=100, offset=0):
        if table not in FIELDS:
            raise ValueError("Unknown governance table")
        if type(limit) is not int or type(offset) is not int or not 1 <= limit <= 500 or offset < 0:
            raise ValueError("Invalid pagination")
        order = ", ".join(KEYS[table])
        return self.connection.execute(
            f"SELECT * FROM {table} WHERE deployment_id=? ORDER BY {order} LIMIT ? OFFSET ?",
            (normalize_uuid(deployment_id), limit, offset),
        ).fetchall()
