# ContractChain

**A Blockchain-Based API Compatibility and Governance System**

ContractChain is a software platform designed to support API evolution and shared governance among independent organizations operating in a consortium.

The platform combines static OpenAPI compatibility analysis, EIP-712 attestations, blockchain-based optimistic governance, Git-based collaboration and runtime deployment authorization.

## Project Status

The ContractChain implementation has been integrated and demonstrated in a local development environment (Hardhat, Docker Compose, React/MetaMask, FastAPI, SQLite, GitHub and Mailpit).

The verified end-to-end demo covers OpenAPI compatibility checking, signed notarization, on-chain optimistic governance, Consumer objections, asynchronous GitHub/SMTP publication, fail-closed deployment authorization, and Blue/Green routing with rollback.

The demo requires a matching local blockchain deployment, database bootstrap, credentials and worker configuration. A fresh clone and `docker compose up` alone do not reproduce the recorded blockchain state. Final NFR benchmarks and a clean-machine bootstrap should be considered separately from the verified demo.

## Documentation

- [Application Domain and Challenges](docs/PROJECT_CONTEXT.md)
- [Quality Attributes and Requirements](docs/REQUIREMENTS.md)
- [Software Architecture](docs/ARCHITECTURE.md)
- [Architectural Patterns and Approaches](docs/PATTERNS.md)
- [Technology Stack](docs/TECHNOLOGY_STACK.md)
- [Interface Design](docs/design/)
- [High-Level Architecture](docs/diagrams/high_level_architecture/ContractChain_HLA.pdf)
- [Design Patterns Diagrams](docs/diagrams/design_patterns/)
- [Project Progress](docs/PROGRESS.md)
- [Verified End-to-End Demo (23 December 2026)](docs/DEMO_SESSION_2026-12-23.md)
- [Demo Environment and Recovery Guide](docs/DEMO_GUIDE.md)
- [Development Plan](docs/DEVELOPMENT_PLAN.md): da visionare per lo sviluppo dei componenti

## Development Environment

- Frontend: React, TypeScript, Vite, wagmi and viem.
- Backend: Python, FastAPI, Pydantic and SQLite.
- Blockchain: Solidity, Hardhat and OpenZeppelin.
- Deployment: Docker Compose and Nginx.
- Collaboration and notifications: GitHub and SMTP/Mailpit.

Refer to the [Installation Guide](Installation_Guide.txt) for the initial development environment setup.

## Project Structure

- `frontend/`: web application.
- `backend/`: backend application.
- `blockchain/`: smart contracts and blockchain tests.
- `docs/`: architecture, design specifications and project documentation.
