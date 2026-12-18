import re
from dataclasses import dataclass
from typing import Any
from ....schemas.compatibility import TechnicalChange
from ..comparator import (
    HTTP_METHODS,
    ComparisonResult,
    LocatedNode,
    OperationPair,
    _same,
    pointer_child,
)
from ..reference_resolver import ReferenceView


@dataclass(frozen=True, slots=True)
class ParameterRuleResult:
    changes: tuple[TechnicalChange, ...]
    covered_locations: frozenset[str]


def _unwrap(value: Any) -> Any:
    while isinstance(value, ReferenceView):
        if value.recursive or value.siblings:
            return None

        value = value.target

    return value


def _parameter(node: LocatedNode | None) -> dict | None:
    if node is None:
        return None

    value = _unwrap(node.resolved)

    return value if isinstance(value, dict) else None


def _without(value: dict, *keys: str) -> dict:
    return {
        k: v for k, v in value.items()
        if k not in keys
    }


def _types(schema: Any) -> set[str] | None:
    schema = _unwrap(schema)

    if not isinstance(schema, dict) or set(schema) != {"type"}:
        return None

    declared = schema["type"]

    if isinstance(declared, str):
        declared = [declared]

    allowed = {
        "string", "integer", "number",
        "boolean", "null", "object", "array",
    }

    if not isinstance(declared, list) or not declared or any(
        not isinstance(t, str) or t not in allowed
        for t in declared
    ):
        return None

    types = set(declared)

    if "number" in types:
        types.remove("number")
        types.update({"integer", "fractional"})

    return types


def _simple_serialization(parameter: dict) -> bool:
    where = parameter["in"]

    styles = {
        "query": "form",
        "cookie": "form",
        "header": "simple",
    }

    types = _types(parameter.get("schema"))

    return (
        where in styles
        and types is not None
        and types <= {"string", "integer", "fractional", "boolean"}
        and re.fullmatch(
            r"[A-Za-z0-9_.~-]+", parameter["name"]
        ) is not None
        and "content" not in parameter
        and parameter.get("style", styles[where]) == styles[where]
        and not parameter.get("allowReserved", False)
        and not parameter.get("allowEmptyValue", False)
    )


def _ignored_header(name: str, where: str) -> bool:
    return where == "header" and name.lower() in {
        "accept", "content-type", "authorization",
    }


def _independent_parameter(parameter: dict,peers: list[dict]) -> bool:

    if not _simple_serialization(parameter):
        return False

    name, where = parameter["name"], parameter["in"]

    for peer in peers:

        if peer["in"] != where:
            continue

        if where == "header" and peer["name"].lower() == name.lower():
            return False

        if peer["name"] == name or not _simple_serialization(peer):
            return False

    return True


def _security_conflict(parameter: dict, *documents: dict) -> bool:
    for document in documents:

        schemes = document.get(
            "components", {}
        ).get("securitySchemes", {})

        for scheme in schemes.values():

            if "$ref" in scheme:
                return True

            if (
                scheme.get("type") != "apiKey"
                or scheme.get("in") != parameter["in"]
            ):
                continue

            name = scheme.get("name")

            if parameter["in"] == "header" and isinstance(name, str):
                if name.lower() == parameter["name"].lower():
                    return True

            elif name == parameter["name"]:
                return True

    return False


def _context_unchanged(result: ComparisonResult, operation: OperationPair) -> bool:

    if any(not (
        c.location.startswith("/paths/")
        or c.location == "/info/version"
        or c.location.startswith("/components/parameters/")
        or c.location.startswith("/components/schemas/")
    ) for c in result.document_changes):
        return False

    before = operation.operation.baseline
    after = operation.operation.candidate

    if not _same(
        _without(before.resolved, "parameters"),
        _without(after.resolved, "parameters"),
    ):
        return False

    path = next(
        p for p in result.paths
        if p.path == operation.path
    )

    old = _unwrap(path.item.baseline.resolved)
    new = _unwrap(path.item.candidate.resolved)

    return (
        isinstance(old, dict)
        and isinstance(new, dict)
        and _same(
            _without(old, "parameters", *HTTP_METHODS),
            _without(new, "parameters", *HTTP_METHODS),
        )
    )


def _field_location(old: LocatedNode, new: LocatedNode, *fields: str) -> str:

    for node in (new, old):

        location = node.location
        value = node.value

        for field in fields:

            if not isinstance(value, dict) or field not in value:
                break

            location = pointer_child(location, field)
            value = value[field]

        else:
            return location

    return new.location


def _covered_array(operation: OperationPair, classified: dict) -> str | None:

    old = operation.operation.baseline
    new = operation.operation.candidate

    direct = pointer_child(
        pointer_child("/paths", operation.path),
        operation.method.lower(),
    )

    if old.location != direct or new.location != direct:
        return None

    location = pointer_child(direct, "parameters")

    def entries(node):
        result = {}

        for i, p in enumerate(node.value.get("parameters", [])):

            if (
                not isinstance(p, dict)
                or "$ref" in p
                or "name" not in p
                or "in" not in p
            ):
                return None

            result[(p["name"], p["in"])] = (
                p,
                pointer_child(location, i),
            )

        return result

    left, right = entries(old), entries(new)

    if left is None or right is None:
        return None

    common = left.keys() & right.keys()

    if (
        [k for k in left if k in common]
        != [k for k in right if k in common]
    ):
        return None

    pairs = {
        (p.name, p.in_): p.parameter
        for p in operation.parameters
    }

    explained = False

    for key in left.keys() | right.keys():

        a, b = left.get(key), right.get(key)

        if a is not None and b is not None and _same(a[0], b[0]):
            continue

        rules = classified.get(key, set())
        pair = pairs[key]

        if a is None:

            if (
                pair.baseline is not None
                or not rules & {"BC-04", "NBC-03"}
            ):
                return None

        elif b is None:

            if pair.candidate is not None or "BC-03" not in rules:
                return None

        else:

            x, y = a[0], b[0]

            if rules & {"BC-05", "NBC-04"}:
                x = _without(x, "required")
                y = _without(y, "required")

            if (
                "BC-06" in rules
                and isinstance(x.get("schema"), dict)
                and isinstance(y.get("schema"), dict)
            ):
                x = {
                    **x,
                    "schema": _without(x["schema"], "type"),
                }

                y = {
                    **y,
                    "schema": _without(y["schema"], "type"),
                }

            if not rules or not _same(x, y):
                return None

        if a is not None and (
            pair.baseline is None
            or pair.baseline.location != a[1]
        ):
            return None

        if b is not None and (
            pair.candidate is None
            or pair.candidate.location != b[1]
        ):
            return None

        explained = True

    return location if explained else None


def evaluate_parameter_rules(result: ComparisonResult, *, baseline: dict, candidate: dict) -> ParameterRuleResult:

    changes: list[TechnicalChange] = []
    covered: set[str] = set()

    raw_locations = {
        c.location for c in result.document_changes
    }

    for operation in result.operations:

        if (
            operation.operation.baseline is None
            or operation.operation.candidate is None
        ):
            continue

        context_ok = _context_unchanged(result, operation)
        classified = {}

        for p in operation.parameters:

            before = p.parameter.baseline
            after = p.parameter.candidate

            old = _parameter(before)
            new = _parameter(after)

            if (
                _ignored_header(p.name, p.in_)
                or (before is not None and old is None)
                or (after is not None and new is None)
            ):
                continue

            rules = classified.setdefault(
                (p.name, p.in_), set()
            )

            def emit(rule, kind, location, description, **values):

                changes.append(TechnicalChange(
                    ruleId=rule,
                    type=kind,
                    classification=(
                        "BREAKING"
                        if rule.startswith("BC-")
                        else "NON_BREAKING"
                    ),
                    location=location,
                    path=operation.path,
                    method=operation.method,
                    description=description,
                    **values,
                ))

                rules.add(rule)

            if new is None:

                emit(
                    "BC-03",
                    "removed",
                    before.location,
                    "Rimosso un parametro dichiarato.",
                    previousValue=before.value,
                )

                continue

            peers = [
                _parameter(other.parameter.candidate)
                for other in operation.parameters
                if other is not p
                and other.parameter.candidate is not None
            ]

            serialization_ok = (
                all(peer is not None for peer in peers)
                and _independent_parameter(new, peers)
                and not _security_conflict(new, baseline, candidate)
            )

            if old is None:

                if new.get("required", False):

                    emit(
                        "BC-04",
                        "added",
                        after.location,
                        "Aggiunto un parametro dichiarato obbligatorio.",
                        newValue=after.value,
                    )

                elif context_ok and serialization_ok and all(
                    (
                        other.parameter.baseline is not None
                        and not other.parameter.changed
                    )
                    or (
                        other.parameter.baseline is None
                        and (
                            v := _parameter(other.parameter.candidate)
                        ) is not None
                        and not v.get("required", False)
                        and _simple_serialization(v)
                    )
                    for other in operation.parameters
                    if other is not p
                ):

                    emit(
                        "NBC-03",
                        "added",
                        after.location,
                        "Aggiunto un parametro opzionale senza interferenze rilevate.",
                        newValue=after.value,
                    )

                continue

            old_required = old.get("required", False)
            new_required = new.get("required", False)

            if not old_required and new_required:

                emit(
                    "BC-05",
                    "modified",
                    _field_location(before, after, "required"),
                    "Il parametro opzionale è diventato obbligatorio.",
                    previousValue=False,
                    newValue=True,
                )

            elif (
                old_required
                and not new_required
                and p.in_ != "path"
                and context_ok
                and serialization_ok
                and _same(
                    _without(old, "required"),
                    _without(new, "required"),
                )
            ):

                emit(
                    "NBC-04",
                    "modified",
                    _field_location(before, after, "required"),
                    "Il parametro obbligatorio è diventato opzionale senza alterare valori e serializzazione.",
                    previousValue=True,
                    newValue=False,
                )

            old_types = _types(old.get("schema"))
            new_types = _types(new.get("schema"))

            if (
                old_types is not None
                and new_types is not None
                and old_types - new_types
                and "content" not in old
                and "content" not in new
            ):

                emit(
                    "BC-06",
                    "modified",
                    _field_location(before, after, "schema", "type"),
                    "Il nuovo tipo esclude valori ammessi dal tipo precedente.",
                    previousValue=_unwrap(old["schema"])["type"],
                    newValue=_unwrap(new["schema"])["type"],
                )

        location = _covered_array(operation, classified)

        if location is not None and location in raw_locations:
            covered.add(location)

    return ParameterRuleResult(
        tuple(changes),
        frozenset(covered),
    )
