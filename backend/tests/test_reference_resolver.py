import copy
import pytest
from backend.app.services.compatibility import reference_resolver as module
from backend.app.services.compatibility.reference_resolver import (
    ReferenceResolutionError,
    ReferenceResolver,
    ReferenceView,
)


def document(**schemas):
    return {"components": {"schemas": schemas}}


def ref(name):
    return {"$ref": f"#/components/schemas/{name}"}


def test_local_reference():
    resolver = ReferenceResolver(
        document(A={"type": "string"})
    )

    result = resolver.resolve(ref("A"))

    assert isinstance(result, ReferenceView)
    assert result.target == {"type": "string"}
    assert result.recursive is False


def test_nested_references():
    resolver = ReferenceResolver(
        document(
            A=ref("B"),
            B={"type": "integer"},
        )
    )

    result = resolver.resolve(ref("A"))

    assert result.target.target == {"type": "integer"}


def test_separate_documents():
    baseline = ReferenceResolver(
        document(A={"type": "string"})
    )

    candidate = ReferenceResolver(
        document(A={"type": "integer"})
    )

    assert (
        baseline.resolve(ref("A")).target
        != candidate.resolve(ref("A")).target
    )


def test_cache_and_reuse(monkeypatch):
    original = module.resolve_local_reference
    calls = []

    def tracked(doc, pointer):
        calls.append(pointer)
        return original(doc, pointer)

    monkeypatch.setattr(
        module, "resolve_local_reference", tracked
    )

    resolver = ReferenceResolver(
        document(A={"type": "string"})
    )

    result = resolver.resolve([ref("A"), ref("A")])

    assert calls == ["#/components/schemas/A"]
    assert all(not item.recursive for item in result)
    assert result[0].target is not result[1].target


def test_self_recursive_schema():
    resolver = ReferenceResolver(
        document(Node={
            "type": "object",
            "properties": {"child": ref("Node")},
        })
    )

    result = resolver.resolve(ref("Node"))
    child = result.target["properties"]["child"]

    assert child.recursive is True
    assert child.target is None


def test_mutual_recursion():
    resolver = ReferenceResolver(
        document(A=ref("B"), B=ref("A"))
    )

    result = resolver.resolve(ref("A"))

    assert result.target.target.recursive is True


def test_escaped_pointer():
    resolver = ReferenceResolver(
        document(**{"A/B~C": {"type": "boolean"}})
    )

    assert resolver.resolve(
        ref("A~1B~0C")
    ).target == {"type": "boolean"}


def test_siblings_preserved():
    resolver = ReferenceResolver(
        document(A={
            "type": "string",
            "maxLength": 10,
        })
    )

    result = resolver.resolve({
        **ref("A"),
        "maxLength": 20,
    })

    assert result.target["maxLength"] == 10
    assert result.siblings == {"maxLength": 20}


def test_source_not_modified():
    source = document(A={"enum": ["a", "b"]})
    before = copy.deepcopy(source)

    resolver = ReferenceResolver(source)
    result = resolver.resolve(ref("A"))

    result.target["enum"].append("c")

    assert source == before
    assert resolver.resolve(ref("A")).target == {
        "enum": ["a", "b"]
    }


@pytest.mark.parametrize("pointer", [
    "#/missing",
    "#/components/~2",
    "https://example.test/a.json",
    "file:///tmp/schema.json",
    42,
])
def test_invalid_reference(pointer):
    with pytest.raises(ReferenceResolutionError):
        ReferenceResolver({}).resolve({
            "$ref": pointer
        })


def test_resolution_budget(monkeypatch):
    monkeypatch.setattr(module, "MAX_NODES", 3)

    resolver = ReferenceResolver(
        document(A={"type": "string"})
    )

    with pytest.raises(
        ReferenceResolutionError,
        match="structural limits",
    ):
        resolver.resolve([ref("A"), ref("A")])


def test_resolution_depth(monkeypatch):
    monkeypatch.setattr(module, "MAX_DEPTH", 2)

    resolver = ReferenceResolver(
        document(
            A=ref("B"),
            B=ref("C"),
            C={"type": "string"},
        )
    )

    with pytest.raises(
        ReferenceResolutionError,
        match="structural limits",
    ):
        resolver.resolve(ref("A"))


def test_null_target_distinct_from_cycle():
    result = ReferenceResolver(
        {"x": None}
    ).resolve({"$ref": "#/x"})

    assert result.target is None
    assert result.recursive is False
