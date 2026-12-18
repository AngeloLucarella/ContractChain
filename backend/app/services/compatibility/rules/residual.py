from typing import Any
from urllib.parse import unquote
from contractchain_openapi import resolve_local_reference
from ....schemas.compatibility import TechnicalChange
from ..comparator import (
    ComparisonResult,
    pointer_child,
)
from .metadata import is_recognized_metadata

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

def _metadata_reference_safe(
    location: str,
    references: list[tuple[str, str]],
) -> bool:

    if not is_recognized_metadata(location):
        return False

    pending = [(location, True)]
    visited = set()

    while pending:

        current, initial = pending.pop()

        if (current, initial) in visited:
            continue

        visited.add((current, initial))

        for source, target in references:

            if not _related(target, current):
                continue

            if initial and target == current:
                return False

            if not _contains(target, current):
                return False

            source_object = source.rsplit("/", 1)[0]

            if not is_recognized_metadata(
                pointer_child(target, "description")
            ):
                return False

            if not is_recognized_metadata(
                pointer_child(source_object, "description")
            ):
                return False

            pending.append((source_object, False))

    return True

def evaluate_residual_rules(
    result: ComparisonResult,
    *,
    baseline: dict,
    candidate: dict,
    covered_locations: frozenset[str],
    metadata_locations: frozenset[str] = frozenset(),
) -> tuple[TechnicalChange, ...]:
    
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

        if already_covered:

            if not indirect_effect:
                continue

            if (
                change.location in metadata_locations
                and _metadata_reference_safe(
                    change.location,
                    references,
                )
            ):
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
