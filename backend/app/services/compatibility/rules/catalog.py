from contractchain_openapi import canonicalize
from ....schemas.compatibility import TechnicalChange
from ..comparator import ComparisonResult
from .operations import evaluate_operation_rules
from .parameters import evaluate_parameter_rules
from .request_body import evaluate_request_body_rules
from .response import evaluate_response_rules
from .metadata import evaluate_metadata_rules
from .residual import evaluate_residual_rules


def evaluate_catalog(result: ComparisonResult, *, baseline: dict, candidate: dict) -> tuple[TechnicalChange, ...]:

    operation_rules = evaluate_operation_rules(result)

    parameter_rules = evaluate_parameter_rules(
        result,
        baseline=baseline,
        candidate=candidate,
    )

    request_rules = evaluate_request_body_rules(
        result,
        baseline=baseline,
        candidate=candidate,
    )

    response_rules = evaluate_response_rules(
        result,
        baseline=baseline,
        candidate=candidate,
    )

    changes = []
    covered = set()

    for rules in (
        operation_rules,
        parameter_rules,
        request_rules,
        response_rules,
    ):

        changes.extend(rules.changes)
        covered.update(rules.covered_locations)

    metadata_rules = evaluate_metadata_rules(
        result,
        covered_locations=frozenset(covered),
    )

    changes.extend(metadata_rules.changes)
    covered.update(metadata_rules.covered_locations)

    changes.extend(evaluate_residual_rules(
        result,
        baseline=baseline,
        candidate=candidate,
        covered_locations=frozenset(covered),
        metadata_locations=metadata_rules.covered_locations,
    ))

    unique = {}

    for change in changes:

        key = canonicalize(
            change.model_dump(
                mode="python",
                exclude_unset=True,
            )
        )

        unique[key] = change

    return tuple(
        unique[key]
        for key in sorted(unique)
    )
