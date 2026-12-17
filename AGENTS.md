# ContractChain - Development Instructions

## Project Overview

ContractChain is a blockchain-based API compatibility and governance system for distributed organizations.

## Architectural Constraints

- Preserve the approved software architecture.
- Use React, TypeScript and Vite for the frontend.
- Use FastAPI and Pydantic for the backend.
- Preserve the Layered Architecture of the backend.
- Use Solidity, Hardhat 3 and OpenZeppelin.
- Store OpenAPI specifications and reports off-chain.
- Use SHA-256 for artifact integrity verification.
- Apply the Strategy Pattern to compatibility analysis.
- Implement Optimistic Governance with a time-bounded objection window.
- Never store organization wallet private keys in the backend.
- The only Ethereum private signing key held by the backend is the operational Notary signing key.
- Authenticate REST requests using administratively provisioned API keys associated with Ethereum addresses.
- Store only hashes of REST API keys. Never expose or commit plaintext credentials.
- Keep REST authentication separate from wallet-based blockchain transaction signing.
- Preserve the approved REST interfaces and request idempotency rules defined in docs/design/REST_API.md.
- Use Python's standard sqlite3 module without an ORM and preserve the schema, constraints and transaction boundaries in docs/design/DATABASE_SCHEMA.md.
- Store immutable canonical artifacts in the filesystem and verify their SHA-256 hashes before use. Store metadata and references in SQLite.
- Keep blockchain state authoritative; never use SQLite projections to authorize governance writes or deployment.
- Commit each completed REST analysis, its single attestation and its idempotency result atomically; do not renew attestations by reusing an existing analysis.
- Commit event logs, projections, persistent tasks and checkpoint atomically; execute external RPC, GitHub and SMTP calls outside SQLite write transactions.
- Publish specifications to the consortium Git repository only after on-chain bootstrap/admission. Never treat a GitHub merge or review as governance authorization.
- Preserve the notification snapshot and check the on-chain deadline and hasObjected before reminder delivery. Do not send obsolete opening or reminder notifications.
- Reconcile uncertain GitHub mutations; do not automatically retry SMTP operations with uncertain outcomes. Preserve the best-effort notification model.
- Follow docs/design/GIT_NOTIFIER.md for Git/SMTP workflows and the consolidated D-105 schema and REST status mapping.
- Integrate the Embedded Deployment Gate into the lifespan of each governed FastAPI service; require lifespan startup verification and fail closed on any invalid configuration, schema, RPC error or non-authorized release.
- Derive the release API ID using the approved provider/name ABI encoding. Check the configured release version and SHA-256 of the actual runtime OpenAPI schema directly against APIGovernance; use the shared canonicalization package and validated deployment manifest.
- Do not use SQLite, REST, GitHub, cached approvals or signing keys in the Gate. Never bypass it.
- Use distinct Docker Compose services for each demonstration release and manual Blue-Green deployment with Nginx OSS. Preserve the running release and active routing on failed candidate startup.
- Change Nginx routing only after successful Gate, readiness and smoke tests; preserve explicit version routes for incompatible consumers. Validate configuration, reload and verify HTTP routing; do not retry requests automatically across versions.
- Rollback is an operational routing/startup action, not a change to governance or Current Baseline. A restarted release must pass the Gate again.
- Follow docs/design/DEPLOYMENT_GATE.md; do not introduce Swarm, Kubernetes, automatic deployment from GitHub or Docker socket access in the backend.

## Development Rules

- Read the relevant documentation in docs/ before implementing a new component.
- Do not introduce new technologies without approval.
- Do not modify architectural decisions without approval.
- Implement one development task at a time.
- Write and execute tests for each implemented component.
- Explain unresolved design decisions before implementing them.
- Update docs/PROGRESS.md after completing a task.
- Never commit secrets, tokens or private keys.
- Do not downgrade Hardhat or force dependency updates.

## Reference Documents

### Architecture and Requirements

- docs/PROJECT_CONTEXT.md
- docs/REQUIREMENTS.md
- docs/ARCHITECTURE.md
- docs/PATTERNS.md
- docs/TECHNOLOGY_STACK.md

### Approved Interface Design

- docs/design/API_IDENTITY.md
- docs/design/CANONICALIZATION.md
- docs/design/COMPATIBILITY_CHECKER.md
- docs/design/GOVERNANCE_RULES.md
- docs/design/ATTESTATION.md
- docs/design/SMART_CONTRACT_INTERFACES.md
- docs/design/REST_API.md
- docs/design/DATABASE_SCHEMA.md
- docs/design/GIT_NOTIFIER.md
- docs/design/DEPLOYMENT_GATE.md

### Supporting Specifications

- docs/design/DATABASE_SCHEMA.sql
- docs/diagrams/high_level_architecture/ContractChain_HLA.txt
- docs/diagrams/database_schema/DATABASE_SCHEMA_ER.txt

### Project Management

- docs/DEVELOPMENT_PLAN.md
- docs/PROGRESS.md

Consult the relevant approved decisions before implementing a component. If specifications appear inconsistent, report the discrepancy before changing the approved design.

# Hardhat + viem project

## Project layout

```
contracts/        Solidity source files (*.sol) and unit tests (*.t.sol)
test/             TypeScript integration tests and Solidity unit tests (*.sol)
ignition/         Hardhat Ignition deployment modules
scripts/          Standalone scripts run with `hardhat run`
hardhat.config.ts
```

## Working in this project

When writing or modifying tests, configuring `hardhat.config.ts`, or interacting with the network from TypeScript, invoke the **`hardhat`** skill. It covers Solidity and TypeScript testing, how to choose between them, `forge-std` cheatcodes, the `network.create()` API, `networkHelpers`, and the compile-then-typecheck workflow. The skill itself points to the matching `hardhat-toolbox-*` skill for toolbox-specific guidance (clients, contract interaction, assertions).

## Docs

- Hardhat 3 — https://hardhat.org/llms.txt
- viem — https://viem.sh/llms.txt
