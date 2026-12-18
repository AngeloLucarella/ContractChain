import re
from dataclasses import dataclass
from jsonschema import Draft202012Validator
from ....schemas.compatibility import TechnicalChange
from ..comparator import (
    ComparisonResult,
    _same,
    pointer_child,
)
from .request_body import (
    _Node,
    _open,
    _object,
    _type_set,
    _enum,
    _inhabited,
    _accepts_additional,
)
from .response_keys import is_response_key


@dataclass(frozen=True, slots=True)
class ResponseRuleResult:
    changes: tuple[TechnicalChange, ...]
    covered_locations: frozenset[str]


def _success_code(code: str) -> bool:
    return re.fullmatch(r"2[0-9]{2}", code) is not None


def evaluate_response_rules(result: ComparisonResult, *, baseline: dict, candidate: dict) -> ResponseRuleResult:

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

            if a is None and b is None:
                return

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
                    and new_types - old_types
                ):
                    emit(
                        "BC-17",
                        a.child("type"),
                        b.child("type"),
                        "Il nuovo tipo ammette output non consentiti dalla baseline.",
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
                    not old_validator.is_valid(v)
                    for v in ey
                ):
                    emit(
                        "BC-19",
                        a.child("enum"),
                        b.child("enum"),
                        "L'enum di risposta ammette nuovi valori non previsti dalla baseline.",
                    )

                elif ey and any(
                    not new_validator.is_valid(v)
                    for v in ex
                ):
                    emit(
                        "NBC-10",
                        a.child("enum"),
                        b.child("enum"),
                        "L'enum di risposta conserva soltanto valori ammessi dalla baseline.",
                    )

                return

            if not (
                _object(x)
                and _object(y)
                and _inhabited(x)
                and _inhabited(y)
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
                        same_additional
                        and _inhabited(q.view)
                        and _accepts_additional(q.view, xa)
                    ):
                        emit(
                            "NBC-08",
                            None,
                            q,
                            f"Aggiunta proprietà di risposta compatibile: {name}.",
                        )

                        explained_properties.add(name)

                        if name in yr and name not in xr:
                            explained_required.add(name)

                    continue

                if q is None:

                    if not _inhabited(p.view):
                        continue

                    emit(
                        "BC-16",
                        p,
                        None,
                        f"Rimossa proprietà dichiarata della risposta: {name}.",
                    )

                    explained_properties.add(name)

                    if name in xr and name not in yr:
                        explained_required.add(name)

                    continue

                rule = None

                if (
                    name in xr
                    and name not in yr
                    and _inhabited(p.view)
                    and _inhabited(q.view)
                ):
                    rule = "BC-18"

                elif (
                    name not in xr
                    and name in yr
                    and same_additional
                    and _same(p.view, q.view)
                    and _inhabited(q.view)
                ):
                    rule = "NBC-09"

                if rule:

                    source = a if rule == "BC-18" else b
                    required = x if rule == "BC-18" else y

                    changes.append(TechnicalChange(
                        ruleId=rule,
                        type="modified",
                        classification=(
                            "BREAKING"
                            if rule == "BC-18"
                            else "NON_BREAKING"
                        ),
                        location=pointer_child(
                            source.child("required").location,
                            required["required"].index(name),
                        ),
                        path=operation.path,
                        method=operation.method,
                        description=(
                            f"Modificata la garanzia di presenza "
                            f"della proprietà di risposta: {name}."
                        ),
                        previousValue=name in xr,
                        newValue=name in yr,
                    ))

                    explained_required.add(name)

                if _inhabited(p.view) and _inhabited(q.view):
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

        old_responses = left.child("responses")
        new_responses = right.child("responses")

        if old_responses is None:
            continue

        old_codes = old_responses.view.keys()

        new_codes = (
            new_responses.view.keys()
            if new_responses is not None
            else set()
        )

        removed_codes = set()

        for code in sorted(old_codes | new_codes):

            if not is_response_key(code):
                continue
            
            a = old_responses.child(code)

            b = (
                new_responses.child(code)
                if new_responses is not None
                else None
            )

            if a is not None and b is None:

                if _success_code(code):

                    emit(
                        "BC-15",
                        a,
                        None,
                        f"Rimosso lo status code di successo: {code}.",
                    )

                    removed_codes.add(code)

                continue

            if a is None or b is None:
                continue

            a = _open(a, baseline)
            b = _open(b, candidate)

            if a is None or b is None:
                continue

            ac = a.child("content")
            bc = b.child("content")

            if ac is None:
                continue

            old_media = ac.view.keys()

            new_media = (
                bc.view.keys()
                if bc is not None
                else set()
            )

            for media in sorted(old_media | new_media):

                am = ac.child(media)

                bm = (
                    bc.child(media)
                    if bc is not None
                    else None
                )

                if am is not None and bm is None:

                    emit(
                        "BC-20",
                        am,
                        None,
                        f"Rimosso il media type {media} "
                        f"dalla risposta {code}.",
                    )

                elif am is not None and bm is not None:

                    schema_rules(
                        am.child("schema"),
                        bm.child("schema"),
                    )

            if bc is None and old_media:
                cover(ac, None)

        if (
            new_responses is None
            and old_codes
            and set(old_codes) == removed_codes
        ):
            cover(old_responses, None)

    return ResponseRuleResult(
        tuple(changes),
        frozenset(covered),
    )
