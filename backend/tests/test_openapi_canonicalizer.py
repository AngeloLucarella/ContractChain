import copy
from decimal import Decimal
from enum import IntEnum
import pytest
from contractchain_openapi.canonicalizer import (
    CanonicalizationError,
    canonicalize,
)
from contractchain_openapi.parser import parse_openapi


EXPECTED = '{"info":{"title":"Città","version":"1"},"openapi":"3.1.0","paths":{}}'.encode("utf-8")


@pytest.mark.parametrize("raw, filename", [
    ('openapi: 3.1.0\npaths: {} # comment\ninfo:\n  version: "1"\n  title: Città\n', "api.yaml"),
    ('{ "info": {"title": "Città", "version": "1"}, "paths": {}, "openapi": "3.1.0" }', "api.json"),
])
def test_documented_golden_bytes(raw, filename):
    result = canonicalize(parse_openapi(raw.encode("utf-8"), filename))
    assert type(result) is bytes
    assert result == EXPECTED
    assert len(result) == 70


def test_nested_key_sorting():
    assert canonicalize({"z": [{"b": 1, "a": 2}], "a": {"d": 3, "c": 4}}) == b'{"a":{"c":4,"d":3},"z":[{"a":2,"b":1}]}'


def test_yaml_json_nested_equivalence():
    yaml_doc = b'z: [{b: 1, a: 2}]\na: {d: 3, c: 4}\n'
    json_doc = b'{"a":{"c":4,"d":3},"z":[{"a":2,"b":1}]}'
    assert canonicalize(parse_openapi(yaml_doc, "a.yaml")) == canonicalize(parse_openapi(json_doc, "a.json")) == json_doc


def test_array_order_is_significant():
    assert canonicalize({"x": ["a", "b"]}) == b'{"x":["a","b"]}'
    assert canonicalize({"x": ["a", "b"]}) != canonicalize({"x": ["b", "a"]})


def test_string_content_and_unicode_are_preserved():
    assert canonicalize({"x": "  Città\n\t \"🙂\"  "}) == '{"x":"  Città\\n\\t \\"🙂\\"  "}'.encode("utf-8")


def test_no_unicode_normalization():
    assert canonicalize({"x": "é"}) != canonicalize({"x": "e\u0301"})


def test_unicode_keys_sorted_and_preserved():
    assert canonicalize({"é": 2, "a": 1}) == '{"a":1,"é":2}'.encode("utf-8")


def test_all_fields_and_references_preserved_without_mutation():
    document = {"openapi": "3.1.0", "info": {"version": "1", "title": "Test", "description": "Description"},
                "paths": {}, "components": {"schemas": {"Node": {"type": "object", "properties": {"child": {"$ref": "#/components/schemas/Node"}}}}},
                "x-extra": [True, None, "  data  "]}
    before = copy.deepcopy(document)
    expected = b'{"components":{"schemas":{"Node":{"properties":{"child":{"$ref":"#/components/schemas/Node"}},"type":"object"}}},"info":{"description":"Description","title":"Test","version":"1"},"openapi":"3.1.0","paths":{},"x-extra":[true,null,"  data  "]}'
    assert canonicalize(document) == expected
    assert canonicalize(document) == expected
    assert document == before
    assert list(document) == list(before)
    document["components"]["schemas"]["Node"]["description"] = "updated"
    assert canonicalize(document) != expected
    assert document["components"]["schemas"]["Node"]["properties"]["child"]["$ref"] == "#/components/schemas/Node"


def test_description_change_changes_bytes():
    assert canonicalize({"description": "Old"}) != canonicalize({"description": "New"})


def test_report_serialization_does_not_require_openapi():
    report = {"hasBreaking": True, "changes": [{"classification": "UNKNOWN", "path": "/items"}]}
    assert canonicalize(report) == b'{"changes":[{"classification":"UNKNOWN","path":"/items"}],"hasBreaking":true}'


def test_generic_serializer_preserves_every_supplied_field():
    assert canonicalize({"reportHash": "example"}) == b'{"reportHash":"example"}'


def test_int_float_and_boolean_distinctions():
    assert canonicalize({"x": 1}) == b'{"x":1}'
    assert canonicalize({"x": 1.0}) == b'{"x":1.0}'
    assert canonicalize({"x": True}) == b'{"x":true}'


def test_large_integer_and_finite_float():
    assert canonicalize({"n": 123456789012345678901234567890, "f": 0.125}) == b'{"f":0.125,"n":123456789012345678901234567890}'


def test_shared_acyclic_objects_are_not_cycles():
    child = {"x": 1}
    assert canonicalize({"a": child, "b": child}) == b'{"a":{"x":1},"b":{"x":1}}'


def test_empty_object():
    assert canonicalize({}) == b'{}'


class Number(IntEnum):
    ONE = 1


@pytest.mark.parametrize("document", [
    {"x": float("nan")}, {"x": float("inf")}, {"x": float("-inf")},
    {1: "number key"}, {"x": {False: "boolean key"}}, {None: "null key"},
    {"x": (1, 2)}, {"x": {1, 2}}, {"x": b"bytes"},
    {"x": Decimal("0.1")}, {"x": Number.ONE}, {"x": "\ud800"},
    {"\ud800": 1}, [], None, "text", 3,
])
def test_unsupported_json_model(document):
    with pytest.raises(CanonicalizationError):
        canonicalize(document)


def test_cyclic_mapping_rejected():
    document = {}
    document["self"] = document
    with pytest.raises(CanonicalizationError, match="Cyclic"):
        canonicalize(document)


def test_cyclic_array_rejected():
    array = []
    array.append(array)
    with pytest.raises(CanonicalizationError, match="Cyclic"):
        canonicalize({"array": array})
