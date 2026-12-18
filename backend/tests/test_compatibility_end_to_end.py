import copy
import hashlib
import json
import pytest
from contractchain_openapi import (
    parse_openapi,
    validate_openapi,
    canonicalize,
    sha256_digest,
    digest_to_hex,
    ValidationError,
)
from backend.app.schemas.compatibility import (
    ReportIdentity,
    SpecificationIdentity,
)
from backend.app.services.compatibility import (
    CompatibilityChecker,
    serialize_report,
)
from backend.app.services.compatibility.policy import (
    BACKWARD_STRATEGY_ID,
    STRICT_STRATEGY_ID,
    UnsupportedCompatibilityPolicyError,
    select_compatibility_policy,
)


STRING = {"type": "string"}
INTEGER = {"type": "integer"}
NUMBER = {"type": "number"}

BASE_PATH = "/paths/~1orders/post"

REQUEST_SCHEMA = (
    BASE_PATH
    + "/requestBody/content/application~1json/schema"
)

RESPONSE_SCHEMA = (
    BASE_PATH
    + "/responses/200/content/application~1json/schema"
)


def obj(
    properties=None,
    required=(),
    additional=False,
):
    return {
        "type": "object",
        "properties": copy.deepcopy(properties or {}),
        "required": list(required),
        "additionalProperties": additional,
    }


def parameter(
    name="q",
    required=False,
    kind="string",
):
    return {
        "name": name,
        "in": "query",
        "required": required,
        "schema": {"type": kind},
    }


def body(schema, required=False):

    return {
        "required": required,
        "content": {
            "application/json": {
                "schema": copy.deepcopy(schema),
            },
        },
    }


def response(schema):

    return {
        "description": "OK",
        "content": {
            "application/json": {
                "schema": copy.deepcopy(schema),
            },
        },
    }


def operation(**fields):

    return {
        "responses": {
            "200": {"description": "OK"},
        },
        **copy.deepcopy(fields),
    }


def spec(
    parameters=None,
    request=None,
    response_schema=None,
):

    op = operation()

    if parameters is not None:
        op["parameters"] = copy.deepcopy(parameters)

    if request is not None:
        op["requestBody"] = copy.deepcopy(request)

    if response_schema is not None:
        op["responses"]["200"] = response(
            response_schema
        )

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Orders API",
            "version": "1",
        },
        "paths": {
            "/orders": {"post": op},
        },
    }


def get_operation(document):

    return document["paths"]["/orders"]["post"]


def changed(document, mutation):

    candidate = copy.deepcopy(document)
    mutation(candidate)

    return candidate


def validated(document):

    parsed = parse_openapi(
        json.dumps(
            document,
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8"),
        "api.json",
    )

    validate_openapi(parsed)

    return parsed


def identity(document, version):

    return SpecificationIdentity(
        version=version,
        openApiHash=digest_to_hex(
            sha256_digest(
                canonicalize(document)
            )
        ),
    )


def analyze(old, new, strict=False):

    baseline = validated(old)
    candidate = validated(new)

    selected = select_compatibility_policy(
        STRICT_STRATEGY_ID if strict else BACKWARD_STRATEGY_ID,
        2 if strict else 1,
    )

    checker = CompatibilityChecker(
        selected.strategy
    )

    report = checker.analyze(
        identity=ReportIdentity(
            reportVersion="1",
            apiId="0x" + "ab" * 32,
        ),
        baseline=identity(baseline, "1"),
        candidate=identity(candidate, "2"),
        baseline_document=baseline,
        candidate_document=candidate,
        policy_version=selected.policy_version,
    )

    return report, serialize_report(report)


def catalog_cases():

    old = spec()

    yield (
        "BC-01",
        old,
        {**old, "paths": {}},
        "/paths/~1orders",
    )

    yield (
        "BC-02",
        changed(
            old,
            lambda d: d["paths"]["/orders"].update(
                get=operation()
            ),
        ),
        old,
        "/paths/~1orders/get",
    )

    yield (
        "BC-03",
        spec(parameters=[parameter()]),
        spec(parameters=[]),
        BASE_PATH + "/parameters/0",
    )

    yield (
        "BC-04",
        spec(parameters=[]),
        spec(parameters=[
            parameter(required=True),
        ]),
        BASE_PATH + "/parameters/0",
    )

    yield (
        "BC-05",
        spec(parameters=[parameter()]),
        spec(parameters=[
            parameter(required=True),
        ]),
        BASE_PATH + "/parameters/0/required",
    )

    yield (
        "BC-06",
        spec(parameters=[
            parameter(kind="number"),
        ]),
        spec(parameters=[
            parameter(kind="integer"),
        ]),
        BASE_PATH + "/parameters/0/schema/type",
    )

    yield (
        "BC-07",
        spec(),
        spec(request=body(STRING, True)),
        BASE_PATH + "/requestBody",
    )

    yield (
        "BC-08",
        spec(request=body(STRING)),
        spec(),
        BASE_PATH + "/requestBody",
    )

    yield (
        "BC-09",
        spec(request=body(obj())),
        spec(request=body(obj(
            {"id": STRING},
            ["id"],
        ))),
        REQUEST_SCHEMA + "/properties/id",
    )

    yield (
        "BC-10",
        spec(request=body(obj({"id": STRING}))),
        spec(request=body(obj(
            {"id": STRING},
            ["id"],
        ))),
        REQUEST_SCHEMA + "/required/0",
    )

    yield (
        "BC-11",
        spec(request=body(obj({"id": STRING}))),
        spec(request=body(obj())),
        REQUEST_SCHEMA + "/properties/id",
    )

    yield (
        "BC-12",
        spec(request=body(obj({"qty": NUMBER}))),
        spec(request=body(obj({"qty": INTEGER}))),
        REQUEST_SCHEMA + "/properties/qty/type",
    )

    yield (
        "BC-13",
        spec(request=body({"enum": ["A", "B"]})),
        spec(request=body({"enum": ["A"]})),
        REQUEST_SCHEMA + "/enum",
    )

    request = body(STRING)

    request["content"]["application/xml"] = {
        "schema": STRING,
    }

    yield (
        "BC-14",
        spec(request=request),
        spec(request=body(STRING)),
        BASE_PATH + "/requestBody/content/application~1xml",
    )

    yield (
        "BC-15",
        changed(
            old,
            lambda d: get_operation(d)["responses"].update(
                {"202": {"description": "Accepted"}}
            ),
        ),
        old,
        BASE_PATH + "/responses/202",
    )

    yield (
        "BC-16",
        spec(response_schema=obj({"id": STRING})),
        spec(response_schema=obj()),
        RESPONSE_SCHEMA + "/properties/id",
    )

    yield (
        "BC-17",
        spec(response_schema=obj({"qty": INTEGER})),
        spec(response_schema=obj({"qty": NUMBER})),
        RESPONSE_SCHEMA + "/properties/qty/type",
    )

    yield (
        "BC-18",
        spec(response_schema=obj(
            {"id": STRING},
            ["id"],
        )),
        spec(response_schema=obj({"id": STRING})),
        RESPONSE_SCHEMA + "/required/0",
    )

    yield (
        "BC-19",
        spec(response_schema={"enum": ["A"]}),
        spec(response_schema={"enum": ["A", "B"]}),
        RESPONSE_SCHEMA + "/enum",
    )

    before = spec(response_schema=STRING)

    get_operation(before)["responses"]["200"][
        "content"
    ]["application/xml"] = {
        "schema": STRING,
    }

    yield (
        "BC-20",
        before,
        spec(response_schema=STRING),
        BASE_PATH + "/responses/200/content/application~1xml",
    )

    yield (
        "NBC-01",
        old,
        changed(
            old,
            lambda d: d["paths"].update({
                "/health": {"get": operation()},
            }),
        ),
        "/paths/~1health",
    )

    yield (
        "NBC-02",
        old,
        changed(
            old,
            lambda d: d["paths"]["/orders"].update(
                get=operation()
            ),
        ),
        "/paths/~1orders/get",
    )

    yield (
        "NBC-03",
        spec(parameters=[]),
        spec(parameters=[parameter()]),
        BASE_PATH + "/parameters/0",
    )

    yield (
        "NBC-04",
        spec(parameters=[
            parameter(required=True),
        ]),
        spec(parameters=[parameter()]),
        BASE_PATH + "/parameters/0/required",
    )

    yield (
        "NBC-05",
        spec(request=body(obj())),
        spec(request=body(obj({"note": STRING}))),
        REQUEST_SCHEMA + "/properties/note",
    )

    yield (
        "NBC-06",
        spec(request=body(obj(
            {"id": STRING},
            ["id"],
        ))),
        spec(request=body(obj({"id": STRING}))),
        REQUEST_SCHEMA + "/required/0",
    )

    yield (
        "NBC-07",
        spec(request=body({"enum": ["A"]})),
        spec(request=body({"enum": ["A", "B"]})),
        REQUEST_SCHEMA + "/enum",
    )

    yield (
        "NBC-08",
        spec(response_schema=obj(additional=True)),
        spec(response_schema=obj(
            {"note": STRING},
            additional=True,
        )),
        RESPONSE_SCHEMA + "/properties/note",
    )

    yield (
        "NBC-09",
        spec(response_schema=obj({"id": STRING})),
        spec(response_schema=obj(
            {"id": STRING},
            ["id"],
        )),
        RESPONSE_SCHEMA + "/required/0",
    )

    yield (
        "NBC-10",
        spec(response_schema={"enum": ["A", "B"]}),
        spec(response_schema={"enum": ["A"]}),
        RESPONSE_SCHEMA + "/enum",
    )

    yield (
        "NBC-11",
        old,
        changed(
            old,
            lambda d: d["info"].update(
                description="New description"
            ),
        ),
        "/info/description",
    )

    yield (
        "NBC-12",
        old,
        changed(
            old,
            lambda d: d["info"].update(version="2"),
        ),
        "/info/version",
    )


CATALOG_CASES = [
    pytest.param(
        rule,
        baseline,
        candidate,
        location,
        id=rule,
    )
    for rule, baseline, candidate, location
    in catalog_cases()
]


@pytest.mark.parametrize(
    "strict",
    [False, True],
    ids=["Backward", "Strict"],
)
@pytest.mark.parametrize(
    "rule,baseline,candidate,location",
    CATALOG_CASES,
)
def test_complete_catalog(
    rule,
    baseline,
    candidate,
    location,
    strict,
):

    report, artifact = analyze(
        baseline,
        candidate,
        strict,
    )

    breaking = rule.startswith("BC-")

    requires_review = (
        breaking
        or (
            strict
            and rule not in {"NBC-11", "NBC-12"}
        )
    )

    assert report.summary.totalChanges == 1
    assert report.summary.unknownChanges == 0

    assert report.summary.breakingChanges == int(
        breaking
    )

    assert report.summary.nonBreakingChanges == int(
        not breaking
    )

    change = report.changes[0]

    assert change.ruleId == rule
    assert change.location == location

    assert change.classification == (
        "BREAKING" if breaking else "NON_BREAKING"
    )

    assert change.requiresReview is requires_review
    assert report.analysis.hasBreaking is requires_review

    assert report.analysis.status == (
        "REQUIRES_REVIEW"
        if requires_review
        else "COMPATIBLE"
    )

    assert artifact.report_hash == hashlib.sha256(
        artifact.canonical_bytes
    ).digest()


def boundary_cases():

    old = spec()

    yield (
        "BC-01",
        {**old, "paths": {"/empty": {}}},
        {**old, "paths": {}},
    )

    yield (
        "BC-02",
        old,
        {**old, "paths": {}},
    )

    a = parameter("a")
    b = parameter("b")

    yield (
        "BC-03",
        spec(parameters=[a, b]),
        spec(parameters=[b, a]),
    )

    yield (
        "BC-04",
        spec(parameters=[]),
        spec(parameters=[parameter()]),
    )

    yield (
        "BC-05",
        spec(parameters=[parameter(required=True)]),
        spec(parameters=[parameter()]),
    )

    yield (
        "BC-06",
        spec(parameters=[parameter(kind="integer")]),
        spec(parameters=[parameter(kind="number")]),
    )

    yield (
        "BC-07",
        spec(),
        spec(request=body(STRING)),
    )

    yield (
        "BC-08",
        spec(request=body(STRING)),
        spec(request=body(INTEGER)),
    )

    yield (
        "BC-09",
        spec(request=body(obj())),
        spec(request=body(obj({"note": STRING}))),
    )

    yield (
        "BC-10",
        spec(request=body(obj())),
        spec(request=body(obj(
            {"id": STRING},
            ["id"],
        ))),
    )

    yield (
        "BC-11",
        spec(request=body(obj({"id": STRING}))),
        spec(request=body(obj({"id": INTEGER}))),
    )

    yield (
        "BC-12",
        spec(request=body(obj({"qty": INTEGER}))),
        spec(request=body(obj({"qty": NUMBER}))),
    )

    yield (
        "BC-13",
        spec(request=body({"enum": ["A"]})),
        spec(request=body({"enum": ["A", "B"]})),
    )

    yield (
        "BC-14",
        spec(request=body(STRING)),
        spec(),
    )

    yield (
        "BC-15",
        changed(
            old,
            lambda d: get_operation(d)["responses"].update(
                {"400": {"description": "Bad request"}}
            ),
        ),
        old,
    )

    yield (
        "BC-16",
        spec(response_schema=obj({"id": STRING})),
        spec(response_schema=obj({"id": INTEGER})),
    )

    yield (
        "BC-17",
        spec(response_schema=obj({"qty": NUMBER})),
        spec(response_schema=obj({"qty": INTEGER})),
    )

    yield (
        "BC-18",
        spec(response_schema=obj({"id": STRING})),
        spec(response_schema=obj(
            {"id": STRING}, ["id"]
        )),
    )

    yield (
        "BC-19",
        spec(response_schema={"enum": ["A", "B"]}),
        spec(response_schema={"enum": ["A"]}),
    )

    after = spec(response_schema=STRING)

    get_operation(after)["responses"]["200"][
        "content"
    ]["application/xml"] = {
        "schema": STRING,
    }

    yield (
        "BC-20",
        spec(response_schema=STRING),
        after,
    )

    templated = spec()

    templated["paths"] = {
        "/orders/{id}": {
            "get": operation(parameters=[{
                "name": "id",
                "in": "path",
                "required": True,
                "schema": STRING,
            }]),
        },
    }

    yield (
        "NBC-01",
        templated,
        changed(
            templated,
            lambda d: d["paths"].update({
                "/orders/search": {
                    "get": operation(),
                },
            }),
        ),
    )

    yield (
        "NBC-02",
        old,
        changed(
            old,
            lambda d: d["paths"]["/orders"].update({
                "get": operation(),
                "post": operation(
                    requestBody=body(STRING, True)
                ),
            }),
        ),
    )

    yield (
        "NBC-03",
        spec(parameters=[]),
        spec(parameters=[parameter(required=True)]),
    )

    yield (
        "NBC-04",
        spec(parameters=[
            parameter(required=True, kind="number"),
        ]),
        spec(parameters=[
            parameter(kind="integer"),
        ]),
    )

    yield (
        "NBC-05",
        spec(request=body(obj(additional=True))),
        spec(request=body(obj(
            {"note": STRING},
            additional=True,
        ))),
    )

    yield (
        "NBC-06",
        spec(request=body(obj(
            {"qty": NUMBER},
            ["qty"],
        ))),
        spec(request=body(obj({"qty": INTEGER}))),
    )

    yield (
        "NBC-07",
        spec(request=body({"enum": ["A", 1]})),
        spec(request=body({
            "type": "string",
            "enum": ["A", "B", 1],
        })),
    )

    yield (
        "NBC-08",
        spec(response_schema=obj()),
        spec(response_schema=obj({"note": STRING})),
    )

    yield (
        "NBC-09",
        spec(response_schema=obj({"qty": INTEGER})),
        spec(response_schema=obj(
            {"qty": NUMBER},
            ["qty"],
        )),
    )

    yield (
        "NBC-10",
        spec(response_schema={"enum": ["A", "B"]}),
        spec(response_schema={"enum": ["C"]}),
    )

    yield (
        "NBC-11",
        spec(request=body(obj({
            "description": STRING,
        }))),
        spec(request=body(obj({
            "description": INTEGER,
        }))),
    )

    yield (
        "NBC-12",
        spec(request=body(obj({
            "version": STRING,
        }))),
        spec(request=body(obj({
            "version": INTEGER,
        }))),
    )


BOUNDARY_CASES = [
    pytest.param(
        rule,
        baseline,
        candidate,
        id=rule,
    )
    for rule, baseline, candidate
    in boundary_cases()
]


@pytest.mark.parametrize(
    "rule,baseline,candidate",
    BOUNDARY_CASES,
)
def test_rule_applicability_limit(
    rule,
    baseline,
    candidate,
):

    report, _ = analyze(
        baseline,
        candidate,
    )

    assert rule not in {
        change.ruleId
        for change in report.changes
    }

    assert report.summary.totalChanges > 0


@pytest.mark.parametrize("strict", [False, True])

def test_identical_specifications(strict):

    document = spec()

    report, artifact = analyze(
        document,
        copy.deepcopy(document),
        strict,
    )

    assert report.summary.totalChanges == 0
    assert report.analysis.hasBreaking is False
    assert len(artifact.report_hash) == 32


@pytest.mark.parametrize("strict", [False, True])

def test_unknown_with_non_breaking(strict):

    old = spec()
    new = copy.deepcopy(old)

    new["info"]["version"] = "2"
    new["x-custom"] = {"enabled": True}

    report, _ = analyze(old, new, strict)

    assert report.summary.nonBreakingChanges == 1
    assert report.summary.unknownChanges == 1
    assert report.summary.breakingChanges == 0
    assert report.analysis.hasBreaking is True


def test_breaking_with_independent_unknown():

    old = spec()
    new = copy.deepcopy(old)

    new["paths"] = {}
    new["x-custom"] = True

    report, _ = analyze(old, new)

    assert report.summary.breakingChanges == 1
    assert report.summary.unknownChanges == 1
    assert report.summary.totalChanges == 2


def test_multiple_request_changes():

    old = spec(request=body(obj({
        "qty": NUMBER,
        "id": STRING,
    })))

    new = spec(request=body(obj(
        {
            "qty": INTEGER,
            "id": STRING,
        },
        ["id"],
    )))

    report, _ = analyze(old, new)

    assert {
        c.ruleId for c in report.changes
    } == {
        "BC-10",
        "BC-12",
    }


def test_metadata_in_parameter_array():

    old = spec(parameters=[{
        **parameter(),
        "description": "Old description",
    }])

    new = copy.deepcopy(old)

    get_operation(new)["parameters"][0][
        "description"
    ] = "New description"

    report, _ = analyze(old, new)

    assert report.summary.totalChanges == 1
    assert report.changes[0].ruleId == "NBC-11"
    assert report.analysis.hasBreaking is False


def test_parameter_override():

    old = spec(parameters=[
        parameter(required=False),
    ])

    old["paths"]["/orders"]["parameters"] = [
        parameter(required=True),
    ]

    new = copy.deepcopy(old)

    get_operation(new)["parameters"][0][
        "required"
    ] = True

    report, _ = analyze(old, new)

    assert {
        c.ruleId for c in report.changes
    } == {"BC-05"}


def test_recursive_schema_unchanged():

    document = spec(request=body({
        "$ref": "#/components/schemas/Node",
    }))

    document["components"] = {
        "schemas": {
            "Node": {
                "type": "object",
                "properties": {
                    "child": {
                        "$ref": "#/components/schemas/Node",
                    },
                },
            },
        },
    }

    report, _ = analyze(document, document)

    assert report.summary.totalChanges == 0
    assert report.analysis.hasBreaking is False


def test_shared_schema_request_response_directions():

    reference = {
        "$ref": "#/components/schemas/Order",
    }

    old = spec(
        request=body(reference),
        response_schema=reference,
    )

    old["components"] = {
        "schemas": {
            "Order": obj({"qty": INTEGER}),
        },
    }

    new = copy.deepcopy(old)

    new["components"]["schemas"]["Order"][
        "properties"
    ]["qty"] = NUMBER

    report, _ = analyze(old, new)

    ids = {c.ruleId for c in report.changes}

    assert "BC-17" in ids
    assert "BC-12" not in ids

    assert report.analysis.hasBreaking is True


def test_invalid_reference_blocks_analysis():

    document = spec(request=body({
        "$ref": "#/components/schemas/Missing",
    }))

    with pytest.raises(ValidationError):
        analyze(document, document)


def test_external_reference_blocks_analysis():

    document = spec(request=body({
        "$ref": "https://example.test/schema.json",
    }))

    with pytest.raises(ValidationError):
        analyze(document, document)


def test_unsupported_policy_blocks_selection():

    with pytest.raises(
        UnsupportedCompatibilityPolicyError
    ):
        select_compatibility_policy(
            BACKWARD_STRATEGY_ID,
            99,
        )


def reverse_keys(value):

    if isinstance(value, dict):

        return {
            k: reverse_keys(v)
            for k, v in reversed(list(value.items()))
        }

    if isinstance(value, list):

        return [
            reverse_keys(v)
            for v in value
        ]

    return value


@pytest.mark.parametrize("strict", [False, True])
def test_canonical_report_reproducibility(strict):

    old = spec(request=body(obj({
        "qty": NUMBER,
    })))

    new = spec(request=body(obj(
        {
            "qty": INTEGER,
            "id": STRING,
        },
        ["id"],
    )))

    new["info"]["version"] = "2"

    _, first = analyze(old, new, strict)

    _, second = analyze(
        reverse_keys(old),
        reverse_keys(new),
        strict,
    )

    assert first.canonical_bytes == second.canonical_bytes
    assert first.report_hash == second.report_hash


def test_policy_changes_report_hash():

    old = spec()

    new = changed(
        old,
        lambda d: d["paths"].update({
            "/health": {"get": operation()},
        }),
    )

    backward, a = analyze(old, new)
    strict, b = analyze(old, new, strict=True)

    assert backward.summary == strict.summary

    assert backward.analysis.hasBreaking is False
    assert strict.analysis.hasBreaking is True

    assert a.report_hash != b.report_hash


def test_pipeline_does_not_mutate_documents():

    old = spec(parameters=[parameter()])
    new = spec(parameters=[
        parameter(required=True),
    ])

    saved = copy.deepcopy((old, new))

    analyze(old, new)

    assert (old, new) == saved


def test_stored_report_integrity(tmp_path):

    old = spec()
    new = changed(
        old,
        lambda d: d["info"].update(version="2"),
    )

    _, artifact = analyze(old, new)

    target = tmp_path / "report.json"

    target.write_bytes(
        artifact.canonical_bytes
    )

    stored = target.read_bytes()

    assert stored == artifact.canonical_bytes

    assert hashlib.sha256(
        stored
    ).digest() == artifact.report_hash

@pytest.mark.parametrize("strict", [False, True])
def test_response_extension_description_requires_review(strict):

    old = spec()

    get_operation(old)["responses"]["x-custom"] = {
        "description": "Original extension",
    }

    new = copy.deepcopy(old)

    get_operation(new)["responses"]["x-custom"][
        "description"
    ] = "Modified extension"

    report, _ = analyze(old, new, strict)

    assert report.summary.totalChanges == 1
    assert report.summary.nonBreakingChanges == 0
    assert report.summary.unknownChanges == 1

    assert report.changes[0].ruleId == "UNKNOWN"

    assert report.analysis.hasBreaking is True


def test_response_extension_not_treated_as_response():

    old = spec()

    get_operation(old)["responses"]["x-custom"] = {
        "content": {
            "application/json": {
                "schema": obj({"id": STRING}),
            },
        },
    }

    new = copy.deepcopy(old)

    get_operation(new)["responses"]["x-custom"][
        "content"
    ]["application/json"]["schema"]["properties"]["id"] = INTEGER

    report, _ = analyze(old, new)

    assert {
        c.ruleId for c in report.changes
    } == {"UNKNOWN"}


def test_response_extension_media_removal_not_bc20():

    old = spec()

    get_operation(old)["responses"]["x-custom"] = {
        "content": {
            "application/json": {
                "schema": STRING,
            },
        },
    }

    new = copy.deepcopy(old)

    del get_operation(new)["responses"]["x-custom"][
        "content"
    ]["application/json"]

    report, _ = analyze(old, new)

    assert {
        c.ruleId for c in report.changes
    } == {"UNKNOWN"}


@pytest.mark.parametrize("strict", [False, True])
def test_shared_schema_metadata_only(strict):

    reference = {
        "$ref": "#/components/schemas/Order",
    }

    old = spec(
        request=body(reference),
        response_schema=reference,
    )

    old["components"] = {
        "schemas": {
            "Order": {
                **obj({"id": STRING}),
                "description": "Original description",
            },
        },
    }

    new = copy.deepcopy(old)

    new["components"]["schemas"]["Order"][
        "description"
    ] = "Updated description"

    report, _ = analyze(old, new, strict)

    assert report.summary.totalChanges == 1
    assert report.summary.nonBreakingChanges == 1
    assert report.summary.unknownChanges == 0

    assert report.changes[0].ruleId == "NBC-11"

    assert report.analysis.hasBreaking is False
    assert report.analysis.status == "COMPATIBLE"


@pytest.mark.parametrize("strict", [False, True])
def test_shared_schema_metadata_with_structural_change(strict):

    reference = {
        "$ref": "#/components/schemas/Order",
    }

    old = spec(
        request=body(reference),
        response_schema=reference,
    )

    old["components"] = {
        "schemas": {
            "Order": {
                **obj({"qty": INTEGER}),
                "description": "Original description",
            },
        },
    }

    new = copy.deepcopy(old)

    schema = new["components"]["schemas"]["Order"]

    schema["description"] = "Updated description"
    schema["properties"]["qty"] = NUMBER

    report, _ = analyze(old, new, strict)

    rules = {
        c.ruleId for c in report.changes
    }

    assert "NBC-11" in rules
    assert "BC-17" in rules
    assert "UNKNOWN" in rules

    assert report.analysis.hasBreaking is True

    assert not any(
        c.classification == "UNKNOWN"
        and c.location.endswith("/description")
        for c in report.changes
    )


def test_recursive_schema_metadata_only():

    old = spec(request=body({
        "$ref": "#/components/schemas/Node",
    }))

    old["components"] = {
        "schemas": {
            "Node": {
                "type": "object",
                "description": "Original node",
                "properties": {
                    "child": {
                        "$ref": "#/components/schemas/Node",
                    },
                },
            },
        },
    }

    new = copy.deepcopy(old)

    new["components"]["schemas"]["Node"][
        "description"
    ] = "Updated node"

    report, _ = analyze(old, new)

    assert report.summary.totalChanges == 1

    assert report.changes[0].ruleId == "NBC-11"

    assert report.analysis.hasBreaking is False
