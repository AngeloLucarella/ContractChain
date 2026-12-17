import json
import math
import re
from decimal import Decimal, InvalidOperation
from pathlib import PurePath
from typing import Any
import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode


class ParseError(ValueError):
    """The upload cannot be represented safely in the supported model."""


# Isolate scalar resolution from PyYAML's default YAML 1.1 rules.
class _JsonModelLoader(yaml.SafeLoader):
    yaml_implicit_resolvers = {}


# Operational safeguards for both input formats. Count expanded YAML aliases
# as separate occurrences so the resulting JSON tree cannot grow unchecked.
MAX_DEPTH = 100
MAX_NODES = 250_000


class _TreeBudget:
    def __init__(self) -> None:
        self.nodes = 0

    def visit(self, depth: int) -> None:
        if depth > MAX_DEPTH:
            raise ParseError("Document nesting limit exceeded")
        self.nodes += 1
        if self.nodes > MAX_NODES:
            raise ParseError("Document node limit exceeded")


_TAG = "tag:yaml.org,2002:"
_BOOL = re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$")
_NULL = re.compile(r"^(?:null|Null|NULL|~)?$")
_INT = re.compile(r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$")
_FLOAT = re.compile(
    r"^[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?$"
)
_NONFINITE = re.compile(r"^[-+]?(?:\.?inf(?:inity)?|\.?nan)$", re.IGNORECASE)

for tag, pattern, initials in (
    ("null", _NULL, ["n", "N", "~", ""]),
    ("bool", _BOOL, list("tTfF")),
    ("int", _INT, list("-+0123456789")),
    ("float", _FLOAT, list("-+.0123456789")),
    ("float", _NONFINITE, list("-+.iInN")),
    ("merge", re.compile(r"^<<$"), ["<"]),
):
    _JsonModelLoader.add_implicit_resolver(_TAG + tag, pattern, initials)


def _decimal_to_float(token: str) -> float:
    """Require preservation of the decimal value in the JSON round trip."""
    try:
        original = Decimal(token)
        value = float(token)
    except (ValueError, OverflowError, InvalidOperation) as exc:
        raise ParseError(f"Invalid decimal: {token}") from exc
    if not math.isfinite(value) or Decimal(str(value)) != original:
        raise ParseError(f"Non-finite or lossy decimal: {token}")
    return value


def _reject_constant(token: str) -> None:
    raise ParseError(f"Non-finite JSON number: {token}")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ParseError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _check_utf8(text: str) -> str:
    # Escaped lone surrogates can survive json.loads but cannot be UTF-8 encoded.
    text.encode("utf-8", errors="strict")
    return text


def _check_json_strings(value: Any, budget: _TreeBudget, depth: int = 0) -> None:
    budget.visit(depth)
    if isinstance(value, str):
        _check_utf8(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            budget.visit(depth + 1)
            _check_utf8(key)
            _check_json_strings(item, budget, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_json_strings(item, budget, depth + 1)


def _yaml_scalar(node: ScalarNode) -> Any:
    tag, value = node.tag, node.value
    if tag == _TAG + "str":
        return _check_utf8(value)
    if tag == _TAG + "null" and _NULL.fullmatch(value):
        return None
    if tag == _TAG + "bool" and _BOOL.fullmatch(value):
        return value.lower() == "true"
    if tag == _TAG + "int" and _INT.fullmatch(value):
        if value.startswith(("0o", "0x")):
            return int(value, 0)
        return int(value, 10)
    if tag == _TAG + "float":
        if _NONFINITE.fullmatch(value):
            raise ParseError(f"Non-finite YAML number: {value}")
        if _FLOAT.fullmatch(value):
            return _decimal_to_float(value)
    raise ParseError(f"Unsupported YAML scalar or tag: {tag}")


def _yaml_value(
    node: Any, active: set[int], budget: _TreeBudget, depth: int = 0
) -> Any:
    """Expand safe YAML nodes into an independent, bounded JSON tree."""
    identity = id(node)
    if identity in active:
        raise ParseError("Cyclic YAML alias")
    budget.visit(depth)
    active.add(identity)
    try:
        if isinstance(node, ScalarNode):
            result = _yaml_scalar(node)
        elif isinstance(node, SequenceNode) and node.tag == _TAG + "seq":
            result = [_yaml_value(item, active, budget, depth + 1) for item in node.value]
        elif isinstance(node, MappingNode) and node.tag == _TAG + "map":
            result = {}
            for key_node, value_node in node.value:
                if not isinstance(key_node, ScalarNode) or key_node.tag != _TAG + "str":
                    raise ParseError("YAML object keys must be strings; merge keys are unsupported")
                budget.visit(depth + 1)
                key = _check_utf8(key_node.value)
                if key in result:
                    raise ParseError(f"Duplicate YAML key: {key!r}")
                result[key] = _yaml_value(value_node, active, budget, depth + 1)
        else:
            raise ParseError(f"Unsupported YAML node or tag: {node.tag}")
        return result
    finally:
        active.remove(identity)


def parse_openapi(raw: bytes, filename: str) -> dict[str, Any]:
    """Parse a .json, .yaml or .yml document without performing validation."""
    suffix = PurePath(filename).suffix.lower()
    if suffix not in {".json", ".yaml", ".yml"}:
        raise ParseError("Expected a .json, .yaml or .yml file")
    try:
        text = raw.decode("utf-8", errors="strict")
        if suffix == ".json":
            document = json.loads(
                text,
                object_pairs_hook=_unique_object,
                parse_float=_decimal_to_float,
                parse_constant=_reject_constant,
            )
            _check_json_strings(document, _TreeBudget())
        else:
            node = yaml.compose(text, Loader=_JsonModelLoader)
            document = _yaml_value(node, set(), _TreeBudget()) if node is not None else None
        if not isinstance(document, dict):
            raise ParseError("The OpenAPI document root must be an object")
        return document
    except ParseError:
        raise
    except (UnicodeError, ValueError, RecursionError, yaml.YAMLError) as exc:
        raise ParseError("Invalid or unsupported document") from exc
