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
- The backend may hold only the Notary signing key.
- The Deployment Gate must fail closed.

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

- docs/PROJECT_CONTEXT.md
- docs/REQUIREMENTS.md
- docs/ARCHITECTURE.md
- docs/PATTERNS.md
- docs/TECHNOLOGY_STACK.md
- docs/DEVELOPMENT_PLAN.md
- docs/PROGRESS.md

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
