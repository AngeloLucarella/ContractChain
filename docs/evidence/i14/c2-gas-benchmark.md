# I-14.15 — Smart Contract Gas Benchmark

## Provenance
- Original activity: I-04.20
- Source: docs/PROGRESS.md
- Test: blockchain/test/APIGovernance.gas-invariants.test.ts
- Historical commit: 64fa88d
- Environment: local Hardhat
- Status: historical measurements reused; not re-executed in I-14

## Measurements

| Operation | Gas used | Test ceiling | Result |
|---|---:|---:|---|
| registerBaseline | 176415 | 500000 | PASS |
| createProposal Fast-Track | 481575 | 1000000 | PASS |
| createProposal Breaking | 678468 | 1000000 | PASS |
| submitObjection | 77203 | 300000 | PASS |
| finalizeProposal | 129606 | 500000 | PASS |
| setCompatibilityPolicy | 36499 | 200000 | PASS |

## Limitations
- Results originate from the earlier I-04.20 execution.
- The gas test covers a fixture with three registered consumers.
- Gas growth as the number of consumers varies has not been
  experimentally characterized by this benchmark.
- Measurements are not estimates of mainnet transaction costs.
- The test also covers lifecycle, policy and notary invariants.

## NFR-06 interpretation
Gas consumption has been measured for the principal governance
transactions. The performance thresholds for REST analysis and report
retrieval are assessed separately by I-14.14.
