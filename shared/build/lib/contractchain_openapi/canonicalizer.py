import json
from typing import Any


class CanonicalizationError(ValueError):
    """The artifact cannot be serialized without leaving the JSON model."""


def _check_json_model(value: Any, active: set[int]) -> None:
    """Reject Python values json.dumps would silently coerce or omit."""
    if value is None or type(value) in (str, bool, int, float):
        return
    if type(value) not in (dict, list):
        raise CanonicalizationError("Unsupported JSON data type")

    identity = id(value)
    if identity in active:
        raise CanonicalizationError("Cyclic Python data structure")
    active.add(identity)
    try:
        if type(value) is dict:
            for key, child in value.items():
                if type(key) is not str:
                    raise CanonicalizationError("Object keys must be strings")
                _check_json_model(child, active)
        else:
            for child in value:
                _check_json_model(child, active)
    finally:
        active.remove(identity)


def canonicalize(document: dict[str, Any]) -> bytes:
    if type(document) is not dict:
        raise CanonicalizationError("The artifact root must be an object")
    try:
        _check_json_model(document, set())
        return json.dumps(
            document,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8", errors="strict")
    except CanonicalizationError:
        raise
    except (TypeError, ValueError, UnicodeError, OverflowError, RecursionError) as exc:
        raise CanonicalizationError("Artifact cannot be serialized as canonical JSON") from exc
