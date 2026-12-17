import math
import re
from typing import Any
from urllib.parse import unquote
from .parser import MAX_DEPTH, MAX_NODES


class ValidationError(ValueError):
    """The document is outside the supported ContractChain profile."""


class ValidationEngineError(RuntimeError):
    """Validation could not be completed; do not attest the document."""


_VERSION = re.compile(r"3\.1\.(?:0|[1-9][0-9]*)")
_FRAGMENT = re.compile(r"(?:[A-Za-z0-9._~!$&'()*+,;=:@/?-]|%[0-9A-Fa-f]{2})*")
_ARRAY_INDEX = re.compile(r"0|[1-9][0-9]*")
_BAD_ESCAPE = re.compile(r"~(?:[^01]|$)")


def resolve_local_reference(document: dict[str, Any], reference: str) -> Any:
    """Resolve one URI-fragment JSON Pointer, without following nested refs."""
    if not isinstance(reference, str) or not reference.startswith("#"):
        raise ValidationError("Only local fragment references are supported")
    fragment = reference[1:]
    if not _FRAGMENT.fullmatch(fragment):
        raise ValidationError("Invalid URI fragment in reference")
    try:
        pointer = unquote(fragment, encoding="utf-8", errors="strict")
    except UnicodeError as exc:
        raise ValidationError("Invalid UTF-8 in reference") from exc
    if pointer == "":
        return document
    if not pointer.startswith("/"):
        raise ValidationError("Reference must contain a JSON Pointer, not an anchor")
    current: Any = document
    for raw_token in pointer[1:].split("/"):
        if _BAD_ESCAPE.search(raw_token):
            raise ValidationError("Invalid JSON Pointer escape")
        token = raw_token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict) and token in current:
            current = current[token]
        elif isinstance(current, list) and _ARRAY_INDEX.fullmatch(token):
            # Avoid converting arbitrarily large integer strings.
            if len(token) > len(str(len(current))) or int(token) >= len(current):
                raise ValidationError("JSON Pointer array index is out of bounds")
            current = current[int(token)]
        else:
            raise ValidationError("JSON Pointer target does not exist")
    return current


def _check_profile(document: dict[str, Any]) -> None:
    count = 0
    active: set[int] = set()

    def visit(value: Any, depth: int) -> None:
        nonlocal count
        count += 1
        if depth > MAX_DEPTH or count > MAX_NODES:
            raise ValidationError("Document exceeds structural limits")
        if type(value) is str:
            try:
                value.encode("utf-8", errors="strict")
            except UnicodeError as exc:
                raise ValidationError("String is not representable in UTF-8") from exc
        elif value is None or type(value) in (bool, int):
            return
        elif type(value) is float:
            if not math.isfinite(value):
                raise ValidationError("Non-finite number")
        elif type(value) in (dict, list):
            identity = id(value)
            if identity in active:
                raise ValidationError("Cyclic Python data structure")
            active.add(identity)
            try:
                if isinstance(value, dict):
                    for key, child in value.items():
                        if type(key) is not str:
                            raise ValidationError("Object keys must be strings")
                        visit(key, depth + 1)
                        if key in ("$id", "$dynamicRef", "$recursiveRef"):
                            raise ValidationError(f"Unsupported reference keyword: {key}")
                        if key == "$ref":
                            resolve_local_reference(document, child)
                        visit(child, depth + 1)
                else:
                    for child in value:
                        visit(child, depth + 1)
            finally:
                active.remove(identity)
        else:
            raise ValidationError("Unsupported JSON data type")

    visit(document, 0)


def _deny_retrieval(*args: Any, **kwargs: Any) -> Any:
    raise ValidationEngineError("External reference retrieval is disabled")


class _OfflineHandlers(dict):

    def __contains__(self, scheme: object) -> bool:
        return True

    def __missing__(self, scheme: str) -> Any:
        return _deny_retrieval


def _validate_standard(document: dict[str, Any]) -> None:
    try:
        from openapi_spec_validator import OpenAPIV31SpecValidator
        from jsonschema.exceptions import ValidationError as SchemaValidationError
    except ImportError as exc:
        raise ValidationEngineError("OpenAPI validation dependency unavailable") from exc

    class OfflineValidator(OpenAPIV31SpecValidator):
        resolver_handlers = _OfflineHandlers({
            scheme: _deny_retrieval
            for scheme in OpenAPIV31SpecValidator.resolver_handlers
        })

    try:
        OfflineValidator(document).validate()
    except SchemaValidationError as exc:
        raise ValidationError("OpenAPI 3.1 validation failed: " + exc.message) from exc
    except ValidationEngineError:
        raise
    except Exception as exc:
        raise ValidationEngineError("OpenAPI validation could not be completed") from exc


def validate_openapi(document: dict[str, Any]) -> None:
    """Validate a parsed or runtime document; return None only on success."""
    if type(document) is not dict:
        raise ValidationError("The OpenAPI document root must be an object")
    version = document.get("openapi")
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        raise ValidationError("Only OpenAPI 3.1.x is supported")
    _check_profile(document)
    _validate_standard(document)
