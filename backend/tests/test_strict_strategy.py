import copy
import pytest
from pydantic import ValidationError
from contractchain_openapi import canonicalize
from backend.app.schemas.compatibility import (
    CompatibilityReport,
    ReportIdentity,
    SpecificationIdentity,
    TechnicalChange,
)
from backend.app.services.compatibility.strategies import (
    CompatibilityStrategy,
    BackwardCompatibilityStrategy,
    StrictCompatibilityStrategy,
)


def evidence(
    classification,
    rule_id,
    location="/info/version",
    **fields,
):

    return TechnicalChange(
        ruleId=rule_id,
        type="modified",
        classification=classification,
        location=location,
        description="Technical evidence.",
        **fields,
    )


def evaluate(
    changes=(),
    policy_version="2",
    strategy=None,
):

    if strategy is None:
        strategy = StrictCompatibilityStrategy()

    return strategy.evaluate(
        identity=ReportIdentity(
            reportVersion="1",
            apiId="0x" + "ab" * 32,
        ),
        baseline=SpecificationIdentity(
            version="1",
            openApiHash="0x" + "11" * 32,
        ),
        candidate=SpecificationIdentity(
            version="2",
            openApiHash="0x" + "22" * 32,
        ),
        policy_version=policy_version,
        changes=changes,
    )


def test_strategy_implements_interface():

    strategy = StrictCompatibilityStrategy()

    assert isinstance(
        strategy,
        CompatibilityStrategy,
    )

    assert strategy.name == (
        "StrictCompatibilityStrategy"
    )


def test_no_changes():

    report = evaluate()

    assert isinstance(report, CompatibilityReport)

    assert report.analysis.status == "COMPATIBLE"
    assert report.analysis.hasBreaking is False

    assert report.summary.totalChanges == 0
    assert report.summary.breakingChanges == 0
    assert report.summary.nonBreakingChanges == 0
    assert report.summary.unknownChanges == 0

    assert report.changes == []


@pytest.mark.parametrize("number", range(1, 21))
def test_all_breaking_rules_require_review(number):

    report = evaluate([
        evidence(
            "BREAKING",
            f"BC-{number:02d}",
        )
    ])

    assert report.changes[0].requiresReview is True
    assert report.changes[0].classification == "BREAKING"

    assert report.analysis.hasBreaking is True
    assert report.analysis.status == "REQUIRES_REVIEW"

    assert report.summary.breakingChanges == 1


@pytest.mark.parametrize("number", range(1, 11))

def test_all_structural_nbc_require_review(number):

    report = evaluate([
        evidence(
            "NON_BREAKING",
            f"NBC-{number:02d}",
        )
    ])

    change = report.changes[0]

    assert change.classification == "NON_BREAKING"
    assert change.requiresReview is True

    assert report.summary.breakingChanges == 0
    assert report.summary.nonBreakingChanges == 1

    assert report.analysis.hasBreaking is True

    assert report.analysis.status == (
        "REQUIRES_REVIEW"
    )


@pytest.mark.parametrize("rule_id", [
    "NBC-11",
    "NBC-12",
])

def test_metadata_does_not_require_review(rule_id):

    report = evaluate([
        evidence(
            "NON_BREAKING",
            rule_id,
        )
    ])

    assert report.changes[0].requiresReview is False
    assert report.analysis.hasBreaking is False

    assert report.analysis.status == "COMPATIBLE"


def test_unknown_requires_review():

    report = evaluate([
        evidence(
            "UNKNOWN",
            "UNKNOWN",
            "/security",
        )
    ])

    assert report.summary.breakingChanges == 0
    assert report.summary.unknownChanges == 1

    assert report.changes[0].requiresReview is True
    assert report.analysis.hasBreaking is True


def test_metadata_only():

    report = evaluate([
        evidence(
            "NON_BREAKING",
            "NBC-11",
            "/info/description",
        ),
        evidence(
            "NON_BREAKING",
            "NBC-12",
            "/info/version",
        ),
    ])

    assert report.summary.totalChanges == 2
    assert report.summary.nonBreakingChanges == 2

    assert report.analysis.hasBreaking is False
    assert report.analysis.status == "COMPATIBLE"


def test_mixed_classifications():

    report = evaluate([
        evidence("BREAKING", "BC-05", "/a"),
        evidence("UNKNOWN", "UNKNOWN", "/b"),
        evidence("NON_BREAKING", "NBC-01", "/c"),
        evidence("NON_BREAKING", "NBC-12", "/d"),
    ])

    assert report.summary.totalChanges == 4
    assert report.summary.breakingChanges == 1
    assert report.summary.nonBreakingChanges == 2
    assert report.summary.unknownChanges == 1

    assert report.analysis.hasBreaking is True

    assert [
        c.requiresReview
        for c in report.changes
    ] == [
        True,
        True,
        True,
        False,
    ]


def test_strict_description_explains_review():

    original = evidence(
        "NON_BREAKING",
        "NBC-01",
        "/paths/~1health",
    )

    report = evaluate([original])

    assert original.description == (
        "Technical evidence."
    )

    assert report.changes[0].description.startswith(
        original.description
    )

    assert "Strict" in report.changes[0].description
    assert "revisione" in report.changes[0].description


def test_backward_and_strict_differ_for_structural_nbc():

    changes = [
        evidence(
            "NON_BREAKING",
            "NBC-01",
            "/paths/~1health",
        ),
    ]

    backward = evaluate(
        changes,
        strategy=BackwardCompatibilityStrategy(),
    )

    strict = evaluate(changes)

    assert backward.summary == strict.summary

    assert (
        backward.changes[0].classification
        == strict.changes[0].classification
        == "NON_BREAKING"
    )

    assert backward.analysis.hasBreaking is False
    assert strict.analysis.hasBreaking is True


@pytest.mark.parametrize(
    "classification,rule_id",
    [
        ("BREAKING", "BC-05"),
        ("UNKNOWN", "UNKNOWN"),
        ("NON_BREAKING", "NBC-11"),
        ("NON_BREAKING", "NBC-12"),
    ],
)

def test_policies_agree_for_non_structural_nbc_cases(
    classification,
    rule_id,
):

    changes = [
        evidence(classification, rule_id)
    ]

    backward = evaluate(
        changes,
        strategy=BackwardCompatibilityStrategy(),
    )

    strict = evaluate(changes)

    assert backward.summary == strict.summary

    assert (
        backward.analysis.hasBreaking
        == strict.analysis.hasBreaking
    )

    assert (
        backward.changes[0].requiresReview
        == strict.changes[0].requiresReview
    )


def test_policy_version_preserved():

    report = evaluate(policy_version="7")

    assert report.analysis.policyVersion == "7"

    assert report.analysis.strategy == (
        "StrictCompatibilityStrategy"
    )


@pytest.mark.parametrize("version", [
    "0",
    "01",
    "-1",
    str(2**256),
])

def test_invalid_policy_version(version):

    with pytest.raises(ValidationError):

        evaluate(policy_version=version)


def test_deterministic_order():

    changes = [
        evidence("UNKNOWN", "UNKNOWN", "/z"),
        evidence("NON_BREAKING", "NBC-01", "/b"),
        evidence("BREAKING", "BC-05", "/a"),
    ]

    first = evaluate(changes)
    second = evaluate(list(reversed(changes)))

    assert [
        c.location for c in first.changes
    ] == ["/a", "/b", "/z"]

    assert canonicalize(
        first.model_dump(exclude_unset=True)
    ) == canonicalize(
        second.model_dump(exclude_unset=True)
    )


def test_canonical_tie_breaker():

    a = evidence(
        "NON_BREAKING",
        "NBC-01",
        "/a",
        newValue="A",
    )

    b = evidence(
        "NON_BREAKING",
        "NBC-01",
        "/a",
        newValue="B",
    )

    first = evaluate([a, b])
    second = evaluate([b, a])

    assert canonicalize(
        first.model_dump(exclude_unset=True)
    ) == canonicalize(
        second.model_dump(exclude_unset=True)
    )


def test_explicit_null_preserved():

    report = evaluate([
        evidence(
            "UNKNOWN",
            "UNKNOWN",
            previousValue=None,
            newValue="value",
        )
    ])

    change = report.changes[0].model_dump(
        exclude_unset=True
    )

    assert "previousValue" in change
    assert change["previousValue"] is None

    assert "path" not in change
    assert "method" not in change


def test_input_not_mutated():

    changes = [
        evidence(
            "NON_BREAKING",
            "NBC-01",
            "/a",
            newValue={"values": [1, 2]},
        )
    ]

    original = copy.deepcopy(changes)

    evaluate(changes)

    assert changes == original


def test_canonical_report_excludes_digest():

    report = evaluate()

    data = report.model_dump(
        mode="python",
        exclude_unset=True,
    )

    assert set(data) == {
        "identity",
        "baseline",
        "candidate",
        "analysis",
        "summary",
        "changes",
    }


def test_catalog_integration():

    from backend.app.services.compatibility.comparator import (
        StructuralComparator,
    )

    from backend.app.services.compatibility.rules.catalog import (
        evaluate_catalog,
    )

    baseline = {
        "openapi": "3.1.0",
        "info": {
            "title": "Orders",
            "version": "1",
        },
        "paths": {},
    }

    candidate = copy.deepcopy(baseline)

    candidate["paths"]["/health"] = {
        "get": {
            "responses": {
                "200": {"description": "OK"},
            },
        },
    }

    candidate["info"]["version"] = "2"

    comparison = StructuralComparator().compare(
        baseline,
        candidate,
    )

    changes = evaluate_catalog(
        comparison,
        baseline=baseline,
        candidate=candidate,
    )

    backward = evaluate(
        changes,
        strategy=BackwardCompatibilityStrategy(),
    )

    strict = evaluate(changes)

    assert backward.summary == strict.summary

    assert strict.summary.breakingChanges == 0
    assert strict.summary.nonBreakingChanges == 2
    assert strict.summary.unknownChanges == 0

    assert backward.analysis.hasBreaking is False
    assert strict.analysis.hasBreaking is True
