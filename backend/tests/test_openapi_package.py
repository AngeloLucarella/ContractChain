from importlib.metadata import version

import contractchain_openapi as api


def test_public_interface():
    assert api.parse_openapi is api.parser.parse_openapi
    assert api.validate_openapi is api.validator.validate_openapi
    assert api.resolve_local_reference is api.validator.resolve_local_reference
    assert api.canonicalize is api.canonicalizer.canonicalize

    assert api.sha256_digest is api.hashing.sha256_digest
    assert api.digest_to_hex is api.hashing.digest_to_hex
    assert api.digest_from_hex is api.hashing.digest_from_hex

    assert api.ParseError is api.parser.ParseError
    assert api.ValidationError is api.validator.ValidationError
    assert api.ValidationEngineError is api.validator.ValidationEngineError
    assert api.CanonicalizationError is api.canonicalizer.CanonicalizationError


def test_installed_package_version():
    assert version("contractchain-openapi") == "0.1.0"
