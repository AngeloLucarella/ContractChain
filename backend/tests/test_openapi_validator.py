import copy
import sys
import socket
import urllib.request
import pytest
from contractchain_openapi import validator
from contractchain_openapi.parser import parse_openapi
from contractchain_openapi.validator import (
    ValidationEngineError,
    ValidationError,
    resolve_local_reference,
    validate_openapi,
)
from importlib.metadata import distribution


def spec():
    return {"openapi": "3.1.0", "info": {"title": "Città", "version": "1"}, "paths": {}}


@pytest.fixture
def standard_spy(monkeypatch):
    calls = []
    monkeypatch.setattr(validator, "_validate_standard", calls.append)
    return calls


@pytest.mark.parametrize("version", [None, 3.1, "2.0", "3.0.3", "3.2.0", "3.1", "3.1.00", "3.1.0-rc", "3.1.0\n"])
def test_unsupported_version(version, standard_spy):
    document = spec()
    document["openapi"] = version
    with pytest.raises(ValidationError):
        validate_openapi(document)
    assert standard_spy == []


@pytest.mark.parametrize("version", ["3.1.0", "3.1.1", "3.1.99"])
def test_supported_version_profile(version, standard_spy):
    document = spec()
    document["openapi"] = version
    assert validate_openapi(document) is None
    assert standard_spy == [document]


@pytest.mark.parametrize("ref", ["https://example.test/a.json", "file:///tmp/schema.json", "../schema.yaml#/A", "//example.test/a", "#anchor", "#/missing", "#/paths/~2", "#/paths/%GG", "#/%FF", "#/paths/with space", "#/paths/#", 123, None, {"value": "#/paths"}])
def test_invalid_reference_precedes_standard_validation(ref, standard_spy):
    document = spec()
    document["x-data"] = [{"$ref": ref}]
    with pytest.raises(ValidationError):
        validate_openapi(document)
    assert standard_spy == []


@pytest.mark.parametrize("keyword", ["$id", "$dynamicRef", "$recursiveRef"])
def test_unsupported_reference_keyword(keyword, standard_spy):
    document = spec()
    document["components"] = {"schemas": {"A": {keyword: "#"}}}
    with pytest.raises(ValidationError):
        validate_openapi(document)
    assert standard_spy == []


@pytest.mark.parametrize("pointer,expected", [("#/a~1b/~0name", 12), ("#/caf%C3%A9", 42), ("#/array/0", "zero"), ("#/", "empty"), ("#/~01", "literal ~1"), ("#/a%2Fb", "nested"), ("#/0", "object key"), ("#/percent%25", True)])
def test_pointer_syntax(pointer, expected):
    document = {"a/b": {"~name": 12}, "café": 42, "array": ["zero"], "": "empty", "~1": "literal ~1", "a": {"b": "nested"}, "0": "object key", "percent%": True}
    assert resolve_local_reference(document, pointer) == expected


@pytest.mark.parametrize("pointer", ["#/array/-", "#/array/00", "#/array/-1", "#/array/1", "#/array/999999999999999999999999999999999999", "#/array/0/x"])
def test_array_pointer_errors(pointer):
    with pytest.raises(ValidationError):
        resolve_local_reference({"array": ["zero"]}, pointer)


def test_empty_pointer():
    document = spec()
    assert resolve_local_reference(document, "#") is document


def recursive_spec():
    document = spec()
    document["components"] = {"schemas": {"Node": {"type": "object", "properties": {"child": {"$ref": "#/components/schemas/Node"}}}}}
    return document


def test_recursive_reference_preserved(standard_spy):
    document = recursive_spec()
    original = copy.deepcopy(document)
    validate_openapi(document)
    assert document == original
    assert standard_spy == [document]


@pytest.mark.parametrize("value", [float("nan"), float("inf"), {1: "numeric key"}, (1, 2), {1, 2}, b"bytes", "\ud800"])
def test_invalid_runtime_model(value, standard_spy):
    document = spec()
    document["x-value"] = value
    with pytest.raises(ValidationError):
        validate_openapi(document)
    assert standard_spy == []


def test_runtime_cycle(standard_spy):
    document = spec()
    document["x-cycle"] = document
    with pytest.raises(ValidationError, match="Cyclic"):
        validate_openapi(document)
    assert standard_spy == []


def test_runtime_budget(monkeypatch, standard_spy):
    monkeypatch.setattr(validator, "MAX_NODES", 20)
    document = spec()
    document["x-array"] = list(range(30))
    with pytest.raises(ValidationError, match="structural limits"):
        validate_openapi(document)
    assert standard_spy == []


def test_runtime_depth(monkeypatch, standard_spy):
    monkeypatch.setattr(validator, "MAX_DEPTH", 4)
    document = spec()
    document["x-deep"] = [[[[[0]]]]]
    with pytest.raises(ValidationError, match="structural limits"):
        validate_openapi(document)
    assert standard_spy == []


def test_external_retrieval_handler_rejects():
    with pytest.raises(ValidationEngineError):
        validator._deny_retrieval("https://example.test")


@pytest.mark.parametrize("scheme", ["http", "https", "file", "data", "", "custom"])
def test_offline_handlers_block_every_scheme(scheme):
    handlers = validator._OfflineHandlers({"https": validator._deny_retrieval})
    assert scheme in handlers
    with pytest.raises(ValidationEngineError):
        handlers[scheme](scheme + ":example")


def test_missing_validation_dependency_fails_closed(monkeypatch):
    monkeypatch.setitem(sys.modules, "openapi_spec_validator", None)
    with pytest.raises(ValidationEngineError, match="dependency unavailable"):
        validate_openapi(spec())


@pytest.fixture
def no_network(monkeypatch):
    calls = []

    def deny(*args, **kwargs):
        calls.append(True)
        raise AssertionError(
            "Unexpected network or external URI access"
        )

    trusted_schema_uri = distribution(
        "openapi-spec-validator"
    ).locate_file(
        "openapi_spec_validator/resources/schemas/v3.1/schema.json"
    ).resolve().as_uri()

    original_urlopen = urllib.request.urlopen

    def guarded_urlopen(url, *args, **kwargs):
        uri = url.full_url if isinstance(
            url, urllib.request.Request
        ) else url

        if uri == trusted_schema_uri:
            return original_urlopen(url, *args, **kwargs)

        return deny(url, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket, "create_connection", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    monkeypatch.setattr(
        urllib.request, "urlopen", guarded_urlopen
    )

    yield
    assert not calls


def test_integration_documented_golden_input(no_network):
    document = parse_openapi('openapi: 3.1.0\npaths: {}\ninfo:\n  version: "1"\n  title: Città\n'.encode(), "api.yaml")
    before = copy.deepcopy(document)
    assert validate_openapi(document) is None
    assert document == before


def test_integration_recursive_schema(no_network):
    document = recursive_spec()
    assert validate_openapi(document) is None


def test_integration_local_schema_ref(no_network):
    document = recursive_spec()
    document["paths"] = {"/node": {"get": {"responses": {"200": {"description": "OK", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Node"}}}}}}}}
    assert validate_openapi(document) is None


def test_integration_missing_info(no_network):
    document = spec()
    del document["info"]
    with pytest.raises(ValidationError):
        validate_openapi(document)


def test_integration_invalid_info_version(no_network):
    document = spec()
    document["info"]["version"] = 1
    with pytest.raises(ValidationError):
        validate_openapi(document)


def test_integration_invalid_schema_type(no_network):
    document = spec()
    document["components"] = {"schemas": {"Bad": {"type": "not-a-type"}}}
    with pytest.raises(ValidationError):
        validate_openapi(document)


def test_integration_unresolved_path_parameter(no_network):
    document = spec()
    document["paths"] = {"/items/{id}": {"get": {"responses": {"200": {"description": "OK"}}}}}
    with pytest.raises(ValidationError):
        validate_openapi(document)
