import pytest
from pydantic import ValidationError
from backend.app.schemas.compatibility import (
    AnalysisResult,
    CompatibilityChange,
    CompatibilityReport,
    ReportIdentity,
    ReportSummary,
    SpecificationIdentity,
    TechnicalChange,
)
from backend.app.services.compatibility.strategies.base import (
    CompatibilityStrategy,
)


def test_abstract_strategy_cannot_be_instantiated():
    with pytest.raises(TypeError):
        CompatibilityStrategy()


def test_incomplete_strategy_cannot_be_instantiated():

    class IncompleteStrategy(CompatibilityStrategy):

        @property
        def name(self):
            return "BackwardCompatibilityStrategy"

    with pytest.raises(TypeError):
        IncompleteStrategy()


def evidence_data():
    return {
        "ruleId": "BC-05",
        "type": "modified",
        "classification": "BREAKING",
        "location": "/paths/~1orders/get/parameters/0/required",
        "description": "Parameter became required.",
        "previousValue": False,
        "newValue": True,
    }


def test_technical_evidence_has_no_policy_decision():
    evidence = TechnicalChange(**evidence_data())

    assert "requiresReview" not in evidence.model_dump()


def test_technical_evidence_rejects_policy_field():
    with pytest.raises(ValidationError):
        TechnicalChange(
            **evidence_data(),
            requiresReview=True,
        )


def test_final_change_preserves_evidence():
    evidence = TechnicalChange(**evidence_data())

    original = evidence.model_dump(exclude_unset=True)

    result = CompatibilityChange(
        **original,
        requiresReview=True,
    )

    assert result.model_dump(exclude_unset=True) == {
        **original,
        "requiresReview": True,
    }

    assert evidence.model_dump(exclude_unset=True) == original


def test_breaking_change_still_requires_review():
    with pytest.raises(ValidationError):
        CompatibilityChange(
            **evidence_data(),
            requiresReview=False,
        )


def test_strategy_contract():

    class StubStrategy(CompatibilityStrategy):

        @property
        def name(self):
            return "BackwardCompatibilityStrategy"

        def evaluate(
            self,
            *,
            identity,
            baseline,
            candidate,
            policy_version,
            changes,
        ):
            assert not changes

            return CompatibilityReport(
                identity=identity,
                baseline=baseline,
                candidate=candidate,
                analysis=AnalysisResult(
                    strategy=self.name,
                    policyVersion=policy_version,
                    status="COMPATIBLE",
                    hasBreaking=False,
                ),
                summary=ReportSummary(
                    totalChanges=0,
                    breakingChanges=0,
                    nonBreakingChanges=0,
                    unknownChanges=0,
                ),
                changes=[],
            )

    strategy = StubStrategy()

    result = strategy.evaluate(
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
            openApiHash="0x" + "11" * 32,
        ),
        policy_version="1",
        changes=(),
    )

    assert isinstance(result, CompatibilityReport)
    assert result.analysis.strategy == strategy.name
    assert result.analysis.policyVersion == "1"
    assert result.analysis.hasBreaking is False
