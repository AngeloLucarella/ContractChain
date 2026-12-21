from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .errors import GateConfigError

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


@dataclass(frozen=True)
class GateConfig:
    provider_address: str
    api_slug: str
    version: int
    manifest_path: Path
    rpc_url: str
    rpc_timeout_seconds: float = 5.0
    total_budget_seconds: float = 15.0
    expected_chain_id: int | None = None
    require_bytecode: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.provider_address, str) or not re.fullmatch(
            r"0x[0-9a-fA-F]{40}", self.provider_address.strip()
        ):
            raise GateConfigError("provider_address deve essere un indirizzo Ethereum valido (0x + 40 hex).")
        slug = self.api_slug.strip()
        if not _SLUG_RE.fullmatch(slug) or len(slug) > 64:
            raise GateConfigError("api_slug non valido (atteso kebab-case ASCII <= 64 caratteri).")
        if isinstance(self.version, bool) or not isinstance(self.version, int) or self.version < 1:
            raise GateConfigError("version deve essere un intero >= 1.")
        if not self.rpc_url or not self.rpc_url.strip():
            raise GateConfigError("rpc_url obbligatorio.")
        if self.rpc_timeout_seconds <= 0:
            raise GateConfigError("rpc_timeout_seconds deve essere > 0.")
        if self.total_budget_seconds <= 0:
            raise GateConfigError("total_budget_seconds deve essere > 0.")
