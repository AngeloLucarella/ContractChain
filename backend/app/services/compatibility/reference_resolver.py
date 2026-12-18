from dataclasses import dataclass
from typing import Any
from contractchain_openapi.validator import (
    ValidationError,
    resolve_local_reference,
)
from contractchain_openapi.parser import MAX_DEPTH, MAX_NODES


class ReferenceResolutionError(RuntimeError):
    """The reference analysis could not be completed."""


@dataclass(frozen=True, slots=True)
class ReferenceView:
    reference: str
    target: Any
    siblings: dict[str, Any]
    recursive: bool = False


class ReferenceResolver:

    def __init__(self, document: dict[str, Any]):
        self._document = document
        self._cache: dict[str, Any] = {}

    def _lookup(self, reference: str) -> Any:
        if not isinstance(reference, str):
            raise ReferenceResolutionError("Reference must be a string")

        if reference not in self._cache:
            try:
                self._cache[reference] = resolve_local_reference(
                    self._document, reference
                )
            except ValidationError as exc:
                raise ReferenceResolutionError(
                    f"Invalid local reference: {reference}"
                ) from exc

        return self._cache[reference]

    def resolve(self, node: Any) -> Any:
        active: set[int] = set()
        count = 0

        def visit(value: Any, depth: int) -> Any:
            nonlocal count
            count += 1

            if depth > MAX_DEPTH or count > MAX_NODES:
                raise ReferenceResolutionError(
                    "Reference resolution exceeds structural limits"
                )

            if value is None or type(value) in (str, bool, int, float):
                return value

            if type(value) not in (dict, list):
                raise ReferenceResolutionError("Unsupported JSON value")

            identity = id(value)

            if identity in active:
                raise ReferenceResolutionError("Cyclic Python structure")

            active.add(identity)

            try:
                if isinstance(value, list):
                    return [
                        visit(item, depth + 1)
                        for item in value
                    ]

                if "$ref" not in value:
                    return {
                        key: visit(child, depth + 1)
                        for key, child in value.items()
                    }

                reference = value["$ref"]
                target = self._lookup(reference)
                recursive = id(target) in active

                siblings = {
                    key: visit(child, depth + 1)
                    for key, child in value.items()
                    if key != "$ref"
                }

                return ReferenceView(
                    reference=reference,
                    target=None if recursive else visit(target, depth + 1),
                    siblings=siblings,
                    recursive=recursive,
                )

            finally:
                active.remove(identity)

        try:
            return visit(node, 0)
        except RecursionError as exc:
            raise ReferenceResolutionError(
                "Reference resolution exceeds recursion limits"
            ) from exc
