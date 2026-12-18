import pytest
from backend.app.services.compatibility.comparator import (
    ComparisonResult,
    StructuralChange,
)
from backend.app.services.compatibility.rules.metadata import (
    evaluate_metadata_rules,
    is_recognized_metadata,
)


@pytest.mark.parametrize("location", [
    "/info/title",
    "/info/description",
    "/info/summary",
    "/paths/~1orders/description",
    "/paths/~1orders/get/summary",
    "/paths/~1orders/get/description",
    "/paths/~1orders/get/parameters/0/description",
    "/paths/~1orders/post/requestBody/description",
    "/paths/~1orders/get/responses/200/description",
    "/components/schemas/Order/description",
    "/components/schemas/Order/properties/id/description",
    "/components/schemas/Order/items/description",
    "/components/schemas/Order/allOf/0/description",
    "/components/parameters/P/description",
    "/components/responses/Order/description",
    "/components/pathItems/Orders/get/summary",
])

def test_recognized_metadata(location):
    assert is_recognized_metadata(location)


@pytest.mark.parametrize("location", [
    "/info/version",
    "/info/x-description",
    "/paths/~1orders/get/operationId",
    "/paths/~1orders/get/security",
    "/components/schemas/Order/properties/description",
    "/components/schemas/Order/example/description",
    "/components/schemas/Order/properties/id/type",
    "/components/schemas/Order/x-extension/description",
    "/components/schemas/Order/default/description",
    "/components/schemas/Order/properties/version",
    "/servers/0/url",
    "/webhooks/event/post/description",
])

def test_unrecognized_metadata(location):
    assert not is_recognized_metadata(location)


def comparison(*changes):
    return ComparisonResult(
        document_changes=changes,
        paths=(),
        operations=(),
    )


@pytest.mark.parametrize("kind,before,after", [
    ("added", None, "New description"),
    ("removed", "Old description", None),
    ("modified", "Old description", "New description"),
])

def test_nbc11(kind, before, after):

    result = evaluate_metadata_rules(comparison(
        StructuralChange(
            "/info/description",
            kind,
            before,
            after,
        ),
    ))

    assert len(result.changes) == 1

    change = result.changes[0]

    assert change.ruleId == "NBC-11"
    assert change.classification == "NON_BREAKING"

    assert result.covered_locations == {
        "/info/description"
    }

    assert (
        "previousValue" in change.model_fields_set
    ) == (kind != "added")

    assert (
        "newValue" in change.model_fields_set
    ) == (kind != "removed")


def test_nbc12():

    result = evaluate_metadata_rules(comparison(
        StructuralChange(
            "/info/version",
            "modified",
            "1",
            "2",
        ),
    ))

    assert [c.ruleId for c in result.changes] == [
        "NBC-12"
    ]


def test_numeric_value_not_metadata():

    result = evaluate_metadata_rules(comparison(
        StructuralChange(
            "/info/description",
            "modified",
            "old",
            42,
        ),
    ))

    assert not result.changes


def test_already_covered_metadata_not_repeated():

    result = evaluate_metadata_rules(
        comparison(
            StructuralChange(
                "/info/description",
                "modified",
                "old",
                "new",
            ),
        ),
        covered_locations=frozenset({
            "/info/description"
        }),
    )

    assert not result.changes

@pytest.mark.parametrize("key", [
    "200",
    "404",
    "2XX",
    "5XX",
    "default",
])
def test_valid_response_metadata_key(key):

    location = (
        f"/paths/~1orders/get/responses/{key}/description"
    )

    assert is_recognized_metadata(location)


@pytest.mark.parametrize("key", [
    "x-custom",
    "x-response",
    "description",
    "999",
    "2xx",
])
def test_invalid_response_metadata_key(key):

    location = (
        f"/paths/~1orders/get/responses/{key}/description"
    )

    assert not is_recognized_metadata(location)