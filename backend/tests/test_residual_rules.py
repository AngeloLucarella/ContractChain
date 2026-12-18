import copy
import pytest
from backend.app.services.compatibility.comparator import (
    StructuralComparator,
)
from backend.app.services.compatibility.rules.residual import (
    evaluate_residual_rules,
)
from backend.app.services.compatibility.rules.catalog import (
    evaluate_catalog,
)


def evaluate(old, new, covered=()):

    result = StructuralComparator().compare(old, new)

    return evaluate_residual_rules(
        result,
        baseline=old,
        candidate=new,
        covered_locations=frozenset(covered),
    )


def catalog(old, new):

    return evaluate_catalog(
        StructuralComparator().compare(old, new),
        baseline=old,
        candidate=new,
    )


def test_identical_document():

    document = {"x-note": 1}

    assert not evaluate(document, document)


def test_unknown_change():

    changes = evaluate(
        {"x-note": 1},
        {"x-note": 2},
    )

    assert len(changes) == 1
    assert changes[0].ruleId == "UNKNOWN"
    assert changes[0].classification == "UNKNOWN"
    assert changes[0].location == "/x-note"


def test_covered_change_not_repeated():

    assert not evaluate(
        {"x-note": 1},
        {"x-note": 2},
        covered={"/x-note"},
    )


def test_independent_change_not_hidden():

    changes = evaluate(
        {"x-a": 1, "x-b": 1},
        {"x-a": 2, "x-b": 2},
        covered={"/x-a"},
    )

    assert [c.location for c in changes] == [
        "/x-b"
    ]


def test_parent_coverage_not_assumed():

    changes = evaluate(
        {"x-object": {"a": 1}},
        {"x-object": {"a": 2}},
        covered={"/x-object"},
    )

    assert changes[0].location == "/x-object/a"


def test_explicit_null_preserved():

    changes = evaluate(
        {},
        {"x-note": None},
    )

    change = changes[0]

    assert change.type == "added"
    assert change.newValue is None
    assert "newValue" in change.model_fields_set
    assert "previousValue" not in change.model_fields_set


def test_indirect_effect_not_silently_covered():

    old = {
        "components": {
            "schemas": {
                "A": {"type": "integer"},
            },
        },
        "x-schema": {
            "$ref": "#/components/schemas/A",
        },
    }

    new = copy.deepcopy(old)

    new["components"]["schemas"]["A"]["type"] = (
        "number"
    )

    changes = evaluate(
        old,
        new,
        covered={
            "/components/schemas/A/type",
        },
    )

    assert len(changes) == 1
    assert changes[0].ruleId == "UNKNOWN"


def test_recursive_reference_terminates():

    old = {
        "components": {
            "schemas": {
                "Node": {
                    "type": "object",
                    "properties": {
                        "child": {
                            "$ref": "#/components/schemas/Node",
                        },
                    },
                },
            },
        },
    }

    new = copy.deepcopy(old)

    new["components"]["schemas"]["Node"][
        "description"
    ] = "Node"

    changes = evaluate(old, new)

    assert len(changes) == 1


def test_invalid_reference_propagates():

    document = {
        "x-schema": {
            "$ref": "#/missing",
        },
    }

    with pytest.raises(ValueError):
        evaluate(document, document)


def test_catalog_metadata_only():

    old = {
        "openapi": "3.1.0",
        "info": {
            "title": "API",
            "version": "1",
        },
        "paths": {},
    }

    new = copy.deepcopy(old)

    new["info"]["version"] = "2"
    new["info"]["description"] = "Description"

    changes = catalog(old, new)

    assert {c.ruleId for c in changes} == {
        "NBC-11",
        "NBC-12",
    }


def test_catalog_unknown_with_non_breaking():

    old = {
        "openapi": "3.1.0",
        "info": {
            "title": "API",
            "version": "1",
        },
        "paths": {},
    }

    new = copy.deepcopy(old)

    new["info"]["version"] = "2"
    new["x-extension"] = "unknown"

    assert {c.ruleId for c in catalog(old, new)} == {
        "NBC-12",
        "UNKNOWN",
    }


def test_catalog_path_removal_once():

    old = {
        "paths": {
            "/orders": {
                "get": {
                    "responses": {
                        "200": {"description": "OK"},
                    },
                },
                "post": {
                    "responses": {
                        "200": {"description": "OK"},
                    },
                },
            },
        },
    }

    changes = catalog(old, {"paths": {}})

    assert [c.ruleId for c in changes] == ["BC-01"]


def test_catalog_determinism():

    old = {
        "x-b": 1,
        "x-a": 2,
    }

    new = {
        "x-b": 3,
        "x-a": 4,
    }

    assert catalog(old, new) == catalog(
        dict(reversed(list(old.items()))),
        dict(reversed(list(new.items()))),
    )


def test_catalog_no_mutation():

    old = {
        "info": {"version": "1"},
    }

    new = {
        "info": {"version": "2"},
    }

    saved = copy.deepcopy((old, new))

    catalog(old, new)

    assert (old, new) == saved

def test_metadata_reference_from_unknown_context():

    old = {
        "components": {
            "schemas": {
                "Order": {
                    "type": "object",
                    "description": "Original",
                },
            },
        },
        "x-custom": {
            "$ref": "#/components/schemas/Order",
        },
    }

    new = copy.deepcopy(old)

    new["components"]["schemas"]["Order"][
        "description"
    ] = "Updated"

    changes = catalog(old, new)

    assert {
        c.ruleId for c in changes
    } == {
        "NBC-11",
        "UNKNOWN",
    }


def test_direct_reference_to_metadata_value():

    old = {
        "components": {
            "schemas": {
                "Order": {
                    "type": "object",
                    "description": "Original",
                },
            },
        },
        "x-custom": {
            "$ref": (
                "#/components/schemas/Order/description"
            ),
        },
    }

    new = copy.deepcopy(old)

    new["components"]["schemas"]["Order"][
        "description"
    ] = "Updated"

    changes = catalog(old, new)

    assert {
        c.ruleId for c in changes
    } == {
        "NBC-11",
        "UNKNOWN",
    }
