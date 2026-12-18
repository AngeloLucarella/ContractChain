from collections.abc import Sequence
from ....schemas.compatibility import (
    CompatibilityChange,
    CompatibilityReport,
    ReportIdentity,
    SpecificationIdentity,
    StrategyName,
    TechnicalChange,
    UInt256String,
)
from ..report import build_report
from .base import CompatibilityStrategy


class StrictCompatibilityStrategy(CompatibilityStrategy):

    METADATA_RULES = frozenset({
        "NBC-11",
        "NBC-12",
    })

    @property
    def name(self) -> StrategyName:
        return "StrictCompatibilityStrategy"

    def evaluate(
        self,
        *,
        identity: ReportIdentity,
        baseline: SpecificationIdentity,
        candidate: SpecificationIdentity,
        policy_version: UInt256String,
        changes: Sequence[TechnicalChange],
    ) -> CompatibilityReport:

        evaluated: list[CompatibilityChange] = []

        for change in changes:

            data = change.model_dump(
                mode="python",
                exclude_unset=True,
            )

            structural_non_breaking = (
                change.classification == "NON_BREAKING"
                and change.ruleId not in self.METADATA_RULES
            )

            requires_review = (
                change.classification in {
                    "BREAKING",
                    "UNKNOWN",
                }
                or structural_non_breaking
            )

            if structural_non_breaking:

                data["description"] = (
                    change.description.rstrip()
                    + " La politica Strict richiede revisione "
                    "per le modifiche strutturali."
                )

            evaluated.append(
                CompatibilityChange(
                    **data,
                    requiresReview=requires_review,
                )
            )

        return build_report(
            identity=identity,
            baseline=baseline,
            candidate=candidate,
            strategy=self.name,
            policy_version=policy_version,
            changes=evaluated,
        )
