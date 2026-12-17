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

## Macro-tasks Splits

Questa sezione identifica tutte le macro e sub-task da implementare. L'ID generico di una macro-task è, per esempio, "I-01", la sub-task di conseguenza è indicata come "I-01.1". Per semplicità nella tabella sono indicate solamente le numerazioni in riferimento alle sub-task. Come sottotitolo di ogni suddivisione è indicato lo sviluppatore di riferimento.

### I-01 — Shared OpenAPI Package - Angelo

*Riferimento*: [CANONICALIZATION.md](docs/design/CANONICALIZATION.md) — D-07-D-13.

| Sub-Task | Activity |
|---|---|
| I-01.1 | Implementazione del parser JSON/YAML, gestione dei duplicati, tipi ammessi, precisione numerica e strutture cicliche |
| I-01.2 | Implementazione del Validator OpenAPI 3.1.x, restrizioni sui riferimenti e risoluzione dei JSON Pointer interni |
| I-01.3 | Implementazione del Canonicalizer JSON deterministico in UTF-8 |
| I-01.4 | Implementazione delle funzioni di hashing SHA-256 per specifiche e report |
| I-01.5 | Definizione delle interfacce pubbliche, packaging e dipendenze condivise |
| I-01.6 | Test unitari, golden tests e verifica della riproducibilità Windows/Linux |

*Deliverable*: package contractchain_openapi installabile e riutilizzabile dal backend e dal Deployment Gate.
*Dipendenze*: nessun altro macro-task.

### I-02 — Compatibility Checker - Angelo

*Riferimento*: [COMPATIBILITY_CHECKER.md](docs/design/COMPATIBILITY_CHECKER.md) — D-14–D-23.

| Sub-Task | Activity |
|---|---|
| I-02.1 | Definizione dei modelli Pydantic per modifiche, classificazioni e Compatibility Report |
| I-02.2 | Implementazione dell'interfaccia astratta CompatibilityStrategy |
| I-02.3 | Implementazione del Reference Resolver con gestione dei riferimenti ricorsivi |
| I-02.4 | Implementazione dello Structural Comparator |
| I-02.5 | Regole di compatibilità relative a path e operazioni HTTP |
| I-02.6 | Regole relative ai parametri effettivi delle operazioni |
| I-02.7 | Regole relative a request body, proprietà, tipi, enum e media type |
| I-02.8 | Regole relative a response, status code, proprietà e garanzie di output |
| I-02.9 | Gestione delle modifiche ai metadati e delle modifiche UNKNOWN |
| I-02.10 | Implementazione di BackwardCompatibilityStrategy |
| I-02.11 | Implementazione di StrictCompatibilityStrategy |
| I-02.12 | Implementazione del Context CompatibilityChecker e della dependency injection |
| I-02.13 | Generazione deterministica del report, requiresReview, hasBreaking e reportHash |
| I-02.14 | Test delle 20 breaking rules, delle 12 non-breaking rules, delle strategie e benchmark preliminari |

```text
compatibility/
├── __init__.py
├── checker.py
├── comparator.py
├── reference_resolver.py
├── strategies/
│   ├── __init__.py
│   ├── base.py
│   ├── backward.py
│   └── strict.py
└── rules/
    ├── __init__.py
    ├── operations.py
    ├── parameters.py
    ├── request_body.py
    └── responses.py
```
*Deliverable*: motore di analisi indipendente dalla blockchain e dalla persistenza, verificabile mediante pytest.

*Dipendenze*: I-01.

### I-03 — Consumer Dependency Registry - Alessandro

*Riferimenti*: [SMART_CONTRACT_INTERFACES.md](docs/design/SMART_CONTRACT_INTERFACES.md), [GOVERNANCE_RULES.md](docs/design/GOVERNANCE_RULES.md).

| Sub-Task | Activity |
|---|---|
| I-03.1 | Definizione delle interfacce Solidity IAPIGovernance e IConsumerDependencyRegistry |
| I-03.2 | Implementazione del contratto ConsumerDependencyRegistry |
| I-03.3 | Implementazione del controllo amministrativo mediante OpenZeppelin AccessControl |
| I-03.4 | Implementazione del One-Time Binding con API Governance |
| I-03.5 | Implementazione della struttura EnumerableSet.AddressSet per API |
| I-03.6 | Implementazione di registerConsumer() e removeConsumer() |
| I-03.7 | Implementazione delle funzioni di membership, enumerazione e cardinalità |
| I-03.8 | Definizione degli eventi e dei custom errors |
| I-03.9 | Test Hardhat su accessi, duplicati, binding e gestione delle dipendenze |

*Deliverable*: smart contract Registry conforme al catalogo ABI approvato.
*Dipendenze*: nessun altro macro-task per l'implementazione isolata; integrazione con I-04 per il binding effettivo.

### I-04 — API Governance - Alessandro

*Riferimenti*: [API_IDENTITY.md](docs/design/API_IDENTITY.md), [GOVERNANCE_RULES.md](docs/design/GOVERNANCE_RULES.md), [ATTESTATION.md](docs/design/ATTESTATION.md), [SMART_CONTRACT_INTERFACES.md](docs/design/SMART_CONTRACT_INTERFACES.md).

| Sub-Task | Activity |
|---|---|
| I-04.1 | Definizione delle strutture Solidity, enumerazioni, mapping e interfacce |
| I-04.2 | Implementazione dei ruoli amministrativi e della configurazione iniziale |
| I-04.3 | Validazione dello slug e derivazione di apiId tramite Keccak-256 e ABI encoding |
| I-04.4 | Implementazione di registerBaseline() e autorizzazione iniziale della v1 |
| I-04.5 | Gestione del versionamento e della Current Baseline |
| I-04.6 | Implementazione della politica di compatibilità autorizzata e versionata |
| I-04.7 | Gestione delle chiavi notarili Active, Standby e Retired |
| I-04.8 | Implementazione della struttura Attestation e della verifica EIP-712 |
| I-04.9 | Verifica delle condizioni di ammissione e replay protection mediante nonce |
| I-04.10 | Implementazione di createProposal() e assegnazione del proposalId |
| I-04.11 | Implementazione del Fast-Track Approval |
| I-04.12 | Inizializzazione dello stato Pending, snapshot, soglia e deadline |
| I-04.13 | Implementazione di submitObjection() e controllo dell'eleggibilità |
| I-04.14 | Implementazione di finalizeProposal() permissionless |
| I-04.15 | Gestione delle Authorized Releases e implementazione di isReleaseAuthorized() |
| I-04.16 | Implementazione delle interfacce di lettura |
| I-04.17 | Implementazione degli eventi Solidity e dei custom errors |
| I-04.18 | Test unitari e di integrazione Registry–Governance |
| I-04.19 | Script di deployment, generazione delle ABI e del manifest pubblico |
| I-04.20 | Misurazione preliminare del gas e verifica degli invarianti |

*Deliverable*: governance on-chain completa, utilizzabile e testata attraverso Hardhat.
*Dipendenze*: I-03. La verifica di interoperabilità delle attestazioni richiederà anche I-05.

### I-05 — Notary Engine - Angelo

*Riferimento*: [ATTESTATION.md](docs/design/ATTESTATION.md) — D-36–D-45.

| Sub-Task | Activity |
|---|---|
| I-05.1 | Definizione del modello tipizzato dei dodici campi dell'attestazione |
| I-05.2 | Definizione del dominio EIP-712 e dei tipi dei dati firmati |
| I-05.3 | Implementazione della generazione del nonce crittografico |
| I-05.4 | Calcolo di expiresAt sulla base del timestamp blockchain |
| I-05.5 | Gestione sicura della chiave notarile operativa |
| I-05.6 | Verifica della corrispondenza tra firmatario locale e Active Notary on-chain |
| I-05.7 | Implementazione della firma tramite eth-account |
| I-05.8 | Calcolo dell'attestation digest e recupero del firmatario |
| I-05.9 | Gestione degli errori di notarizzazione e delle condizioni che impediscono la firma |
| I-05.10 | Golden Test Vector EIP-712 e test di interoperabilità Python–Solidity |

*Deliverable*: componente che produce attestazioni firmate verificabili dal Governance Smart Contract.
*Dipendenze*: I-02, I-04; I-07 per l'integrazione con le informazioni blockchain. La firma isolata può essere sviluppata anticipatamente.

### I-06 — Persistence Layer - Angelo

*Riferimenti*: [DATABASE_SCHEMA.md](docs/design/DATABASE_SCHEMA.md), [DATABASE_SCHEMA.sql](docs/design/DATABASE_SCHEMA.sql) — D-77–D-91, D-105.

| Sub-Task | Activity |
|---|---|
| I-06.1 | Configurazione SQLite, connessioni, WAL, foreign key e transazioni |
| I-06.2 | Sistema di migrazioni numerate e applicazione dello schema SQL delle 21 tabelle |
| I-06.3 | Gestione del contesto di deployment e separazione degli ambienti |
| I-06.4 | Repository delle organizzazioni, credenziali API Key e contatti |
| I-06.5 | Implementazione dell'Artifact Storage content-addressed |
| I-06.6 | Verifica di integrità, scrittura atomica e recupero degli artefatti |
| I-06.7 | Repository delle preparazioni delle baseline |
| I-06.8 | AnalysisRepository e AttestationRepository |
| I-06.9 | Repository delle proiezioni di governance e correlazione delle attestazioni |
| I-06.10 | Repository degli eventi blockchain e dei checkpoint |
| I-06.11 | IdempotencyRepository con fingerprint, riserva, fencing token e recovery |
| I-06.12 | Repository delle attività Outbox, pubblicazioni Git e notifiche |
| I-06.13 | Coordinamento delle transazioni da parte del livello applicativo |
| I-06.14 | Procedure di backup, recovery e controllo dell'integrità |
| I-06.15 | Test di persistenza, vincoli SQL, concorrenza, rollback e deduplicazione |

*Deliverable*: livello di persistenza completo mediante sqlite3 e filesystem, senza ORM.
*Dipendenze*: I-01 per la gestione degli artefatti canonici.

### I-07 — Blockchain Adapter - Alessandro

*Riferimenti*: [SMART_CONTRACT_INTERFACES.md](docs/design/SMART_CONTRACT_INTERFACES.md), [API_IDENTITY.md](docs/design/API_IDENTITY.md), [GOVERNANCE_RULES.md](docs/design/GOVERNANCE_RULES.md).

| Sub-Task | Activity |
|---|---|
| I-07.1 | Configurazione di web3.py, connessione RPC e timeout |
| I-07.2 | Caricamento delle ABI e degli indirizzi dal manifest |
| I-07.3 | Verifica del contesto blockchain e delle istanze dei contratti |
| I-07.4 | Definizione della Blockchain Access Interface |
| I-07.5 | Lettura di API, baseline, versioni e release autorizzate |
| I-07.6 | Lettura di Consumer, proposte, snapshot e opposizioni |
| I-07.7 | Lettura coerente della Compatibility Policy e della configurazione notarile |
| I-07.8 | Recupero dei log e delle informazioni temporali blockchain |
| I-07.9 | Conversione dei risultati Solidity nei modelli applicativi Python |
| I-07.10 | Gestione degli errori RPC, revert e risposte non valide |
| I-07.11 | Test con mock RPC e integrazione con il nodo Hardhat |

*Deliverable*: interfaccia Python read-only verso i contratti, senza gestione delle chiavi private delle organizzazioni.
*Dipendenze*: I-03, I-04.

### I-08 — REST API - Angelo

*Riferimento*: [REST_API.md](docs/design/REST_API.md) — D-62–D-76.

| Sub-Task | Activity |
|---|---|
| I-08.1 | Creazione dell'applicazione FastAPI, configurazione e organizzazione Layered |
| I-08.2 | Definizione dei modelli Pydantic e dei tipi condivisi |
| I-08.3 | Provisioning amministrativo delle credenziali e associazione agli indirizzi Ethereum |
| I-08.4 | Autenticazione Bearer API Key e autorizzazione per risorsa |
| I-08.5 | Implementazione del middleware e delle dipendenze per il controllo degli accessi |
| I-08.6 | Implementazione del workflow di preparazione della baseline |
| I-08.7 | Implementazione dell'API Contract Manager |
| I-08.8 | Coordinamento della pipeline upload, validazione, analisi, notarizzazione e persistenza |
| I-08.9 | Implementazione dell'idempotenza delle richieste di creazione |
| I-08.10 | Endpoint di recupero delle analisi e delle attestazioni |
| I-08.11 | Endpoint di recupero e verifica degli artefatti canonici |
| I-08.12 | Endpoint di consultazione della governance on-chain |
| I-08.13 | Endpoint di consultazione dello storico e delle proiezioni SQLite |
| I-08.14 | Endpoint relativi allo stato delle pubblicazioni e delle notifiche |
| I-08.15 | Paginazione, error handling, limiti degli input e sicurezza |
| I-08.16 | Documentazione Swagger/OpenAPI e test dei 23 endpoint previsti |

Gli endpoint di consultazione dipendenti dalle proiezioni e dal Notifier potranno essere completati e verificati progressivamente dopo I-09 e I-10.

*Deliverable*: backend REST operativo, conforme al catalogo delle interfacce.
*Dipendenze*: I-01, I-02, I-05, I-06, I-07; I-09 e I-10 per la validazione completa delle funzionalità asincrone.

### I-09 — Blockchain Event Listener - Alessandro

*Riferimenti*: [SMART_CONTRACT_INTERFACES.md](docs/design/SMART_CONTRACT_INTERFACES.md), [DATABASE_SCHEMA.md](docs/design/DATABASE_SCHEMA.md), [GIT_NOTIFIER.md](docs/design/GIT_NOTIFIER.md).

| Sub-Task | Activity |
|---|---|
| I-09.1 | Implementazione del polling periodico HTTP JSON-RPC |
| I-09.2 | Recupero e decodifica dei log dei due smart contract |
| I-09.3 | Gestione del checkpoint e verifica dell'hash del blocco |
| I-09.4 | Ordinamento deterministico e deduplicazione degli eventi |
| I-09.5 | Implementazione dell'Event Dispatcher |
| I-09.6 | Implementazione degli Event Handler per registrazione API e release |
| I-09.7 | Implementazione degli handler delle dipendenze Consumer |
| I-09.8 | Implementazione degli handler di proposta, opposizione e finalizzazione |
| I-09.9 | Aggiornamento delle proiezioni e correlazione delle attestazioni |
| I-09.10 | Registrazione delle cinque tipologie di task nell'Outbox |
| I-09.11 | Gestione atomica di eventi, proiezioni, Outbox e checkpoint |
| I-09.12 | Recovery dopo interruzioni, reset blockchain ed errori di elaborazione |
| I-09.13 | Test di ordinamento, idempotenza, transazioni e ripresa dopo arresto |

*Deliverable*: sincronizzazione affidabile tra blockchain e stato off-chain, senza esecuzione diretta di operazioni GitHub o SMTP.
*Dipendenze*: I-06, I-07.

### I-10 — Git & Notifier - Angelo

*Riferimento*: [GIT_NOTIFIER.md](docs/design/GIT_NOTIFIER.md) — D-92–D-106.

| Sub-Task | Activity |
|---|---|
| I-10.1 | Configurazione della repository consortile separata e dei permessi GitHub |
| I-10.2 | Implementazione del client GitHub REST API mediante HTTPX |
| I-10.3 | Definizione del namespace degli artefatti e del naming di branch e commit |
| I-10.4 | Pubblicazione della baseline iniziale su main |
| I-10.5 | Pubblicazione delle specifiche candidate e verifica della loro integrità |
| I-10.6 | Creazione delle Pull Request per le proposte ammesse |
| I-10.7 | Merge delle proposte Approved e chiusura delle proposte Rejected |
| I-10.8 | Riconciliazione dello stato remoto e gestione degli esiti GitHub incerti |
| I-10.9 | Implementazione del Notification Worker e del claim atomico delle attività |
| I-10.10 | Materializzazione delle notifiche iniziali a partire dallo snapshot |
| I-10.11 | Pianificazione dei reminder secondo il tempo blockchain |
| I-10.12 | Implementazione del Notification Service SMTP e dei contenuti delle email |
| I-10.13 | Verifica dell'eleggibilità e cancellazione degli avvisi obsoleti |
| I-10.14 | Implementazione di retry, exponential backoff e gestione dei fallimenti |
| I-10.15 | Recovery delle attività dopo arresti e gestione degli esiti SMTP ambigui |
| I-10.16 | Aggiornamento degli stati di pubblicazione e notifica per la consultazione REST |
| I-10.17 | Test con mock GitHub, repository di prova e Mailpit |

*Deliverable*: sistema asincrono di pubblicazione e notifica basato sul Transactional Outbox Pattern.
*Dipendenze*: I-01, I-06, I-07, I-09.

### I-11 — Frontend - Alessandro
*Riferimenti*: [REST_API.md](docs/design/REST_API.md), [GOVERNANCE_RULES.md](docs/design/GOVERNANCE_RULES.md), [SMART_CONTRACT_INTERFACES.md](docs/design/SMART_CONTRACT_INTERFACES.md), [ATTESTATION.md](docs/design/ATTESTATION.md).

| Sub-Task | Activity |
|---|---|
| I-11.1 | Definizione della struttura React, componenti, pagine e navigazione |
| I-11.2 | Configurazione di wagmi, viem e TanStack React Query |
| I-11.3 | Connessione MetaMask e verifica della rete blockchain |
| I-11.4 | Gestione dell'autenticazione REST e verifica della corrispondenza wallet/identità |
| I-11.5 | Implementazione del client REST tipizzato |
| I-11.6 | Dashboard amministrativa per bootstrap, dipendenze, politiche e gestione notarile |
| I-11.7 | Dashboard Provider e visualizzazione delle API |
| I-11.8 | Upload delle specifiche OpenAPI e richiesta di analisi |
| I-11.9 | Visualizzazione del Compatibility Report e dei risultati della strategia |
| I-11.10 | Creazione delle proposte tramite firma client-side |
| I-11.11 | Dashboard Consumer e consultazione delle proposte |
| I-11.12 | Presentazione delle opposizioni e visualizzazione della deadline |
| I-11.13 | Finalizzazione permissionless delle proposte |
| I-11.14 | Consultazione dello storico, delle release autorizzate e degli stati |
| I-11.15 | Visualizzazione delle Pull Request e degli stati delle notifiche |
| I-11.16 | Gestione delle transazioni, receipt, revert, loading ed errori |
| I-11.17 | Test dei componenti, delle interazioni e verifica dei principali workflow |

*Deliverable*: interfaccia completa per Administrator, Provider e Consumer.
*Dipendenze*: I-04, I-08; I-09 e I-10 per la verifica delle funzionalità di consultazione complete.

### I-12 — Deployment Gate - Alessandro

*Riferimenti*: [DEPLOYMENT_GATE.md](docs/design/DEPLOYMENT_GATE.md), [CANONICALIZATION.md](docs/design/CANONICALIZATION.md), [API_IDENTITY.md](docs/design/API_IDENTITY.md).

| Sub-Task | Activity |
|---|---|
| I-12.1 | Creazione del package condiviso contractchain_gate |
| I-12.2 | Validazione della configurazione e dell'identità della release |
| I-12.3 | Derivazione locale di apiId |
| I-12.4 | Integrazione con la libreria OpenAPI condivisa |
| I-12.5 | Generazione della specifica runtime tramite app.openapi() |
| I-12.6 | Validazione, canonicalizzazione e calcolo di runtimeHash |
| I-12.7 | Implementazione dell'adapter blockchain indipendente dal backend |
| I-12.8 | Verifica del manifest e del contesto di deployment |
| I-12.9 | Verifica della tripla API, versione e hash mediante isReleaseAuthorized() |
| I-12.10 | Implementazione del Fail-Fast Startup Guard nel lifespan FastAPI |
| I-12.11 | Gestione dei timeout RPC, del budget complessivo e del comportamento Fail-Closed |
| I-12.12 | Gestione della readiness, logging ed errori strutturati |
| I-12.13 | Test di autorizzazione, manomissione, timeout e indisponibilità RPC |
| I-12.14 | Packaging e verifica del riutilizzo nelle release dei microservizi |

*Deliverable*: libreria Embedded Gate indipendente da backend, SQLite, GitHub e SMTP.
*Dipendenze*: I-01, I-04.

### I-13 — Demo Services & Infrastructure - Alessandro

*Riferimento*: [DEPLOYMENT_GATE.md](docs/design/DEPLOYMENT_GATE.md) — D-116–D-121.

| Sub-Task | Activity |
|---|---|
| I-13.1 | Implementazione del Payment Service v1 |
| I-13.2 | Implementazione del Payment Service v2 con scenario breaking change |
| I-13.3 | Implementazione dell'Order Service come Consumer |
| I-13.4 | Integrazione del Gate nelle due release Payment |
| I-13.5 | Generazione delle specifiche OpenAPI dimostrative |
| I-13.6 | Creazione dei Dockerfile dei componenti |
| I-13.7 | Estensione di Docker Compose per l'intero sistema |
| I-13.8 | Configurazione delle reti Docker e delle dipendenze infrastrutturali |
| I-13.9 | Configurazione Nginx per il routing iniziale verso Blue |
| I-13.10 | Configurazione del routing esplicito per versione |
| I-13.11 | Procedura manuale di startup Green, readiness e smoke test |
| I-13.12 | Procedura di cutover, coesistenza e rollback |
| I-13.13 | Script di bootstrap dell'ambiente dimostrativo |
| I-13.14 | Test dell'infrastruttura, delle reti e della continuità operativa |
| I-13.15 | Aggiornamento della guida di installazione e di esecuzione della demo |

Angelo contribuirà alla configurazione del container backend, delle sue dipendenze e della persistenza, mentre Alessandro rimarrà responsabile dell'integrazione infrastrutturale complessiva.

*Deliverable*: ambiente Docker Compose completo e scenario Blue-Green funzionante.
*Dipendenze*: I-12 per i servizi governati; tutti i componenti applicativi per il deployment completo.

### I-14 — Integration & Testing - Entrambi

*Riferimento*: [REQUIREMENTS.md](docs/REQUIREMENTS.md) e tutte le specifiche di Interface Design.

| Sub-Task | Activity | Dev |
|---|---|---|
| I-14.1 | Integrazione della pipeline off-chain completa | Angelo |
| I-14.2 | Verifica dell'interoperabilità Python–Solidity | Entrambi |
| I-14.3 | Integrazione delle API REST con il frontend | Entrambi |
| I-14.4 | Verifica del workflow eventi, GitHub e notifiche | Entrambi |
| I-14.5 | Scenario Fast-Track Approval | Entrambi |
| I-14.6 | Scenario Objection Window con rigetto | Entrambi |
| I-14.7 | Scenario approvazione per silenzio-assenso | Entrambi |
| I-14.8 | Scenario zero Consumer | Alessandro |
| I-14.9 | Scenario cambio della politica di compatibilità | Entrambi |
| I-14.10 | Test di rotazione e revoca delle chiavi notarili | Entrambi |
| I-14.11 | Test di manomissione, replay protection e accessi non autorizzati | Entrambi |
| I-14.12 | Test di indisponibilità RPC e Fail-Closed | Alessandro |
| I-14.13 | Test di continuità Blue-Green e rollback | Alessandro |
| I-14.14 | Benchmark del Compatibility Checker e delle REST API | Angelo |
| I-14.15 | Benchmark del gas degli smart contract | Alessandro |
| I-14.16 | Benchmark dello startup del Deployment Gate | Alessandro |
| I-14.17 | Validazione degli NFR-01–NFR-09 | Entrambi |
| I-14.18 | Regression testing complessivo | Entrambi |
| I-14.19 | Correzione delle anomalie emerse durante l'integrazione | Entrambi |
| I-14.20 | Preparazione delle evidenze sperimentali e della demo finale | Entrambi |

*Deliverable*: prototipo integrato, risultati dei test, benchmark e documentazione delle evidenze relative ai requisiti.
*Dipendenze*: completamento dei componenti precedenti.

### Git Branches 

```text
main
│
├── feature/i-01-shared-openapi
├── feature/i-02-compatibility-checker
├── feature/i-03-consumer-registry
├── feature/i-04-api-governance
├── feature/i-05-notary-engine
├── feature/i-06-persistence
├── feature/i-07-blockchain-adapter
├── feature/i-08-rest-api
├── feature/i-09-event-listener
├── feature/i-10-git-notifier
├── feature/i-11-frontend
├── feature/i-12-deployment-gate
├── feature/i-13-demo-infrastructure
└── feature/i-14-integration-testing
```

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