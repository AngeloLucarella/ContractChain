from collections.abc import Sequence
from dataclasses import dataclass, field
from contractchain_openapi import (
    canonicalize,
    sha256_digest,
    digest_to_hex,
)
from ...schemas.compatibility import (
    AnalysisResult,
    CompatibilityChange,
    CompatibilityReport,
    ReportIdentity,
    ReportSummary,
    SpecificationIdentity,
    StrategyName,
    UInt256String,
)


class ReportGenerationError(RuntimeError):
    """The report cannot be finalized consistently."""


@dataclass(frozen=True, slots=True)
class ReportArtifact:
    canonical_bytes: bytes

    report_hash: bytes = field(init=False)

    def __post_init__(self):
        if type(self.canonical_bytes) is not bytes:
            raise TypeError("Report artifact must contain bytes")

        object.__setattr__(
            self,
            "report_hash",
            sha256_digest(self.canonical_bytes),
        )

    @property
    def report_hash_hex(self) -> str:
        return digest_to_hex(self.report_hash)

    @property
    def size_bytes(self) -> int:
        return len(self.canonical_bytes)


def _change_data(change: CompatibilityChange) -> dict:

    return change.model_dump(
        mode="python",
        exclude_unset=True,
    )


def _ordered_changes(changes: Sequence[CompatibilityChange]) -> list[CompatibilityChange]:

    entries = []
    seen = set()

    for change in changes:

        data = _change_data(change)
        encoded = canonicalize(data)

        if encoded in seen:
            raise ReportGenerationError(
                "Duplicate compatibility evidence"
            )

        seen.add(encoded)

        entries.append((
            change.location,
            change.ruleId,
            encoded,
            CompatibilityChange.model_validate(data),
        ))

    entries.sort(
        key=lambda item: (
            item[0],
            item[1],
            item[2],
        )
    )

    return [
        item[3]
        for item in entries
    ]


def _validate_policy_decisions(strategy: StrategyName, changes: Sequence[CompatibilityChange]) -> None:

    for change in changes:

        if strategy == "BackwardCompatibilityStrategy":

            expected = change.classification in {
                "BREAKING",
                "UNKNOWN",
            }

        elif strategy == "StrictCompatibilityStrategy":

            expected = (
                change.classification in {
                    "BREAKING",
                    "UNKNOWN",
                }
                or (
                    change.classification == "NON_BREAKING"
                    and change.ruleId not in {
                        "NBC-11",
                        "NBC-12",
                    }
                )
            )

        else:
            raise ReportGenerationError(
                "Unsupported strategy"
            )

        if change.requiresReview != expected:

            raise ReportGenerationError(
                f"Inconsistent policy decision for "
                f"{change.ruleId} at {change.location}"
            )


def build_report(
    *,
    identity: ReportIdentity,
    baseline: SpecificationIdentity,
    candidate: SpecificationIdentity,
    strategy: StrategyName,
    policy_version: UInt256String,
    changes: Sequence[CompatibilityChange],
) -> CompatibilityReport:

    ordered = _ordered_changes(changes)

    _validate_policy_decisions(
        strategy,
        ordered,
    )

    counters = {
        "BREAKING": 0,
        "NON_BREAKING": 0,
        "UNKNOWN": 0,
    }

    for change in ordered:
        counters[change.classification] += 1

    has_breaking = any(
        change.requiresReview
        for change in ordered
    )

    return CompatibilityReport(
        identity=identity,
        baseline=baseline,
        candidate=candidate,
        analysis=AnalysisResult(
            strategy=strategy,
            policyVersion=policy_version,
            status=(
                "REQUIRES_REVIEW"
                if has_breaking
                else "COMPATIBLE"
            ),
            hasBreaking=has_breaking,
        ),
        summary=ReportSummary(
            totalChanges=len(ordered),
            breakingChanges=counters["BREAKING"],
            nonBreakingChanges=counters["NON_BREAKING"],
            unknownChanges=counters["UNKNOWN"],
        ),
        changes=ordered,
    )


def serialize_report(
    report: CompatibilityReport,
) -> ReportArtifact:

    if not isinstance(report, CompatibilityReport):
        raise TypeError("Expected CompatibilityReport")

    validated = CompatibilityReport.model_validate(
        report.model_dump(
            mode="python",
            exclude_unset=True,
        )
    )

    _validate_policy_decisions(
        validated.analysis.strategy,
        validated.changes,
    )

    ordered = _ordered_changes(
        validated.changes
    )

    data = validated.model_dump(
        mode="python",
        exclude_unset=True,
    )

    data["changes"] = [
        _change_data(change)
        for change in ordered
    ]

    return ReportArtifact(
        canonical_bytes=canonicalize(data)
    )
