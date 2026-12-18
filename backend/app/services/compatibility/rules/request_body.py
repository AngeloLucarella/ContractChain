from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote
from jsonschema import Draft202012Validator
from contractchain_openapi import resolve_local_reference
from ....schemas.compatibility import TechnicalChange
from ..comparator import (
    ComparisonResult,
    _same,
    pointer_child,
)
from ..reference_resolver import ReferenceView
from .parameters import _types


@dataclass(frozen=True, slots=True)
class RequestBodyRuleResult:
    changes: tuple[TechnicalChange, ...]
    covered_locations: frozenset[str]


@dataclass(frozen=True, slots=True)
class _Node:
    location: str
    raw: Any
    view: Any
    direct: bool

    def child(self, key: str):
        if not isinstance(self.view, dict) or key not in self.view:
            return None

        return _Node(
            pointer_child(self.location, key),
            self.raw[key],
            self.view[key],
            self.direct,
        )


def _open(node, document):
    while node is not None and isinstance(node.view, ReferenceView):

        ref = node.view

        if ref.recursive or ref.siblings:
            return None

        node = _Node(
            unquote(
                ref.reference[1:],
                encoding="utf-8",
                errors="strict",
            ),
            resolve_local_reference(document, ref.reference),
            ref.target,
            False,
        )

    return node


def _plain(value):
    while isinstance(value, ReferenceView):

        if value.recursive or value.siblings:
            return None

        value = value.target

    return value


def _shape(value):
    if not isinstance(value, dict):
        return value

    return {
        k: v for k, v in value.items()
        if k not in {"title", "description"}
    }


def _type_set(value):
    return _types(_shape(_plain(value)))


def _object(value):
    return (
        isinstance(value, dict)
        and value.get("type") == "object"
        and set(_shape(value)) <= {
            "type",
            "properties",
            "required",
            "additionalProperties",
        }
    )


def _enum(value):

    if (
        not isinstance(value, dict)
        or "enum" not in value
        or not set(_shape(value)) <= {"type", "enum"}
    ):
        return None

    if "type" in value and _types({"type": value["type"]}) is None:
        return None

    if any(
        v is not None and type(v) not in (str, bool, int, float)
        for v in value["enum"]
    ):
        return None

    validator = Draft202012Validator(value)

    return [
        v for v in value["enum"]
        if validator.is_valid(v)
    ]


def _inhabited(value):
    """Prove satisfiability only in the supported simple subset."""

    value = _plain(value)

    if value is True or _same(value, {}):
        return True

    if _type_set(value) is not None:
        return True

    options = _enum(value)

    if options is not None:
        return bool(options)

    if _object(value):

        properties = value.get("properties", {})
        additional = value.get("additionalProperties", True)

        return all(
            _inhabited(properties.get(k, additional))
            for k in value.get("required", [])
        )

    return False


def _accepts_additional(old, new):

    old, new = _plain(old), _plain(new)

    if old is False or new is True or _same(new, {}):
        return True

    if old is None or new is None:
        return False

    if _same(old, new):
        return True

    a, b = _type_set(old), _type_set(new)

    return (
        a is not None
        and b is not None
        and a <= b
    )


def evaluate_request_body_rules(result: ComparisonResult, *, baseline: dict, candidate: dict) -> RequestBodyRuleResult:

    changes = []
    covered = set()

    raw_keys = {
        (c.location, c.type)
        for c in result.document_changes
    }

    for operation in result.operations:

        old = operation.operation.baseline
        new = operation.operation.candidate

        if old is None or new is None:
            continue

        direct = pointer_child(
            pointer_child("/paths", operation.path),
            operation.method.lower(),
        )

        left = _Node(
            old.location,
            old.value,
            old.resolved,
            old.location == direct,
        )

        right = _Node(
            new.location,
            new.value,
            new.resolved,
            new.location == direct,
        )

        def cover(a, b):

            kind = (
                "added" if a is None
                else "removed" if b is None
                else "modified"
            )

            node = b if b is not None else a

            if node.direct and (
                a is None
                or b is None
                or (
                    a.direct
                    and b.direct
                    and a.location == b.location
                )
            ):
                if (node.location, kind) in raw_keys:
                    covered.add(node.location)

        def emit(rule, a, b, description):

            kind = (
                "added" if a is None
                else "removed" if b is None
                else "modified"
            )

            node = b if b is not None else a

            values = {}

            if a is not None:
                values["previousValue"] = a.raw

            if b is not None:
                values["newValue"] = b.raw

            changes.append(TechnicalChange(
                ruleId=rule,
                type=kind,
                classification=(
                    "BREAKING"
                    if rule.startswith("BC-")
                    else "NON_BREAKING"
                ),
                location=node.location,
                path=operation.path,
                method=operation.method,
                description=description,
                **values,
            ))

            cover(a, b)

        def schema_rules(a, b, property_context=False):

            a = _open(a, baseline)
            b = _open(b, candidate)

            if a is None or b is None or _same(a.view, b.view):
                return

            x, y = a.view, b.view

            if property_context:

                old_types = _type_set(x)
                new_types = _type_set(y)

                if (
                    old_types is not None
                    and new_types is not None
                    and old_types - new_types
                ):
                    emit(
                        "BC-12",
                        a.child("type"),
                        b.child("type"),
                        "Il nuovo tipo esclude valori ammessi in richiesta.",
                    )

                    return

            ex, ey = _enum(x), _enum(y)

            if (
                ex is not None
                and ey is not None
                and _same(x.get("type"), y.get("type"))
            ):

                old_validator = Draft202012Validator(x)
                new_validator = Draft202012Validator(y)

                if any(
                    not new_validator.is_valid(v)
                    for v in ex
                ):
                    emit(
                        "BC-13",
                        a.child("enum"),
                        b.child("enum"),
                        "Rimosso almeno un valore effettivamente ammesso dall'enum di richiesta.",
                    )

                elif any(
                    not old_validator.is_valid(v)
                    for v in ey
                ):
                    emit(
                        "NBC-07",
                        a.child("enum"),
                        b.child("enum"),
                        "Esteso l'enum preservando i valori precedentemente ammessi.",
                    )

                return

            if not (
                _object(x)
                and _object(y)
                and _inhabited(x)
            ):
                return

            ap = a.child("properties")
            bp = b.child("properties")

            xp = x.get("properties", {})
            yp = y.get("properties", {})

            xr = set(x.get("required", []))
            yr = set(y.get("required", []))

            xa = x.get("additionalProperties", True)
            ya = y.get("additionalProperties", True)

            same_additional = _same(xa, ya)

            explained_required = set()
            explained_properties = set()

            for name in sorted(xp.keys() | yp.keys()):

                p = ap.child(name) if ap is not None else None
                q = bp.child(name) if bp is not None else None

                if p is None:

                    if (
                        name in yr
                        and name not in xr
                        and _inhabited(q.view)
                    ):
                        emit(
                            "BC-09",
                            None,
                            q,
                            f"Aggiunta proprietà obbligatoria: {name}.",
                        )

                        explained_required.add(name)
                        explained_properties.add(name)

                    elif (
                        name not in yr
                        and name not in xr
                        and same_additional
                        and _accepts_additional(xa, q.view)
                    ):
                        emit(
                            "NBC-05",
                            None,
                            q,
                            f"Aggiunta proprietà opzionale compatibile: {name}.",
                        )

                        explained_properties.add(name)

                    continue

                if q is None:

                    if not _inhabited(p.view):
                        continue

                    emit(
                        "BC-11",
                        p,
                        None,
                        f"Rimossa proprietà dichiarata: {name}.",
                    )

                    explained_properties.add(name)

                    if name in xr and name not in yr:
                        explained_required.add(name)

                    continue

                rule = None

                if (
                    name not in xr
                    and name in yr
                    and _inhabited(p.view)
                    and _inhabited(q.view)
                ):
                    rule = "BC-10"

                elif (
                    name in xr
                    and name not in yr
                    and same_additional
                    and _same(p.view, q.view)
                    and _inhabited(p.view)
                ):
                    rule = "NBC-06"

                if rule:

                    changes.append(TechnicalChange(
                        ruleId=rule,
                        type="modified",
                        classification=(
                            "BREAKING"
                            if rule == "BC-10"
                            else "NON_BREAKING"
                        ),
                        location=pointer_child(
                            (
                                b if rule == "BC-10" else a
                            ).child("required").location,
                            (
                                y if rule == "BC-10" else x
                            )["required"].index(name),
                        ),
                        path=operation.path,
                        method=operation.method,
                        description=(
                            f"Modificata obbligatorietà della proprietà: {name}."
                        ),
                        previousValue=name in xr,
                        newValue=name in yr,
                    ))

                    explained_required.add(name)

                if _inhabited(p.view):
                    schema_rules(
                        p, q,
                        property_context=True,
                    )

            old_req = x.get("required", [])
            new_req = y.get("required", [])

            if (
                (xr ^ yr)
                and (xr ^ yr) <= explained_required
                and [k for k in old_req if k in yr]
                == [k for k in new_req if k in xr]
            ):
                cover(
                    a.child("required"),
                    b.child("required"),
                )

            if (
                (ap is None or bp is None)
                and (xp.keys() ^ yp.keys())
                and (xp.keys() ^ yp.keys()) <= explained_properties
            ):
                cover(ap, bp)

        a = left.child("requestBody")
        b = right.child("requestBody")

        if a is None and b is None:
            continue

        old_body = _open(a, baseline)
        new_body = _open(b, candidate)

        if b is None:

            emit(
                "BC-08",
                a,
                None,
                "Rimosso il request body dichiarato.",
            )

            continue

        if a is None:

            if (
                new_body is not None
                and new_body.view.get("required", False)
            ):
                emit(
                    "BC-07",
                    None,
                    b,
                    "Aggiunto un request body obbligatorio.",
                )

            continue

        if old_body is None or new_body is None:
            continue

        if (
            not old_body.view.get("required", False)
            and new_body.view.get("required", False)
        ):
            changes.append(TechnicalChange(
                ruleId="BC-07",
                type="modified",
                classification="BREAKING",
                location=new_body.child("required").location,
                path=operation.path,
                method=operation.method,
                description="Il request body è diventato obbligatorio.",
                previousValue=False,
                newValue=True,
            ))

            cover(
                old_body.child("required"),
                new_body.child("required"),
            )

        ac = old_body.child("content")
        bc = new_body.child("content")

        if ac is None or bc is None:
            continue

        for media in sorted(ac.view.keys() | bc.view.keys()):

            am = ac.child(media)
            bm = bc.child(media)

            if bm is None:

                emit(
                    "BC-14",
                    am,
                    None,
                    f"Rimosso il media type di richiesta: {media}.",
                )

            elif am is not None and _same(
                am.view.get("encoding", {}),
                bm.view.get("encoding", {}),
            ):
                schema_rules(
                    am.child("schema"),
                    bm.child("schema"),
                )

    return RequestBodyRuleResult(
        tuple(changes),
        frozenset(covered),
    )
