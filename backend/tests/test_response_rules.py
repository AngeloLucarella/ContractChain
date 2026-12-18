import copy
import pytest
from backend.app.services.compatibility.comparator import (
    StructuralComparator,
)
from backend.app.services.compatibility.rules.response import (
    evaluate_response_rules,
)


S = {"type": "string"}
I = {"type": "integer"}
N = {"type": "number"}

ROOT = "/paths/~1orders/get/responses"
SCHEMA = ROOT + "/200/content/application~1json/schema"


def obj(properties=None, required=(), additional=True, **fields):
    return {
        "type": "object",
        "properties": properties or {},
        "required": list(required),
        "additionalProperties": additional,
        **fields,
    }


def response(schema):
    return {
        "description": "OK",
        "content": {
            "application/json": {
                "schema": schema,
            },
        },
    }


def spec(responses):
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Orders",
            "version": "1",
        },
        "paths": {
            "/orders": {
                "get": {
                    "responses": responses,
                },
            },
        },
    }


def schema_spec(schema):
    return spec({"200": response(schema)})


def evaluate(old, new):
    return evaluate_response_rules(
        StructuralComparator().compare(old, new),
        baseline=old,
        candidate=new,
    )


def ids(result):
    return [c.ruleId for c in result.changes]


@pytest.mark.parametrize("before,after,rule,locations", [
    (
        obj({"id": S}),
        obj(),
        "BC-16",
        {SCHEMA + "/properties/id"},
    ),
    (
        obj({"id": I}),
        obj({"id": N}),
        "BC-17",
        {SCHEMA + "/properties/id/type"},
    ),
    (
        obj({"id": S}, ["id"]),
        obj({"id": S}),
        "BC-18",
        {SCHEMA + "/required"},
    ),
    (
        {"enum": ["A"]},
        {"enum": ["A", "B"]},
        "BC-19",
        {SCHEMA + "/enum"},
    ),
    (
        obj(),
        obj({"id": S}),
        "NBC-08",
        {SCHEMA + "/properties/id"},
    ),
    (
        obj({"id": S}),
        obj({"id": S}, ["id"]),
        "NBC-09",
        {SCHEMA + "/required"},
    ),
    (
        {"enum": ["A", "B"]},
        {"enum": ["A"]},
        "NBC-10",
        {SCHEMA + "/enum"},
    ),
])


def test_schema_catalog(before, after, rule, locations):

    result = evaluate(
        schema_spec(before),
        schema_spec(after),
    )

    assert ids(result) == [rule]
    assert result.covered_locations == locations
    assert result.changes[0].method == "GET"

    assert result.changes[0].classification == (
        "BREAKING"
        if rule.startswith("BC-")
        else "NON_BREAKING"
    )


def test_success_status_removed():

    result = evaluate(
        spec({
            "200": response(S),
            "202": response(S),
        }),
        spec({
            "200": response(S),
        }),
    )

    assert ids(result) == ["BC-15"]

    assert result.covered_locations == {
        ROOT + "/202"
    }


def test_error_status_removed_is_residual():

    result = evaluate(
        spec({
            "200": response(S),
            "400": response(S),
        }),
        spec({
            "200": response(S),
        }),
    )

    assert not result.changes
    assert not result.covered_locations


def test_removed_status_does_not_count_nested_removals():

    result = evaluate(
        spec({
            "200": response(S),
            "202": response(obj({"id": S})),
        }),
        spec({"200": response(S)}),
    )

    assert ids(result) == ["BC-15"]


def test_media_type_removed():

    old = response(S)
    old["content"]["application/xml"] = {"schema": S}

    result = evaluate(
        spec({"200": old}),
        spec({"200": response(S)}),
    )

    assert ids(result) == ["BC-20"]

    assert result.covered_locations == {
        ROOT + "/200/content/application~1xml"
    }


def test_entire_response_content_removed():

    result = evaluate(
        spec({"200": response(S)}),
        spec({"200": {"description": "OK"}}),
    )

    assert ids(result) == ["BC-20"]

    assert result.covered_locations == {
        ROOT + "/200/content"
    }


@pytest.mark.parametrize("additional,new_property,expected", [
    (True, S, ["NBC-08"]),
    (False, S, []),
    (N, I, ["NBC-08"]),
    (I, N, []),
    (S, I, []),
])


def test_additional_properties(
    additional, new_property, expected
):

    result = evaluate(
        schema_spec(obj(additional=additional)),
        schema_spec(obj(
            {"note": new_property},
            additional=additional,
        )),
    )

    assert ids(result) == expected


def test_added_required_response_property():

    result = evaluate(
        schema_spec(obj()),
        schema_spec(obj({"id": S}, ["id"])),
    )

    assert ids(result) == ["NBC-08"]

    assert result.covered_locations == {
        SCHEMA + "/properties/id",
        SCHEMA + "/required",
    }


def test_narrower_type_is_not_bc17():

    result = evaluate(
        schema_spec(obj({"id": N})),
        schema_spec(obj({"id": I})),
    )

    assert not result.changes


def test_nullable_type_added():

    result = evaluate(
        schema_spec(obj({"id": S})),
        schema_spec(obj({
            "id": {"type": ["string", "null"]},
        })),
    )

    assert ids(result) == ["BC-17"]


def test_enum_boolean_is_not_integer():

    result = evaluate(
        schema_spec({"enum": [1]}),
        schema_spec({"enum": [1, True]}),
    )

    assert ids(result) == ["BC-19"]


def test_enum_ignores_values_excluded_by_type():

    result = evaluate(
        schema_spec({
            "type": "string",
            "enum": ["A"],
        }),
        schema_spec({
            "type": "string",
            "enum": ["A", 2],
        }),
    )

    assert not result.changes
    assert not result.covered_locations


def test_required_change_with_wider_type():

    result = evaluate(
        schema_spec(obj({"id": I})),
        schema_spec(obj({"id": N}, ["id"])),
    )

    assert ids(result) == ["BC-17"]

    assert SCHEMA + "/required" not in result.covered_locations


def test_required_change_preserves_unknown():

    before = obj({
        "id": S,
        "note": {**S, "pattern": "^x"},
    }, ["id"])

    after = obj({
        "id": S,
        "note": {**S, "pattern": "^y"},
    })

    result = evaluate(
        schema_spec(before),
        schema_spec(after),
    )

    assert ids(result) == ["BC-18"]

    assert result.covered_locations == {
        SCHEMA + "/required"
    }


def test_nested_response_property():

    before = obj({
        "item": obj({"qty": I}),
    })

    after = obj({
        "item": obj({"qty": N}),
    })

    result = evaluate(
        schema_spec(before),
        schema_spec(after),
    )

    assert ids(result) == ["BC-17"]

    assert result.changes[0].location == (
        SCHEMA + "/properties/item/properties/qty/type"
    )


def test_complex_schema_remains_residual():

    result = evaluate(
        schema_spec(obj({"id": S}, minProperties=1)),
        schema_spec(obj({"id": I}, minProperties=1)),
    )

    assert not result.changes
    assert not result.covered_locations


def test_referenced_response_schema():

    old = schema_spec({
        "$ref": "#/components/schemas/Order",
    })

    old["components"] = {
        "schemas": {
            "Order": obj({"qty": I}),
        },
    }

    new = copy.deepcopy(old)

    new["components"]["schemas"]["Order"][
        "properties"
    ]["qty"] = N

    result = evaluate(old, new)

    assert ids(result) == ["BC-17"]

    assert result.changes[0].location == (
        "/components/schemas/Order/properties/qty/type"
    )

    assert not result.covered_locations


def test_referenced_response_object():

    old = spec({
        "200": {
            "$ref": "#/components/responses/Order",
        },
    })

    old["components"] = {
        "responses": {
            "Order": response(obj({"qty": I})),
        },
    }

    new = copy.deepcopy(old)

    new["components"]["responses"]["Order"][
        "content"
    ]["application/json"]["schema"]["properties"]["qty"] = N

    result = evaluate(old, new)

    assert ids(result) == ["BC-17"]
    assert not result.covered_locations


def test_removed_operation_not_counted():

    old = schema_spec(obj({"id": S}))
    new = copy.deepcopy(old)

    del new["paths"]["/orders"]["get"]

    assert not evaluate(old, new).changes


def test_source_unchanged():

    old = schema_spec(obj({"id": I}))
    new = schema_spec(obj({"id": N}))

    saved = copy.deepcopy((old, new))

    evaluate(old, new)

    assert (old, new) == saved
