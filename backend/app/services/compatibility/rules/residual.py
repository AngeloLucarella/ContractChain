from typing import Any
from urllib.parse import unquote
from contractchain_openapi import resolve_local_reference
from ....schemas.compatibility import TechnicalChange
from ..comparator import (
    ComparisonResult,
    pointer_child,
)


def _contains(parent: str, child: str) -> bool:
    return (
        parent == child
        or child.startswith(parent + "/")
    )


def _related(first: str, second: str) -> bool:
    return (
        _contains(first, second)
        or _contains(second, first)
    )


def _references(document: dict) -> tuple[tuple[str, str], ...]:

    references = []

    def visit(value: Any, location: str):

        if isinstance(value, dict):

            if "$ref" in value:

                reference = value["$ref"]

                resolve_local_reference(document, reference)

                target = unquote(
                    reference[1:],
                    encoding="utf-8",
                    errors="strict",
                )

                references.append((
                    pointer_child(location, "$ref"),
                    target,
                ))

            for key in sorted(value):

                visit(
                    value[key],
                    pointer_child(location, key),
                )

        elif isinstance(value, list):

            for i, child in enumerate(value):

                visit(
                    child,
                    pointer_child(location, i),
                )

    visit(document, "")

    return tuple(references)


def evaluate_residual_rules(result: ComparisonResult, *, baseline: dict, candidate: dict, covered_locations: frozenset[str]) -> tuple[TechnicalChange, ...]:

    changes = []

    references = sorted(
        set(_references(baseline))
        | set(_references(candidate))
    )

    for change in result.document_changes:

        already_covered = (
            change.location in covered_locations
        )

        indirect_effect = any(
            _related(target, change.location)
            for _, target in references
        )

        if already_covered and not indirect_effect:
            continue

        values = {}

        if change.type != "added":
            values["previousValue"] = change.previous_value

        if change.type != "removed":
            values["newValue"] = change.new_value

        if already_covered:

            description = (
                "La modifica è classificata in un contesto, ma ulteriori effetti indiretti tramite riferimenti non sono stati completamente dimostrati."
            )

        else:

            description = (
                "Differenza strutturale rilevata ma non classificabile mediante le regole supportate."
            )

        changes.append(TechnicalChange(
            ruleId="UNKNOWN",
            type=change.type,
            classification="UNKNOWN",
            location=change.location,
            description=description,
            **values,
        ))

    return tuple(changes)
