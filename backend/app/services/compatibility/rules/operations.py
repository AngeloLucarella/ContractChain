from collections import defaultdict
from dataclasses import dataclass
from ....schemas.compatibility import TechnicalChange
from ..comparator import (
    HTTP_METHODS,
    ComparisonResult,
    LocatedNode,
    OperationPair,
    PathPair,
    _same,
    pointer_child,
)


@dataclass(frozen=True, slots=True)
class OperationRuleResult:
    changes: tuple[TechnicalChange, ...]
    covered_locations: frozenset[str]


def _may_overlap(first: str, second: str) -> bool:
    left = first.split("/")
    right = second.split("/")

    if len(left) != len(right):
        return False

    return all(
        a == b or "{" in a or "{" in b
        for a, b in zip(left, right)
    )


def _independent(
    path: str,
    paths: tuple[PathPair, ...],
) -> bool:
    return not any(
        other.path != path and _may_overlap(path, other.path)
        for other in paths
    )


def _global_context_unchanged(
    result: ComparisonResult,
) -> bool:
    return all(
        change.location == "/paths"
        or change.location.startswith("/paths/")
        or change.location == "/info/version"
        for change in result.document_changes
    )


def _path_context_unchanged(pair: PathPair) -> bool:
    old = pair.item.baseline
    new = pair.item.candidate

    if old is None or new is None:
        return False

    if not isinstance(old.resolved, dict) or not isinstance(new.resolved, dict):
        return False

    return _same(
        {
            k: v for k, v in old.resolved.items()
            if k not in HTTP_METHODS
        },
        {
            k: v for k, v in new.resolved.items()
            if k not in HTTP_METHODS
        },
    )


def evaluate_operation_rules(
    result: ComparisonResult,
) -> OperationRuleResult:

    changes: list[TechnicalChange] = []
    covered: set[str] = set()

    raw_keys = {
        (c.location, c.type)
        for c in result.document_changes
    }

    by_path: dict[str, list[OperationPair]] = defaultdict(list)

    for operation in result.operations:
        by_path[operation.path].append(operation)

    global_unchanged = _global_context_unchanged(result)

    def emit(
        rule: str,
        path: str,
        node: LocatedNode,
        description: str,
        method: str | None = None,
    ) -> None:

        removed = rule.startswith("BC-")
        kind = "removed" if removed else "added"

        fields = {
            "previousValue" if removed else "newValue": node.value
        }

        if method is not None:
            fields["method"] = method

        changes.append(TechnicalChange(
            ruleId=rule,
            type=kind,
            classification="BREAKING" if removed else "NON_BREAKING",
            location=node.location,
            path=path,
            description=description,
            **fields,
        ))

        direct = pointer_child("/paths", path)

        if method is not None:
            direct = pointer_child(direct, method.lower())

        if node.location == direct and (direct, kind) in raw_keys:
            covered.add(direct)

    for pair in result.paths:

        if pair.opaque:
            continue

        old = pair.item.baseline
        new = pair.item.candidate

        operations = by_path[pair.path]

        if new is None:

            if old is not None and any(
                op.operation.baseline is not None
                for op in operations
            ):
                emit(
                    "BC-01",
                    pair.path,
                    old,
                    "Rimosso un path contenente operazioni.",
                )

            continue

        independent = (
            global_unchanged
            and _independent(pair.path, result.paths)
        )

        if old is None:

            if independent and any(
                op.operation.candidate is not None
                for op in operations
            ):
                emit(
                    "NBC-01",
                    pair.path,
                    new,
                    "Aggiunto un endpoint indipendente.",
                )

            continue

        existing_preserved = all(
            op.operation.candidate is not None
            and not op.changed
            for op in operations
            if op.operation.baseline is not None
        )

        can_add_method = (
            independent
            and existing_preserved
            and _path_context_unchanged(pair)
        )

        for op in operations:

            before = op.operation.baseline
            after = op.operation.candidate

            if before is not None and after is None:

                emit(
                    "BC-02",
                    pair.path,
                    before,
                    "Rimosso un metodo HTTP da un path esistente.",
                    op.method,
                )

            elif before is None and after is not None and can_add_method:

                emit(
                    "NBC-02",
                    pair.path,
                    after,
                    "Aggiunto un metodo HTTP senza alterare le operazioni esistenti.",
                    op.method,
                )

    return OperationRuleResult(
        tuple(changes),
        frozenset(covered),
    )
