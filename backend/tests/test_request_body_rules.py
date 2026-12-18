import copy
import pytest
from backend.app.services.compatibility.comparator import (
    StructuralComparator,
)
from backend.app.services.compatibility.rules.request_body import (
    evaluate_request_body_rules,
)


S = {"type": "string"}
I = {"type": "integer"}
N = {"type": "number"}

ROOT = "/paths/~1orders/post/requestBody"
SCHEMA = ROOT + "/content/application~1json/schema"


def obj(properties=None, required=(), additional=False, **fields):
    return {
        "type": "object",
        "properties": properties or {},
        "required": list(required),
        "additionalProperties": additional,
        **fields,
    }


def body(schema, required=False):
    return {
        "required": required,
        "content": {
            "application/json": {
                "schema": schema,
            },
        },
    }


def spec(request=None):

    operation = {
        "responses": {
            "200": {"description": "OK"},
        },
    }

    if request is not None:
        operation["requestBody"] = request

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Orders",
            "version": "1",
        },
        "paths": {
            "/orders": {"post": operation},
        },
    }


def evaluate(old, new):
    return evaluate_request_body_rules(
        StructuralComparator().compare(old, new),
        baseline=old,
        candidate=new,
    )


def ids(result):
    return [c.ruleId for c in result.changes]


@pytest.mark.parametrize("before,after,rule,locations", [
    (
        None,
        body(obj(), True),
        "BC-07",
        {ROOT},
    ),
    (
        body(obj()),
        body(obj(), True),
        "BC-07",
        {ROOT + "/required"},
    ),
    (
        body(obj()),
        None,
        "BC-08",
        {ROOT},
    ),
    (
        body(obj()),
        body(obj({"id": S}, ["id"])),
        "BC-09",
        {
            SCHEMA + "/properties/id",
            SCHEMA + "/required",
        },
    ),
    (
        body(obj({"id": S})),
        body(obj({"id": S}, ["id"])),
        "BC-10",
        {SCHEMA + "/required"},
    ),
    (
        body(obj({"id": S}, ["id"])),
        body(obj()),
        "BC-11",
        {
            SCHEMA + "/properties/id",
            SCHEMA + "/required",
        },
    ),
    (
        body(obj({"qty": N})),
        body(obj({"qty": I})),
        "BC-12",
        {SCHEMA + "/properties/qty/type"},
    ),
    (
        body({"enum": ["A", "B"]}),
        body({"enum": ["A"]}),
        "BC-13",
        {SCHEMA + "/enum"},
    ),
    (
        body(obj()),
        body(obj({"note": S})),
        "NBC-05",
        {SCHEMA + "/properties/note"},
    ),
    (
        body(obj({"id": S}, ["id"])),
        body(obj({"id": S})),
        "NBC-06",
        {SCHEMA + "/required"},
    ),
    (
        body({"enum": ["A"]}),
        body({"enum": ["A", "B"]}),
        "NBC-07",
        {SCHEMA + "/enum"},
    ),
])


def test_catalog(before, after, rule, locations):

    result = evaluate(spec(before), spec(after))

    assert ids(result) == [rule]
    assert result.covered_locations == locations
    assert result.changes[0].method == "POST"

    assert result.changes[0].classification == (
        "BREAKING"
        if rule.startswith("BC-")
        else "NON_BREAKING"
    )


def test_removed_media_type():

    before = body(S)
    before["content"]["application/xml"] = {"schema": S}

    result = evaluate(
        spec(before),
        spec(body(S)),
    )

    assert ids(result) == ["BC-14"]

    assert result.covered_locations == {
        ROOT + "/content/application~1xml"
    }


@pytest.mark.parametrize("additional,new_property,expected", [
    (True, S, []),
    (True, {}, ["NBC-05"]),
    (False, S, ["NBC-05"]),
    (I, N, ["NBC-05"]),
    (N, I, []),
])


def test_additional_properties(
    additional, new_property, expected
):

    result = evaluate(
        spec(body(obj(additional=additional))),
        spec(body(obj(
            {"note": new_property},
            additional=additional,
        ))),
    )

    assert ids(result) == expected


def test_enum_ignores_values_excluded_by_type():

    result = evaluate(
        spec(body({
            "type": "string",
            "enum": ["A", 2],
        })),
        spec(body({
            "type": "string",
            "enum": ["A"],
        })),
    )

    assert not result.changes
    assert not result.covered_locations


def test_enum_boolean_is_not_integer():

    result = evaluate(
        spec(body({"enum": [True, 1]})),
        spec(body({"enum": [1]})),
    )

    assert ids(result) == ["BC-13"]


def test_integer_to_number_not_bc12():

    result = evaluate(
        spec(body(obj({"qty": I}))),
        spec(body(obj({"qty": N}))),
    )

    assert not result.changes


def test_nested_property():

    before = obj({
        "item": obj({
            "qty": {**N, "title": "Qty"},
        }),
    })

    after = obj({
        "item": obj({
            "qty": {**I, "title": "Qty"},
        }),
    })

    result = evaluate(
        spec(body(before)),
        spec(body(after)),
    )

    assert ids(result) == ["BC-12"]

    assert result.changes[0].location == (
        SCHEMA + "/properties/item/properties/qty/type"
    )


def test_required_with_independent_unknown():

    before = obj({
        "id": S,
        "note": {**S, "pattern": "^x"},
    })

    after = obj(
        {
            "id": S,
            "note": {**S, "pattern": "^y"},
        },
        ["id"],
    )

    result = evaluate(
        spec(body(before)),
        spec(body(after)),
    )

    assert ids(result) == ["BC-10"]

    assert result.covered_locations == {
        SCHEMA + "/required"
    }


def test_relaxation_with_changed_type_is_not_nbc06():

    result = evaluate(
        spec(body(obj({"id": S}, ["id"]))),
        spec(body(obj({"id": I}))),
    )

    assert ids(result) == ["BC-12"]

    assert SCHEMA + "/required" not in result.covered_locations


def test_complex_parent_remains_unclassified():

    before = obj(
        {"id": S},
        minProperties=1,
    )

    after = obj(
        {"id": S, "note": S},
        minProperties=1,
    )

    assert not evaluate(
        spec(body(before)),
        spec(body(after)),
    ).changes


def test_read_only_required_not_bc10():

    p = {
        **S,
        "readOnly": True,
    }

    result = evaluate(
        spec(body(obj({"id": p}))),
        spec(body(obj({"id": p}, ["id"]))),
    )

    assert not result.changes


def test_referenced_schema_changed():

    old = spec(body({
        "$ref": "#/components/schemas/Order",
    }))

    old["components"] = {
        "schemas": {
            "Order": obj({"qty": N}),
        },
    }

    new = copy.deepcopy(old)

    new["components"]["schemas"]["Order"][
        "properties"
    ]["qty"] = I

    result = evaluate(old, new)

    assert ids(result) == ["BC-12"]

    assert result.changes[0].location == (
        "/components/schemas/Order/properties/qty/type"
    )

    assert not result.covered_locations


def test_body_added_to_new_operation_not_counted():

    result = evaluate(
        {**spec(), "paths": {}},
        spec(body(S, True)),
    )

    assert not result.changes


def test_source_unchanged():

    old = spec(body(obj()))
    new = spec(body(obj({"id": S}, ["id"])))

    saved = copy.deepcopy((old, new))

    evaluate(old, new)

    assert (old, new) == saved
