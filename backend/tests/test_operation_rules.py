import copy
import pytest
from backend.app.services.compatibility.comparator import (
    StructuralComparator,
)
from backend.app.services.compatibility.rules.operations import (
    evaluate_operation_rules,
)


def op(**fields):
    return {
        "responses": {"200": {"description": "OK"}},
        **fields,
    }


def spec(paths, **fields):
    return {
        "openapi": "3.1.0",
        "info": {"title": "API", "version": "1"},
        "paths": paths,
        **fields,
    }


def evaluate(old, new):
    comparison = StructuralComparator().compare(old, new)
    return evaluate_operation_rules(comparison)


def test_bc01_counts_whole_path_once():
    result = evaluate(
        spec({
            "/orders": {"get": op(), "post": op()},
        }),
        spec({}),
    )

    assert [c.ruleId for c in result.changes] == ["BC-01"]

    assert result.covered_locations == {
        "/paths/~1orders"
    }

    assert "method" not in result.changes[0].model_fields_set


def test_bc02_removes_only_method():
    result = evaluate(
        spec({
            "/orders": {"get": op(), "post": op()},
        }),
        spec({
            "/orders": {"get": op()},
        }),
    )

    assert [
        (c.ruleId, c.method)
        for c in result.changes
    ] == [("BC-02", "POST")]

    assert result.covered_locations == {
        "/paths/~1orders/post"
    }


def test_nbc01_independent_path():
    old = spec({
        "/orders": {"get": op()},
    })

    new = spec({
        "/orders": {"get": op()},
        "/health": {"get": op(), "post": op()},
    })

    new["info"]["version"] = "2"

    result = evaluate(old, new)

    assert [c.ruleId for c in result.changes] == ["NBC-01"]

    assert result.covered_locations == {
        "/paths/~1health"
    }


@pytest.mark.parametrize("existing, added", [
    ("/orders/{id}", "/orders/search"),
    ("/orders/search", "/orders/{id}"),
    ("/files/{name}.json", "/files/report.json"),
])
def test_overlapping_paths_not_classified(existing, added):
    result = evaluate(
        spec({existing: {"get": op()}}),
        spec({
            existing: {"get": op()},
            added: {"get": op()},
        }),
    )

    assert not result.changes
    assert not result.covered_locations


def test_nbc02_independent_method():
    result = evaluate(
        spec({
            "/orders": {"get": op()},
        }),
        spec({
            "/orders": {"get": op(), "post": op()},
        }),
    )

    assert [
        (c.ruleId, c.method)
        for c in result.changes
    ] == [("NBC-02", "POST")]

    assert result.covered_locations == {
        "/paths/~1orders/post"
    }


def test_existing_operation_changed():
    old = spec({
        "/orders": {"get": op()},
    })

    new = spec({
        "/orders": {
            "get": op(responses={
                "200": {"description": "OK"},
                "201": {"description": "Created"},
            }),
            "post": op(),
        },
    })

    assert not evaluate(old, new).changes


def test_inherited_server_changed():
    old = spec({
        "/orders": {
            "servers": [{"url": "/v1"}],
            "get": op(),
        },
    })

    new = spec({
        "/orders": {
            "servers": [{"url": "/v2"}],
            "get": op(),
            "post": op(),
        },
    })

    assert not evaluate(old, new).changes


def test_root_context_changed():
    old = spec(
        {"/orders": {"get": op()}},
        security=[],
    )

    new = spec(
        {"/orders": {"get": op(), "post": op()}},
        security=[{"key": []}],
    )

    assert not evaluate(old, new).changes


def test_removed_and_added_method_not_nbc02():
    result = evaluate(
        spec({"/orders": {"get": op()}}),
        spec({"/orders": {"post": op()}}),
    )

    assert [c.ruleId for c in result.changes] == ["BC-02"]

    assert result.covered_locations == {
        "/paths/~1orders/get"
    }


def test_empty_path_is_not_an_endpoint():
    assert not evaluate(
        spec({"/orders": {}}),
        spec({}),
    ).changes

    assert not evaluate(
        spec({}),
        spec({"/orders": {}}),
    ).changes


def test_reference_change_does_not_cover_shared_component():
    old = spec(
        {
            "/orders": {
                "$ref": "#/components/pathItems/Orders",
            },
        },
        components={
            "pathItems": {
                "Orders": {
                    "get": op(),
                    "post": op(),
                },
            },
        },
    )

    new = copy.deepcopy(old)

    del new["components"]["pathItems"]["Orders"]["post"]

    result = evaluate(old, new)

    assert [c.ruleId for c in result.changes] == ["BC-02"]

    assert result.changes[0].location == (
        "/components/pathItems/Orders/post"
    )

    assert not result.covered_locations


def test_opaque_path_does_not_invent_removed_operation():
    old = spec(
        {"/orders": {"get": op()}},
        components={
            "pathItems": {
                "Orders": {"get": op()},
            },
        },
    )

    new = copy.deepcopy(old)

    new["paths"]["/orders"] = {
        "$ref": "#/components/pathItems/Orders",
        "summary": "opaque",
    }

    assert not evaluate(old, new).changes


def test_independent_change_not_covered():
    old = spec(
        {"/orders": {"get": op()}},
        **{"x-note": 1},
    )

    new = spec({}, **{"x-note": 2})

    result = evaluate(old, new)

    assert result.covered_locations == {
        "/paths/~1orders"
    }

    assert [c.ruleId for c in result.changes] == ["BC-01"]


def test_two_new_overlapping_paths():
    result = evaluate(
        spec({}),
        spec({
            "/orders/{id}": {"get": op()},
            "/orders/search": {"post": op()},
        }),
    )

    assert not result.changes
    assert not result.covered_locations


def test_effective_parameter_changed():
    parameter = {
        "name": "id",
        "in": "query",
        "required": False,
        "schema": {"type": "string"},
    }

    old = spec({
        "/orders": {
            "parameters": [parameter],
            "get": op(),
        },
    })

    new = copy.deepcopy(old)

    new["paths"]["/orders"]["parameters"][0]["required"] = True
    new["paths"]["/orders"]["post"] = op()

    assert not evaluate(old, new).changes


def test_existing_ref_target_changed():
    old = spec(
        {
            "/orders": {
                "get": op(parameters=[
                    {"$ref": "#/components/parameters/P"},
                ]),
            },
        },
        components={
            "parameters": {
                "P": {
                    "name": "id",
                    "in": "query",
                    "schema": {"type": "string"},
                },
            },
        },
    )

    new = copy.deepcopy(old)

    new["components"]["parameters"]["P"]["schema"]["type"] = "integer"
    new["paths"]["/orders"]["post"] = op()

    assert not evaluate(old, new).changes
