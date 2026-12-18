import copy
import pytest
from backend.app.services.compatibility.comparator import (
    StructuralComparator,
)
from backend.app.services.compatibility.rules.parameters import (
    evaluate_parameter_rules,
)


def param(
    name="q",
    where="query",
    required=False,
    kind="string",
    **fields,
):
    return {
        "name": name,
        "in": where,
        "required": required,
        "schema": {"type": kind},
        **fields,
    }


def spec(parameters=(), inherited=(), **root):
    return {
        "openapi": "3.1.0",
        "info": {"title": "API", "version": "1"},
        "paths": {
            "/orders": {
                "parameters": list(inherited),
                "get": {
                    "parameters": list(parameters),
                    "responses": {
                        "200": {"description": "OK"},
                    },
                },
            }
        },
        **root,
    }


def evaluate(old, new):
    comparison = StructuralComparator().compare(old, new)

    return evaluate_parameter_rules(
        comparison,
        baseline=old,
        candidate=new,
    )


@pytest.mark.parametrize("before,after,rule", [
    ([param()], [], "BC-03"),
    ([], [param(required=True)], "BC-04"),
    ([param()], [param(required=True)], "BC-05"),
    ([param(kind="string")], [param(kind="integer")], "BC-06"),
    ([], [param()], "NBC-03"),
    ([param(required=True)], [param()], "NBC-04"),
    ([param(kind="number")], [param(kind="integer")], "BC-06"),
    (
        [param(kind=["string", "integer"])],
        [param(kind="integer")],
        "BC-06",
    ),
])
def test_catalog(before, after, rule):

    result = evaluate(spec(before), spec(after))

    assert [c.ruleId for c in result.changes] == [rule]

    assert result.covered_locations == {
        "/paths/~1orders/get/parameters"
    }

    assert result.changes[0].method == "GET"


def test_integer_to_number_not_bc06():
    result = evaluate(
        spec([param(kind="integer")]),
        spec([param(kind="number")]),
    )

    assert not result.changes


def test_reordering_not_add_remove():
    a, b = param("a"), param("b")

    assert not evaluate(
        spec([a, b]), spec([b, a])
    ).changes


def test_override_removal_relaxes_effective_parameter():

    result = evaluate(
        spec([param(required=True)], [param()]),
        spec([], [param()]),
    )

    assert [c.ruleId for c in result.changes] == ["NBC-04"]

    assert not result.covered_locations


def test_override_removal_does_not_remove_inherited_parameter():

    assert not evaluate(
        spec([param()], [param()]),
        spec([], [param()]),
    ).changes


def test_multiple_independent_optional_additions():

    result = evaluate(
        spec(),
        spec([param("a"), param("b")]),
    )

    assert [c.ruleId for c in result.changes] == [
        "NBC-03", "NBC-03",
    ]


def test_object_serialization_conflict():

    p = param("filters", kind="object")

    assert not evaluate(
        spec([p]),
        spec([p, param("a")]),
    ).changes


def test_header_case_conflict():

    p = param("X-Key", "header")

    assert not evaluate(
        spec([p]),
        spec([p, param("x-key", "header")]),
    ).changes


def test_security_scheme_conflict():

    root = {
        "components": {
            "securitySchemes": {
                "key": {
                    "type": "apiKey",
                    "in": "query",
                    "name": "q",
                },
            },
        },
        "security": [{"key": []}],
    }

    assert not evaluate(
        spec(**root),
        spec([param()], **root),
    ).changes


def test_relaxation_with_changed_schema_is_not_nbc04():

    result = evaluate(
        spec([param(required=True)]),
        spec([param(kind="integer")]),
    )

    assert [c.ruleId for c in result.changes] == ["BC-06"]
    assert not result.covered_locations


def test_complex_schema_leaves_residual():

    before = param(schema={
        "type": "string",
        "pattern": "^x",
    })

    after = param(kind="integer")

    assert not evaluate(
        spec([before]),
        spec([after]),
    ).changes


def test_required_change_does_not_hide_pattern_change():

    before = param(schema={
        "type": "string",
        "pattern": "^x",
    })

    after = param(required=True, schema={
        "type": "string",
        "pattern": "^y",
    })

    result = evaluate(
        spec([before]),
        spec([after]),
    )

    assert [c.ruleId for c in result.changes] == ["BC-05"]
    assert not result.covered_locations


def test_two_independent_breaking_changes():

    result = evaluate(
        spec([param()]),
        spec([param(required=True, kind="integer")]),
    )

    assert [c.ruleId for c in result.changes] == [
        "BC-05", "BC-06",
    ]

    assert result.covered_locations


def test_referenced_parameter_target_changed():

    ref = {"$ref": "#/components/parameters/P"}

    old = spec(
        [ref],
        components={
            "parameters": {"P": param()},
        },
    )

    new = copy.deepcopy(old)

    new["components"]["parameters"]["P"]["required"] = True

    result = evaluate(old, new)

    assert [c.ruleId for c in result.changes] == ["BC-05"]

    assert not result.covered_locations

    assert result.changes[0].location == (
        "/paths/~1orders/get/parameters/0"
    )


def test_removed_operation_not_counted():

    old = spec([param()])
    new = copy.deepcopy(old)

    del new["paths"]["/orders"]["get"]

    assert not evaluate(old, new).changes


def test_required_addition_blocks_optional_addition():

    result = evaluate(
        spec(),
        spec([
            param("a"),
            param("b", required=True),
        ]),
    )

    assert [c.ruleId for c in result.changes] == ["BC-04"]

    assert not result.covered_locations


def test_inputs_not_mutated():

    old = spec([param()])
    new = spec([param(required=True)])

    saved = copy.deepcopy((old, new))

    evaluate(old, new)

    assert (old, new) == saved


def test_inherited_required_parameter_added():

    result = evaluate(
        spec(),
        spec(inherited=[param(required=True)]),
    )

    assert [c.ruleId for c in result.changes] == ["BC-04"]

    assert result.changes[0].location == (
        "/paths/~1orders/parameters/0"
    )

    assert not result.covered_locations


def test_referenced_schema_type_changed():

    p = param(schema={
        "$ref": "#/components/schemas/Q",
    })

    old = spec(
        [p],
        components={
            "schemas": {
                "Q": {"type": "string"},
            },
        },
    )

    new = copy.deepcopy(old)

    new["components"]["schemas"]["Q"]["type"] = "integer"

    result = evaluate(old, new)

    assert [c.ruleId for c in result.changes] == ["BC-06"]

    assert not result.covered_locations


def test_referenced_parameter_relaxed():

    ref = {"$ref": "#/components/parameters/P"}

    old = spec(
        [ref],
        components={
            "parameters": {
                "P": param(required=True),
            },
        },
    )

    new = copy.deepcopy(old)

    new["components"]["parameters"]["P"]["required"] = False

    assert [c.ruleId for c in evaluate(old, new).changes] == [
        "NBC-04",
    ]


def test_relaxation_with_changed_serialization_not_nbc04():

    old = spec([
        param(required=True, explode=True),
    ])

    new = spec([
        param(explode=False),
    ])

    assert not evaluate(old, new).changes
