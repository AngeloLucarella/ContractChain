import pytest
from contractchain_openapi.canonicalizer import canonicalize
from contractchain_openapi.hashing import (
    digest_from_hex,
    digest_to_hex,
    sha256_digest,
)


GOLDEN = "0x44e2df73a65f61c6e09ffe4b7ef1a722c7ff48de7a806b0256e9ddbc0867813a"


@pytest.mark.parametrize("data, expected", [
    (b"", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
    (b"abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
])
def test_known_vectors(data, expected):
    result = sha256_digest(data)

    assert type(result) is bytes
    assert len(result) == 32
    assert result.hex() == expected


def test_openapi_golden_hash():
    document = {
        "openapi": "3.1.0",
        "paths": {},
        "info": {
            "version": "1",
            "title": "Città",
        },
    }

    assert digest_to_hex(
        sha256_digest(canonicalize(document))
    ) == GOLDEN


def test_artifact_tampering():
    original = canonicalize({
        "changes": [],
        "hasBreaking": False,
    })

    modified = canonicalize({
        "changes": [],
        "hasBreaking": True,
    })

    assert sha256_digest(original) != sha256_digest(modified)


def test_hex_roundtrip():
    digest = bytes(range(32))
    value = digest_to_hex(digest)

    assert len(value) == 66
    assert value.startswith("0x00")
    assert digest_from_hex(value) == digest


@pytest.mark.parametrize("digest", [
    b"",
    bytes(31),
    bytes(33),
])
def test_invalid_digest_length(digest):
    with pytest.raises(ValueError):
        digest_to_hex(digest)


@pytest.mark.parametrize("value", [
    "ab" * 32,
    "0X" + "ab" * 32,
    "0x" + "AB" * 32,
    "0x" + "ab" * 31,
    "0x" + "ab" * 33,
    "0x" + "zz" * 32,
    "0x" + "ab" * 32 + "\n",
])
def test_invalid_hex(value):
    with pytest.raises(ValueError):
        digest_from_hex(value)


def test_no_implicit_type_conversion():
    with pytest.raises(TypeError):
        sha256_digest("abc")

    with pytest.raises(TypeError):
        digest_to_hex("00" * 32)

    with pytest.raises(TypeError):
        digest_from_hex(bytes(32))
