# ContractChain

**A Blockchain-Based API Compatibility and Governance System**

ContractChain è una piattaforma progettata per supportare l'evoluzione delle API e la governance condivisa tra organizzazioni indipendenti che operano all'interno di un consorzio.

La piattaforma combina l'analisi statica della compatibilità OpenAPI, attestazioni basate sullo standard EIP-712, una governance di tipo "optimistic" basata su blockchain, collaborazione tramite Git e autorizzazione al deployment in fase di runtime.

## Stato del progetto

La demo end-to-end verificata comprende: verifica della compatibilità OpenAPI, notarizzazione tramite firme digitali, governance "optimistic" on-chain, gestione delle obiezioni da parte dei consumer, pubblicazione asincrona su GitHub/SMTP, autorizzazione al deployment con logica "fail-closed" (blocco in caso di errore) e routing di tipo Blue/Green con possibilità di rollback.

La demo richiede una configurazione specifica che include una blockchain locale, l'inizializzazione del database, le credenziali di accesso e la configurazione dei worker. La semplice clonazione del repository seguita dal comando `docker compose up` non è sufficiente a riprodurre lo stato della blockchain registrato nella demo. I benchmark finali sui requisiti non funzionali (NFR) e la procedura di avvio su un sistema pulito (clean-machine bootstrap) devono essere considerati separatamente rispetto alla demo verificata.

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
