import pytest
from pydantic import ValidationError
from backend.app.schemas.compatibility import (
    CompatibilityChange,
    CompatibilityReport,
    SpecificationIdentity,
)


def report_data():
    return {
        "identity": {
            "reportVersion": "1",
            "apiId": "0x" + "ab" * 32,
        },
        "baseline": {
            "version": "1",
            "openApiHash": "0x" + "11" * 32,
        },
        "candidate": {
            "version": "2",
            "openApiHash": "0x" + "22" * 32,
        },
        "analysis": {
            "strategy": "BackwardCompatibilityStrategy",
            "policyVersion": "1",
            "status": "COMPATIBLE",
            "hasBreaking": False,
        },
        "summary": {
            "totalChanges": 1,
            "breakingChanges": 0,
            "nonBreakingChanges": 1,
            "unknownChanges": 0,
        },
        "changes": [
            {
                "ruleId": "NBC-12",
                "type": "modified",
                "classification": "NON_BREAKING",
                "location": "/info/version",
                "description": "Updated info.version.",
                "previousValue": "1",
                "newValue": "2",
                "requiresReview": False,
            }
        ],
    }


def test_report_roundtrip():
    data = report_data()
    report = CompatibilityReport.model_validate(data)

    assert report.model_dump(
        mode="python",
        exclude_unset=True,
    ) == data


def test_explicit_null_preserved():
    data = report_data()["changes"][0]
    data["previousValue"] = None

    result = CompatibilityChange.model_validate(data).model_dump(
        exclude_unset=True
    )

    assert "previousValue" in result
    assert result["previousValue"] is None
    assert "path" not in result


@pytest.mark.parametrize("value", [
    "0",
    "01",
    "-1",
    "1\n",
    1,
    str(2**256),
])
def test_invalid_version(value):
    with pytest.raises(ValidationError):
        SpecificationIdentity(
            version=value,
            openApiHash="0x" + "11" * 32,
        )


def test_uint256_boundary():
    result = SpecificationIdentity(
        version=str(2**256 - 1),
        openApiHash="0x" + "11" * 32,
    )

    assert result.version == str(2**256 - 1)


@pytest.mark.parametrize("value", [
    "0x" + "AB" * 32,
    "ab" * 32,
    "0x01",
])
def test_invalid_hash(value):
    with pytest.raises(ValidationError):
        SpecificationIdentity(
            version="1",
            openApiHash=value,
        )


@pytest.mark.parametrize("field,value", [
    ("ruleId", "BC-01"),
    ("location", "/paths/~2bad"),
    ("requiresReview", "false"),
    ("previousValue", float("nan")),
    ("previousValue", (1, 2)),
])
def test_invalid_change(field, value):
    data = report_data()["changes"][0]
    data[field] = value

    with pytest.raises(ValidationError):
        CompatibilityChange.model_validate(data)


@pytest.mark.parametrize("classification,rule_id", [
    ("BREAKING", "BC-05"),
    ("UNKNOWN", "UNKNOWN"),
])
def test_mandatory_review(classification, rule_id):
    data = report_data()["changes"][0]

    data.update(
        classification=classification,
        ruleId=rule_id,
    )

    with pytest.raises(ValidationError):
        CompatibilityChange.model_validate(data)


@pytest.mark.parametrize("section,field,value", [
    ("summary", "totalChanges", 2),
    ("summary", "breakingChanges", 1),
    ("analysis", "hasBreaking", True),
    ("analysis", "status", "FAILED"),
    ("candidate", "version", "3"),
    ("summary", "unknownChanges", False),
])


def test_inconsistent_report(section, field, value):
    data = report_data()
    data[section][field] = value

    with pytest.raises(ValidationError):
        CompatibilityReport.model_validate(data)


def test_strict_non_breaking_review():
    data = report_data()

    data["analysis"].update(
        strategy="StrictCompatibilityStrategy",
        status="REQUIRES_REVIEW",
        hasBreaking=True,
    )

    data["changes"] = [
        {
            "ruleId": "NBC-01",
            "type": "added",
            "classification": "NON_BREAKING",
            "location": "/paths/~1salute",
            "path": "/salute",
            "description": "Independent endpoint; Strict requires review.",
            "newValue": {
                "get": {
                    "responses": {
                        "200": {"description": "OK"},
                    }
                }
            },
            "requiresReview": True,
        }
    ]

    report = CompatibilityReport.model_validate(data)

    assert report.summary.breakingChanges == 0


def test_no_offchain_fields():
    data = report_data()
    data["reportHash"] = "0x" + "11" * 32

    with pytest.raises(ValidationError):
        CompatibilityReport.model_validate(data)


def test_empty_report():
    data = report_data()
    data["changes"] = []

    data["summary"].update(
        totalChanges=0,
        nonBreakingChanges=0,
    )

    report = CompatibilityReport.model_validate(data)

    assert report.analysis.hasBreaking is False


def test_counts_match_classifications():
    data = report_data()

    data["summary"].update(
        nonBreakingChanges=0,
        breakingChanges=1,
    )

    with pytest.raises(ValidationError):
        CompatibilityReport.model_validate(data)


def test_unknown_report():
    data = report_data()

    data["changes"][0].update(
        ruleId="UNKNOWN",
        classification="UNKNOWN",
        requiresReview=True,
    )

    data["summary"].update(
        nonBreakingChanges=0,
        unknownChanges=1,
    )

    data["analysis"].update(
        status="REQUIRES_REVIEW",
        hasBreaking=True,
    )

    report = CompatibilityReport.model_validate(data)

    assert report.analysis.hasBreaking is True


def test_numeric_types_preserved():
    data = report_data()["changes"][0]
    data.update(previousValue=1, newValue=1.0)

    dumped = CompatibilityChange.model_validate(data).model_dump(
        exclude_unset=True
    )

    assert type(dumped["previousValue"]) is int
    assert type(dumped["newValue"]) is float
