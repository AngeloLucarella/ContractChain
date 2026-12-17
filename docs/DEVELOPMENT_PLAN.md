# DEVELOPMENT PLAN

The original development timeline is documented in the [Development Plan Gantt Diagram](diagrams/Development_Plan_Gantt.svg).

The initial schedule was revised following the refinement and consolidation of the Architectural Design and Interface Design phases.

The following implementation roadmap defines the development tasks, their dependencies, the implementation milestones and the criteria for their completion.

The actual project progress is documented in [PROGRESS.md](PROGRESS.md).

## Implementation Roadmap & Component Dependencies Map

La roadmap identifica i componenti da implementare e le relative specifiche progettuali di riferimento. L'ordine dei task tiene conto delle dipendenze implementative, consentendo lo sviluppo parallelo dei componenti indipendenti.

La mappa seguente rappresenta le dipendenze tra i task. Le frecce continue indicano le principali dipendenze implementative, mentre quelle tratteggiate identificano dipendenze di integrazione. Il diagramma non rappresenta le comunicazioni runtime tra componenti.

| Task | Componente | Attività principale | Specifiche di riferimento
|---|---|---|---|
| I-01 | Shared OpenAPI Package | Parsing, validazione, canonicalizzazione e SHA-256 | [CANONICALIZATION.md](design/CANONICALIZATION.md) - D-07–D-13 |
| I-02 | Compatibility Checker | Strategy Pattern, regole di compatibilità e generazione dei report | [COMPATIBILITY_CHECKER.md](design/COMPATIBILITY_CHECKER.md) [CANONICALIZATION.md](design/CANONICALIZATION.md) - D-14–D-23 Il Checker opera su specifiche validate e canonicalizzate |
| I-03 | Consumer Dependency Registry | Registrazione e gestione delle dipendenze on-chain | [SMART_CONTRACT_INTERFACES.md](design/SMART_CONTRACT_INTERFACES.md), [GOVERNANCE_RULES.md](design/GOVERNANCE_RULES.md) - D-24, D-25, D-46, D-47, D-50 |
| I-04 | API Governance	| Baseline, ammissione delle proposte, opposizioni, finalizzazione e autorizzazioni | [API_IDENTITY.md](design/API_IDENTITY.md), [SMART_CONTRACT_INTERFACES.md](design/SMART_CONTRACT_INTERFACES.md), [GOVERNANCE_RULES.md](design/GOVERNANCE_RULES.md) [ATTESTATION.md](design/ATTESTATION.md) - D-01–D-06, D-24–D-59 |
| I-05 | Notary Engine | Generazione e firma delle attestazioni EIP-712 | [ATTESTATION.md](design/ATTESTATION.md) - D-36–D-45 |
| I-06 | Persistence Layer | SQLite, migrazioni, Repository e Artifact Storage | [DATABASE_SCHEMA.md](design/DATABASE_SCHEMA.md), [DATABASE_SCHEMA.sql](design/DATABASE_SCHEMA.sql) - D-77–D-91, D-105 |
| I-07 | Blockchain Adapter | Comunicazione tra backend e smart contract | [SMART_CONTRACT_INTERFACES.md](design/SMART_CONTRACT_INTERFACES.md) [API_IDENTITY.md](design/API_IDENTITY.md) [GOVERNANCE_RULES.md](design/GOVERNANCE_RULES.md) - D-46–D-59 Identità delle API e interpretazione dello stato on-chain |
| I-08 | REST API | Endpoint FastAPI, autenticazione e idempotenza | [REST_API.md](design/REST_API.md) [API_IDENTITY.md](design/API_IDENTITY.md) [DATABASE_SCHEMA.md](design/DATABASE_SCHEMA.md) - D-62–D-76 Gestione delle versioni, persistenza e idempotenza |
| I-09 | Blockchain Event Listener | Event Dispatcher, checkpoint e Transactional Outbox | [SMART_CONTRACT_INTERFACES.md](design/SMART_CONTRACT_INTERFACES.md), [DATABASE_SCHEMA.md](design/DATABASE_SCHEMA.md) [GIT_NOTIFIER.md](design/GIT_NOTIFIER.md) - D-60, D-88, D-90, D-102 è definita in questo documento |
| I-10 | Git \& Notifier | Pubblicazione GitHub, pull request, notifiche e reminder | [GIT_NOTIFIER.md](design/GIT_NOTIFIER.md) - D-92–D-106 |
| I-11 | Frontend | React, dashboard di governance e integrazione MetaMask | [REST_API.md](design/REST_API.md) [GOVERNANCE_RULES.md](design/GOVERNANCE_RULES.md) [SMART_CONTRACT_INTERFACES.md](design/SMART_CONTRACT_INTERFACES.md) [ATTESTATION.md](design/ATTESTATION.md) - Interfacce REST, ABI e firma client-side. Gestione delle attestazioni utilizzate nelle transazioni |
| I-12 | Deployment Gate | Verifica delle autorizzazioni e controllo dello startup | [DEPLOYMENT_GATE.md](design/DEPLOYMENT_GATE.md) [CANONICALIZATION.md](design/CANONICALIZATION.md) [API_IDENTITY.md](design/API_IDENTITY.md) - D-107–D-115, D-120 Calcolo dell'hash runtime e derivazione di apiId |
| I-13 | Demo Services \& Infrastructure | Order Service, Payment Service, Docker Compose e Nginx | [DEPLOYMENT_GATE.md](design/DEPLOYMENT_GATE.md) - D-116–D-121 |
| I-14 | Integration \& Testing | Test end-to-end, scenari dimostrativi e misurazione degli NFR | [REQUIREMENTS.md](REQUIREMENTS.md) e specifiche di Interface Design - NFR-01–NFR-09 |

 

I riferimenti alle decisioni sono orientativi e non esclusivi: uno stesso task può concorrere all'implementazione di più decisioni.

```mermaid
flowchart TD
    A["I-01 Shared OpenAPI Package"]
    B["I-02 Compatibility Checker"]
    C["I-03 Consumer Dependency Registry"]
    D["I-04 API Governance"]
    E["I-05 Notary Engine"]
    F["I-06 Persistence Layer"]
    G["I-07 Blockchain Adapter"]
    H["I-08 REST API"]
    I["I-09 Event Listener & Outbox"]
    J["I-10 Git & Notifier"]
    K["I-11 Frontend"]
    L["I-12 Deployment Gate"]
    M["I-13 Demo Services & Infrastructure"]
    N["I-14 Integration & Testing"]

    A --> B
    A --> F
    B --> E
    B --> H

    C --> D
    D --> E
    D --> G

    G -. Integration .-> E

    E --> H
    F --> H
    G --> H

    F --> I
    G --> I

    I --> J
    F --> J
    G --> J
    A --> J

    H --> K
    D --> K
    I --> K

    A --> L
    D --> L

    L --> M

    K --> N
    J --> N
    M --> N
    H --> N
```

Il completamento di un singolo task non implica automaticamente il soddisfacimento dei requisiti non funzionali end-to-end, che saranno verificati durante la fase di Integration & Testing.

## Implementation Milestones

Le milestone identificano risultati intermedi verificabili, senza impedire lo sviluppo parallelo dei componenti indipendenti.

| Milestone | Denominazione | Task | Risultato atteso |
|---|---|---|---|
| M-01 | Core Foundations | I-01–I-04 | Canonicalizzazione, analisi di compatibilità e governance on-chain implementate e testate indipendentemente. |
| M-02 | Core Backend Integration | I-05–I-08 | Backend operativo, persistenza, attestazioni EIP-712 e integrazione blockchain. |
| M-03 | Governance Collaboration | I-09–I-11 | Gestione degli eventi, pubblicazioni GitHub, notifiche e interfaccia utente. |
| M-04 | Runtime Deployment | I-12–I-13 | Deployment Gate, microservizi dimostrativi e Blue-Green Deployment. |
| M-05 | System Validation | I-14 | Integrazione complessiva, scenari dimostrativi, benchmark e validazione degli NFR. |

## Implementation Methodology

In accordo con le regole definite in [AGENTS.md](../AGENTS.md), ciascun task implementativo segue le seguenti attività:

1. Consultazione delle specifiche progettuali approvate.
2. Definizione della struttura delle classi e dei file sorgente.
3. Implementazione del componente.
4. Scrittura ed esecuzione dei test.
5. Verifica della conformità alle decisioni architetturali.
6. Revisione del codice.
7. Commit e aggiornamento di PROGRESS.md.

## Definition of Done
Un task implementativo può essere considerato completato quando sono soddisfatte le seguenti condizioni:

- Il componente è stato implementato secondo le specifiche progettuali approvate.
- Le interfacce e le responsabilità architetturali sono state rispettate.
- I test unitari e gli eventuali test di integrazione pertinenti sono stati implementati ed eseguiti con successo.
- Il codice è stato sottoposto a revisione.
- Non sono presenti regressioni note rispetto ai componenti precedentemente implementati.
- Le eventuali decisioni implementative aggiuntive e le limitazioni riscontrate sono state documentate.
- Il codice sorgente e i relativi test sono stati versionati nella repository.
- Il registro `PROGRESS.md` è stato aggiornato.

## Work Organization

La fase di implementazione segue un approccio Agile e Iterative, organizzato in task incrementali e milestone verificabili.

I componenti privi di dipendenze implementative reciproche possono essere sviluppati parallelamente dai membri del team, nel rispetto delle interfacce e delle decisioni progettuali approvate.

Lo sviluppo avviene mediante feature branch dedicati ai singoli task. L'integrazione nel branch principale avviene dopo il completamento delle verifiche previste dalla Definition of Done e la revisione del codice.

Eventuali modifiche alle decisioni architetturali devono essere preventivamente discusse e approvate dal team, aggiornando i documenti interessati e, ove necessario, gli Architectural Decision Records (ADR).