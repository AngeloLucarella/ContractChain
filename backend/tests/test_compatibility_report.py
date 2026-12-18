import copy
import hashlib
import json
from dataclasses import FrozenInstanceError
import pytest
from pydantic import ValidationError
from backend.app.schemas.compatibility import (
    CompatibilityChange,
    ReportIdentity,
    SpecificationIdentity,
    TechnicalChange,
)
from backend.app.services.compatibility.report import (
    ReportArtifact,
    ReportGenerationError,
    build_report,
    serialize_report,
)
from backend.app.services.compatibility.strategies import (
    BackwardCompatibilityStrategy,
    StrictCompatibilityStrategy,
)


GOLDEN_BYTES = (
    b'{"analysis":{"hasBreaking":false,'
    b'"policyVersion":"1",'
    b'"status":"COMPATIBLE",'
    b'"strategy":"BackwardCompatibilityStrategy"},'
    b'"baseline":{"openApiHash":"0x'
    + b'11' * 32
    + b'","version":"1"},'
    b'"candidate":{"openApiHash":"0x'
    + b'11' * 32
    + b'","version":"2"},'
    b'"changes":[],'
    b'"identity":{"apiId":"0x'
    + b'ab' * 32
    + b'","reportVersion":"1"},'
    b'"summary":{"breakingChanges":0,'
    b'"nonBreakingChanges":0,'
    b'"totalChanges":0,"unknownChanges":0}}'
)

GOLDEN_HASH = (
    "0x511fe50d2ded9b5119abd3e4ee3ad43"
    "cfb29a9adb9f691ce675e326bbb3343c5"
)


def identities():

    return {
        "identity": ReportIdentity(
            reportVersion="1",
            apiId="0x" + "ab" * 32,
        ),
        "baseline": SpecificationIdentity(
            version="1",
            openApiHash="0x" + "11" * 32,
        ),
        "candidate": SpecificationIdentity(
            version="2",
            openApiHash="0x" + "11" * 32,
        ),
    }


def evidence(
    classification="UNKNOWN",
    rule_id="UNKNOWN",
    location="/x-note",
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
    strategy=None,
    policy_version="1",
):

    if strategy is None:
        strategy = BackwardCompatibilityStrategy()

    return strategy.evaluate(
        **identities(),
        policy_version=policy_version,
        changes=changes,
    )


def test_golden_report_bytes():

    artifact = serialize_report(evaluate())

    assert artifact.canonical_bytes == GOLDEN_BYTES
    assert artifact.size_bytes == 554


def test_golden_report_hash():

    artifact = serialize_report(evaluate())

    assert artifact.report_hash_hex == GOLDEN_HASH
    assert artifact.report_hash == bytes.fromhex(
        GOLDEN_HASH[2:]
    )


def test_digest_matches_stored_bytes():

    artifact = serialize_report(evaluate())

    assert artifact.report_hash == hashlib.sha256(
        artifact.canonical_bytes
    ).digest()

    assert len(artifact.report_hash) == 32


def test_hash_is_excluded_from_artifact():

    artifact = serialize_report(evaluate())

    data = json.loads(artifact.canonical_bytes)

    assert set(data) == {
        "identity",
        "baseline",
        "candidate",
        "analysis",
        "summary",
        "changes",
    }


def test_artifact_is_immutable():

    artifact = serialize_report(evaluate())

    with pytest.raises(FrozenInstanceError):
        artifact.canonical_bytes = b"modified"

    with pytest.raises(FrozenInstanceError):
        artifact.report_hash = b"\xff" * 32


def test_artifact_requires_bytes():

    with pytest.raises(TypeError):
        ReportArtifact(
            canonical_bytes="invalid"
        )


def test_changes_order_is_deterministic():

    changes = [
        evidence(location="/z"),
        evidence(location="/a"),
        evidence(location="/b"),
    ]

    first = serialize_report(
        evaluate(changes)
    )

    second = serialize_report(
        evaluate(list(reversed(changes)))
    )

    assert first == second

    data = json.loads(first.canonical_bytes)

    assert [
        c["location"] for c in data["changes"]
    ] == [
        "/a", "/b", "/z"
    ]


def test_rule_id_secondary_order():

    report = evaluate([
        evidence("BREAKING", "BC-06", "/a"),
        evidence("BREAKING", "BC-05", "/a"),
    ])

    assert [
        c.ruleId for c in report.changes
    ] == [
        "BC-05",
        "BC-06",
    ]


def test_canonical_tie_breaker():

    a = evidence(
        location="/a",
        newValue="A",
    )

    b = evidence(
        location="/a",
        newValue="B",
    )

    first = serialize_report(evaluate([a, b]))
    second = serialize_report(evaluate([b, a]))

    assert first == second


def test_distinct_contexts_are_preserved():

    a = evidence(
        location="/components/schemas/A/type",
        path="/orders",
        method="GET",
    )

    b = evidence(
        location="/components/schemas/A/type",
        path="/orders",
        method="POST",
    )

    report = evaluate([a, b])

    assert report.summary.totalChanges == 2


def test_duplicate_evidence_rejected():

    change = evidence()

    with pytest.raises(
        ReportGenerationError,
        match="Duplicate",
    ):
        evaluate([change, change])


def test_explicit_null_preserved():

    report = evaluate([
        evidence(
            previousValue=None,
            newValue="updated",
        )
    ])

    artifact = serialize_report(report)

    change = json.loads(
        artifact.canonical_bytes
    )["changes"][0]

    assert "previousValue" in change
    assert change["previousValue"] is None
    assert "path" not in change


def test_unicode_preserved():

    artifact = serialize_report(
        evaluate([
            evidence(newValue="Città")
        ])
    )

    assert "Città".encode("utf-8") in (
        artifact.canonical_bytes
    )


def test_numeric_representation_affects_hash():

    first = serialize_report(
        evaluate([evidence(newValue=1)])
    )

    second = serialize_report(
        evaluate([evidence(newValue=1.0)])
    )

    assert first.canonical_bytes != second.canonical_bytes
    assert first.report_hash != second.report_hash


def test_policy_version_affects_hash():

    first = serialize_report(
        evaluate(policy_version="1")
    )

    second = serialize_report(
        evaluate(policy_version="3")
    )

    assert first.report_hash != second.report_hash


def test_strategy_affects_hash():

    first = serialize_report(
        evaluate(
            strategy=BackwardCompatibilityStrategy()
        )
    )

    second = serialize_report(
        evaluate(
            strategy=StrictCompatibilityStrategy(),
            policy_version="2",
        )
    )

    assert first.report_hash != second.report_hash


def test_mixed_classifications_summary():

    report = evaluate([
        evidence("BREAKING", "BC-05", "/a"),
        evidence("NON_BREAKING", "NBC-01", "/b"),
        evidence("UNKNOWN", "UNKNOWN", "/c"),
    ])

    assert report.summary.totalChanges == 3
    assert report.summary.breakingChanges == 1
    assert report.summary.nonBreakingChanges == 1
    assert report.summary.unknownChanges == 1
    assert report.analysis.hasBreaking is True


@pytest.mark.parametrize(
    "strategy,rule_id,requires_review",
    [
        (
            "BackwardCompatibilityStrategy",
            "NBC-01",
            True,
        ),
        (
            "StrictCompatibilityStrategy",
            "NBC-01",
            False,
        ),
        (
            "StrictCompatibilityStrategy",
            "NBC-12",
            True,
        ),
    ],
)

def test_inconsistent_policy_decision_rejected(
    strategy,
    rule_id,
    requires_review,
):

    change = CompatibilityChange(
        **evidence(
            "NON_BREAKING",
            rule_id,
        ).model_dump(exclude_unset=True),
        requiresReview=requires_review,
    )

    with pytest.raises(ReportGenerationError):

        build_report(
            **identities(),
            strategy=strategy,
            policy_version="1",
            changes=[change],
        )


def test_inconsistent_mutated_report_rejected():

    report = evaluate()

    report.changes.append(
        CompatibilityChange(
            **evidence().model_dump(
                exclude_unset=True
            ),
            requiresReview=True,
        )
    )

    with pytest.raises(ValidationError):
        serialize_report(report)


def test_serialization_does_not_mutate_report():

    report = evaluate([
        evidence(location="/z"),
        evidence(location="/a"),
    ])

    original = copy.deepcopy(report)

    serialize_report(report)

    assert report == original


def test_serialization_restores_order():

    report = evaluate([
        evidence(location="/a"),
        evidence(location="/z"),
    ])

    first = serialize_report(report)

    report.changes.reverse()

    second = serialize_report(report)

    assert first == second


def test_artifact_independent_from_model_mutation():

    report = evaluate([
        evidence(
            newValue={"values": [1, 2]},
        )
    ])

    artifact = serialize_report(report)

    before_bytes = artifact.canonical_bytes
    before_hash = artifact.report_hash

    report.changes[0].newValue[
        "values"
    ].append(3)

    assert artifact.canonical_bytes == before_bytes
    assert artifact.report_hash == before_hash

    assert serialize_report(
        report
    ).report_hash != before_hash


def test_tampering_changes_digest():

    artifact = serialize_report(evaluate())

    modified = artifact.canonical_bytes.replace(
        b'"policyVersion":"1"',
        b'"policyVersion":"2"',
    )

    assert modified != artifact.canonical_bytes

    assert hashlib.sha256(
        modified
    ).digest() != artifact.report_hash


def test_invalid_report_type():

    with pytest.raises(TypeError):
        serialize_report({})


def test_serialization_has_no_trailing_newline():

    artifact = serialize_report(evaluate())

    assert not artifact.canonical_bytes.endswith(
        b"\n"
    )
