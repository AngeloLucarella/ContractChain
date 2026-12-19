import hashlib
import re
import secrets
import sqlite3
from dataclasses import dataclass, field
from uuid import uuid4
from ..database import (
    PersistenceError,
    normalize_address,
    normalize_uuid,
    utc_now,
)


class IdentityError(PersistenceError):
    """Invalid identity operation."""


@dataclass(frozen=True, slots=True)
class IssuedCredential:

    credential_id: str
    wallet_address: str
    api_key: str = field(repr=False)


def hash_api_key(api_key: str) -> str:

    if type(api_key) is not str or not re.fullmatch(
        r"[A-Za-z0-9_-]{43}", api_key
    ):
        raise IdentityError("Invalid API key format")

    return "0x" + hashlib.sha256(
        api_key.encode("ascii")
    ).hexdigest()


def validate_email(email: str) -> str:

    if type(email) is not str or len(email) > 254:
        raise IdentityError("Invalid email address")

    pattern = (
        r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
        r"(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
        r"@"
        r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}"
        r"[A-Za-z0-9])?\.)+"
        r"[A-Za-z]{2,63}"
    )

    if not re.fullmatch(pattern, email):
        raise IdentityError("Invalid email address")

    local, domain = email.rsplit("@", 1)

    if len(local) > 64:
        raise IdentityError("Invalid email address")

    return local + "@" + domain.lower()


class IdentityRepository:

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def _require_transaction(self) -> None:

        if not self.connection.in_transaction:
            raise PersistenceError(
                "Identity writes require a transaction"
            )

    def create_organization(self, wallet_address: str, display_name: str) -> sqlite3.Row:

        self._require_transaction()

        wallet_address = normalize_address(
            wallet_address
        )

        if (
            type(display_name) is not str
            or not display_name.strip()
            or any(ord(char) < 32 for char in display_name)
        ):
            raise IdentityError(
                "Invalid organization display name"
            )

        self.connection.execute(
            """
            INSERT INTO organizations (
                wallet_address,
                display_name,
                created_at
            )
            VALUES (?, ?, ?)
            """,
            (
                wallet_address,
                display_name.strip(),
                utc_now(),
            ),
        )

        return self.get_organization(wallet_address)

    def get_organization(self, wallet_address: str) -> sqlite3.Row | None:

        return self.connection.execute(
            """
            SELECT *
            FROM organizations
            WHERE wallet_address = ?
            """,
            (normalize_address(wallet_address),),
        ).fetchone()

    def issue_credential(self, wallet_address: str) -> IssuedCredential:

        self._require_transaction()

        wallet_address = normalize_address(
            wallet_address
        )

        if self.get_organization(wallet_address) is None:
            raise IdentityError(
                "Organization does not exist"
            )

        api_key = secrets.token_urlsafe(32)

        credential_id = str(uuid4())

        self.connection.execute(
            """
            INSERT INTO api_credentials (
                credential_id,
                wallet_address,
                api_key_hash,
                is_active,
                created_at,
                revoked_at
            )
            VALUES (?, ?, ?, 1, ?, NULL)
            """,
            (
                credential_id,
                wallet_address,
                hash_api_key(api_key),
                utc_now(),
            ),
        )

        return IssuedCredential(
            credential_id=credential_id,
            wallet_address=wallet_address,
            api_key=api_key,
        )

    def authenticate(self, api_key: str) -> sqlite3.Row | None:

        try:
            digest = hash_api_key(api_key)

        except IdentityError:
            return None

        return self.connection.execute(
            """
            SELECT
                c.credential_id,
                o.wallet_address,
                o.display_name
            FROM api_credentials AS c
            JOIN organizations AS o
                ON o.wallet_address = c.wallet_address
            WHERE c.api_key_hash = ?
              AND c.is_active = 1
              AND c.revoked_at IS NULL
            """,
            (digest,),
        ).fetchone()

    def revoke_credential(self, credential_id: str) -> bool:

        self._require_transaction()

        cursor = self.connection.execute(
            """
            UPDATE api_credentials
            SET is_active = 0,
                revoked_at = ?
            WHERE credential_id = ?
              AND is_active = 1
            """,
            (
                utc_now(),
                normalize_uuid(credential_id),
            ),
        )

        return cursor.rowcount == 1

    def get_credentials(self, wallet_address: str) -> list[sqlite3.Row]:

        return self.connection.execute(
            """
            SELECT
                credential_id,
                wallet_address,
                is_active,
                created_at,
                revoked_at
            FROM api_credentials
            WHERE wallet_address = ?
            ORDER BY created_at, credential_id
            """,
            (normalize_address(wallet_address),),
        ).fetchall()

    def get_active_contact(
        self,
        wallet_address: str,
    ) -> sqlite3.Row | None:

        return self.connection.execute(
            """
            SELECT *
            FROM organization_contacts
            WHERE wallet_address = ?
              AND is_active = 1
            """,
            (normalize_address(wallet_address),),
        ).fetchone()

    def replace_contact(self, wallet_address: str, email: str) -> sqlite3.Row:

        self._require_transaction()

        wallet_address = normalize_address(
            wallet_address
        )

        email = validate_email(email)

        if self.get_organization(wallet_address) is None:
            raise IdentityError(
                "Organization does not exist"
            )

        current = self.get_active_contact(
            wallet_address
        )

        if current is not None and current["email"] == email:
            return current

        now = utc_now()

        self.connection.execute(
            """
            UPDATE organization_contacts
            SET is_active = 0,
                updated_at = ?
            WHERE wallet_address = ?
              AND is_active = 1
            """,
            (now, wallet_address),
        )

        self.connection.execute(
            """
            INSERT INTO organization_contacts (
                contact_id,
                wallet_address,
                email,
                is_active,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, 1, ?, ?)
            """,
            (
                str(uuid4()),
                wallet_address,
                email,
                now,
                now,
            ),
        )

        return self.get_active_contact(
            wallet_address
        )

    def deactivate_contact(self, wallet_address: str) -> bool:

        self._require_transaction()

        cursor = self.connection.execute(
            """
            UPDATE organization_contacts
            SET is_active = 0,
                updated_at = ?
            WHERE wallet_address = ?
              AND is_active = 1
            """,
            (
                utc_now(),
                normalize_address(wallet_address),
            ),
        )

        return cursor.rowcount == 1
