from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_pkg_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Impossibile caricare {name} da {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


for pkg_name in (
    "cc_compat",
    "cc_compat.schemas",
    "cc_compat.services",
    "cc_compat.services.compatibility",
    "cc_compat.services.compatibility.strategies",
    "cc_compat.services.compatibility.rules",
):
    if pkg_name not in sys.modules:
        sys.modules[pkg_name] = importlib.util.module_from_spec(
            importlib.machinery.ModuleSpec(pkg_name, None, is_package=True)
        )

compat_schemas = _load_pkg_module(
    "cc_compat.schemas.compatibility",
    BACKEND_ROOT / "app" / "schemas" / "compatibility.py",
)
sys.modules["cc_compat.schemas"].compatibility = compat_schemas  # type: ignore[attr-defined]

_load_pkg_module(
    "cc_compat.services.compatibility.reference_resolver",
    BACKEND_ROOT / "app" / "services" / "compatibility" / "reference_resolver.py",
)
_load_pkg_module(
    "cc_compat.services.compatibility.comparator",
    BACKEND_ROOT / "app" / "services" / "compatibility" / "comparator.py",
)

rules_dir = BACKEND_ROOT / "app" / "services" / "compatibility" / "rules"
for stem in (
    "response_keys",
    "metadata",
    "operations",
    "parameters",
    "request_body",
    "response",
    "residual",
    "catalog",
):
    _load_pkg_module(f"cc_compat.services.compatibility.rules.{stem}", rules_dir / f"{stem}.py")

_load_pkg_module(
    "cc_compat.services.compatibility.report",
    BACKEND_ROOT / "app" / "services" / "compatibility" / "report.py",
)
_load_pkg_module(
    "cc_compat.services.compatibility.strategies.base",
    BACKEND_ROOT / "app" / "services" / "compatibility" / "strategies" / "base.py",
)
backward_mod = _load_pkg_module(
    "cc_compat.services.compatibility.strategies.backward",
    BACKEND_ROOT / "app" / "services" / "compatibility" / "strategies" / "backward.py",
)
checker_mod = _load_pkg_module(
    "cc_compat.services.compatibility.checker",
    BACKEND_ROOT / "app" / "services" / "compatibility" / "checker.py",
)

ReportIdentity = compat_schemas.ReportIdentity
SpecificationIdentity = compat_schemas.SpecificationIdentity
BackwardCompatibilityStrategy = backward_mod.BackwardCompatibilityStrategy
CompatibilityChecker = checker_mod.CompatibilityChecker

from contractchain_gate import GateAuthorizationError, GateConfig, compute_runtime_openapi_hash
from contractchain_openapi import canonicalize, digest_to_hex, sha256_digest

from demo.payment.app import create_payment_app

TEST_PROVIDER = "0x1111111111111111111111111111111111111111"
TEST_GOV_ADDR = "0x2222222222222222222222222222222222222222"
TEST_CHAIN_ID = 31337
TEST_API_ID = "0x" + ("ab" * 32)
TEST_REPORT_ID = "0x" + ("cd" * 32)


class FakeGovernanceReader:
    def __init__(self, *, authorized: bool = True, chain_id: int = TEST_CHAIN_ID, bytecode: bytes = b"\x60\x80") -> None:
        self._authorized = authorized
        self._chain_id = chain_id
        self._bytecode = bytecode

    def get_chain_id(self) -> int:
        return self._chain_id

    def get_code(self, address: str) -> bytes:
        return self._bytecode

    def is_release_authorized(self, api_id: bytes, version: int, openapi_hash_hex: str) -> bool:
        return self._authorized


def _write_test_manifest(tmp_path: Path) -> Path:
    abi_dir = tmp_path / "abi"
    abi_dir.mkdir(parents=True, exist_ok=True)
    (abi_dir / "APIGovernance.json").write_text(json.dumps([]), encoding="utf-8")
    manifest_path = tmp_path / "governance.manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "networkName": "localhost",
                "chainId": TEST_CHAIN_ID,
                "governance": {
                    "address": TEST_GOV_ADDR,
                    "abiPath": "abi/APIGovernance.json",
                },
            }
        ),
        encoding="utf-8",
    )
    return manifest_path


def _make_gate_config(manifest_path: Path, version: int) -> GateConfig:
    return GateConfig(
        provider_address=TEST_PROVIDER,
        api_slug="payment-api",
        version=version,
        manifest_path=manifest_path,
        rpc_url="http://127.0.0.1:8545",
        expected_chain_id=TEST_CHAIN_ID,
    )


def _spec_identity(spec: dict[str, Any], version: str) -> SpecificationIdentity:
    return SpecificationIdentity(
        version=version,
        openApiHash=digest_to_hex(sha256_digest(canonicalize(spec))),
    )


def test_v1_accepts_baseline_and_rejects_invalid_payload(tmp_path: Path) -> None:
    manifest = _write_test_manifest(tmp_path)
    app = create_payment_app(
        variant="v1",
        gate_config=_make_gate_config(manifest, 1),
        reader_factory=lambda cfg, m: FakeGovernanceReader(authorized=True),
    )

    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "payment", "variant": "v1"}
        assert client.get("/readyz").status_code == 200
        ok = client.post("/payments", json={"orderId": "ord-1", "amount": 42.5})
        assert ok.status_code == 201
        body = ok.json()
        assert body["variant"] == "v1"
        assert body["currency"] == "EUR"
        bad = client.post("/payments", json={"orderId": "ord-1", "amount": -5})
        assert bad.status_code == 422


def test_v2a_requires_currency_and_v2b_defaults_to_eur(tmp_path: Path) -> None:
    manifest = _write_test_manifest(tmp_path)

    app_v2a = create_payment_app(
        variant="v2a",
        gate_config=_make_gate_config(manifest, 2),
        reader_factory=lambda cfg, m: FakeGovernanceReader(authorized=True),
    )
    with TestClient(app_v2a) as client:
        assert client.post("/payments", json={"orderId": "ord-2", "amount": 10.0}).status_code == 422
        with_currency = client.post("/payments", json={"orderId": "ord-2", "amount": 10.0, "currency": "usd"})
        assert with_currency.status_code == 201
        assert with_currency.json()["currency"] == "USD"
        assert with_currency.json()["variant"] == "v2a"

    app_v2b = create_payment_app(
        variant="v2b",
        gate_config=_make_gate_config(manifest, 2),
        reader_factory=lambda cfg, m: FakeGovernanceReader(authorized=True),
    )
    with TestClient(app_v2b) as client:
        default_currency = client.post("/payments", json={"orderId": "ord-3", "amount": 15.0})
        assert default_currency.status_code == 201
        assert default_currency.json()["currency"] == "EUR"
        assert default_currency.json()["variant"] == "v2b"


def test_gate_blocks_startup_when_unauthorized(tmp_path: Path) -> None:
    manifest = _write_test_manifest(tmp_path)
    app = create_payment_app(
        variant="v2a",
        gate_config=_make_gate_config(manifest, 2),
        reader_factory=lambda cfg, m: FakeGovernanceReader(authorized=False),
    )

    with pytest.raises(GateAuthorizationError):
        with TestClient(app):
            pass


def test_openapi_variants_and_real_compatibility_checker() -> None:
    spec_v1 = create_payment_app(variant="v1", enable_gate=False).openapi()
    spec_v2a = create_payment_app(variant="v2a", enable_gate=False).openapi()
    spec_v2b = create_payment_app(variant="v2b", enable_gate=False).openapi()

    hash_v1 = compute_runtime_openapi_hash(spec_v1)
    hash_v2a = compute_runtime_openapi_hash(spec_v2a)
    hash_v2b = compute_runtime_openapi_hash(spec_v2b)
    assert len({hash_v1, hash_v2a, hash_v2b}) == 3

    checker = CompatibilityChecker(BackwardCompatibilityStrategy())
    identity = ReportIdentity(reportVersion="1", apiId=TEST_API_ID)

    report_v2a = checker.analyze(
        identity=identity,
        baseline=_spec_identity(spec_v1, "1"),
        candidate=_spec_identity(spec_v2a, "2"),
        baseline_document=spec_v1,
        candidate_document=spec_v2a,
        policy_version="1",
    )
    assert report_v2a.analysis.hasBreaking is True
    assert report_v2a.analysis.status == "REQUIRES_REVIEW"

    report_v2b = checker.analyze(
        identity=identity,
        baseline=_spec_identity(spec_v1, "1"),
        candidate=_spec_identity(spec_v2b, "2"),
        baseline_document=spec_v1,
        candidate_document=spec_v2b,
        policy_version="1",
    )
    assert report_v2b.summary.breakingChanges == 0
    assert report_v2b.summary.unknownChanges >= 1
    assert report_v2b.analysis.hasBreaking is True
    assert report_v2b.analysis.status == "REQUIRES_REVIEW"



def test_gate_blocks_startup_on_real_manifest_fail_closed() -> None:
    manifest_path = REPO_ROOT / "blockchain" / "deployments" / "default" / "governance.manifest.json"
    if not manifest_path.exists():
        pytest.skip("Manifest reale non presente")
    from contractchain_gate import GateManifestError

    app = create_payment_app(
        variant="v1",
        gate_config=GateConfig(
            provider_address=TEST_PROVIDER,
            api_slug="payment-api",
            version=1,
            manifest_path=manifest_path,
            rpc_url="http://127.0.0.1:18545",
            expected_chain_id=TEST_CHAIN_ID,
        ),
    )
    with pytest.raises(GateManifestError):
        with TestClient(app):
            pass
