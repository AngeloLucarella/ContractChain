from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import unquote
from contractchain_openapi.validator import resolve_local_reference
from .reference_resolver import ReferenceResolver, ReferenceView


HTTP_METHODS = frozenset({
    "get", "put", "post", "delete",
    "options", "head", "patch", "trace",
})


class StructuralComparisonError(RuntimeError):
    """The structural comparison could not be completed."""


def pointer_child(pointer: str, token: str | int) -> str:
    escaped = str(token).replace("~", "~0").replace("/", "~1")
    return f"{pointer}/{escaped}"


def _same(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False

    if isinstance(left, ReferenceView):
        return (
            left.reference == right.reference
            and left.recursive == right.recursive
            and _same(left.target, right.target)
            and _same(left.siblings, right.siblings)
        )

    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            _same(left[key], right[key]) for key in left
        )

    if isinstance(left, list):
        return len(left) == len(right) and all(
            _same(a, b) for a, b in zip(left, right)
        )

    if isinstance(left, float):
        return repr(left) == repr(right)

    return left == right


@dataclass(frozen=True, slots=True)
class StructuralChange:
    location: str
    type: Literal["added", "removed", "modified"]
    previous_value: Any = None
    new_value: Any = None


@dataclass(frozen=True, slots=True)
class LocatedNode:
    location: str
    value: Any
    resolved: Any


@dataclass(frozen=True, slots=True)
class NodePair:
    baseline: LocatedNode | None
    candidate: LocatedNode | None

    @property
    def changed(self) -> bool:
        if self.baseline is None or self.candidate is None:
            return self.baseline is not self.candidate

        return not _same(
            self.baseline.resolved,
            self.candidate.resolved,
        )


@dataclass(frozen=True, slots=True)
class ParameterPair:
    name: str
    in_: str
    parameter: NodePair


@dataclass(frozen=True, slots=True)
class OperationPair:
    path: str
    method: str
    operation: NodePair
    parameters: tuple[ParameterPair, ...]

    @property
    def changed(self) -> bool:
        return self.operation.changed or any(
            p.parameter.changed for p in self.parameters
        )


@dataclass(frozen=True, slots=True)
class PathPair:
    path: str
    item: NodePair
    opaque: bool


@dataclass(frozen=True, slots=True)
class ComparisonResult:
    document_changes: tuple[StructuralChange, ...]
    paths: tuple[PathPair, ...]
    operations: tuple[OperationPair, ...]


def _diff(
    left: Any,
    right: Any,
    location: str,
    output: list,
) -> None:

    if isinstance(left, dict) and isinstance(right, dict):

        for key in sorted(left.keys() | right.keys()):
            child = pointer_child(location, key)

            if key not in left:
                output.append(StructuralChange(
                    child,
                    "added",
                    new_value=deepcopy(right[key]),
                ))

            elif key not in right:
                output.append(StructuralChange(
                    child,
                    "removed",
                    previous_value=deepcopy(left[key]),
                ))

            else:
                _diff(left[key], right[key], child, output)

    elif not _same(left, right):
        output.append(StructuralChange(
            location,
            "modified",
            deepcopy(left),
            deepcopy(right),
        ))


def _node(
    location: str,
    raw: Any,
    resolved: Any,
) -> LocatedNode:

    return LocatedNode(location, deepcopy(raw), resolved)


def _path_target(
    document: dict,
    item: LocatedNode,
) -> LocatedNode | None:

    raw = item.value
    view = item.resolved
    location = item.location

    while isinstance(view, ReferenceView):

        if view.recursive or view.siblings:
            return None

        raw = resolve_local_reference(document, view.reference)

        location = unquote(
            view.reference[1:],
            encoding="utf-8",
            errors="strict",
        )

        view = view.target

    if not isinstance(raw, dict) or not isinstance(view, dict):
        raise StructuralComparisonError("Invalid Path Item target")

    return _node(location, raw, view)


def _parameters(parent: LocatedNode) -> dict[tuple[str, str], LocatedNode]:

    raw = parent.value.get("parameters", [])
    views = parent.resolved.get("parameters", [])

    if (
        not isinstance(raw, list)
        or not isinstance(views, list)
        or len(raw) != len(views)
    ):
        raise StructuralComparisonError("Invalid parameters array")

    result = {}

    for index, (parameter, view) in enumerate(zip(raw, views)):
        target = view

        while isinstance(target, ReferenceView):
            if target.recursive:
                raise StructuralComparisonError(
                    "Recursive parameter reference"
                )

            target = target.target

        if not isinstance(target, dict):
            raise StructuralComparisonError("Invalid parameter target")

        name = target.get("name")
        where = target.get("in")

        if not isinstance(name, str) or not isinstance(where, str):
            raise StructuralComparisonError("Parameter identity is missing")

        key = (name, where)

        if key in result:
            raise StructuralComparisonError("Duplicate parameter identity")

        location = pointer_child(
            pointer_child(parent.location, "parameters"),
            index,
        )

        result[key] = _node(location, parameter, view)

    return result


def _operations(item: LocatedNode | None) -> dict[str, LocatedNode]:

    if item is None:
        return {}

    return {
        method: _node(
            pointer_child(item.location, method),
            item.value[method],
            item.resolved[method],
        )
        for method in sorted(HTTP_METHODS & item.value.keys())
    }


def _effective_parameters(item: LocatedNode | None, operation: LocatedNode | None,):

    if operation is None:
        return {}

    assert item is not None

    return {
        **_parameters(item),
        **_parameters(operation),
    }


class StructuralComparator:

    def compare(self, baseline: dict[str, Any], candidate: dict[str, Any]) -> ComparisonResult:

        raw_changes: list[StructuralChange] = []
        _diff(baseline, candidate, "", raw_changes)

        old_paths = baseline.get("paths", {})
        new_paths = candidate.get("paths", {})

        if not isinstance(old_paths, dict) or not isinstance(new_paths, dict):
            raise StructuralComparisonError("Invalid paths object")

        old_resolver = ReferenceResolver(baseline)
        new_resolver = ReferenceResolver(candidate)

        paths: list[PathPair] = []
        operations: list[OperationPair] = []

        for path in sorted(old_paths.keys() | new_paths.keys()):

            if not path.startswith("/"):
                continue

            location = pointer_child("/paths", path)

            old = (
                _node(
                    location,
                    old_paths[path],
                    old_resolver.resolve(old_paths[path]),
                )
                if path in old_paths else None
            )

            new = (
                _node(
                    location,
                    new_paths[path],
                    new_resolver.resolve(new_paths[path]),
                )
                if path in new_paths else None
            )

            old_item = (
                _path_target(baseline, old)
                if old is not None else None
            )

            new_item = (
                _path_target(candidate, new)
                if new is not None else None
            )

            opaque = (
                (old is not None and old_item is None)
                or (new is not None and new_item is None)
            )

            paths.append(
                PathPair(path, NodePair(old, new), opaque)
            )

            if opaque:
                continue

            old_ops = _operations(old_item)
            new_ops = _operations(new_item)

            for method in sorted(old_ops.keys() | new_ops.keys()):

                before = old_ops.get(method)
                after = new_ops.get(method)

                old_params = _effective_parameters(old_item, before)
                new_params = _effective_parameters(new_item, after)

                pairs = tuple(
                    ParameterPair(
                        name,
                        where,
                        NodePair(
                            old_params.get((name, where)),
                            new_params.get((name, where)),
                        ),
                    )
                    for name, where in sorted(
                        old_params.keys() | new_params.keys()
                    )
                )

                operations.append(
                    OperationPair(
                        path,
                        method.upper(),
                        NodePair(before, after),
                        pairs,
                    )
                )

        return ComparisonResult(
            tuple(raw_changes),
            tuple(paths),
            tuple(operations),
        )
