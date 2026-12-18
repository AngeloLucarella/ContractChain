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


def evaluate(changes=(), policy_version="1"):

    strategy = BackwardCompatibilityStrategy()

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

    strategy = BackwardCompatibilityStrategy()

    assert isinstance(
        strategy,
        CompatibilityStrategy,
    )

    assert strategy.name == (
        "BackwardCompatibilityStrategy"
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


@pytest.mark.parametrize(
    "classification,rule_id,review,status",
    [
        (
            "BREAKING",
            "BC-05",
            True,
            "REQUIRES_REVIEW",
        ),
        (
            "NON_BREAKING",
            "NBC-01",
            False,
            "COMPATIBLE",
        ),
        (
            "NON_BREAKING",
            "NBC-11",
            False,
            "COMPATIBLE",
        ),
        (
            "NON_BREAKING",
            "NBC-12",
            False,
            "COMPATIBLE",
        ),
        (
            "UNKNOWN",
            "UNKNOWN",
            True,
            "REQUIRES_REVIEW",
        ),
    ],
)

def test_policy_decision(
    classification,
    rule_id,
    review,
    status,
):

    report = evaluate([
        evidence(classification, rule_id)
    ])

    change = report.changes[0]

    assert change.classification == classification
    assert change.ruleId == rule_id
    assert change.requiresReview is review

    assert report.analysis.status == status
    assert report.analysis.hasBreaking is review


def test_multiple_non_breaking_changes():

    report = evaluate([
        evidence(
            "NON_BREAKING",
            "NBC-01",
            "/paths/~1health",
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

    assert all(
        not change.requiresReview
        for change in report.changes
    )


def test_mixed_classifications():

    report = evaluate([
        evidence(
            "BREAKING",
            "BC-05",
            "/paths/~1orders/get/parameters/0/required",
        ),
        evidence(
            "UNKNOWN",
            "UNKNOWN",
            "/x-extension",
        ),
        evidence(
            "NON_BREAKING",
            "NBC-12",
            "/info/version",
        ),
    ])

    assert report.summary.totalChanges == 3
    assert report.summary.breakingChanges == 1
    assert report.summary.nonBreakingChanges == 1
    assert report.summary.unknownChanges == 1

    assert report.analysis.hasBreaking is True

    assert report.analysis.status == "REQUIRES_REVIEW"


def test_unknown_without_breaking_changes():

    report = evaluate([
        evidence(
            "UNKNOWN",
            "UNKNOWN",
            "/security",
        )
    ])

    assert report.summary.breakingChanges == 0
    assert report.summary.unknownChanges == 1

    assert report.analysis.hasBreaking is True


def test_technical_evidence_preserved():

    change = evidence(
        "BREAKING",
        "BC-05",
        previousValue=False,
        newValue=True,
        path="/orders",
        method="GET",
    )

    original = change.model_dump(
        exclude_unset=True
    )

    report = evaluate([change])

    result = report.changes[0].model_dump(
        exclude_unset=True
    )

    assert result == {
        **original,
        "requiresReview": True,
    }

    assert change.model_dump(
        exclude_unset=True
    ) == original


def test_policy_version_preserved():

    report = evaluate(
        policy_version="3",
    )

    assert report.analysis.policyVersion == "3"

    assert report.analysis.strategy == (
        "BackwardCompatibilityStrategy"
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
        evidence(
            "UNKNOWN",
            "UNKNOWN",
            "/z",
        ),
        evidence(
            "NON_BREAKING",
            "NBC-12",
            "/info/version",
        ),
        evidence(
            "BREAKING",
            "BC-05",
            "/a",
        ),
    ]

    first = evaluate(changes)

    second = evaluate(
        list(reversed(changes))
    )

    assert [
        change.location
        for change in first.changes
    ] == [
        "/a",
        "/info/version",
        "/z",
    ]

    assert canonicalize(
        first.model_dump(exclude_unset=True)
    ) == canonicalize(
        second.model_dump(exclude_unset=True)
    )


def test_rule_id_secondary_order():

    report = evaluate([
        evidence("BREAKING", "BC-06", "/a"),
        evidence("BREAKING", "BC-05", "/a"),
    ])

    assert [
        change.ruleId
        for change in report.changes
    ] == [
        "BC-05",
        "BC-06",
    ]


def test_canonical_tie_breaker():

    first = evidence(
        "UNKNOWN",
        "UNKNOWN",
        "/a",
        newValue="B",
    )

    second = evidence(
        "UNKNOWN",
        "UNKNOWN",
        "/a",
        newValue="A",
    )

    a = evaluate([first, second])
    b = evaluate([second, first])

    assert canonicalize(
        a.model_dump(exclude_unset=True)
    ) == canonicalize(
        b.model_dump(exclude_unset=True)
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
            "UNKNOWN",
            "UNKNOWN",
            "/z",
            newValue={"values": [1, 2]},
        ),
        evidence(
            "NON_BREAKING",
            "NBC-12",
            "/info/version",
        ),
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

    assert "reportHash" not in data
    assert "analysisId" not in data
    assert "attestationId" not in data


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

    candidate["info"]["version"] = "2"
    candidate["x-custom"] = True

    comparison = StructuralComparator().compare(
        baseline,
        candidate,
    )

    changes = evaluate_catalog(
        comparison,
        baseline=baseline,
        candidate=candidate,
    )

    report = evaluate(changes)

    assert report.summary.nonBreakingChanges == 1
    assert report.summary.unknownChanges == 1

    assert report.analysis.hasBreaking is True
