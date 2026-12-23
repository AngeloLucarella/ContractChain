$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
if (-not (Test-Path 'backend/tests/test_compatibility_policy.py') -or -not (Test-Path 'blockchain/contracts/APIGovernance.sol')) { throw 'Eseguire dalla root di ContractChain-I14-Validation.' }
if ((git branch --show-current).Trim() -ne 'test/i14-validation') { throw 'Branch diverso da test/i14-validation: nessuna operazione eseguita.' }
$evidence = Join-Path $root 'docs/evidence/i14'
New-Item -ItemType Directory -Force $evidence | Out-Null
$temp = Join-Path $env:TEMP 'i14-d4-nfr04-run.py'
@'
from pathlib import Path
import subprocess, sys, re, json, hashlib
base = Path('/app/backend/app/services/compatibility')
schema = Path('/app/backend/app/schemas/compatibility.py')
policy = base / 'policy.py'
strategy = base / 'strategies/review_all.py'
# Modifiche soltanto nel filesystem effimero del container Docker.
schema_src = schema.read_text(encoding='utf-8-sig')
needle = 'StrategyName = Literal[\n    "BackwardCompatibilityStrategy",\n    "StrictCompatibilityStrategy",\n]'
assert schema_src.count(needle) == 1, 'Schema StrategyName inatteso'
schema.write_text(schema_src.replace(needle, 'StrategyName = Literal[\n    "BackwardCompatibilityStrategy",\n    "StrictCompatibilityStrategy",\n    "ReviewAllChangesStrategy",\n]'), encoding='utf-8')
strategy.write_text('''from collections.abc import Sequence
from ....schemas.compatibility import CompatibilityChange, CompatibilityReport, ReportIdentity, SpecificationIdentity, StrategyName, TechnicalChange, UInt256String
from ..report import build_report
from .base import CompatibilityStrategy

class ReviewAllChangesStrategy(CompatibilityStrategy):
    @property
    def name(self) -> StrategyName:
        return "ReviewAllChangesStrategy"

    def evaluate(self, *, identity: ReportIdentity, baseline: SpecificationIdentity, candidate: SpecificationIdentity, policy_version: UInt256String, changes: Sequence[TechnicalChange]) -> CompatibilityReport:
        reviewed = [CompatibilityChange(**item.model_dump(mode="python", exclude_unset=True), requiresReview=True) for item in changes]
        return build_report(identity=identity, baseline=baseline, candidate=candidate, strategy=self.name, policy_version=policy_version, changes=reviewed)
''', encoding='utf-8')
p = policy.read_text(encoding='utf-8-sig')
needle = '    (STRICT_STRATEGY_ID, 2): StrictCompatibilityStrategy,'
assert p.count(needle) == 1, 'Registry policy inatteso'
p = p.replace('from .strategies import (', 'from .strategies.review_all import ReviewAllChangesStrategy\nfrom .strategies import (')
p = p.replace(needle, needle + '\n    (compute_strategy_id("ReviewAllChangesStrategy"), 3): ReviewAllChangesStrategy,')
policy.write_text(p, encoding='utf-8')
# The report layer ALSO validates policy decisions. Extending only
# StrategyName and the policy registry is not sufficient.
report_file = base / 'report.py'
r = report_file.read_text(encoding='utf-8-sig')
old = '''        else:
            raise ReportGenerationError(
                "Unsupported strategy"
            )'''
new = '''        elif strategy == "ReviewAllChangesStrategy":
            expected = True

        else:
            raise ReportGenerationError(
                "Unsupported strategy"
            )'''
assert r.count(old) == 1, 'Unexpected report policy validation: no changes applied'
report_file.write_text(r.replace(old, new), encoding='utf-8')
# Test originale delle due strategie + caso nuovo.
test = Path('/tmp/test_d4_extension.py')
test.write_text('''import pytest
from backend.app.services.compatibility.policy import compute_strategy_id, select_compatibility_policy, UnsupportedCompatibilityPolicyError
from backend.app.schemas.compatibility import ReportIdentity, SpecificationIdentity, TechnicalChange
from backend.app.services.compatibility.report import serialize_report

def test_third_strategy_selected_and_applied():
    strategy_id = compute_strategy_id("ReviewAllChangesStrategy")
    selected = select_compatibility_policy(strategy_id, 3)
    assert selected.strategy.name == "ReviewAllChangesStrategy"
    assert selected.policy_version == "3"
    report = selected.strategy.evaluate(
        identity=ReportIdentity(reportVersion="1", apiId="0x" + "ab" * 32),
        baseline=SpecificationIdentity(version="1", openApiHash="0x" + "11" * 32),
        candidate=SpecificationIdentity(version="2", openApiHash="0x" + "22" * 32),
        policy_version="3",
        changes=[TechnicalChange(ruleId="NBC-11", type="modified", classification="NON_BREAKING", location="/info/description", description="Description updated")]
    )
    assert report.analysis.strategy == "ReviewAllChangesStrategy"
    assert report.analysis.hasBreaking is True
    assert report.changes[0].requiresReview is True
    artifact = serialize_report(report)
    assert len(artifact.report_hash) == 32
    assert artifact.size_bytes > 0

def test_new_policy_wrong_version_has_no_fallback():
    with pytest.raises(UnsupportedCompatibilityPolicyError):
        select_compatibility_policy(compute_strategy_id("ReviewAllChangesStrategy"), 2)
''', encoding='utf-8')
files = [schema, policy, strategy, report_file]
assert all(x.exists() for x in files)
cmd = [sys.executable, '-m', 'pytest', '-q', '--tb=short', '/app/backend/tests/test_compatibility_policy.py', '/app/backend/tests/test_compatibility_strategy.py', '/tmp/test_d4_extension.py']
completed = subprocess.run(cmd, text=True, capture_output=True)
out = completed.stdout + ('\n' + completed.stderr if completed.stderr else '')
Path('/output/d4-nfr04-tests.txt').write_text('D.4 v2 - strategy, registry, schema and report validation extension; no REST/Solidity edits\n' + out, encoding='utf-8')
print(out[-3500:])
print('PASS - D.4 third strategy, report serialization + regression' if completed.returncode == 0 else 'FAIL - D.4 (see docs/evidence/i14/d4-nfr04-tests.txt)')
sys.exit(completed.returncode)
'@ | Set-Content -Path $temp -Encoding utf8
try {
    & docker run --rm --network none --user 0:0 `
      --env 'PYTHONPATH=/app:/app/backend' `
      --mount "type=bind,source=$temp,target=/tmp/d4-run.py,readonly" `
      --mount "type=bind,source=$root/backend/tests,target=/app/backend/tests,readonly" `
      --mount "type=bind,source=$root/test-vectors,target=/app/test-vectors,readonly" `
      --mount "type=bind,source=$evidence,target=/output" `
      contractchain-backend:i14-validation python /tmp/d4-run.py
    $code = $LASTEXITCODE
    if ($code -ne 0) { throw "D.4 fallito (exit code $code). Vedere docs/evidence/i14/d4-nfr04-tests.txt" }
} finally { Remove-Item $temp -Force -ErrorAction SilentlyContinue }
