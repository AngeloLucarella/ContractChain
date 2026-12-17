import copy
import json
import pytest
from contractchain_openapi import (
    ParseError,
    ValidationError,
    parse_openapi,
    validate_openapi,
    canonicalize,
    sha256_digest,
    digest_to_hex,
)


RECURSIVE_JSON = '''{
  "x-decimal": 1.0, "x-number": 1, "x-order": ["a", "b"],
  "paths": {}, "openapi": "3.1.0",
  "info": {"description": "  spazi  ", "version": "1", "title": "Città"},
  "components": {"schemas": {"Node": {"type": "object",
    "properties": {"child": {"$ref": "#/components/schemas/Node"}}}}}
}'''


VECTORS = [
    pytest.param(
        'openapi: 3.1.0\npaths: {}\ninfo:\n  version: "1"\n  title: Città\n',
        '{"info": {"title": "Città", "version": "1"}, "paths": {}, "openapi": "3.1.0"}',
        '{"info":{"title":"Città","version":"1"},"openapi":"3.1.0","paths":{}}'.encode("utf-8"),
        "0x44e2df73a65f61c6e09ffe4b7ef1a722c7ff48de7a806b0256e9ddbc0867813a",
        id="documented",
    ),
    pytest.param(
        '''openapi: 3.1.0
info:
  title: Città
  version: "1"
  description: "  spazi  "
paths: {} # Commento non significativo
components:
  schemas:
    Node:
      type: object
      properties:
        child:
          $ref: '#/components/schemas/Node'
x-order: [a, b]
x-number: 1
x-decimal: 1.0
''',
        RECURSIVE_JSON,
        ('{"components":{"schemas":{"Node":{"properties":{"child":'
         '{"$ref":"#/components/schemas/Node"}},"type":"object"}}},'
         '"info":{"description":"  spazi  ","title":"Città","version":"1"},'
         '"openapi":"3.1.0","paths":{},"x-decimal":1.0,"x-number":1,'
         '"x-order":["a","b"]}').encode("utf-8"),
        "0x94a78d27431cf44be7b2a41e4e1a94393af65f06ed47871b4bc1cf25f985f295",
        id="recursive",
    ),
]


def artifact(document):
    validate_openapi(document)
    data = canonicalize(document)
    return data, digest_to_hex(sha256_digest(data))


@pytest.mark.parametrize("filename", ["api.yaml", "api.json"])
@pytest.mark.parametrize("yaml_text,json_text,expected,digest", VECTORS)
def test_golden_bytes_and_digest(
    filename, yaml_text, json_text, expected, digest
):
    text = yaml_text if filename.endswith(".yaml") else json_text

    document = parse_openapi(text.encode("utf-8"), filename)
    data = canonicalize(document)

    assert data == expected
    assert digest_to_hex(sha256_digest(data)) == digest


@pytest.mark.parametrize("yaml_text,json_text,expected,digest", VECTORS)
def test_upload_and_runtime_agree(
    yaml_text, json_text, expected, digest
):
    documents = [
        parse_openapi(yaml_text.encode("utf-8"), "api.yaml"),
        parse_openapi(json_text.encode("utf-8"), "api.json"),
        json.loads(json_text),
    ]

    for document in documents:
        before = copy.deepcopy(document)

        assert artifact(document) == (expected, digest)
        assert document == before


@pytest.mark.parametrize(
    "change", ["array", "description", "component", "number"]
)
def test_significant_changes_alter_hash(change):
    document = json.loads(RECURSIVE_JSON)
    original = canonicalize(document)

    if change == "array":
        document["x-order"].reverse()

    elif change == "description":
        document["info"]["description"] = "spazi"

    elif change == "component":
        document["components"]["schemas"]["Node"]["description"] = "Modified"

    else:
        document["x-number"] = 1.0

    modified = canonicalize(document)

    assert modified != original
    assert sha256_digest(modified) != sha256_digest(original)


def test_report_integrity():
    report = {
        "hasBreaking": False,
        "changes": [],
    }

    stored = canonicalize(report)
    expected = b'{"changes":[],"hasBreaking":false}'

    digest = (
        "0xcd6592202a70a7393118c6e741c06c40b"
        "6e37bcd3d93a1ddb701382d17ccb27e"
    )

    assert stored == expected
    assert digest_to_hex(sha256_digest(stored)) == digest

    modified = stored.replace(b"false", b"true")

    assert digest_to_hex(sha256_digest(modified)) != digest


@pytest.mark.parametrize("raw,error", [
    pytest.param(
        b'{"a":1,"a":2}',
        ParseError,
        id="duplicate-key",
    ),
    pytest.param(
        b'{"openapi":"3.0.3","info":{"title":"API","version":"1"},"paths":{}}',
        ValidationError,
        id="unsupported-version",
    ),
    pytest.param(
        b'{"openapi":"3.1.0","info":{"title":"API","version":"1"},"paths":{},"components":{"schemas":{"A":{"$ref":"#/components/schemas/Missing"}}}}',
        ValidationError,
        id="missing-ref",
    ),
    pytest.param(
        b'{"openapi":"3.1.0","info":{"title":"API","version":"1"},"paths":{},"components":{"schemas":{"A":{"$ref":"https://example.test/schema.json"}}}}',
        ValidationError,
        id="external-ref",
    ),
    pytest.param(
        b'{"openapi":"3.1.0","info":{"title":"API","version":1},"paths":{}}',
        ValidationError,
        id="invalid-info",
    ),
])
def test_invalid_upload_rejected(raw, error):
    with pytest.raises(error):
        artifact(parse_openapi(raw, "api.json"))
