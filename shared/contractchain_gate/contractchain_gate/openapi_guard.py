from __future__ import annotations

import hashlib
import json
from typing import Any

from .errors import GateOpenApiError


def _canonical_json_bytes(spec: dict[str, Any]) -> bytes:
    return json.dumps(spec, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def compute_runtime_openapi_hash(spec: dict[str, Any]) -> str:
    """Valida e calcola SHA-256 canonico (0x + 64 hex) della specifica runtime."""
    if not isinstance(spec, dict) or not spec:
        raise GateOpenApiError("Specifica OpenAPI runtime non valida o vuota.")
    if "openapi" not in spec or "paths" not in spec:
        raise GateOpenApiError("Specifica OpenAPI runtime priva di campi obbligatori ('openapi', 'paths').")

    canonical: bytes | None = None
    try:
        import contractchain_openapi as openapi_pkg  # type: ignore

        canonicalize_fn = getattr(openapi_pkg, "canonicalize", None)
        if callable(canonicalize_fn):
            res = canonicalize_fn(spec)
            if isinstance(res, (bytes, bytearray)):
                canonical = bytes(res)
            elif isinstance(res, str):
                canonical = res.encode("utf-8")
            elif isinstance(res, dict):
                canonical = _canonical_json_bytes(res)
    except Exception as exc:
        raise GateOpenApiError(f"Canonicalizzazione OpenAPI fallita: {exc}") from exc

    if canonical is None:
        try:
            canonical = _canonical_json_bytes(spec)
        except (TypeError, ValueError) as exc:
            raise GateOpenApiError(f"Impossibile canonicalizzare la specifica OpenAPI runtime: {exc}") from exc

    digest = hashlib.sha256(canonical).hexdigest()
    return f"0x{digest}"


def extract_app_openapi_hash(app: Any) -> str:
    openapi_fn = getattr(app, "openapi", None)
    if not callable(openapi_fn):
        raise GateOpenApiError("L'istanza applicativa non espone un metodo openapi() valido.")
    try:
        spec = openapi_fn()
    except Exception as exc:
        raise GateOpenApiError(f"Errore durante la generazione della specifica OpenAPI runtime: {exc}") from exc
    return compute_runtime_openapi_hash(spec)
