import re
from typing import Annotated, Literal, Self
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    field_validator,
    model_validator,
)
from contractchain_openapi import CanonicalizationError, canonicalize


MAX_UINT256 = 2**256 - 1


def _positive_uint256(value: str) -> str:
    if len(value) > 78 or not re.fullmatch(r"[1-9][0-9]*", value):
        raise ValueError("Expected a canonical positive uint256 string")

    if int(value) > MAX_UINT256:
        raise ValueError("uint256 overflow")

    return value


def _bytes32_hex(value: str) -> str:
    if not re.fullmatch(r"0x[0-9a-f]{64}", value):
        raise ValueError("Expected lowercase 0x-prefixed bytes32")

    return value


UInt256String = Annotated[str, AfterValidator(_positive_uint256)]
Bytes32Hex = Annotated[str, AfterValidator(_bytes32_hex)]
NonNegativeInt = Annotated[int, Field(ge=0)]

Classification = Literal["BREAKING", "NON_BREAKING", "UNKNOWN"]

ChangeType = Literal["added", "removed", "modified"]

AnalysisStatus = Literal["COMPATIBLE", "REQUIRES_REVIEW"]

StrategyName = Literal[
    "BackwardCompatibilityStrategy",
    "StrictCompatibilityStrategy",
]

HttpMethod = Literal[
    "GET", "PUT", "POST", "DELETE",
    "OPTIONS", "HEAD", "PATCH", "TRACE",
]


class ReportModel(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
    )


class ReportIdentity(ReportModel):
    reportVersion: Literal["1"]
    apiId: Bytes32Hex


class SpecificationIdentity(ReportModel):
    version: UInt256String
    openApiHash: Bytes32Hex


class AnalysisResult(ReportModel):
    strategy: StrategyName
    policyVersion: UInt256String
    status: AnalysisStatus
    hasBreaking: bool

    @model_validator(mode="after")
    def check_status(self) -> Self:
        expected = (
            "REQUIRES_REVIEW"
            if self.hasBreaking
            else "COMPATIBLE"
        )

        if self.status != expected:
            raise ValueError("status and hasBreaking are inconsistent")

        return self


class ReportSummary(ReportModel):
    totalChanges: NonNegativeInt
    breakingChanges: NonNegativeInt
    nonBreakingChanges: NonNegativeInt
    unknownChanges: NonNegativeInt

    @model_validator(mode="after")
    def check_total(self) -> Self:
        if self.totalChanges != (
            self.breakingChanges
            + self.nonBreakingChanges
            + self.unknownChanges
        ):
            raise ValueError("Inconsistent summary totals")

        return self


class TechnicalChange(ReportModel):
    ruleId: str
    type: ChangeType
    classification: Classification
    location: str
    description: Annotated[str, Field(min_length=1)]

    path: str | None = None
    method: HttpMethod | None = None
    previousValue: JsonValue = None
    newValue: JsonValue = None

    @field_validator("location")
    @classmethod
    def check_pointer(cls, value: str) -> str:
        if not re.fullmatch(r"(?:/(?:[^~/]|~[01])*)*", value):
            raise ValueError("Invalid JSON Pointer")

        return value

    @field_validator("previousValue", "newValue", mode="before")
    @classmethod
    def check_json_value(cls, value):
        try:
            canonicalize({"value": value})
        except CanonicalizationError as exc:
            raise ValueError("Expected a supported JSON value") from exc

        return value

    @model_validator(mode="after")
    def check_classification(self) -> Self:
        patterns = {
            "BREAKING": r"BC-(?:0[1-9]|1[0-9]|20)",
            "NON_BREAKING": r"NBC-(?:0[1-9]|1[0-2])",
            "UNKNOWN": r"UNKNOWN",
        }

        if not re.fullmatch(
            patterns[self.classification],
            self.ruleId,
        ):
            raise ValueError("ruleId does not match classification")

        return self


class CompatibilityChange(TechnicalChange):
    requiresReview: bool

    @model_validator(mode="after")
    def check_required_review(self) -> Self:
        if self.classification != "NON_BREAKING" and not self.requiresReview:
            raise ValueError("BREAKING and UNKNOWN changes require review")

        return self


class CompatibilityReport(ReportModel):
    identity: ReportIdentity
    baseline: SpecificationIdentity
    candidate: SpecificationIdentity
    analysis: AnalysisResult
    summary: ReportSummary
    changes: list[CompatibilityChange]

    @model_validator(mode="after")
    def check_consistency(self) -> Self:
        if int(self.candidate.version) != int(self.baseline.version) + 1:
            raise ValueError("Candidate version must follow baseline version")

        counts = {
            "BREAKING": 0,
            "NON_BREAKING": 0,
            "UNKNOWN": 0,
        }

        for change in self.changes:
            counts[change.classification] += 1

        expected = (
            len(self.changes),
            counts["BREAKING"],
            counts["NON_BREAKING"],
            counts["UNKNOWN"],
        )

        actual = (
            self.summary.totalChanges,
            self.summary.breakingChanges,
            self.summary.nonBreakingChanges,
            self.summary.unknownChanges,
        )

        if actual != expected:
            raise ValueError("Summary does not match changes")

        if self.analysis.hasBreaking != any(
            c.requiresReview for c in self.changes
        ):
            raise ValueError("hasBreaking does not match changes")

        if self.analysis.strategy == "BackwardCompatibilityStrategy" and any(
            c.classification == "NON_BREAKING" and c.requiresReview
            for c in self.changes
        ):
            raise ValueError("Backward cannot require review for NON_BREAKING")

        return self
