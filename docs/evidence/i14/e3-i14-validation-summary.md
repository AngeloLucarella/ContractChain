# I-14 â€” Experimental validation and evidence summary

Date: 2026-12-23. Scope: isolated worktree `test/i14-validation`; original main demo unchanged.

## Benchmark results

| Check | Workload | Result | Interpretation |
|---|---|---|---|
| C.1 Compatibility analysis REST | 100 requests, 50 OpenAPI operations, concurrency 5 | P95 1714.92 ms | PASS: under 2000 ms |
| C.1 REST report retrieval | 100 requests, concurrency 5 | P95 68.63 ms | PASS: under 1000 ms |
| C.2 Governance gas | Six historical operations, local Hardhat | See c2-gas-benchmark.md | Measurements reused from I-04.20 |
| C.3 Deployment Gate verification | 30 positive startup checks, real isolated RPC | P50 20.50 ms; P95 32.20 ms; max 39.72 ms | PASS; application Gate verification only |

## NFR traceability

NFR-01 through NFR-09: PASS within their tested scope, per `d1-nfr-traceability.csv`.
- NFR-01: tampering, hashes, signatures and runtime OpenAPI Gate rejection.
- NFR-02: proposal/objection/finalization trace in on-chain records, Listener and SQLite.
- NFR-03: organizational signing separated from notary; unauthorized, notary and authorized Consumer objection tests.
- NFR-04: temporary third Strategy integration; existing REST endpoints and Solidity unchanged.
- NFR-05: 80/80 valid requests to v1 via unchanged Nginx routing during rejected v2 startup.
- NFR-06: C.1 REST latency thresholds plus historical gas measurements.
- NFR-07: independent automated backend/blockchain tests.
- NFR-08: permissionless finalization after deadline with an unrelated wallet.
- NFR-09: candidate startup blocked when RPC unavailable; previous release remains responsive; explicit restart succeeds after connectivity restored.

## Regression E.1

PASS for Python pytest, Hardhat Node.js, frontend npm ci, frontend npm test and frontend npm build. Source: `e1-regression-summary.json` and corresponding logs.

## Limitations and unresolved closure activities

1. Results apply to isolated/local experimental conditions, not production SLAs.
2. Gas scaling as Consumer count increases is not systematically characterized.
3. NFR-04 temporary Strategy requires report/schema/policy updates; no permanent third strategy was shipped.
4. Demo proposal #3 finalization/PR and specific `merge_commit_sha` fallback remain subject to distinct verification.
5. Sensitive-content audit, selective staging and git review must precede any commit/merge.

## Evidence index
- **C1_REST**: `i14-rest-benchmark.json`
- **C2_GAS**: `c2-gas-benchmark.md`
- **C3_GATE**: `c3-gate-startup.json`
- **D1_MATRIX**: `d1-nfr-traceability.csv`
- **D2_PYTHON**: `d2-python-tests.txt`
- **D3_NOTARY**: `d3-notary-objection.txt`
- **D4_STRATEGY**: `d4-nfr04-tests.txt`
- **D5_CONTINUITY**: `d5-continuity.json`
- **D7_FAIL_CLOSED**: `d7-rpc-failclosed.json`
- **E1_REGRESSION**: `e1-regression-summary.json`
- **E2_AUDIT**: `e2-repository-audit.json`
