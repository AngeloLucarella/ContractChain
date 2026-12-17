# ContractChain

**A Blockchain-Based API Compatibility and Governance System**

ContractChain is a software platform designed to support API evolution and shared governance among independent organizations operating in a consortium.

The platform combines static OpenAPI compatibility analysis, EIP-712 attestations, blockchain-based optimistic governance, Git-based collaboration and runtime deployment authorization.

## Project Status

Architectural Design and Interface Design have been completed. The implementation and integration phases are pending.

The current repository contains the project specifications and the initial development environment.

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
