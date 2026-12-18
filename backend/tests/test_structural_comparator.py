import copy
import pytest
from backend.app.services.compatibility.comparator import (
    StructuralComparator,
    pointer_child,
)
from backend.app.services.compatibility.reference_resolver import (
    ReferenceResolutionError,
)


def compare(old, new):
    return StructuralComparator().compare(old, new)


def operation(**fields):
    return {
        "responses": {"200": {"description": "OK"}},
        **fields,
    }


def spec(path_item, **fields):
    return {
        "paths": {"/orders": path_item},
        **fields,
    }


def parameter(name, where="query", required=False):
    return {
        "name": name,
        "in": where,
        "required": required,
        "schema": {"type": "string"},
    }


def test_pointer_escape():
    assert pointer_child(
        "/paths", "/a~b"
    ) == "/paths/~1a~0b"


def test_identical_document():
    doc = spec({"get": operation()})

    result = compare(doc, copy.deepcopy(doc))

    assert not result.document_changes
    assert not result.operations[0].changed


def test_whole_path_removal():
    result = compare(
        spec({
            "get": operation(),
            "post": operation(),
        }),
        {"paths": {}},
    )

    assert [
        (d.location, d.type)
        for d in result.document_changes
    ] == [
        ("/paths/~1orders", "removed")
    ]

    assert result.paths[0].item.candidate is None

    assert all(
        p.operation.candidate is None
        for p in result.operations
    )


def test_operation_matching():
    result = compare(
        spec({
            "get": operation(),
            "post": operation(),
        }),
        spec({
            "get": operation(),
            "put": operation(),
        }),
    )

    assert [p.method for p in result.operations] == [
        "GET", "POST", "PUT",
    ]

    assert not result.operations[0].changed
    assert result.operations[1].operation.candidate is None
    assert result.operations[2].operation.baseline is None


def test_parameter_reordering():
    a = parameter("a")
    b = parameter("b")

    result = compare(
        spec({"get": operation(parameters=[a, b])}),
        spec({"get": operation(parameters=[b, a])}),
    )

    pairs = result.operations[0].parameters

    assert [p.name for p in pairs] == ["a", "b"]

    assert all(
        not p.parameter.changed
        for p in pairs
    )

    assert result.document_changes

    assert pairs[0].parameter.baseline.location.endswith("/0")
    assert pairs[0].parameter.candidate.location.endswith("/1")


def test_effective_parameter_override():
    old = spec({
        "parameters": [parameter("a")],
        "get": operation(parameters=[
            parameter("a", required=True),
        ]),
    })

    new = spec({
        "parameters": [parameter("a")],
        "get": operation(),
    })

    pair = compare(
        old, new
    ).operations[0].parameters[0].parameter

    assert pair.baseline.value["required"] is True
    assert pair.candidate.value["required"] is False

    assert pair.baseline.location == (
        "/paths/~1orders/get/parameters/0"
    )

    assert pair.candidate.location == (
        "/paths/~1orders/parameters/0"
    )


def test_same_name_different_in():
    result = compare(
        spec({
            "get": operation(parameters=[
                parameter("id"),
            ])
        }),
        spec({
            "get": operation(parameters=[
                parameter("id", "header"),
            ])
        }),
    )

    pairs = result.operations[0].parameters

    assert [(p.name, p.in_) for p in pairs] == [
        ("id", "header"),
        ("id", "query"),
    ]

    assert pairs[0].parameter.baseline is None
    assert pairs[1].parameter.candidate is None


def test_changed_inherited_parameter():
    old = spec({
        "parameters": [parameter("a")],
        "get": operation(),
    })

    new = spec({
        "parameters": [
            parameter("a", required=True),
        ],
        "get": operation(),
    })

    pair = compare(old, new).operations[0]

    assert not pair.operation.changed
    assert pair.changed


def test_same_reference_changed_target():

    def make(kind):
        return spec(
            {
                "get": operation(parameters=[
                    {"$ref": "#/components/parameters/P"},
                ])
            },
            components={
                "parameters": {
                    "P": {
                        **parameter("a"),
                        "schema": {"type": kind},
                    }
                }
            },
        )

    result = compare(make("string"), make("integer"))

    pair = result.operations[0].parameters[0].parameter

    assert pair.baseline.value == pair.candidate.value
    assert pair.changed

    assert result.document_changes[0].location == (
        "/components/parameters/P/schema/type"
    )


def test_recursive_response_schema():

    def make(kind):
        return spec(
            {
                "get": {
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "$ref": "#/components/schemas/Node"
                                    }
                                }
                            },
                        }
                    }
                }
            },
            components={
                "schemas": {
                    "Node": {
                        "type": "object",
                        "properties": {
                            "value": {"type": kind},
                            "child": {
                                "$ref": "#/components/schemas/Node"
                            },
                        },
                    }
                }
            },
        )

    assert not compare(
        make("string"), make("string")
    ).operations[0].changed

    assert compare(
        make("string"), make("integer")
    ).operations[0].changed


def test_pure_path_reference():
    doc = spec(
        {"$ref": "#/components/pathItems/Orders"},
        components={
            "pathItems": {
                "Orders": {
                    "get": operation(parameters=[
                        parameter("id"),
                    ])
                }
            }
        },
    )

    pair = compare(doc, doc).operations[0]

    assert pair.method == "GET"

    assert pair.operation.baseline.location == (
        "/components/pathItems/Orders/get"
    )

    assert pair.parameters[
        0
    ].parameter.baseline.location.endswith(
        "/get/parameters/0"
    )


def test_opaque_path_reference():
    old = spec(
        {
            "$ref": "#/components/pathItems/Orders",
            "summary": "old",
        },
        components={
            "pathItems": {
                "Orders": {"get": operation()}
            }
        },
    )

    new = copy.deepcopy(old)
    new["paths"]["/orders"]["summary"] = "new"

    result = compare(old, new)

    assert result.paths[0].opaque
    assert result.paths[0].item.changed
    assert not result.operations
    assert result.document_changes


def test_raw_diff_preserves_types_null_and_residuals():
    result = compare(
        {
            "x-number": 1,
            "x-null": None,
            "x-list": [1, 2],
        },
        {
            "x-number": True,
            "x-list": [2, 1],
            "x-new": None,
        },
    )

    assert [
        (d.location, d.type)
        for d in result.document_changes
    ] == [
        ("/x-list", "modified"),
        ("/x-new", "added"),
        ("/x-null", "removed"),
        ("/x-number", "modified"),
    ]

    assert compare(
        {"x": 1}, {"x": 1.0}
    ).document_changes

    assert compare(
        {"x": -0.0}, {"x": 0.0}
    ).document_changes


def test_invalid_reference_propagates():
    doc = spec({
        "get": operation(parameters=[
            {"$ref": "#/missing"},
        ])
    })

    with pytest.raises(ReferenceResolutionError):
        compare(doc, doc)


def test_determinism_and_no_mutation():
    old = spec(
        {
            "post": operation(),
            "get": operation(),
        },
        **{"x-z": 1, "x-a": 2},
    )

    new = spec(
        {
            "get": operation(),
            "post": operation(),
        },
        **{"x-a": 3, "x-z": 2},
    )

    before = copy.deepcopy((old, new))

    result = compare(old, new)

    assert (old, new) == before

    assert result == compare(
        dict(reversed(list(old.items()))),
        new,
    )

    result.operations[0].operation.baseline.value[
        "responses"
    ].clear()

    assert (old, new) == before
