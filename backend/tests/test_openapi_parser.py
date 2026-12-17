import pytest
import json
from hashlib import sha256
from contractchain_openapi.parser import ParseError, parse_openapi


def test_documented_golden_input():
    yaml_data = 'openapi: 3.1.0\npaths: {} # comment\ninfo:\n  version: "1"\n  title: Città\n'
    json_data = '{"info": {"title": "Città", "version": "1"}, "paths": {}, "openapi": "3.1.0"}'
    y = parse_openapi(yaml_data.encode(), "api.yaml")
    j = parse_openapi(json_data.encode(), "api.json")
    assert y == j
    # Reference serialization for this parser test, not the production canonicalizer.
    canonical = json.dumps(y, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
    assert len(canonical) == 70
    assert sha256(canonical).hexdigest() == "44e2df73a65f61c6e09ffe4b7ef1a722c7ff48de7a806b0256e9ddbc0867813a"


def test_yaml_scalar_types():
    result = parse_openapi(b'date: 2026-12-16\non: on\noff: off\nyes: yes\nno: no\nt: true\nf: false\ns: "true"\nn: null\ni: 1\nd: 1.0\ne: 1e-3\n', "api.yml")
    assert result == {"date": "2026-12-16", "on": "on", "off": "off", "yes": "yes", "no": "no", "t": True, "f": False, "s": "true", "n": None, "i": 1, "d": 1.0, "e": 0.001}
    assert type(result["i"]) is int
    assert type(result["d"]) is float
    assert type(result["e"]) is float
    assert type(result["t"]) is bool


@pytest.mark.parametrize("data,filename", [
    (b'{"a":1,"a":2}', "a.json"),
    (b'{"x":{"a":1,"a":2}}', "a.json"),
    (b'{"a":1,"\\u0061":2}', "a.json"),
    (b'a: 1\na: 2', "a.yaml"),
    (b'x:\n  a: 1\n  a: 2', "a.yaml"),
    (b'1: value', "a.yaml"),
    (b'true: value', "a.yaml"),
    (b'{"a": NaN}', "a.json"),
    (b'{"a": Infinity}', "a.json"),
    (b'{"a": -Infinity}', "a.json"),
    (b'a: .nan', "a.yaml"),
    (b'a: .Inf', "a.yaml"),
    (b'a: -.inf', "a.yaml"),
    (b'a: Infinity', "a.yaml"),
    (b'a: !!set {x: null}', "a.yaml"),
    (b'a: !!binary SGVsbG8=', "a.yaml"),
    (b'a: !!timestamp 2026-12-16', "a.yaml"),
    (b'a: !!python/object/apply:os.system [echo invalid]', "a.yaml"),
    (b'a: &self [*self]', "a.yaml"),
    (b'a: &self {b: *self}', "a.yaml"),
    (b'a: &base {x: 1}\nb: {<<: *base}', "a.yaml"),
    (b'a: 1\n---\nb: 2', "a.yaml"),
    (b'{"a": 1.234567890123456789}', "a.json"),
    (b'a: 1.234567890123456789', "a.yaml"),
    (b'{"a": 1e999}', "a.json"),
    (b'a: 1e999', "a.yaml"),
    (b'{"a": 1e-999}', "a.json"),
    (b'a: 1e-999', "a.yaml"),
    (b'{"a":"\\ud800"}', "a.json"),
    (b'{"\\ud800":1}', "a.json"),
    (b'{"a":"\xff"}', "a.json"),
    (b'[]', "a.json"),
    (b'[]', "a.yaml"),
    (b'', "a.yaml"),
    (b'{', "a.json"),
    (b'a: [', "a.yaml"),
    (b'{}', "a.txt"),
])
def test_unsupported_documents(data, filename):
    with pytest.raises(ParseError):
        parse_openapi(data, filename)


def test_noncyclic_alias():
    assert parse_openapi(b'a: &shared {x: 1}\nb: *shared', "a.yaml") == {"a": {"x": 1}, "b": {"x": 1}}


def test_recursive_ref_preserved_for_validator():
    assert parse_openapi(b"components:\n  schemas:\n    Node:\n      $ref: '#/components/schemas/Node'", "a.yaml")["components"]["schemas"]["Node"]["$ref"] == "#/components/schemas/Node"


def test_large_int_and_decimal_roundtrip():
    for suffix, data in [("json", b'{"i":123456789012345678901234567890,"d":0.1}'), ("yaml", b'i: 123456789012345678901234567890\nd: 0.1')]:
        assert parse_openapi(data, f"a.{suffix}") == {"i":123456789012345678901234567890,"d":0.1}


def test_yaml_core_integer_forms():
    assert parse_openapi(b'a: 012\nb: 0x10\nc: 0o10', "a.yaml") == {"a":12,"b":16,"c":8}


def test_quoted_nonfinite_and_merge_key_are_strings():
    assert parse_openapi(b'"<<": "NaN"\na: "Infinity"', "a.yaml") == {"<<":"NaN","a":"Infinity"}


def test_aliases_are_independent_json_values():
    document = parse_openapi(b'a: &shared {x: 1}\nb: *shared', 'api.yaml')
    document['a']['x'] = 2
    assert document['b']['x'] == 1


def test_yaml_alias_expansion_limit(monkeypatch):
    from contractchain_openapi import parser
    monkeypatch.setattr(parser, 'MAX_NODES', 100)
    lines = ['a0: &a0 [1, 2]']
    for i in range(1, 10):
        lines.append(f'a{i}: &a{i} [*a{i-1}, *a{i-1}]')
    with pytest.raises(ParseError, match='node limit'):
        parse_openapi('\n'.join(lines).encode(), 'api.yaml')


@pytest.mark.parametrize('suffix,data', [
    ('json', b'{"x": [[[[1]]]]}'),
    ('yaml', b'x: [[[[1]]]]'),
])
def test_nesting_limit(monkeypatch, suffix, data):
    from contractchain_openapi import parser
    monkeypatch.setattr(parser, 'MAX_DEPTH', 3)
    with pytest.raises(ParseError, match='nesting limit'):
        parse_openapi(data, f'api.{suffix}')


@pytest.mark.parametrize('suffix,data', [
    ('json', b'{"x": [1, 2, 3]}'),
    ('yaml', b'x: [1, 2, 3]'),
])
def test_same_node_limit_in_both_formats(monkeypatch, suffix, data):
    from contractchain_openapi import parser
    monkeypatch.setattr(parser, 'MAX_NODES', 6)
    assert parse_openapi(data, f'api.{suffix}') == {'x': [1, 2, 3]}
    monkeypatch.setattr(parser, 'MAX_NODES', 5)
    with pytest.raises(ParseError, match='node limit'):
        parse_openapi(data, f'api.{suffix}')
