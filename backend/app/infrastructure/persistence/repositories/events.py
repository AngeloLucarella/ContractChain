"""Blockchain log and checkpoint repositories; event ingestion uses caller-owned transactions."""
import json
import sqlite3

from ..database import (
    PersistenceError, normalize_address, normalize_bytes32,
    normalize_uint256, normalize_uuid, utc_now,
)
from .analysis import require_transaction, require_deployment


class EventPersistenceError(PersistenceError):
    """Conflicting log, checkpoint, or event ingestion state."""


def _canonical_payload(payload):
    if type(payload) is not dict:
        raise ValueError("Blockchain event payload must be an object")
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


class BlockchainEventRepository:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def _write(self, deployment_id):
        require_transaction(self.connection)
        return require_deployment(self.connection, deployment_id)

    def checkpoint(self, deployment_id):
        return self.connection.execute(
            "SELECT * FROM event_checkpoints WHERE deployment_id=?",
            (normalize_uuid(deployment_id),),
        ).fetchone()

    def require_checkpoint(self, deployment_id, *, block_number=None, block_hash=None):
        """Guard optimistic batches fetched before BEGIN IMMEDIATE."""
        row = self.checkpoint(deployment_id)
        if block_number is None:
            if row is not None:
                raise EventPersistenceError("Checkpoint changed during RPC acquisition")
        elif row is None or (
            row["last_processed_block"] != normalize_uint256(block_number)
            or row["last_processed_block_hash"] != normalize_bytes32(block_hash)
        ):
            raise EventPersistenceError("Checkpoint changed during RPC acquisition")
        return row

    def record(
        self, *, deployment_id, chain_id, contract_address,
        block_number, block_hash, transaction_hash,
        transaction_index, log_index, event_name, event_payload,
    ):
        """Return (row, inserted); exact replay is harmless, conflicting replay fails."""
        ctx = self._write(deployment_id)
        deployment_id = normalize_uuid(deployment_id)
        chain_id = normalize_uint256(chain_id)
        if chain_id != ctx["chain_id"]:
            raise EventPersistenceError("Event belongs to a different blockchain")
        address = normalize_address(contract_address)
        if address not in (ctx["governance_address"], ctx["registry_address"]):
            raise EventPersistenceError("Unknown event emitter")
        block_number = normalize_uint256(block_number)
        block_hash = normalize_bytes32(block_hash)
        transaction_hash = normalize_bytes32(transaction_hash)
        if any(type(x) is not int or x < 0 for x in (transaction_index, log_index)):
            raise ValueError("Invalid blockchain event index")
        if type(event_name) is not str or not event_name or len(event_name) > 128:
            raise ValueError("Invalid blockchain event name")
        payload = _canonical_payload(event_payload)
        existing = self.connection.execute(
            "SELECT * FROM blockchain_events WHERE deployment_id=? "
            "AND contract_address=? AND block_hash=? AND log_index=?",
            (deployment_id, address, block_hash, log_index),
        ).fetchone()
        if existing is not None:
            actual = (existing["chain_id"], existing["block_number"], existing["transaction_hash"],
                      existing["transaction_index"], existing["event_name"], existing["event_payload"])
            expected = (chain_id, block_number, transaction_hash, transaction_index, event_name, payload)
            if actual != expected:
                raise EventPersistenceError("Conflicting log at an existing event identity")
            return existing, False
        cursor = self.connection.execute(
            "INSERT INTO blockchain_events "
            "(deployment_id,chain_id,contract_address,block_number,block_hash,"
            "transaction_hash,transaction_index,log_index,event_name,event_payload,processed_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (deployment_id, chain_id, address, block_number, block_hash, transaction_hash,
             transaction_index, log_index, event_name, payload, utc_now()),
        )
        return self.connection.execute(
            "SELECT * FROM blockchain_events WHERE event_id=?",
            (cursor.lastrowid,),
        ).fetchone(), True

    def advance_checkpoint(
        self, *, deployment_id, block_number, block_hash,
        expected_block=None, expected_hash=None,
    ):
        """Only call after all logs, projections, and outbox tasks have been written."""
        self._write(deployment_id)
        self.require_checkpoint(deployment_id, block_number=expected_block, block_hash=expected_hash)
        new_block = normalize_uint256(block_number)
        new_hash = normalize_bytes32(block_hash)
        current = self.checkpoint(deployment_id)
        if current is not None and int(new_block) <= int(current["last_processed_block"]):
            raise EventPersistenceError("Checkpoint must advance monotonically")
        if current is None:
            self.connection.execute(
                "INSERT INTO event_checkpoints "
                "(deployment_id,last_processed_block,last_processed_block_hash,updated_at) "
                "VALUES (?,?,?,?)",
                (normalize_uuid(deployment_id), new_block, new_hash, utc_now()),
            )
        else:
            self.connection.execute(
                "UPDATE event_checkpoints SET last_processed_block=?, "
                "last_processed_block_hash=?, updated_at=? WHERE deployment_id=?",
                (new_block, new_hash, utc_now(), normalize_uuid(deployment_id)),
            )
        return self.checkpoint(deployment_id)

    def list_events(self, deployment_id, *, after_block=None, limit=500):
        if type(limit) is not int or not 1 <= limit <= 5000:
            raise ValueError("Invalid event limit")
        sql = "SELECT * FROM blockchain_events WHERE deployment_id=?"
        args = [normalize_uuid(deployment_id)]
        if after_block is not None:
            number = normalize_uint256(after_block)
            sql += " AND (length(block_number)>? OR (length(block_number)=? AND block_number COLLATE BINARY>?))"
            args += [len(number), len(number), number]
        sql += " ORDER BY length(block_number), block_number COLLATE BINARY, transaction_index, log_index, event_id LIMIT ?"
        return self.connection.execute(sql, (*args, limit)).fetchall()

    def apply_batch(
        self, *, deployment_id, events, last_block, last_block_hash,
        expected_block=None, expected_hash=None, project=None,
    ):
        """One transaction: caller supplies already-verified ordered events.

        project(row, connection) writes projections/outbox in this same transaction.
        The callback must not perform RPC/network I/O.
        """
        self._write(deployment_id)
        self.require_checkpoint(deployment_id, block_number=expected_block, block_hash=expected_hash)
        previous = None
        for event in events:
            key = (int(normalize_uint256(event["block_number"])),
                   event["transaction_index"], event["log_index"])
            if previous is not None and key <= previous:
                raise EventPersistenceError("Events are not in canonical blockchain order")
            if key[0] > int(normalize_uint256(last_block)):
                raise EventPersistenceError("Event after requested checkpoint")
            previous = key
            row, inserted = self.record(deployment_id=deployment_id, **event)
            if inserted and project is not None:
                project(row, self.connection)
        return self.advance_checkpoint(
            deployment_id=deployment_id, block_number=last_block, block_hash=last_block_hash,
            expected_block=expected_block, expected_hash=expected_hash,
        )
