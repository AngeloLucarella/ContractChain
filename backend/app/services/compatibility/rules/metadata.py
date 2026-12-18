import re
from dataclasses import dataclass
from ....schemas.compatibility import TechnicalChange
from ..comparator import (
    HTTP_METHODS,
    ComparisonResult,
    StructuralChange,
    _same,
    _diff,
    pointer_child,
)
from .response_keys import is_response_key

@dataclass(frozen=True, slots=True)
class MetadataRuleResult:
    changes: tuple[TechnicalChange, ...]
    covered_locations: frozenset[str]


def _tokens(pointer: str) -> list[str]:

    if pointer == "":
        return []

    if not pointer.startswith("/"):
        raise ValueError("Invalid JSON Pointer")

    return [
        token.replace("~1", "/").replace("~0", "~")
        for token in pointer[1:].split("/")
    ]


def _index(value: str) -> bool:
    return re.fullmatch(r"0|[1-9][0-9]*", value) is not None


def _schema_metadata(tokens: list[str]) -> bool:

    if not tokens:
        return False

    if tokens in (["description"], ["title"]):
        return True

    if (
        len(tokens) >= 3
        and tokens[0] in {
            "properties",
            "$defs",
            "patternProperties",
            "dependentSchemas",
        }
    ):
        return _schema_metadata(tokens[2:])

    if tokens[0] in {
        "items",
        "additionalProperties",
        "contains",
        "not",
        "if",
        "then",
        "else",
    }:
        return _schema_metadata(tokens[1:])

    if (
        len(tokens) >= 3
        and tokens[0] in {
            "allOf", "anyOf", "oneOf", "prefixItems",
        }
        and _index(tokens[1])
    ):
        return _schema_metadata(tokens[2:])

    return False


def _content_metadata(tokens: list[str]) -> bool:

    return (
        len(tokens) >= 3
        and tokens[1] == "schema"
        and _schema_metadata(tokens[2:])
    )


def _parameter_metadata(tokens: list[str]) -> bool:

    if tokens == ["description"]:
        return True

    if tokens and tokens[0] == "schema":
        return _schema_metadata(tokens[1:])

    if tokens and tokens[0] == "content":
        return _content_metadata(tokens[1:])

    return False


def _body_metadata(tokens: list[str]) -> bool:

    if tokens == ["description"]:
        return True

    if tokens and tokens[0] == "content":
        return _content_metadata(tokens[1:])

    return False


def _operation_metadata(tokens: list[str]) -> bool:

    if tokens in (["summary"], ["description"]):
        return True

    if (
        len(tokens) >= 3
        and tokens[0] == "parameters"
        and _index(tokens[1])
    ):
        return _parameter_metadata(tokens[2:])

    if tokens and tokens[0] == "requestBody":
        return _body_metadata(tokens[1:])

    if (
        len(tokens) >= 3
        and tokens[0] == "responses"
        and is_response_key(tokens[1])
    ):
        return _body_metadata(tokens[2:])

    return False


def _path_item_metadata(tokens: list[str]) -> bool:

    if tokens in (["summary"], ["description"]):
        return True

    if (
        len(tokens) >= 3
        and tokens[0] == "parameters"
        and _index(tokens[1])
    ):
        return _parameter_metadata(tokens[2:])

    if tokens and tokens[0] in HTTP_METHODS:
        return _operation_metadata(tokens[1:])

    return False


def is_recognized_metadata(pointer: str) -> bool:

    tokens = _tokens(pointer)

    if tokens in (
        ["info", "title"],
        ["info", "description"],
        ["info", "summary"],
    ):
        return True

    # Declared Path Items.
    if (
        len(tokens) >= 3
        and tokens[0] == "paths"
        and tokens[1].startswith("/")
    ):
        return _path_item_metadata(tokens[2:])

    if len(tokens) >= 4 and tokens[0] == "components":

        category = tokens[1]
        rest = tokens[3:]

        if category == "schemas":
            return _schema_metadata(rest)

        if category == "parameters":
            return _parameter_metadata(rest)

        if category in {"requestBodies", "responses"}:
            return _body_metadata(rest)

        if category == "pathItems":
            return _path_item_metadata(rest)

    return False

def _is_parameter_array(pointer: str) -> bool:

    tokens = _tokens(pointer)

    if (
        len(tokens) == 3
        and tokens[0] == "paths"
        and tokens[1].startswith("/")
        and tokens[2] == "parameters"
    ):
        return True

    if (
        len(tokens) == 4
        and tokens[0] == "paths"
        and tokens[1].startswith("/")
        and tokens[2] in HTTP_METHODS
        and tokens[3] == "parameters"
    ):
        return True

    if (
        len(tokens) == 4
        and tokens[:2] == ["components", "pathItems"]
        and tokens[3] == "parameters"
    ):
        return True

    if (
        len(tokens) == 5
        and tokens[:2] == ["components", "pathItems"]
        and tokens[3] in HTTP_METHODS
        and tokens[4] == "parameters"
    ):
        return True

    return False


def _metadata_array_changes(change: StructuralChange) -> tuple[StructuralChange, ...]:

    if (
        change.type != "modified"
        or not _is_parameter_array(change.location)
    ):
        return ()

    old = change.previous_value
    new = change.new_value

    if (
        not isinstance(old, list)
        or not isinstance(new, list)
        or len(old) != len(new)
    ):
        return ()

    differences: list[StructuralChange] = []

    for index, (before, after) in enumerate(zip(old, new)):

        if not isinstance(before, dict) or not isinstance(after, dict):
            return ()

        if _same(before, after):
            continue

        _diff(
            before,
            after,
            pointer_child(change.location, index),
            differences,
        )

    for difference in differences:

        if not is_recognized_metadata(difference.location):
            return ()

        if (
            difference.type != "added"
            and not isinstance(difference.previous_value, str)
        ):
            return ()

        if (
            difference.type != "removed"
            and not isinstance(difference.new_value, str)
        ):
            return ()

    return tuple(differences)

def evaluate_metadata_rules(result: ComparisonResult, *, covered_locations: frozenset[str] = frozenset()) -> MetadataRuleResult:

    changes = []
    covered = set()

    def classify(change: StructuralChange):

        values = {}

        if change.type != "added":
            values["previousValue"] = change.previous_value

        if change.type != "removed":
            values["newValue"] = change.new_value

        if not all(
            isinstance(value, str)
            for value in values.values()
        ):
            return None

        if (
            change.location == "/info/version"
            and change.type == "modified"
        ):
            rule = "NBC-12"
            description = "Aggiornato il metadato info.version."

        elif is_recognized_metadata(change.location):
            rule = "NBC-11"
            description = "Modificato un metadato OpenAPI riconosciuto."

        else:
            return None

        return TechnicalChange(
            ruleId=rule,
            type=change.type,
            classification="NON_BREAKING",
            location=change.location,
            description=description,
            **values,
        )

    for change in result.document_changes:

        if change.location in covered_locations:
            continue

        direct = classify(change)

        if direct is not None:

            changes.append(direct)
            covered.add(change.location)

            continue

        nested = _metadata_array_changes(change)

        if not nested:
            continue

        classified = [
            classify(item)
            for item in nested
        ]

        if any(item is None for item in classified):
            continue

        changes.extend(classified)

        covered.add(change.location)

    return MetadataRuleResult(
        tuple(changes),
        frozenset(covered),
    )
