import copy
from unittest.mock import Mock
import pytest
from contractchain_openapi import (
    canonicalize,
    sha256_digest,
    digest_to_hex,
)
from backend.app.schemas.compatibility import (
    CompatibilityReport,
    ReportIdentity,
    SpecificationIdentity,
)
from backend.app.services.compatibility import (
    CompatibilityChecker,
    CompatibilityAnalysisError,
)
from backend.app.services.compatibility import checker as module
from backend.app.services.compatibility.comparator import (
    StructuralComparator,
    StructuralComparisonError,
)
from backend.app.services.compatibility.reference_resolver import (
    ReferenceResolutionError,
)
from backend.app.services.compatibility.strategies import (
    BackwardCompatibilityStrategy,
    StrictCompatibilityStrategy,
)
from backend.app.services.compatibility.policy import (
    BACKWARD_STRATEGY_ID,
    STRICT_STRATEGY_ID,
    select_compatibility_policy,
)


def spec():

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Orders",
            "version": "1",
        },
        "paths": {
            "/orders": {
                "get": {
                    "responses": {
                        "200": {
                            "description": "OK",
                        },
                    },
                },
            },
        },
    }


def artifact_identity(document, version):

    return SpecificationIdentity(
        version=version,
        openApiHash=digest_to_hex(
            sha256_digest(
                canonicalize(document)
            )
        ),
    )


def analysis_args(old, new, policy_version="1"):

    return {
        "identity": ReportIdentity(
            reportVersion="1",
            apiId="0x" + "ab" * 32,
        ),
        "baseline": artifact_identity(old, "1"),
        "candidate": artifact_identity(new, "2"),
        "baseline_document": old,
        "candidate_document": new,
        "policy_version": policy_version,
    }


def analyze(old, new, strategy=None):

    if strategy is None:
        strategy = BackwardCompatibilityStrategy()

    checker = CompatibilityChecker(strategy)

    return checker.analyze(
        **analysis_args(old, new)
    )


def test_invalid_strategy_rejected():

    with pytest.raises(TypeError):
        CompatibilityChecker(None)


def test_injected_strategy_preserved():

    strategy = BackwardCompatibilityStrategy()
    checker = CompatibilityChecker(strategy)

    assert checker.strategy is strategy


@pytest.mark.parametrize("strategy_class", [
    BackwardCompatibilityStrategy,
    StrictCompatibilityStrategy,
])

def test_identical_specifications(strategy_class):

    old = spec()
    new = copy.deepcopy(old)

    report = analyze(
        old,
        new,
        strategy_class(),
    )

    assert isinstance(report, CompatibilityReport)

    assert report.summary.totalChanges == 0
    assert report.analysis.hasBreaking is False
    assert report.analysis.status == "COMPATIBLE"


@pytest.mark.parametrize("strategy_class", [
    BackwardCompatibilityStrategy,
    StrictCompatibilityStrategy,
])

def test_metadata_only(strategy_class):

    old = spec()
    new = copy.deepcopy(old)

    new["info"]["version"] = "2"

    report = analyze(
        old,
        new,
        strategy_class(),
    )

    assert report.summary.nonBreakingChanges == 1

    assert report.changes[0].ruleId == "NBC-12"
    assert report.analysis.hasBreaking is False


def test_structural_non_breaking_under_both_policies():

    old = spec()
    new = copy.deepcopy(old)

    new["paths"]["/health"] = {
        "get": {
            "responses": {
                "200": {"description": "OK"},
            },
        },
    }

    backward = analyze(
        old,
        new,
        BackwardCompatibilityStrategy(),
    )

    strict = analyze(
        old,
        new,
        StrictCompatibilityStrategy(),
    )

    assert backward.summary == strict.summary

    assert backward.summary.nonBreakingChanges == 1
    assert backward.summary.breakingChanges == 0

    assert backward.analysis.hasBreaking is False
    assert strict.analysis.hasBreaking is True


def test_breaking_path_removal():

    old = spec()
    new = copy.deepcopy(old)

    new["paths"] = {}

    report = analyze(old, new)

    assert report.summary.totalChanges == 1
    assert report.summary.breakingChanges == 1

    assert report.changes[0].ruleId == "BC-01"
    assert report.analysis.hasBreaking is True


def test_unknown_change_requires_review():

    old = spec()
    new = copy.deepcopy(old)

    new["x-custom"] = True

    report = analyze(old, new)

    assert report.summary.breakingChanges == 0
    assert report.summary.unknownChanges == 1

    assert report.analysis.hasBreaking is True
    assert report.analysis.status == "REQUIRES_REVIEW"


def test_invalid_candidate_version():

    old = spec()
    new = copy.deepcopy(old)

    arguments = analysis_args(old, new)

    arguments["candidate"] = artifact_identity(
        new,
        "3",
    )

    checker = CompatibilityChecker(
        BackwardCompatibilityStrategy()
    )

    with pytest.raises(CompatibilityAnalysisError):
        checker.analyze(**arguments)


@pytest.mark.parametrize("field", [
    "baseline",
    "candidate",
])

def test_artifact_hash_mismatch(field):

    old = spec()
    new = copy.deepcopy(old)

    arguments = analysis_args(old, new)

    arguments[field] = SpecificationIdentity(
        version="1" if field == "baseline" else "2",
        openApiHash="0x" + "ff" * 32,
    )

    checker = CompatibilityChecker(
        BackwardCompatibilityStrategy()
    )

    with pytest.raises(
        CompatibilityAnalysisError,
        match="hash mismatch",
    ):
        checker.analyze(**arguments)


@pytest.mark.parametrize("version", [
    "0",
    "01",
    "-1",
    1,
    str(2**256),
])

def test_invalid_policy_version(version):

    old = spec()
    new = copy.deepcopy(old)

    checker = CompatibilityChecker(
        BackwardCompatibilityStrategy()
    )

    with pytest.raises(CompatibilityAnalysisError):
        checker.analyze(
            **analysis_args(old, new, version)
        )


def test_comparator_error_propagates():

    old = spec()
    new = copy.deepcopy(old)

    comparator = Mock(spec=StructuralComparator)

    comparator.compare.side_effect = (
        StructuralComparisonError("Comparison failed")
    )

    checker = CompatibilityChecker(
        BackwardCompatibilityStrategy(),
        comparator=comparator,
    )

    with pytest.raises(StructuralComparisonError):
        checker.analyze(
            **analysis_args(old, new)
        )


def test_reference_error_propagates():

    old = spec()

    old["paths"]["/orders"]["get"]["parameters"] = [
        {"$ref": "#/missing"}
    ]

    new = copy.deepcopy(old)

    with pytest.raises(ReferenceResolutionError):
        analyze(old, new)


def test_catalog_error_prevents_strategy_execution(
    monkeypatch,
):

    old = spec()
    new = copy.deepcopy(old)

    strategy = BackwardCompatibilityStrategy()

    evaluation = Mock(
        wraps=strategy.evaluate,
    )

    monkeypatch.setattr(
        strategy,
        "evaluate",
        evaluation,
    )

    def failing_catalog(*args, **kwargs):
        raise RuntimeError("Catalog failed")

    monkeypatch.setattr(
        module,
        "evaluate_catalog",
        failing_catalog,
    )

    checker = CompatibilityChecker(strategy)

    with pytest.raises(
        RuntimeError,
        match="Catalog failed",
    ):
        checker.analyze(
            **analysis_args(old, new)
        )

    evaluation.assert_not_called()


def test_input_documents_not_mutated():

    old = spec()
    new = copy.deepcopy(old)

    new["info"]["version"] = "2"

    original = copy.deepcopy((old, new))

    analyze(old, new)

    assert (old, new) == original


def test_deterministic_report():

    old = spec()
    new = copy.deepcopy(old)

    new["info"]["version"] = "2"
    new["x-z"] = 1
    new["x-a"] = 2

    first = analyze(old, new)

    second = analyze(
        dict(reversed(list(old.items()))),
        dict(reversed(list(new.items()))),
    )

    assert canonicalize(
        first.model_dump(exclude_unset=True)
    ) == canonicalize(
        second.model_dump(exclude_unset=True)
    )


def test_policy_change_between_analyses():

    old = spec()
    new = copy.deepcopy(old)

    new["paths"]["/health"] = {
        "get": {
            "responses": {
                "200": {"description": "OK"},
            },
        },
    }

    first_policy = select_compatibility_policy(
        BACKWARD_STRATEGY_ID,
        1,
    )

    first_checker = CompatibilityChecker(
        first_policy.strategy
    )

    first = first_checker.analyze(
        **analysis_args(
            old,
            new,
            first_policy.policy_version,
        )
    )

    second_policy = select_compatibility_policy(
        STRICT_STRATEGY_ID,
        2,
    )

    second_checker = CompatibilityChecker(
        second_policy.strategy
    )

    second = second_checker.analyze(
        **analysis_args(
            old,
            new,
            second_policy.policy_version,
        )
    )

    assert first.summary == second.summary

    assert first.analysis.policyVersion == "1"
    assert second.analysis.policyVersion == "2"

    assert first.analysis.hasBreaking is False
    assert second.analysis.hasBreaking is True
