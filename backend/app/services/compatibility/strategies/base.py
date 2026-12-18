from abc import ABC, abstractmethod
from collections.abc import Sequence
from ....schemas.compatibility import (
    CompatibilityReport,
    ReportIdentity,
    SpecificationIdentity,
    StrategyName,
    TechnicalChange,
    UInt256String,
)


class CompatibilityStrategy(ABC):

    @property
    @abstractmethod
    def name(self) -> StrategyName:
        """Return the canonical strategy name."""
        raise NotImplementedError

    @abstractmethod
    def evaluate(
        self,
        *,
        identity: ReportIdentity,
        baseline: SpecificationIdentity,
        candidate: SpecificationIdentity,
        policy_version: UInt256String,
        changes: Sequence[TechnicalChange],
    ) -> CompatibilityReport:
       
        raise NotImplementedError