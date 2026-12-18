from contractchain_openapi import (
    canonicalize,
    sha256_digest,
    digest_to_hex,
)
from ...schemas.compatibility import (
    CompatibilityReport,
    ReportIdentity,
    SpecificationIdentity,
    UInt256String,
    MAX_UINT256,
)
from .comparator import StructuralComparator
from .rules.catalog import evaluate_catalog
from .strategies.base import CompatibilityStrategy


class CompatibilityAnalysisError(RuntimeError):
    """The compatibility analysis cannot produce a valid report."""


class CompatibilityChecker:

    def __init__(self, strategy: CompatibilityStrategy, *, comparator: StructuralComparator | None = None):

        if not isinstance(strategy, CompatibilityStrategy):
            raise TypeError(
                "Expected a CompatibilityStrategy implementation"
            )

        self._strategy = strategy

        self._comparator = (
            comparator
            if comparator is not None
            else StructuralComparator()
        )

    @property
    def strategy(self) -> CompatibilityStrategy:
        return self._strategy

    @staticmethod
    def _verify_artifact(document: dict, identity: SpecificationIdentity) -> None:

        actual_hash = digest_to_hex(
            sha256_digest(
                canonicalize(document)
            )
        )

        if actual_hash != identity.openApiHash:
            raise CompatibilityAnalysisError(
                "OpenAPI artifact hash mismatch"
            )

    def analyze(
        self,
        *,
        identity: ReportIdentity,
        baseline: SpecificationIdentity,
        candidate: SpecificationIdentity,
        baseline_document: dict,
        candidate_document: dict,
        policy_version: UInt256String,
    ) -> CompatibilityReport:

        if int(candidate.version) != int(baseline.version) + 1:
            raise CompatibilityAnalysisError(
                "Candidate version must follow baseline version"
            )

        if (
            type(policy_version) is not str
            or not policy_version.isascii()
            or not policy_version.isdecimal()
            or len(policy_version) > 78
            or policy_version.startswith("0")
            or not 1 <= int(policy_version) <= MAX_UINT256
        ):
            raise CompatibilityAnalysisError(
                "Invalid policy version"
            )

        self._verify_artifact(
            baseline_document,
            baseline,
        )

        self._verify_artifact(
            candidate_document,
            candidate,
        )

        comparison = self._comparator.compare(
            baseline_document,
            candidate_document,
        )

        changes = evaluate_catalog(
            comparison,
            baseline=baseline_document,
            candidate=candidate_document,
        )

        report = self._strategy.evaluate(
            identity=identity,
            baseline=baseline,
            candidate=candidate,
            policy_version=policy_version,
            changes=changes,
        )

        if (
            report.identity != identity
            or report.baseline != baseline
            or report.candidate != candidate
            or report.analysis.strategy != self._strategy.name
            or report.analysis.policyVersion != policy_version
        ):
            raise CompatibilityAnalysisError(
                "Strategy returned an inconsistent report"
            )

        return report
