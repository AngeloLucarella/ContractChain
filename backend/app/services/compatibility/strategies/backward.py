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


class BackwardCompatibilityStrategy(CompatibilityStrategy):

    @property
    def name(self) -> StrategyName:
        return "BackwardCompatibilityStrategy"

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

            requires_review = change.classification in {
                "BREAKING",
                "UNKNOWN",
            }

            evaluated.append(
                CompatibilityChange(
                    **change.model_dump(
                        mode="python",
                        exclude_unset=True,
                    ),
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
