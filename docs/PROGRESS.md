## 23 dicembre 2026 (I-14) — Validazione finale, benchmark e regression testing

### Ambiente di validazione isolato

Per completare le attività di validazione previste da I-14 è stato predisposto un worktree Git dedicato (`test/i14-validation`), separato dal branch `main` e dall'ambiente dimostrativo già funzionante.

È stato configurato uno stack Docker isolato, comprendente Hardhat, backend FastAPI, frontend e Mailpit, con porte, rete e volumi dedicati. Sono stati eseguiti il deployment degli smart contract, l'inizializzazione della persistenza SQLite, il provisioning delle credenziali dimostrative e la verifica della configurazione del Notary Engine.

La separazione ha consentito di eseguire benchmark, test negativi e verifiche di sicurezza senza compromettere lo stato blockchain, il database e i servizi della demo originale.

### Benchmark prestazionali — I-14.14, I-14.15 e I-14.16

**Compatibility Checker e REST API (I-14.14)**

È stata consolidata la precedente misurazione del Compatibility Checker, comprendente 600 analisi con specifiche da 10, 25 e 50 operazioni, strategie Backward e Strict e cinque worker concorrenti.

È stato inoltre eseguito un benchmark REST con specifiche OpenAPI da 50 operazioni e cinque richieste concorrenti.

| Operazione | Campioni | P95 misurato | Soglia | Esito |
|---|---:|---:|---:|---|
| Analisi di compatibilità REST | 100 | 1.714,92 ms | 2.000 ms | PASS |
| Recupero Compatibility Report | 100 | 68,63 ms | 1.000 ms | PASS |

Il benchmark REST comprende il trasporto HTTP, l'autenticazione, l'interazione con la blockchain, l'esecuzione del Compatibility Checker, la notarizzazione EIP-712 e la persistenza SQLite degli artefatti.

**Consumo gas degli smart contract (I-14.15)**

Sono stati consolidati i risultati del benchmark I-04.20, senza ripetere le misurazioni già eseguite.

| Operazione | Gas utilizzato |
|---|---:|
| `registerBaseline` | 176.415 |
| `createProposal` Fast-Track | 481.575 |
| `createProposal` Breaking | 678.468 |
| `submitObjection` | 77.203 |
| `finalizeProposal` | 129.606 |
| `setCompatibilityPolicy` | 36.499 |

Tutte le operazioni rispettano le soglie definite nei test. Le misurazioni si riferiscono all'ambiente Hardhat locale; la crescita del gas rispetto al numero di Consumer non è stata caratterizzata sistematicamente.

**Startup Deployment Gate (I-14.16)**

Sono state effettuate 30 verifiche positive dello startup applicativo FastAPI con Deployment Gate e chiamate RPC reali.

| Metrica | Risultato |
|---|---:|
| P50 | 20,50 ms |
| P95 | 32,20 ms |
| Massimo | 39,72 ms |

È stato inoltre verificato il rifiuto di una specifica OpenAPI runtime manomessa, confermando il comportamento Fail-Closed.

I tempi rappresentano la verifica applicativa del Gate e non includono il tempo complessivo di avvio dei container Docker.

### Validazione dei requisiti non funzionali — I-14.17

È stata completata la matrice di tracciabilità NFR-01–NFR-09, associando ciascun requisito alle verifiche automatiche, ai test integrati e alle evidenze sperimentali disponibili.

| NFR | Verifica principale | Esito |
|---|---|---|
| NFR-01 — Integrità e autenticità | Hash SHA-256, manomissione artefatti, attestazioni EIP-712 e verifica runtime OpenAPI | PASS |
| NFR-02 — Auditabilità e tracciabilità | Eventi blockchain, decisioni governance e proiezioni SQLite | PASS |
| NFR-03 — Sicurezza e controllo delle chiavi | Opposizioni non autorizzate, separazione Notary/Consumer e protezione API Key | PASS |
| NFR-04 — Modificabilità | Introduzione di una terza Strategy senza modifiche REST/Solidity | PASS |
| NFR-05 — Disponibilità e continuità | 80/80 richieste corrette verso Payment v1 durante il rifiuto della release candidata | PASS |
| NFR-06 — Prestazioni | Benchmark REST con 50 operazioni, concorrenza 5 e misurazioni gas | PASS |
| NFR-07 — Testabilità | Test indipendenti Python e Hardhat | PASS |
| NFR-08 — Prevenzione Consumer lock-in | Finalizzazione permissionless dopo la deadline | PASS |
| NFR-09 — Integrità e sicurezza del deployment | Indisponibilità RPC, Gate Fail-Closed, continuità v1 e ripristino controllato | PASS |

**Risultato complessivo: 9/9 NFR verificati (PASS)**, relativamente agli scenari e agli ambienti sperimentali documentati.

Durante la validazione di NFR-04 è emerso che l'aggiunta di una nuova Strategy richiede modifiche al registro delle policy, allo schema del report e alla sua logica di validazione. L'estendibilità è stata dimostrata mediante test isolato, pur non essendo completamente disaccoppiata.

### Regression testing complessivo — I-14.18

È stata eseguita la regressione generale sui componenti principali del sistema:

| Componente | Verifica | Esito |
|---|---|---|
| Backend | Suite pytest complessiva | PASS |
| Blockchain | Suite Hardhat Node.js | PASS |
| Frontend | Installazione dipendenze con `npm ci` | PASS |
| Frontend | Test automatici `npm test` | PASS |
| Frontend | Build TypeScript/Vite `npm run build` | PASS |

**Risultato: 5/5 verifiche superate**, senza regressioni rilevate dalle suite eseguite.

I test sono stati eseguiti nell'ambiente isolato, evitando interferenze con il deployment dimostrativo.

### Revisione e consolidamento delle evidenze — I-14.19 e I-14.20

È stato eseguito un audit preliminare del worktree di validazione, con i seguenti risultati:

- 34 file modificati o non tracciati, di cui 17 file aggiuntivi di script/configurazione e 17 evidenze.
- Nessun conflitto Git.
- Nessuna anomalia rilevata dal controllo `git diff --check`.
- Nessuna evidenza obbligatoria mancante.
- Nessun percorso sospetto individuato dal controllo preliminare sui nomi dei file.

È stata inoltre consolidata la documentazione sperimentale in `docs/evidence/i14/`, comprendente:

- `d1-nfr-traceability.csv`: matrice definitiva dei requisiti non funzionali.
- `i14-rest-benchmark.json`: risultati del benchmark REST.
- `c2-gas-benchmark.md`: risultati storici del benchmark gas.
- `c3-gate-startup.json`: misurazioni dello startup del Deployment Gate.
- `d5-continuity.json`: verifica della continuità del servizio.
- `d7-rpc-failclosed.json`: verifica di indisponibilità RPC e Fail-Closed.
- `e1-regression-summary.json`: risultati del regression testing.
- `e3-i14-validation-summary.md`: riepilogo delle evidenze sperimentali.
- `e3-evidence-manifest.json`: inventario delle evidenze con impronte SHA-256.

Le attività di validazione e consolidamento sono state completate con esito positivo. La revisione dei contenuti sensibili, la selezione definitiva dei file da versionare e il commit sul branch di validazione rimangono da completare.

Restano inoltre da confermare, prima della chiusura definitiva di I-14, gli eventuali riscontri ancora aperti sul deployment dimostrativo, in particolare la finalizzazione della proposta #3 e la verifica mirata della correzione relativa a `merge_commit_sha`.

**Stato:** benchmark completati, NFR-01–NFR-09 validati, regression testing superato ed evidenze sperimentali consolidate. In attesa della revisione conclusiva e dell'integrazione Git.

## 23 dicembre 2026 (I-14) - Consolidamento benchmark, NFR e regressione (E.3)

### Evidenze sperimentali e verifica dei requisiti

- **I-14.14 / C.1:** benchmark REST su specifiche OpenAPI con 50 operazioni, 5 richieste concorrenti e 100 campioni per metrica; P95 analisi **1714,92 ms** (soglia 2000 ms) e P95 recupero report **68,63 ms** (soglia 1000 ms). Risultati in `docs/evidence/i14/i14-rest-benchmark.json`. Il benchmark preliminare del Checker (600 analisi) resta distinto da quello REST.
- **I-14.15 / C.2:** consolidati i consumi gas delle sei operazioni governance gia' misurate in I-04.20; risultati storici su Hardhat locale, non ripetuti in I-14. Evidenza `docs/evidence/i14/c2-gas-benchmark.md`.
- **I-14.16 / C.3:** 30 verifiche positive del Deployment Gate via RPC reale nell'ambiente isolato; P50 **20,50 ms**, P95 **32,20 ms**, massimo **39,72 ms**. Rifiuto Fail-Closed di OpenAPI manomessa: PASS. La metrica misura il Gate durante startup applicativo, non il provisioning Docker. Evidenza `docs/evidence/i14/c3-gate-startup.json`.
- **I-14.17 / D.1-D.7:** NFR-01â€“NFR-09 verificati con esito PASS negli scenari dichiarati. NFR-03 include il rifiuto dell'opposizione notarile non eleggibile; NFR-04 include una terza Strategy introdotta soltanto in container temporaneo, senza modifiche REST/Solidity; NFR-05 verifica **80/80** risposte corrette verso Payment v1 prima/durante/dopo il tentativo di avvio v2 bloccato; NFR-09 verifica Fail-Closed in caso di RPC non disponibile, continuita' v1 e nuovo avvio esplicito dopo ripristino. Matrice in `docs/evidence/i14/d1-nfr-traceability.csv`.
- **I-14.18 / E.1:** regressione generale PASS per Python pytest, Hardhat Node.js, npm ci, frontend npm test e npm build. Evidenza `docs/evidence/i14/e1-regression-summary.json`.
- **I-14.19 / E.2:** audit del worktree di validazione: 34 percorsi inizialmente non tracciati, 0 conflitti, diff check PASS, 0 evidenze obbligatorie mancanti. Revisione dei contenuti e staging selettivo restano da completare.

### Limiti e attivita' ancora aperte

- La validazione si riferisce ai carichi e agli scenari sperimentali locali; non prova garanzie generali in produzione.
- Il consumo gas e' misurato su fixture limitata: la crescita rispetto al numero di Consumer non e' caratterizzata sistematicamente.
- NFR-04 e' stato dimostrato in estensione temporanea: attualmente nuove strategie richiedono aggiornamenti a registro, schema e validazione del report; non e' stata integrata una terza strategia permanente nel codice di produzione.
- Non sono stati verificati con queste evidenze gli esiti definitivi della proposta #3 e della sua PR nella demo originale, ne' il caso mirato di fallback `merge_commit_sha` menzionato nella sezione di stabilizzazione precedente.
- Prima del commit: effettuare scansione dei contenuti sensibili, revisione di artefatti/script/Compose e staging esplicito; non modificare o riavviare la demo originale. Nessun merge e' stato eseguito.

Riepilogo sperimentale: `docs/evidence/i14/e3-i14-validation-summary.md`.
## 23 dicembre 2026 (I-14) - Stabilizzazione demo integrata

### Governance, frontend e interoperabilità

Nel collaudo locale su Hardhat (chain ID 31337) è stato verificato il flusso applicativo dal frontend React/MetaMask al backend FastAPI e agli smart contract, con firma delle transazioni lato wallet e attestazioni EIP-712 del Notary Engine. Le correzioni di integrazione riguardano ABI e parametri di registerBaseline, gestione delle transazioni nel pannello Consumer e sincronizzazione degli eventi nel dispatcher.

In una nuova sessione di demo isolata, distinta dagli scenari registrati il 22 dicembre, sono stati eseguiti:
- Proposta #1: evoluzione breaking Payment v1 → v2a, Approved per silenzio-assenso; baseline on-chain aggiornata alla versione 2.
- Proposta #2: candidata breaking v3, Rejected a seguito di opposizione Consumer; baseline approvata conservata alla versione 2.
- Proposta #3: candidata breaking v3 utilizzata per verificare la generazione automatica dell'email di apertura della finestra di opposizione. L'email è stata ricevuta su Mailpit dal contatto del Consumer. La finalizzazione Rejected e la chiusura della relativa PR richiedono riscontro conclusivo, se non ancora verificati nei log/nel database.
Gli ID delle proposte sono locali alla specifica istanza Hardhat; non vanno confusi con quelli di altri deployment o con gli scenari del 22 dicembre.

### Blockchain Event Listener e persistenza

- Verificato il polling reale degli eventi blockchain con proiezione su SQLite e gestione dei checkpoint.
- Avviato un servizio Docker listener persistente con entrypoint backend/app/listener_service.py, utilizzando lo stesso volume dati del backend.
- Arrestato il listener avviato manualmente, evitando due processi di polling concorrenti.

### Git Publisher, Transactional Outbox e notifiche

- Configurata la repository consortile AngeloLucarella/ContractChain-API-Specs per la pubblicazione degli artefatti OpenAPI.
- Baseline v1 pubblicata correttamente su GitHub.
- Proposta #1: Pull Request #3 effettivamente merged e pubblicazione riconciliata con SQLite.
- Proposta #2: Pull Request #4 chiusa senza merge a seguito del rigetto.
- Verificate nove attività Outbox relative a baseline e proposte #1/#2, tutte in stato terminale (COMPLETED o CANCELLED); le notifiche dei cicli già scaduti sono state cancellate coerentemente.
- Identificato un caso reale in cui GitHub restituiva merged_at valorizzato ma merge_commit_sha = null dopo il merge. Applicata una correzione locale nel Git Publisher per riconciliare in sicurezza lo stato della pubblicazione, con verifica dell'ascendenza e degli artefatti. La copertura tramite test di regressione resta da confermare con pytest prima del commit.
- Verificato l'invio SMTP a Mailpit e, successivamente, la notifica applicativa automatica al Consumer per la proposta #3 durante una finestra di opposizione aperta.
- Avviato un servizio Docker notifier persistente, con polling dell'Outbox e integrazione GitHub/SMTP, tramite backend/app/worker_service.py.

### Infrastruttura e riproducibilità

- I servizi listener e notifier risultano entrambi Up nella sessione locale.
- Introdotto compose.i14.workers.yaml, con volume SQLite condiviso dichiarato tramite variabile d'ambiente CONTRACTCHAIN_DATA_VOLUME.
- La configurazione della demo richiede un manifest di deployment coerente con l'istanza Hardhat, credenziali API del backend, configurazione della chiave notarile e token GitHub non versionati.
- La guida di allestimento, esecuzione e registrazione della demo è documentata in docs/DEMO_GUIDE.md.

### Stato, verifiche residue e consegna

Risultati funzionali già osservati: governance Approved/Rejected, frontend MetaMask, Event Listener, pubblicazione baseline, merge e chiusura Pull Request, SMTP/Mailpit, notifica automatica, servizi Docker persistenti e scenari Blue/Green/rollback verificati il 22 dicembre.

Prima del merge definitivo: confermare sul deployment corrente lo stato terminale della proposta #3 e la relativa PR; eseguire il test mirato del fallback merge_commit_sha; verificare build/configurazione Compose e frontend; revisionare il diff per escludere backup, segreti e dati locali; completare e documentare separatamente benchmark, regressione generale e validazione degli NFR-01–NFR-09 non ancora attestati da evidenze sufficienti.

Stato: pipeline E2E e percorso dimostrativo funzionanti e validati negli scenari sopra descritti; stabilizzazione documentale e verifiche finali di I-14 ancora da completare prima di dichiarare soddisfatta l'intera Definition of Done.

## 22 dicembre 2026 (I-14)

### Integration & Testing — Integrazione I-11/I-12/I-13 e validazione E2E

Proseguite sul branch locale `integration/i-14` le attività di integrazione e testing previste da `docs/DEVELOPMENT_PLAN.md`, riutilizzando i componenti già sviluppati nelle issue precedenti. Le implementazioni I-13 risultano già integrate in `main` tramite la PR #14 del 22 dicembre 2026; le modifiche locali di I-14 riguardano il consolidamento e le correzioni emerse durante il collaudo complessivo.

**Integrazione dei componenti**

- Avviato lo stack Docker locale con frontend React/Vite, backend FastAPI, nodo Hardhat (chain ID 31337), SQLite, Mailpit, Nginx, Order Service e Payment Service.
- Configurati i servizi dimostrativi Payment v1, v2a e v2b, con Deployment Gate e manifest reale generato dal deploy Solidity.
- Aggiunti i Dockerfile per Order e Payment e consolidata la configurazione Compose dei servizi dimostrativi.
- Corretto il caricamento del manifest nel package `contractchain_gate`, per supportare la struttura `contracts.apiGovernance` prodotta dallo script di deploy, preservando la compatibilità con il formato precedente.
- Aggiunto un test di regressione dedicato al formato reale del manifest.
- Escluso `/readyz` dallo schema OpenAPI del Payment Service, mantenendolo disponibile come endpoint di readiness.
- Predisposto il passaggio dell'indirizzo di governance alla build del frontend tramite `VITE_GOVERNANCE_ADDRESS`.

**Governance blockchain e proiezioni SQLite**

- Verificata sul nodo Hardhat la proposta #1 relativa a Payment v2a: stato `Rejected`, con un'obiezione Consumer su una soglia di una.
- Verificata la proposta #2 relativa a Payment v2b: stato `Approved`, senza obiezioni, con release v2 autorizzata.
- Eseguito il polling reale del Blockchain Event Listener, con avanzamento del checkpoint dal blocco 21 al blocco 24.
- Confermati 17 eventi indicizzati, stato delle due proposte coerente con la blockchain e zero violazioni dei vincoli foreign key.
- Rilevate due attestazioni di proposta e due release autorizzate nella persistenza locale.

**Deployment Gate e servizi dimostrativi**

- Verificato il comportamento Fail-Closed di Payment v2a: il servizio non autorizzato termina l'avvio con exit code 3.
- Avviato Payment v2b con Gate abilitato e autorizzazione on-chain valida; gli endpoint `/health` e `/readyz` restituiscono HTTP 200.
- Confermato il funzionamento di Payment v1 durante la coesistenza con la release v2b.

**Frontend e letture on-chain**

- Avviato il frontend su `http://localhost:5173`, con dashboard e dati di governance disponibili.
- Verificata dal pannello Release la risposta `AUTORIZZATA` per Payment v2b, versione 2 e hash OpenAPI approvato.
- Verificata la risposta `NON AUTORIZZATA` utilizzando l'hash della release Payment v2a respinta.
- Confermata l'integrazione di lettura tra frontend React, wagmi/viem e smart contract APIGovernance.

**Blue/Green Deployment e rollback — I-14.13**

Eseguito il collaudo reale del percorso `Order -> Nginx -> Payment`:

1. Routing iniziale Blue verso Payment v1: PASS.
2. Cutover Green verso Payment v2b: PASS.
3. Rollback verso Payment v1: PASS.

Risultato complessivo: **3/3 PASS — BLUE/GREEN E2E: ALL CHECKS PASSED**.

La configurazione Nginx originale è stata ripristinata e validata con `nginx -t`. Durante il collaudo è stato inoltre risolto un problema di codifica UTF-8 BOM introdotto dalla scrittura del file tramite Windows PowerShell.

**Stato della pipeline Git e notifiche**

- Il database locale contiene nove task Outbox in stato `PENDING`: una pubblicazione baseline, due pubblicazioni proposta, due notifiche di apertura, due reminder e due sincronizzazioni di finalizzazione.
- Al momento del controllo risultavano zero record in `git_publications`, zero notifiche e zero contatti organizzazione.
- La repository consortile prevista per la pubblicazione degli artefatti è `AngeloLucarella/ContractChain-API-Specs`.
- I componenti GitPublisher, NotificationService e NotifierWorker erano già implementati e sottoposti a test nelle attività precedenti. I task pendenti non dimostrano un difetto implementativo; la loro elaborazione nel deployment corrente non è stata validata.
- Non sono stati avviati worker con effetti esterni né create nuove Pull Request durante questa attività di collaudo.

**Verifiche residue e limiti**

- Completare la validazione E2E delle transazioni realmente inviate tramite il frontend e MetaMask, incluse le operazioni Provider e Consumer.
- Verificare, dove richiesto da I-14, il workflow integrato di pubblicazione Git e notifiche senza duplicare i test unitari già svolti.
- Consolidare le evidenze dei benchmark e la validazione degli NFR-01–NFR-09 previsti dal Development Plan.
- Eseguire i controlli finali mirati sulle modifiche in staging e registrare gli esiti prima del merge.
- Escludere dal commit file `.env` con credenziali, backup, artefatti generati e fixture temporanee locali.

**Stato:** I-14 in completamento. Le verifiche di governance, sincronizzazione SQLite, autorizzazioni frontend, Deployment Gate e Blue/Green sono superate; il collaudo applicativo completo e la validazione finale non sono ancora dichiarati conclusi.

## 21 dicembre 2026 (I-13)

### Implementation — I-13 (Blocchi A & B): Demo Services

Implementati e verificati in locale (senza Docker) i servizi dimostrativi Payment e Order sul branch `i-13-demo-services` (commit `2f1e4d9`), con integrazione reale di `contractchain_gate` e verifica tramite `CompatibilityChecker`.

- **Payment Service (`demo/payment/app.py`):** factory FastAPI unica configurabile tramite `PAYMENT_VARIANT` (`v1`, `v2a`, `v2b`), modelli Pydantic con `extra="forbid"`, endpoint `/health`, `/readyz` e `POST /payments`, integrazione reale di `GateConfig`, `DeploymentGate` e `gate_lifespan()`.
- **Order Service (`demo/order/app.py`):** consumer FastAPI con `PAYMENT_BASE_URL` (default locale `http://127.0.0.1:8080`, in Compose `http://nginx:80`), timeout espliciti con `httpx`, supporto payload `v1`/`v2` e mapping errori HTTP/timeout (`422`, `502`, `504`).
- **Specifiche OpenAPI (`demo/payment/openapi/`):** generate `payment-v1.json`, `payment-v2a.json` e `payment-v2b.json` con hash SHA-256 canonici distinti.
- **Test (`demo/payment/test_payment.py`, `demo/order/test_order.py`):** **6/6 passed** (`pytest --import-mode=importlib`), inclusi blocco Fail-Closed del Gate su release non autorizzata e analisi reale `v1 -> v2a` / `v1 -> v2b` (`REQUIRES_REVIEW` con `unknownChanges` rilevati su schema/riferimenti FastAPI).
## 21 dicembre 2026 (I-12)

### Implementation ? I-12: Deployment Gate

? stato implementato e verificato il package condiviso `contractchain_gate` sul branch `i-12-deployment-gate`, con integrazione nativa di `contractchain_openapi`, helper di readiness (`gate_ready_payload`) e test Fail-Closed (inclusa la manomissione dell'hash OpenAPI runtime).

- **Package:** `shared/contractchain_gate` (`config.py`, `identity.py`, `openapi_guard.py`, `blockchain_client.py`, `gate.py`, `errors.py`)
- **Test:** `backend/tests/blockchain/test_deployment_gate.py` (**8 passed**)

## 21 dicembre 2026 (I-11)

### Implementation ? I-11: Frontend Dashboard (in corso)

Impostata la base della dashboard React + TypeScript + Vite (`wagmi`, `viem`, `@tanstack/react-query`) sul branch `i-11-frontend` con tipi di governance, client REST con Bearer API Key, `WalletBar`, `AdminPanel`, `ProviderPanel` e `ConsumerProposalsPanel`.

- **Build & Lint:** `npm run build` e `npm run lint` verdi (0 warning, 0 errori).
- **On-chain (`wagmi`/`viem`):** aggiunto `src/contracts/apiGovernance.ts` e collegate `registerBaseline`, `setCompatibilityPolicy`, `rotateNotary`, `submitObjection` e `finalizeProposal` tramite `useWriteContract`.
- **Provider, Proposte & Release:** aggiunti upload file `.json`/`.yaml` e `createProposal` on-chain in `ProviderPanel`, colonna `Deadline` in `ConsumerProposalsPanel` e pannello `ReleasesPanel` (`isReleaseAuthorized`) con tab dedicata.
- **Da completare:** scrittura transazioni on-chain reali (`useWriteContract`), test E2E su stack locale e verifica finale del flusso.

# Stato di avanzamento di ContractChain

## 19 dicembre 2026

## I-09 â€” Blockchain Event Listener (2026-12-19)

- **Branch:** `i-09-event-listener`
- **Moduli implementati:** `event_errors.py`, `event_models.py`, `event_dispatcher.py`, `event_handlers.py`, `event_listener.py` in `backend/app/infrastructure/blockchain/`
- **Test:** `backend/tests/blockchain/test_event_listener.py` e `backend/tests/blockchain/test_event_listener_edge_cases.py` (suite `backend/tests/blockchain` verde: 23/23 passed)
- **Esclusioni:** artefatti untracked in `blockchain/deployments/localhost/` non inclusi
- **Limiti / verifiche rinviate:** validazione diretta contro DDL completo `DATABASE_SCHEMA.sql` (vincoli `STRICT`/FK composte), correlazione `ProposalCreated` con attestazione assente, `ProposalFinalized` + `ReleaseAuthorized(v>1)` nello stesso receipt, ciclo `run_forever()`/`stop()` e controlli statici/export in `__init__.py`

### Implementation â€” I-08: REST API (Blocchi Aâ€“E)

Ãˆ stata predisposta l'implementazione del livello REST di ContractChain, secondo il [Development Plan](DEVELOPMENT_PLAN.md) e le decisioni D-62â€“D-76 definite in [REST_API.md](design/REST_API.md).

Il componente espone mediante FastAPI le funzionalitÃ  di preparazione delle baseline, analisi di compatibilitÃ , notarizzazione, recupero degli artefatti e consultazione della governance blockchain. L'implementazione segue una Layered Architecture, mantenendo separati il livello HTTP, la logica applicativa, i servizi di dominio e l'infrastruttura.

**Componenti applicativi predisposti**

- `app/main.py`: inizializzazione FastAPI, lifecycle applicativo, configurazione CORS, middleware, exception handler, registrazione dei router e documentazione OpenAPI.
- `app/schemas/rest.py`: modelli Pydantic delle richieste e risposte REST, identificatori Ethereum, valori uint256, paginazione, attestazioni, governance e notifiche.
- `app/api/dependencies.py`: autenticazione mediante API Key, recupero dell'identitÃ  associata all'organizzazione, verifica del deployment context e autorizzazioni on-chain.
- `app/api/contracts.py`: endpoint per preparazione della baseline e analisi della candidata, validazione multipart e gestione degli errori applicativi.
- `app/services/contract_manager.py`: coordinamento dei workflow applicativi mediante Compatibility Checker, Notary Engine, Blockchain Adapter e Persistence Layer.
- `app/api/retrieval.py`: endpoint read-only per analisi, attestazioni, report e specifiche OpenAPI, con verifica dell'integritÃ  degli artefatti.
- `app/api/governance.py`: consultazione delle API e delle proposte, elenchi storici, politica di compatibilitÃ , configurazione notarile, pubblicazioni Git e notifiche.
- `app/api/security.py`: limiti delle richieste multipart, rate limiting configurabile e controllo della concorrenza per le operazioni di creazione.

**FunzionalitÃ  REST**

La superficie applicativa prevista comprende 23 operazioni HTTP, organizzate nelle seguenti categorie:

- Autenticazione e identificazione dell'organizzazione.
- Preparazione della baseline iniziale.
- Upload e analisi delle specifiche OpenAPI candidate.
- Emissione e consegna delle attestazioni EIP-712.
- Recupero storico delle analisi e delle attestazioni originali.
- Recupero verificato dei report e delle specifiche canoniche.
- Consultazione delle API, dei Consumer e delle release autorizzate.
- Consultazione delle proposte, degli snapshot e delle opposizioni.
- Consultazione della politica di compatibilitÃ  e delle chiavi notarili.
- Consultazione dello stato delle pubblicazioni Git e delle notifiche SMTP.

**Scelte implementative**

- Utilizzo di FastAPI e Pydantic, senza introdurre nuovi framework applicativi.
- Organizzazione secondo Layered Architecture e Dependency Injection.
- Riutilizzo dello Shared OpenAPI Package per parsing, validazione, canonicalizzazione e SHA-256.
- Riutilizzo del Compatibility Checker per il confronto delle specifiche e la selezione delle strategie approvate.
- Riutilizzo del Notary Engine per l'emissione delle attestazioni EIP-712.
- Accesso allo stato autorevole della governance mediante Blockchain Adapter.
- Utilizzo dei repository SQLite e dell'Artifact Storage giÃ  implementati durante I-06.
- Autenticazione REST mediante API Key Bearer, senza sessioni o gestione delle chiavi private delle organizzazioni.
- Autorizzazione basata sull'identitÃ  autenticata e sulle verifiche on-chain dei ruoli e dei diritti di accesso.
- Idempotenza persistente delle operazioni di creazione mediante Idempotency-Key, fingerprint e fencing token.
- Separazione tra le operazioni HTTP di analisi e le transazioni blockchain firmate dal wallet.
- Persistenza dei byte canonici prima della pubblicazione del risultato applicativo.
- Recupero degli artefatti con controllo SHA-256, senza rigenerazione dei report o delle firme.
- Separazione tra query puntuali on-chain e viste storiche eventualmente consistenti costruite dal Listener.
- Gestione uniforme degli errori REST, con codici applicativi e requestId.
- Limiti configurabili per file multipart, frequenza delle richieste e concorrenza.
- Esposizione della documentazione Swagger UI, ReDoc e OpenAPI JSON.

**Testing e validazione**

Sono state predisposte le seguenti suite pytest:

| Suite | ResponsabilitÃ  |
|---|---|
| `test_rest_foundation.py` | Configurazione FastAPI, autenticazione, autorizzazioni e modelli condivisi |
| `test_rest_contract_manager.py` | Baseline Preparation, workflow applicativi e idempotenza |
| `test_rest_retrieval.py` | Recupero degli artefatti, verifica dell'integritÃ  e autorizzazione |
| `test_rest_governance.py` | Query on-chain, proiezioni SQLite, paginazione e sincronizzazione |
| `test_rest_security.py` | Rate limiting, limiti delle richieste, error handling e documentazione OpenAPI |

Le suite sono state predisposte durante lo sviluppo dei blocchi. I risultati delle esecuzioni REST, il numero di test superati e l'esito della regressione complessiva devono ancora essere registrati.

La copertura prevista comprende autenticazione, autorizzazione, validazione degli input, idempotenza, integritÃ  degli artefatti, consultazione della governance e conformitÃ  al catalogo delle 23 operazioni REST.

**Limiti e integrazioni da completare**

- Verificare l'integrazione effettiva del Blockchain Adapter di I-07 nel branch applicativo.
- Completare la validazione della coerenza delle letture blockchain durante i workflow di analisi, evitando combinazioni di stato provenienti da blocchi differenti.
- Verificare end-to-end la preparazione delle baseline, la generazione delle analisi e la persistenza delle attestazioni.
- Verificare che il recupero storico restituisca gli identificativi, il dominio, il payload e la firma originari.
- Completare la verifica di sicurezza dei multipart, della gestione degli errori e dei limiti configurabili.
- Validare il catalogo OpenAPI generato rispetto alle 23 operazioni previste.
- Integrare le proiezioni SQLite con il Blockchain Event Listener di I-09.
- Integrare gli stati di pubblicazione e notificazione con Git Publisher e Notification Service di I-10.
- Eseguire i test di interoperabilitÃ  con gli smart contract e i benchmark end-to-end previsti durante I-14.

Il rate limiting predisposto Ã¨ locale al processo applicativo e non rappresenta una quota distribuita tra piÃ¹ worker. Le consultazioni dello storico dipendono dalla disponibilitÃ  e dalla sincronizzazione delle proiezioni SQLite.

La validazione funzionale completa non puÃ² essere considerata conclusa finchÃ© non saranno verificati i workflow REST reali e le integrazioni con i componenti dipendenti.

**AttivitÃ  successive**

- Eseguire e registrare i test REST dei blocchi Aâ€“E.
- Risolvere eventuali incongruenze individuate durante la regressione del backend.
- Completare l'integrazione con I-07.
- Verificare progressivamente gli endpoint dipendenti da I-09 e I-10.
- Eseguire la validazione end-to-end e le misurazioni degli NFR durante I-14.


### Implementation â€” I-07: Blockchain Adapter

Ãˆ stata completata e validata localmente l'implementazione dell'adapter Python read-only verso i contratti `APIGovernance` e `ConsumerDependencyRegistry` e delle relative suite di test (unitari, edge-case e integrazione su nodo Hardhat locale), sul branch `i-07-blockchain-adapter` (allineato a `origin/i-07-blockchain-adapter` fino al commit `d4949e3`).

**Componenti e test implementati**

- `backend/app/infrastructure/blockchain/`: adapter read-only (`BlockchainAdapter`), caricamento e validazione del manifest/ABI (`load_deployment_manifest`) e mappatura degli errori (`ManifestError`, `RpcConnectionError`, `RpcTimeoutError`).
- `backend/tests/blockchain/test_blockchain_adapter.py`: test unitari con mock su caricamento manifest, mismatch `chain_id`, errori RPC/timeout ed enum (**4/4 passing**).
- `backend/tests/blockchain/test_blockchain_adapter_edge_cases.py`: test di edge-case e validazione su ABI mancante, JSON corrotto, bytecode assente, intervallo log invertito, mappatura `OSError` -> `RpcConnectionError` e presenza dell'interfaccia read-only (**6/6 passing**).
- `backend/tests/blockchain/test_blockchain_adapter_integration.py`: test di integrazione reali contro nodo Hardhat locale (`localhost`, `chainId: 31337`) per verifica contesto e blocchi, lettura di compatibility policy e notary config e recupero log (**3/3 passing**).

**Verifiche eseguite**

- Deploy locale su nodo Hardhat attivo: `npx hardhat run scripts/deploy-governance.ts --network localhost` in `blockchain/` (`APIGovernance`: `0xe7f1725e7734ce288f8367e1bb143e90bb3f0512`, `ConsumerDependencyRegistry`: `0x5fbdb2315678afecb367f032d93f642f64180aa3`).
- Suite completa blockchain (`pytest backend\tests\blockchain -v --cache-clear`): **13/13 passing** in 1,49 s.
- Commit sul branch `i-07-blockchain-adapter`: `9d2b24b` (implementazione e unit test), `11045cd` (test di integrazione Hardhat), `d4949e3` (test edge-case e validazione manifest), tutti pushati su `origin/i-07-blockchain-adapter`.

**Limiti e note**

- In locale `npm ci` in `blockchain/` ha richiesto `npm_config_allow_git=all` per risolvere la dipendenza Git `forge-std` (`EALLOWGIT`).
- Il file generato dal deploy locale `blockchain/deployments/localhost/` Ã¨ rimasto untracked e fuori dal repository.

### Implementation â€” I-06: Persistence Layer

Ãˆ stata completata l'implementazione del Persistence Layer di ContractChain, secondo il [Development Plan](DEVELOPMENT_PLAN.md) e le decisioni D-77â€“D-91 e D-105 definite in [DATABASE_SCHEMA.md](design/DATABASE_SCHEMA.md) e [GIT_NOTIFIER.md](design/GIT_NOTIFIER.md).

Il componente realizza la persistenza dei dati applicativi off-chain mediante SQLite e filesystem, adottando il Repository Pattern, l'Off-Chain Storage & Hash Anchoring Pattern e le strutture persistenti necessarie al Transactional Outbox Pattern.

L'implementazione preserva la blockchain come fonte autorevole delle decisioni di governance, utilizzando SQLite per i dati applicativi, le proiezioni ricostruibili, gli eventi e le attivitÃ  asincrone.

**Componenti implementati**

- `persistence/database.py`: configurazione SQLite, gestione delle connessioni, WAL, foreign key, transazioni esplicite, migrazioni numerate e deployment context.
- `persistence/migrations/001_initial_schema.sql`: migrazione iniziale contenente le 21 tabelle previste dallo schema consolidato.
- `persistence/artifacts.py`: Artifact Storage content-addressed, persistenza dei byte canonici, deduplicazione, scrittura atomica e verifica SHA-256.
- `persistence/repositories/identity.py`: gestione delle organizzazioni, credenziali API Key e contatti operativi.
- `persistence/repositories/analysis.py`: persistenza delle preparazioni delle baseline, analisi, attestazioni firmate e richieste idempotenti.
- `persistence/repositories/governance.py`: proiezioni locali delle API, dipendenze consumer, proposte, release autorizzate, opposizioni e correlazione delle attestazioni.
- `persistence/repositories/events.py`: registrazione e deduplicazione degli eventi blockchain, ordinamento, checkpoint e supporto ai batch transazionali.
- `persistence/repositories/outbox.py`: persistenza delle attivitÃ  Outbox, pubblicazioni Git e notifiche individuali, con gestione degli stati e del recovery.
- `persistence/recovery.py`: procedure di backup coordinato, verifica dell'integritÃ , ripristino e recupero conservativo delle operazioni interrotte.

**Scelte implementative**

- Utilizzo di `sqlite3` senza ORM, preservando lo schema fisico approvato.
- Configurazione SQLite con WAL, foreign key abilitate e transazioni esplicite.
- Separazione dei deployment mediante identificatori UUID e vincoli referenziali.
- Gestione degli artefatti canonici nel filesystem e dei relativi metadati in SQLite.
- Deduplicazione degli artefatti mediante SHA-256.
- Persistenza atomica di analisi, attestazione e risultato idempotente.
- Separazione tra proiezioni SQLite e stato autorevole della blockchain.
- Deduplicazione degli eventi blockchain e persistenza dei checkpoint.
- Supporto alla registrazione atomica di eventi, proiezioni e attivitÃ  Outbox.
- Separazione tra transazioni SQLite e operazioni esterne RPC, GitHub e SMTP.
- Recupero conservativo delle operazioni interrotte, senza reinvio automatico delle notifiche SMTP con esito incerto.
- Backup SQLite mediante Backup API, accompagnato da copia verificata degli artefatti canonici e manifest.
- Riduzione della frammentazione del codice attraverso l'accorpamento delle responsabilitÃ  affini.

**Testing e validazione**

Sono state predisposte suite pytest per i diversi componenti del Persistence Layer:

| Suite | ResponsabilitÃ  |
|---|---|
| `test_persistence_database.py` | Configurazione SQLite, migrazioni, deployment context e vincoli |
| `test_persistence_identity_artifacts.py` | Organizzazioni, credenziali, contatti e Artifact Storage |
| `test_persistence_analysis.py` | Analisi, attestazioni, idempotenza e transazioni |
| `test_persistence_outbox.py` | Governance projections, eventi, checkpoint, Outbox e concorrenza |
| `test_persistence_recovery.py` | Backup, ripristino, integritÃ  e recovery |

I test locali del Blocco E hanno avuto esito positivo, secondo le verifiche effettuate nell'ambiente di sviluppo.

La validazione comprende i meccanismi di backup e ripristino, i controlli di integritÃ , la gestione delle transazioni e il comportamento in presenza di errori simulati.

I risultati quantitativi delle regressioni complessive e degli ulteriori scenari di recovery devono essere registrati separatamente, senza considerarli automaticamente verificati dal solo superamento dei test del Blocco E.

**Limiti e integrazioni successive**

Il Persistence Layer fornisce i repository e i meccanismi transazionali necessari ai componenti applicativi, ma non implementa direttamente il polling RPC, il Blockchain Event Listener, il Git Publisher o il servizio SMTP.

Le proiezioni locali possono essere temporaneamente non sincronizzate con lo stato blockchain e non costituiscono una fonte autorevole per l'autorizzazione delle operazioni di governance o dei deployment.

La procedura di backup richiede una condizione di quiescenza verificata esternamente. Il ripristino dei dati SQLite e degli artefatti non ripristina automaticamente lo stato blockchain nÃ© gli effetti esterni giÃ  prodotti su GitHub o SMTP.

Le verifiche end-to-end, la recovery completa dei servizi e le misurazioni prestazionali rimangono previste durante I-14.

**AttivitÃ  successive**

- Integrare il Persistence Layer con il Blockchain Adapter e le REST API.
- Collegare il Blockchain Event Listener alle proiezioni e ai checkpoint persistenti.
- Integrare il Git Publisher e il Notifier con il Transactional Outbox.
- Eseguire i test end-to-end e le misurazioni degli NFR durante I-14.

### Implementation â€” I-04: API Governance Smart Contract

Ãˆ stata completata e validata localmente l'implementazione di `APIGovernance` e delle relative suite di test, inclusi i casi limite (**E-02**), lo script di deployment con esportazione di ABI e manifest (**I-04.19**) e i benchmark del gas con verifiche di invarianza (**I-04.20**), sul branch `i-04-api-governance` (allineato fino al commit `64fa88d`).

**Componenti implementati**

- `blockchain/contracts/APIGovernance.sol`: contratto di governance per registrazione baseline, verifica attestazioni EIP-712, fast-track e finestra di opposizione, finalizzazione permissionless, aggiornamento versionato della politica di compatibilitÃ  e gestione/rotazione del notaio (chiave attiva e fino a due chiavi di riserva).
- `blockchain/scripts/deploy-governance.ts`: script di deployment locale per `ConsumerDependencyRegistry` e `APIGovernance`, binding one-time ed esportazione di ABI e manifest (**I-04.19**).
- `blockchain/deployments/default/governance.manifest.json`: manifest di deployment su rete locale Hardhat (`default`, `chainId: 31337`, blocco `3`, dominio EIP-712 `ContractChain` v`1`).
- `blockchain/deployments/default/abi/APIGovernance.json` e `blockchain/deployments/default/abi/ConsumerDependencyRegistry.json`: ABI esportate dal deployment.
- `blockchain/test/APIGovernance.extra.test.ts`: suite **E-02** per casi limite e invarianti (immutabilitÃ  dello snapshot, scenario zero Consumer, rifiuto di proposte duplicate, slug non validi, chiamate admin non autorizzate e riuso di chiavi notarili ritirate).
- `blockchain/test/APIGovernance.gas-invariants.test.ts`: suite **I-04.20** per benchmark del gas sulle operazioni principali e verifica delle invarianti di ciclo di vita, aggiornamento policy e rotazione notarile.

**Verifiche eseguite**

- Suite di test complessiva (`npx hardhat test` in `blockchain/`): **72/72 passing** (3 test Solidity su `Counter.t.sol`, 69 test Node.js/viem comprendenti `APIGovernance`, `E-02`, `I-04.20`, `ConsumerDependencyRegistry` `T-01`â€“`T-53` e `Counter`).
- Verifiche di deployment e manifest (**I-04.19**): deployment locale, binding (`bindTxHash: 0xbe9105280c1e505ac830563162ac4fa5ae08f0427e8f0b38e067d69fab31de2d`) ed esportazione ABI/manifest completati (commit `67bd1e1`).
- Verifiche su commit `8a62976` (implementazione e test base), `8fd3d11` (**E-02**), `67bd1e1` (**I-04.19**) e `64fa88d` (**I-04.20**), tutti pushati su `origin/i-04-api-governance`.

**Gas Benchmark (I-04.20)**

| Operazione | Gas utilizzato |
|---|---:|
| `registerBaseline` | 176.415 |
| `createProposal` (Fast-Track) | 481.575 |
| `createProposal` (Breaking) | 678.468 |
| `submitObjection` | 77.203 |
| `finalizeProposal` | 129.606 |
| `setCompatibilityPolicy` | 36.499 |

**Limiti e note**

- Il manifest `deployments/default/governance.manifest.json` si riferisce alla rete locale Hardhat (`chainId: 31337`), non a una testnet o mainnet esterna.
- Tutti i test `I-03` e `I-04` convivono ora nell'unica esecuzione `npx hardhat test` (con un warning non bloccante sulla futura deprecazione di `hre.network.connect()`).


## 18 dicembre 2026

### Implementation â€” I-05: Notary Engine

Ãˆ stata completata l'implementazione del Notary Engine, secondo il [Development Plan](DEVELOPMENT_PLAN.md) e le decisioni D-36â€“D-45 definite in [ATTESTATION.md](design/ATTESTATION.md).

Il componente realizza il Blockchain Oracle Pattern â€” Inbound Attestation-Based, trasformando il risultato conclusivo del Compatibility Checker in un'attestazione notarile firmata e verificabile dal Governance Smart Contract mediante EIP-712 ed ECDSA.

| Subtask | AttivitÃ  implementata | Stato |
|---|---|---|
| I-05.1 | Typed Attestation Model | Implementato |
| I-05.2 | EIP-712 Domain & Typed Data | Implementato |
| I-05.3â€“I-05.4 | Cryptographic Nonce & Blockchain-Based Expiration | Implementato |
| I-05.5â€“I-05.6 | Secure Key Management & Active Notary Verification | Implementato |
| I-05.7â€“I-05.9 | Signing, Digest, Signer Recovery & Error Handling | Implementato |
| I-05.10 | Golden Test Vector & Pythonâ€“Solidity Interoperability | Solidity validato |

**Componenti implementati**

- `schemas/attestation.py`: modello Pydantic immutabile dei dodici campi firmati, validazione rigorosa dei tipi Solidity e verifica della sequenza delle versioni applicative.
- `services/notary/eip712.py`: definizione del dominio EIP-712, dei tipi canonici e costruzione deterministica del messaggio tipizzato.
- `services/notary/issuance.py`: generazione crittografica del nonce di 32 byte e calcolo di expiresAt mediante timestamp blockchain e TTL configurabile.
- `services/notary/engine.py`: caricamento della chiave notarile operativa, derivazione dell'indirizzo Ethereum, verifica dell'Active Notary, validazione del Compatibility Report, costruzione dell'attestazione, firma ECDSA, calcolo del digest e recupero del firmatario.
- `services/notary/__init__.py`: definizione dell'interfaccia pubblica del package.
- `test-vectors/attestation_eip712.json`: Golden Test Vector condiviso tra Python e Solidity.
- `blockchain/contracts/AttestationInterop.t.sol`: Verification Harness e test Solidity di interoperabilitÃ  mediante OpenZeppelin.

**Integrazione con il Compatibility Checker**

Il Notary Engine costruisce l'attestazione a partire dal ReportArtifact prodotto durante I-02, verificando la validitÃ  del modello, la rappresentazione canonica del report e la corrispondenza del digest SHA-256.

Le informazioni relative all'identitÃ  dell'API, alle versioni applicative, agli hash degli artefatti, alla strategia, alla revisione della politica e al flag hasBreaking derivano dal medesimo Compatibility Report.

Sono supportate le coppie BackwardCompatibilityStrategy/1 e StrictCompatibilityStrategy/2, senza fallback verso politiche differenti.

Il nonce e la scadenza sono generati internamente e non possono essere scelti dal Provider.

**Scelte implementative**

- Modelli Pydantic immutabili con validazione rigorosa e rivalidazione prima della costruzione del messaggio.
- Rappresentazione interna dei bytes32 mediante bytes e degli uint256 mediante interi Python esatti.
- Separazione tra modello interno dell'attestazione e futura rappresentazione REST.
- Dominio EIP-712 con name ContractChain, version 1, chainId e verifyingContract.
- Generazione del nonce mediante secrets.token_bytes(32).
- TTL predefinito pari a 3600 secondi, configurabile mediante ATTESTATION_TTL_SECONDS.
- Calcolo della scadenza esclusivamente a partire dal timestamp blockchain fornito dal workflow autorizzato.
- Caricamento della sola chiave notarile operativa mediante NOTARY_PRIVATE_KEY.
- Dependency Injection per la lettura dell'Active Notary, senza dipendenza diretta da Web3 nel Notary Engine.
- Verifica dell'Active Notary durante la validazione di startup e prima di ogni firma.
- Rifiuto delle firme in presenza di revoca, disallineamento della chiave o errore di comunicazione blockchain.
- Firma EIP-712 mediante eth-account e calcolo del digest mediante Keccak-256.
- Verifica della rappresentazione Ethereum della firma, del vincolo low-s e del firmatario recuperato.
- Distinzione tra hash SHA-256 degli artefatti e digest EIP-712 dell'attestazione.
- Gestione fail-closed degli errori, senza fallback o restituzione di risultati parziali.
- Accorpamento delle funzionalitÃ  affini per ridurre la frammentazione dei moduli e delle suite di testing.
- Nessuna nuova dipendenza esterna o modifica all'architettura approvata.

**Testing**

Sono state predisposte quattro suite Python:

| File | ResponsabilitÃ  |
|---|---|
| `test_attestation_models.py` | Validazione del modello tipizzato |
| `test_eip712.py` | Dominio, definizioni canoniche e costruzione del messaggio |
| `test_notary_issuance.py` | Nonce crittografico e scadenza blockchain |
| `test_notary_engine.py` | Gestione delle chiavi, firma, digest, recupero, errori e Golden Test Vector |

**Risultati delle verifiche Solidity**

| Verifica | Risultato |
|---|---|
| Compilazione Solidity 0.8.34 | PASS |
| TypeScript Type Checking | PASS |
| Attestation Type Hash | PASS |
| Domain Type Hash | PASS |
| Struct Hash | PASS |
| Domain Separator | PASS |
| EIP-712 Digest | PASS |
| Signature Recovery | PASS |
| IntegritÃ  dei dodici campi | PASS |
| Domain Separation | PASS |
| Invalid Signature Length | PASS |
| Invalid Recovery Identifier | PASS |
| High-s Signature Rejection | PASS |
| Test Solidity complessivi di interoperabilitÃ  | 14/14 PASS |

Il Verification Harness ha ricostruito correttamente il digest EIP-712 atteso e recuperato il firmatario associato alla firma contenuta nel Golden Test Vector.

La compilazione iniziale ha evidenziato un conflitto tra il nome di una variabile e la funzione built-in invalid di Yul. L'anomalia Ã¨ stata corretta rinominando la variabile malformedSignature nel test relativo alla malleabilitÃ  ECDSA.

L'installazione delle dipendenze blockchain ha richiesto l'opzione npm ci --allow-git=root per consentire il recupero della dipendenza forge-std giÃ  dichiarata nel progetto. Non sono stati effettuati aggiornamenti forzati delle dipendenze.

I risultati delle suite Python e delle regressioni complessive devono ancora essere registrati.

**Limiti**

Il Notary Engine verifica la consistenza del Compatibility Report, ma non costituisce una prova autonoma della correttezza semantica dell'analisi o della sua provenienza dal workflow autorizzato.

La verifica dell'Active Notary Ã¨ effettuata mediante un'interfaccia iniettata. L'integrazione con il Blockchain Adapter effettivo e la verifica della rete e del contratto destinatario saranno completate durante I-07 e I-08.

La generazione crittografica del nonce non garantisce matematicamente l'assenza di collisioni. L'unicitÃ  definitiva sarÃ  assicurata mediante il vincolo UNIQUE(deployment_id, nonce) previsto dallo schema SQLite.

La consegna dell'attestazione al frontend richiederÃ  il completamento della transazione atomica di persistenza dell'analisi, dell'attestazione e del risultato idempotente.

Il Golden Test Vector Ã¨ stato validato mediante un contratto Solidity isolato. I risultati non costituiscono una verifica completa delle condizioni di ammissione di APIGovernance.

Le misurazioni prestazionali della notarizzazione e del consumo di gas rimangono da eseguire.

**AttivitÃ  successive**

- Confermare i risultati delle suite Python e del regression testing complessivo.
- Completare la peer review e l'integrazione del feature branch.
- Esaminare separatamente le 17 vulnerabilitÃ  segnalate da npm audit, evitando aggiornamenti incompatibili delle dipendenze.
- Implementare la persistenza delle analisi e delle attestazioni durante I-06.
- Integrare le letture blockchain durante I-07.
- Completare il workflow autorizzato di analisi, notarizzazione e persistenza durante I-08.
- Verificare l'interoperabilitÃ  con APIGovernance definitivo e completare la validazione prestazionale durante I-14.

### Implementation â€” I-03: Consumer Dependency Registry

ÃƒË† stata completata l'implementazione e la validazione locale del Consumer Dependency Registry (inclusa la macro-attivitÃƒÂ  **I-03.9 Ã¢â‚¬â€ Testing del Consumer Dependency Registry**), secondo il [Development Plan](DEVELOPMENT_PLAN.md) e le decisioni D-24, D-25, D-46, D-47 e D-50 definite in [SMART_CONTRACT_INTERFACES.md](design/SMART_CONTRACT_INTERFACES.md) e [GOVERNANCE_RULES.md](design/GOVERNANCE_RULES.md)[cite: 3].

**Componenti implementati**

- `blockchain/contracts/ConsumerDependencyRegistry.sol`: registro delle dipendenze Consumer per API con `AccessControl`, one-time binding verificato tramite `staticcall` verso `APIGovernance` e gestione insiemistica tramite `EnumerableSet`.
- `blockchain/contracts/interfaces/IAPIGovernance.sol` e `IConsumerDependencyRegistry.sol`: interfacce Solidity di integrazione.
- `blockchain/contracts/mocks/MockAPIGovernance.sol` (e relativi mock di supporto): simulazione isolata per i test del Registry.
- `blockchain/test/ConsumerDependencyRegistry.ts`: suite di test Hardhat 3 / viem / `node:test` organizzata in 7 categorie (`T-01`Ã¢â‚¬â€œ`T-53`).

**Verifiche eseguite**

- Installazione dipendenze in `blockchain/`: `npm ci --allow-git=all` (con redirect HTTPS `insteadOf` per `forge-std` su npm 12.2.3 / Node.js 26.10.0) Ã¢â‚¬â€ completata.
- Compilazione: `npx hardhat compile --force` Ã¢â‚¬â€ superata (con `APIGovernance.sol` temporaneamente isolato fuori da `contracts/` per non bloccare la compilazione di `I-03` a causa di `Stack too deep`).
- Controllo tipi TypeScript: `npx tsc --noEmit` Ã¢â‚¬â€ superato (0 errori).
- Test mirati Registry (`I-03.9`): `npx hardhat test test/ConsumerDependencyRegistry.ts` Ã¢â‚¬â€ **53/53 passing** (`T-01`Ã¢â‚¬â€œ`T-53`).
- Regression testing complessivo: `npx hardhat test` Ã¢â‚¬â€ **58/58 passing** (3 Solidity, 55 Node/viem).

**Note e attivitÃƒÂ  successive**

- L'isolamento temporaneo di `APIGovernance.sol` ÃƒÂ¨ limitato alla fase di verifica di `I-03`; il contratto di governance (`I-04`) resta da riallineare sul compilatore (`viaIR` / refactoring helper per `createProposal`) e da coprire con la propria suite di test.

### Implementation Ã¢â‚¬â€ I-02: Compatibility Checker

ÃƒË† stata completata l'implementazione e la validazione funzionale locale del Compatibility Checker, secondo il [Development Plan](DEVELOPMENT_PLAN.md) e le decisioni D-14Ã¢â‚¬â€œD-23 definite in [COMPATIBILITY_CHECKER.md](design/COMPATIBILITY_CHECKER.md)[cite: 3].

Il componente realizza il confronto statico tra due specifiche OpenAPI 3.1.x, separando la classificazione tecnica delle modifiche dalla politica di governance applicata mediante lo Strategy Pattern[cite: 3].

| Subtask | AttivitÃƒÂ  completata | Stato |
|---|---|---|
| I-02.1 | Compatibility Report Ã¢â‚¬â€ Pydantic Models | Completato |
| I-02.2 | Abstract Compatibility Strategy | Completato |
| I-02.3 | Reference Resolver | Completato |
| I-02.4 | Structural Comparator | Completato |
| I-02.5 | Path & Operation Compatibility Rules | Completato |
| I-02.6 | Parameter Compatibility Rules | Completato |
| I-02.7 | Request Body Compatibility Rules | Completato |
| I-02.8 | Response Compatibility Rules | Completato |
| I-02.9 | Metadata & UNKNOWN Changes | Completato |
| I-02.10 | BackwardCompatibilityStrategy | Completato |
| I-02.11 | StrictCompatibilityStrategy | Completato |
| I-02.12 | CompatibilityChecker Context & Dependency Injection | Completato |
| I-02.13 | Deterministic Compatibility Report & Hash | Completato |
| I-02.14 | Testing & Performance Benchmark | Completato[cite: 3] |

**Componenti implementati**

- `schemas/compatibility.py`: modelli Pydantic per identitÃƒÂ , evidenze tecniche, classificazioni, riepilogo ed esito del Compatibility Report.
- `reference_resolver.py`: risoluzione dei riferimenti interni mediante JSON Pointer, gestione dei riferimenti ricorsivi e conservazione degli artefatti originali.
- `comparator.py`: confronto strutturale delle specifiche, associazione delle operazioni e composizione dei parametri effettivi.
- `rules/operations.py`: regole relative a path e operazioni HTTP.
- `rules/parameters.py`: regole relative ai parametri effettivi.
- `rules/request_body.py`: regole relative agli schemi e ai media type delle richieste.
- `rules/response.py`: regole relative agli status code, agli schemi e ai media type delle risposte.
- `rules/response_keys.py`: riconoscimento delle chiavi valide del Responses Object, condiviso dalle Response Rules e dalle Metadata Rules.
- `rules/metadata.py`: riconoscimento conservativo dei metadati ammessi.
- `rules/residual.py`: classificazione delle differenze residue come `UNKNOWN`.
- `rules/catalog.py`: coordinamento delle 20 breaking rules, delle 12 non-breaking rules e delle evidenze residue.
- `strategies/base.py`: interfaccia astratta delle strategie.
- `strategies/backward.py`: implementazione della politica Backward.
- `strategies/strict.py`: implementazione della politica Strict.
- `policy.py`: selezione esplicita dell'implementazione associata alla coppia `strategyId` e `policyVersion`, senza fallback.
- `checker.py`: Context dello Strategy Pattern e coordinamento della pipeline mediante Dependency Injection.
- `report.py`: generazione deterministica del report, serializzazione canonica e calcolo SHA-256[cite: 3].

**Verifiche eseguite**

- Test unitari dei modelli, del Reference Resolver, dello Structural Comparator e delle singole famiglie di regole.
- Verifica delle 20 breaking rules e delle 12 non-breaking rules con entrambe le strategie.
- Verifica dei limiti di applicabilitÃƒÂ  delle 32 regole.
- Test di integrazione con lo Shared OpenAPI Package.
- Verifica della conservazione delle classificazioni tecniche indipendentemente dalla politica applicata.
- Verifica della gestione delle differenze `UNKNOWN` e della propagazione degli errori tecnici.
- Verifica della selezione delle politiche supportate e del rifiuto delle revisioni non riconosciute.
- Golden tests, verifica della serializzazione deterministica e riproducibilitÃƒÂ  del `reportHash`.
- Verifica dell'immutabilitÃƒÂ  dell'artefatto canonico e della distinzione tra campi assenti e valori JSON `null`.
- Superamento dei 114 test end-to-end.
- Superamento del regression testing complessivo nell'ambiente locale di sviluppo[cite: 3].

Durante la validazione ÃƒÂ¨ stata individuata e corretta un'anomalia relativa alle modifiche descrittive negli array dei parametri. Il componente Metadata Rules riconosce ora tali modifiche come NBC-11 quando tutte le differenze interne riguardano metadati ammessi, evitando una classificazione `UNKNOWN` non necessaria[cite: 3].

**Performance Benchmark**

ÃƒË† stato eseguito il benchmark preliminare previsto da D-23 in ambiente Windows 11, Python 3.13.7 e processore Intel64 Family 6 Model 186[cite: 3].

Sono state utilizzate specifiche contenenti 10, 25 e 50 operazioni, entrambe le strategie, cinque worker concorrenti e 100 analisi per configurazione, precedute da cinque esecuzioni di warm-up[cite: 3].

| Strategia | Operazioni | Mean (ms) | Median (ms) | P95 (ms) | Max (ms) | Throughput (analisi/s) | Peak Memory (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Backward | 10 | 18.41 | 4.55 | 94.02 | 132.55 | 220.30 | 0.527 |
| Strict | 10 | 20.39 | 14.18 | 62.14 | 114.32 | 216.96 | 0.724 |
| Backward | 25 | 48.54 | 43.70 | 119.05 | 170.10 | 89.64 | 1.381 |
| Strict | 25 | 49.60 | 36.90 | 137.30 | 186.02 | 89.54 | 1.981 |
| Backward | 50 | 108.49 | 86.03 | 258.53 | 360.66 | 44.03 | 4.777 |
| Strict | 50 | 119.74 | 112.16 | 210.80 | 287.19 | 39.78 | 5.379[cite: 3] |

**Risultati complessivi**

- 600 analisi misurate e completate correttamente.
- Nessun errore di esecuzione.
- 100% delle analisi completate entro due secondi.
- P95 massimo osservato: 258,53 ms.
- Latenza individuale massima: 360,66 ms.
- Picco massimo delle allocazioni Python tracciate: 5,379 MiB.
- Determinismo del report verificato in tutte e sei le configurazioni.
- Corrispondenza tra numero atteso e numero rilevato delle modifiche[cite: 3].

L'obiettivo prestazionale preliminare del Compatibility Checker ÃƒÂ¨ stato soddisfatto in tutte le configurazioni sperimentali[cite: 3].

**Scelte implementative**

- Separazione tra classificazione tecnica e decisione della politica.
- Catalogo condiviso dalle strategie Backward e Strict.
- Dependency Injection mediante costruttore.
- Supporto iniziale delle coppie Backward/1 e Strict/2.
- Interruzione dell'analisi in presenza di errori tecnici, senza fallback.
- Gestione conservativa delle differenze residue.
- Whitelist contestuale dei metadati riconosciuti.
- Costruzione centralizzata del Compatibility Report.
- Ordinamento dei rilievi per posizione JSON Pointer, identificatore della regola e byte canonici dell'intero rilievo.
- Calcolo di `reportHash` mediante SHA-256, esterno al contenuto del report.
- Conservazione dei byte canonici e del digest mediante un contenitore immutabile.
- Nessuna nuova dipendenza esterna o modifica all'architettura approvata[cite: 3].

**Limiti**

Il Compatibility Checker realizza un'analisi statica delle specifiche OpenAPI e non costituisce una prova generale di compatibilitÃƒÂ  semantica o comportamentale dei microservizi[cite: 3].

Le modifiche relative a costrutti complessi di JSON Schema, vincoli non supportati e alcuni effetti indiretti dei riferimenti condivisi possono produrre evidenze `UNKNOWN`. L'approccio conservativo puÃƒÂ² comportare l'apertura di finestre di opposizione anche in presenza di modifiche effettivamente retrocompatibili[cite: 3].

Il benchmark comprende il confronto strutturale, la risoluzione dei riferimenti, la classificazione tecnica, l'applicazione della politica, la generazione del report e il calcolo degli hash. Sono esclusi upload, parsing, validazione OpenAPI iniziale, comunicazione RPC, trasporto REST, notarizzazione e persistenza[cite: 3].

La memoria misurata mediante `tracemalloc` rappresenta le allocazioni Python tracciate e non l'intera memoria residente del processo[cite: 3].

I risultati costituiscono una validazione prestazionale preliminare del Checker e non una verifica definitiva di NFR-06[cite: 3].

**AttivitÃƒÂ  successive**

- Integrare il Compatibility Checker con il Notary Engine durante I-05.
- Integrare la persistenza degli artefatti canonici durante I-06.
- Integrare la lettura della politica autorizzata mediante Blockchain Adapter durante I-07.
- Completare il workflow REST di analisi, notarizzazione e persistenza durante I-08.
- Eseguire i benchmark end-to-end delle REST API e del recupero degli artefatti durante I-14.14[cite: 3].

**Prossima attivitÃƒÂ  Ã¢â‚¬â€ I-05: Notary Engine.** Implementare la costruzione, la codifica EIP-712, la firma e la verifica delle attestazioni secondo le decisioni D-36Ã¢â‚¬â€œD-45 definite in [ATTESTATION.md](design/ATTESTATION.md)[cite: 3].

## 17 dicembre 2026

### Implementation Ã¢â‚¬â€ I-01: Shared OpenAPI Package

ÃƒË† stata completata l'implementazione dello Shared OpenAPI Package, secondo il [Development Plan](DEVELOPMENT_PLAN.md) e le decisioni D-07Ã¢â‚¬â€œD-13 definite in [CANONICALIZATION.md](design/CANONICALIZATION.md)[cite: 3].

Il package `contractchain_openapi`, indipendente da FastAPI e dalla blockchain, costituisce l'implementazione condivisa destinata al Backend e all'Embedded Deployment Gate[cite: 3].

| Subtask | AttivitÃƒÂ  completata | Test |
|---|---|---|
| I-01.1 | Secure JSON/YAML Parser | 50 |
| I-01.2 | Offline OpenAPI Validator | 70 |
| I-01.3 | Deterministic JSON Canonicalizer | 35 |
| I-01.4 | SHA-256 Artifact Hashing | 16 |
| I-01.5 | Package Interface & Packaging | 2 |
| I-01.6 | Integration & Golden Tests | 16 |
| **Totale** | | **189**[cite: 3] |

**Componenti implementati**

- `parser.py`: parsing sicuro JSON/YAML, rilevamento dei duplicati, controllo della precisione numerica, delle strutture cicliche e dell'espansione degli alias.
- `validator.py`: validazione OpenAPI 3.1.x offline, controllo delle restrizioni ContractChain e risoluzione dei JSON Pointer interni.
- `canonicalizer.py`: serializzazione JSON deterministica in UTF-8 senza alterazione del documento originale.
- `hashing.py`: calcolo SHA-256 e conversione tra digest binario e rappresentazione esadecimale.
- `__init__.py`: definizione dell'interfaccia pubblica del package.
- `pyproject.toml`: configurazione del packaging e delle dipendenze condivise[cite: 3].

**Verifiche eseguite**

- Test unitari e di integrazione dei componenti.
- Golden tests con byte canonici e digest SHA-256 predeterminati.
- Equivalenza tra documenti YAML, JSON e dizionari Python.
- Verifica della riproducibilitÃƒÂ  in ambiente Windows e Docker Linux.
- Verifica del rifiuto degli input invalidi e dei riferimenti esterni.
- Code review tra i membri del team[cite: 3].

**Scelte implementative**

- Versione iniziale del package: `0.1.0`.
- Packaging mediante setuptools.
- Versione Python di riferimento: 3.13.x.
- Dipendenze applicative coerenti con `backend/requirements.txt`.
- Importazione uniforme attraverso `contractchain_openapi`.
- ProfonditÃƒÂ  massima delle strutture: 100 livelli.
- Numero massimo di nodi: 250.000.
- Controllo conservativo delle chiavi relative ai riferimenti nell'intero documento.
- Distinzione tra errori di validazione ed errori tecnici del validatore[cite: 3].

**Limiti**

La canonicalizzazione non implementa integralmente RFC 8785 e non garantisce equivalenza semantica tra specifiche OpenAPI. Il controllo dei riferimenti puÃƒÂ² rifiutare chiavi riservate presenti in dati esemplificativi. I limiti strutturali introdotti riducono il rischio di esaurimento delle risorse, senza garantire una protezione assoluta[cite: 3].

I test del Compatibility Report utilizzano artefatti sintetici. L'integrazione con il modello definitivo del report e con il Deployment Gate sarÃƒÂ  verificata rispettivamente durante I-02 e I-12[cite: 3].

## 10 dicembre 2026

### Interface Design Ã¢â‚¬â€ Deployment Gate

Il team ha completato la revisione e approvato [DEPLOYMENT_GATE.md](design/DEPLOYMENT_GATE.md), formalizzando le decisioni D-107Ã¢â‚¬â€œD-121 e i relativi allineamenti[cite: 3].

| Decisione | Regola |
|---|---|
| D-107 Ã¢â‚¬â€œ Deployment Gate Responsibilities | Verifica pre-avvio autonoma e read-only on-chain. |
| D-108 Ã¢â‚¬â€œ Gate Integration & Packaging | Embedded Gate integrato nel lifespan FastAPI. |
| D-109 Ã¢â‚¬â€œ Release Identity & Configuration | Provider, slug e versione dichiarata; apiId derivato localmente. |
| D-110 Ã¢â‚¬â€œ Runtime OpenAPI Generation | Specifica generata dall'istanza FastAPI effettiva. |
| D-111 Ã¢â‚¬â€œ Runtime Canonicalization & Hashing | Package condiviso, validazione e SHA-256. |
| D-112 Ã¢â‚¬â€œ Blockchain Connectivity & Trust | Manifest pubblico, controllo di rete e istanza, RPC diretto. |
| D-113 Ã¢â‚¬â€œ Release Authorization Verification | Verifica della tripla autorizzata; solo true consente lo startup. |
| D-114 Ã¢â‚¬â€œ Fail-Fast Startup Lifecycle | Lifespan obbligatorio, un worker nella demo, readiness dopo verifica. |
| D-115 Ã¢â‚¬â€œ Error Handling & Fail-Closed | Blocco all'errore, timeout espliciti, nessun bypass o fallback. |
| D-116 Ã¢â‚¬â€œ Docker Deployment Architecture | Container distinti per release; reti Compose e Nginx. |
| D-117 Ã¢â‚¬â€œ Release Deployment Workflow | Blue-Green Deployment manuale senza arresto preventivo della release attiva. |
| D-118 Ã¢â‚¬â€œ Nginx Reverse Proxy & Traffic Management | Switch dopo Gate/readiness/smoke test, routing per versione per migrazioni. |
| D-119 Ã¢â‚¬â€œ Rollback Management | Ripristino del routing o nuovo startup autorizzato; baseline invariata. |
| D-120 Ã¢â‚¬â€œ Security & Observability | Consorzio cooperativo, governance indipendente, logging locale. |
| D-121 Ã¢â‚¬â€œ Testing & Demonstration Scenario | Demo Order/Payment, NFR-01, NFR-05 e NFR-09, benchmark startup[cite: 3]. |

**Allineamenti.** Nginx aggiunto allo stack, Blue-Green come approccio complementare, HLA aggiornato nel sorgente, verifica della continuitÃƒÂ  precisata senza alterare gli NFR. Nessun cambiamento a Solidity ABI, EIP-712, schema SQLite (21 tabelle), catalogo REST o politiche di governance[cite: 3].

**Limiti.** Il Gate verifica il contratto OpenAPI generato all'avvio nell'infrastruttura cooperativa concordata, non certifica l'intero codice eseguibile. La continuitÃƒÂ  dipende anche da Docker/Nginx; approvazione non significa retrocompatibilitÃƒÂ . Il proxy non decide la governance. La configurazione e il nodo RPC sono fidati; la demo Hardhat non costituisce una rete distribuita reale[cite: 3].

**AttivitÃƒÂ  implementative successive**

- Implementare i package condivisi, il validatore, il Checker, il Notary e gli smart contract con test indipendenti.
- Generare ABI/manifest dal deployment, implementare persistenza, REST, frontend e gestione delle credenziali.
- Implementare listener, Outbox, Git Publisher e Notification Service; predisporre repository e contatti dimostrativi.
- Implementare Embedded Gate, Dockerfile, Compose, immagini Payment v1/v2, Order e Nginx OSS con versione fissata; renderizzare e verificare l'HLA.
- Eseguire golden tests di canonicalizzazione, interoperabilitÃƒÂ  EIP-712, test Solidity/Python/REST, scenari Git/SMTP e test end-to-end Docker/Nginx; misurare gli NFR e il gas. Le verifiche isolate dei frammenti documentali non costituiscono test applicativi del sistema[cite: 3].

### Interface Design Ã¢â‚¬â€ Git Notifier

Il team ha completato la revisione e approvato [GIT_NOTIFIER.md](design/GIT_NOTIFIER.md), le decisioni D-92Ã¢â‚¬â€œD-106 e gli allineamenti documentali, incluso lo schema consolidato D-105[cite: 3].

| Decisione | Regola |
|---|---|
| D-92 Ã¢â‚¬â€œ Consortium Git & Notifier Responsibilities | Worker, Git Publisher e Notification Service interni al backend. |
| D-93 Ã¢â‚¬â€œ GitHub Repository & Access Control | Repository privata separata e credenziale a privilegi limitati. |
| D-94 Ã¢â‚¬â€œ Repository Structure & Naming | Namespace ambiente/API, storico delle versioni e branch per proposta; JSON leggibile verificato. |
| D-95 Ã¢â‚¬â€œ Git Publication Trigger | Pubblicazione dopo ammissione on-chain. |
| D-96 Ã¢â‚¬â€œ Baseline Publication | Bootstrap v1 direttamente su main. |
| D-97 Ã¢â‚¬â€œ Proposal Branch & Commit | Git Data API, commit coerente e verifica baseline. |
| D-98 Ã¢â‚¬â€œ Pull Request Management | Una PR per proposta ammessa, anche Fast-Track. |
| D-99 Ã¢â‚¬â€œ Governance Outcome Synchronization | Merge per Approved, chiusura per Rejected, ordine per API. |
| D-100 Ã¢â‚¬â€œ Notification Trigger & Recipients | Opening allo snapshot e reminder ai Consumer senza opposizione registrata. |
| D-101 Ã¢â‚¬â€œ Email Content & SMTP Integration | Email individuali via SMTP/Mailpit e link verificati; reminder anche senza PR disponibile. |
| D-102 Ã¢â‚¬â€œ Outbox & Worker Lifecycle | Task persistenti e pianificazione in funzione del tempo blockchain. |
| D-103 Ã¢â‚¬â€œ Retry & Failure Management | Backoff, retry limitati e recovery amministrativo Git. |
| D-104 Ã¢â‚¬â€œ External Operation Idempotency | Riconciliazione Git; SMTP best effort senza reinvio automatico di esiti incerti. |
| D-105 Ã¢â‚¬â€œ Persistence & REST Status Mapping | DDL/ER consolidati, 21 tabelle; cancelled e byType nelle viste REST. |
| D-106 Ã¢â‚¬â€œ Security, Testing & Limitations | Verifiche previste e assunzioni operative esplicite[cite: 3]. |

Il DDL consolidato ÃƒÂ¨ stato eseguito isolatamente su SQLite 3.46.1 con 34 controlli mirati superati. Non sono stati rieseguiti integralmente i 31 controlli precedenti; nessun test applicativo, rendering PlantUML, richiesta GitHub operativa, invio SMTP reale o benchmark ÃƒÂ¨ stato eseguito[cite: 3].

**Limiti.** GitHub ÃƒÂ¨ una proiezione eventualmente consistente, dipende dai permessi e dalla disponibilitÃƒÂ  del servizio; la pubblicazione non condiziona il Gate. Le email possono essere perse o avere esito incerto; la consegna non ÃƒÂ¨ garantita. Il reminder usa tempo blockchain (30 s demo / 30 min scenario operativo), non richiede un voto favorevole e non modifica la deadline o il principio di silenzio-assenso. Una decisione giÃƒÂ  registrata non viene annullata da anomalie off-chain[cite: 3].

**AttivitÃƒÂ  rinviate**

- Definire verifica runtime, Fail-Closed, rollback e orchestrazione Docker in [DEPLOYMENT_GATE.md](design/DEPLOYMENT_GATE.md).
- Configurare repository, permessi, credenziale GitHub, contatti e SMTP; implementare migrazioni e servizi, test end-to-end, verifiche temporali Hardhat e benchmark[cite: 3].

### Interface Design Ã¢â‚¬â€ Database Schema

Il team ha completato la revisione e approvato [DATABASE_SCHEMA.md](design/DATABASE_SCHEMA.md), comprese le decisioni D-77Ã¢â‚¬â€œD-91 e gli allineamenti documentali[cite: 3].

| Decisione | Regola approvata |
|---|---|
| D-77 Ã¢â‚¬â€œ Persistence Architecture | SQLite tramite sqlite3 senza ORM; filesystem per artefatti canonici. |
| D-78 Ã¢â‚¬â€œ Database Configuration | Foreign key, WAL, transazioni brevi e migrazioni SQL. |
| D-79 Ã¢â‚¬â€œ Data Types & Identifiers | Rappresentazione esatta dei uint256 e identificatori uniformi. |
| D-80 Ã¢â‚¬â€œ Blockchain Deployment Context | UUID stabile per ambiente e separazione dello storico. |
| D-81 Ã¢â‚¬â€œ Credentials & Organization Contacts | PiÃƒÂ¹ API Key per indirizzo, una email attiva. |
| D-82 Ã¢â‚¬â€œ Artifact Storage | Hash e riferimenti SQLite, byte canonici immutabili nel filesystem. |
| D-83 Ã¢â‚¬â€œ Baseline Preparation Persistence | Preparazione off-chain separata dalla registrazione on-chain. |
| D-84 Ã¢â‚¬â€œ Analysis Persistence | Risultati conclusivi e riferimenti agli artefatti. |
| D-85 Ã¢â‚¬â€œ Attestation Persistence | Relazione 1:1 fra analisi REST completata e attestazione immutabile. |
| D-86 Ã¢â‚¬â€œ Governance Projections | Proiezioni SQLite non autorevoli per storico e consultazione. |
| D-87 Ã¢â‚¬â€œ Proposal Correlation | Associazione opzionale verificata per ambiente e digest. |
| D-88 Ã¢â‚¬â€œ Events & Checkpoint Persistence | Persistenza atomica dei log, proiezioni, attivitÃƒÂ  e checkpoint. |
| D-89 Ã¢â‚¬â€œ REST Idempotency Persistence | Riserva univoca, fingerprint, token di tentativo e risultato atomico. |
| D-90 Ã¢â‚¬â€œ Transactional Outbox Persistence | AttivitÃƒÂ  persistenti, pubblicazioni Git e notifiche individuali. |
| D-91 Ã¢â‚¬â€œ Integrity, Recovery & Testing | Vincoli, indici, retention, backup e verifiche[cite: 3]. |

Il DDL iniziale comprende 21 tabelle, incluse 20 applicative e una tecnica per le migrazioni. ÃƒË† stato verificato isolatamente su SQLite 3.46.1 con 31 controlli superati, inclusi vincoli, tipi, deduplicazione, integritÃƒÂ  e rollback. Non ÃƒÂ¨ ancora stato applicato al database di progetto; non sono stati eseguiti test applicativi, crittografici, concorrenti multi-processo o benchmark. Il diagramma ER ÃƒÂ¨ definito in PlantUML; il rendering resta da verificare[cite: 3].

**Limiti e assunzioni.** SQLite ha un solo writer, il filesystem non partecipa alla transazione SQL e l'indice puÃƒÂ² essere arretrato. Il contesto di deployment richiede verifica e gestione amministrativa dei reset. Le API Key non provano il possesso del wallet. La deduplicazione delle attivitÃƒÂ  locali non garantisce Exactly-Once degli effetti GitHub/SMTP[cite: 3].

**AttivitÃƒÂ  rinviate**

- Completare il workflow Git/PR, contatti, stati delle attivitÃƒÂ , retry, riconciliazione e mapping REST in [GIT_NOTIFIER.md](design/GIT_NOTIFIER.md), con eventuale affinamento del DDL D-90.
- Definire verifica runtime, Fail-Closed, rollback e orchestrazione in [DEPLOYMENT_GATE.md](design/DEPLOYMENT_GATE.md).
- Implementare migrazioni, Repository e gestione degli artefatti; eseguire test di concorrenza, integrazione, interoperabilitÃƒÂ , recovery e benchmark[cite: 3].

## 9 dicembre 2026

### Interface Design Ã¢â‚¬â€ REST API
Il team ha completato la revisione e approvato [REST_API.md](design/REST_API.md), formalizzando le decisioni D-62Ã¢â‚¬â€œD-76[cite: 3].

| Decisione | Regola approvata |
|---|---|
| D-62 Ã¢â‚¬â€œ REST API Responsibilities | Separazione delle operazioni off-chain dalle transazioni blockchain firmate mediante wallet. |
| D-63 Ã¢â‚¬â€œ API Versioning & Conventions | Prefisso /api/v1 e convenzioni uniformi di rappresentazione dei dati. |
| D-64 Ã¢â‚¬â€œ Authentication & Authorization | API Key associate agli indirizzi Ethereum mediante provisioning amministrativo e verifica dei privilegi on-chain. |
| D-65 Ã¢â‚¬â€œ Baseline Preparation | Preparazione off-chain della baseline mediante endpoint amministrativo. |
| D-66 Ã¢â‚¬â€œ Candidate Upload & Analysis | Il Provider dichiara la versione candidata. Il backend verifica la coerenza con la baseline corrente. |
| D-67 Ã¢â‚¬â€œ Attestation Delivery | Restituzione e recupero delle attestazioni EIP-712 complete dopo persistenza riuscita. |
| D-68 Ã¢â‚¬â€œ Proposal Synchronization | Correlazione tra attestazioni e proposte mediante attestationDigest. |
| D-69 Ã¢â‚¬â€œ Artifact Retrieval | Recupero controllato degli artefatti e verifica dei byte canonici mediante SHA-256. |
| D-70 Ã¢â‚¬â€œ Governance Query API | Consultazione dello stato autorevole on-chain e dello storico indicizzato in SQLite. |
| D-71 Ã¢â‚¬â€œ Notification & Git Status | Consultazione separata dello stato della pubblicazione Git e delle notifiche. |
| D-72 Ã¢â‚¬â€œ Request & Response Models | Modelli Pydantic tipizzati e separati dalla persistenza. |
| D-73 Ã¢â‚¬â€œ Error Handling | Errori applicativi strutturati e codici HTTP coerenti. |
| D-74 Ã¢â‚¬â€œ Idempotency & Concurrency | Idempotency-Key per le richieste di creazione e gestione delle analisi concorrenti. |
| D-75 Ã¢â‚¬â€œ API Security & Input Limits | Validazione, protezione delle credenziali e limiti configurabili. |
| D-76 Ã¢â‚¬â€œ API Documentation & Testing | Documentazione OpenAPI, test pytest e benchmark end-to-end[cite: 3]. |

**Limiti e assunzioni di fiducia.** Il consorzio ÃƒÂ¨ responsabile del provisioning delle API Key e della loro associazione agli indirizzi Ethereum delle organizzazioni. L'autenticazione REST non dimostra il possesso del wallet e non consente di firmare transazioni blockchain. La compromissione di una API Key puÃƒÂ² consentire accessi indebiti alle funzionalitÃƒÂ  off-chain fino alla revoca della credenziale[cite: 3].

L'indice SQLite puÃƒÂ² risultare temporaneamente arretrato rispetto alla blockchain. La correlazione delle proposte avviene mediante digest delle attestazioni e non mediante identificatori dichiarati arbitrariamente dal frontend[cite: 3].

**AttivitÃƒÂ  rinviate**

- Definire tabelle, relazioni, vincoli e indici SQLite in [DATABASE_SCHEMA.md](design/DATABASE_SCHEMA.md).
- Definire la persistenza delle credenziali REST, delle richieste idempotenti, delle analisi, delle attestazioni e delle correlazioni con le proposte.
- Definire pubblicazione Git, Pull Request, notifiche e politiche di retry in [GIT_NOTIFIER.md](design/GIT_NOTIFIER.md).
- Definire la configurazione del Deployment Gate e il processo di rilascio in [DEPLOYMENT_GATE.md](design/DEPLOYMENT_GATE.md).
- Eseguire i test applicativi, i test di interoperabilitÃƒÂ  e i benchmark durante l'implementazione[cite: 3].

Non sono stati eseguiti test applicativi durante questa fase documentale[cite: 3].

### Interface Design Ã¢â‚¬â€ SMART CONTRACT INTERFACES
Il team ha approvato definitivamente [SMART_CONTRACT_INTERFACES.md](design/SMART_CONTRACT_INTERFACES.md). Sono approvati anche gli aggiornamenti di allineamento a [API_IDENTITY.md](design/API_IDENTITY.md), [GOVERNANCE_RULES.md](design/GOVERNANCE_RULES.md), [ATTESTATION.md](design/ATTESTATION.md), [ARCHITECTURE.md](ARCHITECTURE.md), [PATTERNS.md](PATTERNS.md) e [TECHNOLOGY_STACK.md](TECHNOLOGY_STACK.md). E' stato aggiornato [ContractChain_HLA.svg](diagrams/high_level_architecture/ContractChain_HLA.svg)[cite: 3].

| Decisione | Regola |
| --- | --- |
| D-46 Ã¢â‚¬â€œ Smart Contract Responsibilities | Governance custodisce identitÃƒÂ , proposte e release. Registry custodisce le dipendenze correnti. |
| D-47 Ã¢â‚¬â€œ Contract Binding & Deployment | Registry distribuito per primo e collegato una sola volta al Governance. |
| D-48 Ã¢â‚¬â€œ API Identity & Registration | Slug ASCII validato ed identitÃƒÂ  derivata dal Provider. Bootstrap amministrativo della v1. |
| D-49 Ã¢â‚¬â€œ Solidity Data Structures | Tipi espliciti, esistenza separata dallo stato e identificatori globali progressivi. |
| D-50 Ã¢â‚¬â€œ Consumer Dependency Registry Interface | Accesso amministrativo alle dipendenze, appartenenza ed enumerazione tramite EnumerableSet. |
| D-51 Ã¢â‚¬â€œ Proposal Admission Interface | Una sola operazione di ammissione per entrambi i percorsi. |
| D-52 Ã¢â‚¬â€œ Consumer Snapshot Management | Copia atomica degli indirizzi e indice di eleggibilitÃƒÂ  per proposta. |
| D-53 Ã¢â‚¬â€œ Objection Interface | Opposizione individuale irrevocabile entro la finestra. |
| D-54 Ã¢â‚¬â€œ Finalization Interface | Finalizzazione permissionless dalla deadline, con ramo esplicito per elettorato vuoto. |
| D-55 Ã¢â‚¬â€œ Release Authorization Interface | Autorizzazioni persistenti per API e versione con confronto esatto dellÃ¢â‚¬â„¢hash. |
| D-56 Ã¢â‚¬â€œ Compatibility Policy Interface | Lettura coerente e aggiornamento versionato della politica globale. |
| D-57 Ã¢â‚¬â€œ Notary Key Management Interface | Una chiave attiva e fino a due riserve. Ritiro definitivo. |
| D-58 Ã¢â‚¬â€œ Read & Query Interfaces | Getter puntuali e predicati, storico indicizzato dai log. |
| D-59 Ã¢â‚¬â€œ Smart Contract Events & Custom Errors | Eventi ordinati, custom errors e azioni degli handler. |
| D-60 Ã¢â‚¬â€œ Blockchain Event Processing | Polling, checkpoint verificato e attivitÃƒÂ  di notifica persistenti. |
| D-61 Ã¢â‚¬â€œ Storage, Gas & Testing | Costi, invarianti e verifiche previste per contratti e backend[cite: 3]. |

**Limiti e verifiche.** Bootstrap, dipendenze, politica e chiavi notarili dipendono dallÃ¢â‚¬â„¢amministrazione del consorzio. La correttezza dellÃ¢â‚¬â„¢analisi dipende dal backend e dal Trusted Notary. La copia dello snapshot ha costo lineare rispetto ai Consumer e il limite pratico richiede misure del gas. La finalizzazione richiede una transazione permissionless. Le release precedentemente approvate conservano lÃ¢â‚¬â„¢autorizzazione. Il polling puÃƒÂ² ritardare le notifiche; un arresto dopo lÃ¢â‚¬â„¢accettazione SMTP puÃƒÂ² duplicare un invio. Reset e hash del checkpoint incoerenti richiedono sospensione e riallineamento controllato[cite: 3].

**AttivitÃƒÂ  rinviate**
- Definire endpoint, paginazione e modelli Pydantic in [REST_API.md](design/REST_API.md), indicato come prossimo documento da progettare.
- Definire tabelle, indici e persistenza di eventi, attestazioni e attivitÃƒÂ  in [DATABASE_SCHEMA.md](design/DATABASE_SCHEMA.md).
- Definire contatti, pubblicazione Git e Pull Request, correlazione degli artefatti, retry e coordinamento dei worker in [GIT_NOTIFIER.md](design/GIT_NOTIFIER.md).
- Definire configurazione del Gate, rollback e orchestrazione Docker in [DEPLOYMENT_GATE.md](design/DEPLOYMENT_GATE.md).
- Durante lÃ¢â‚¬â„¢implementazione, compilare le interfacce, generare le ABI, verificare interoperabilitÃƒÂ  e recupero dopo errori e misurare prestazioni e consumo del gas[cite: 3].

## 7 dicembre 2026

### Interface Design Ã¢â‚¬â€ Attestation

Il team ha approvato definitivamente [ATTESTATION.md](design/ATTESTATION.md), incluse le tre precisazioni sugli invarianti, sui limiti delle chiavi notarili e sulla verifica storica del report. Sono approvati anche gli aggiornamenti di allineamento a [API_IDENTITY.md](design/API_IDENTITY.md) e [GOVERNANCE_RULES.md](design/GOVERNANCE_RULES.md)[cite: 3].

| Decisione | Regola approvata |
|---|---|
| D-36 Ã¢â‚¬â€œ Attestation Data Structure | Una firma copre i dodici campi tipizzati descritti nel Ã‚Â§3 di ATTESTATION.md. |
| D-37 Ã¢â‚¬â€œ Digital Signature Standard | ECDSA su secp256k1, firma Ethereum di 65 byte e recupero del firmatario con OpenZeppelin. |
| D-38 Ã¢â‚¬â€œ Typed Structured Data Encoding | EIP-712, primary type `Attestation`, ordine e tipi dei campi fissi. |
| D-39 Ã¢â‚¬â€œ Domain Separation | Il dominio lega il protocollo alla rete e allÃ¢â‚¬â„¢istanza del Governance Smart Contract. |
| D-40 Ã¢â‚¬â€œ Replay Protection | Ogni attestazione ha un nonce casuale di 32 byte, consumabile una sola volta nellÃ¢â‚¬â„¢istanza. |
| D-41 Ã¢â‚¬â€œ Attestation Validity & Expiration | Scadenza firmata calcolata dal tempo della blockchain. Ammissione solo prima di `expiresAt`. |
| D-42 Ã¢â‚¬â€œ Notary Identity & Key Rotation | Un Trusted Notary logico, al massimo una chiave attiva e fino a due chiavi di riserva. Rotazione e revoca sono amministrative. |
| D-43 Ã¢â‚¬â€œ Attestation Generation Workflow | Solo il risultato conclusivo della pipeline autorizzata puÃƒÂ² essere firmato e consegnato dopo la persistenza. |
| D-44 Ã¢â‚¬â€œ On-Chain Attestation Verification | Il contratto verifica firma, firmatario attivo e condizioni di ammissione nella transazione del Provider. |
| D-45 Ã¢â‚¬â€œ Attestation Persistence & Auditability | Artefatti e attestazioni complete off-chain. Digest, firmatario recuperato e dati di governance on-chain[cite: 3]. |

**Limiti e assunzioni di fiducia.** La verifica on-chain della firma garantisce autenticitÃƒÂ  e integritÃƒÂ  delle dichiarazioni firmate. LÃ¢â‚¬â„¢effettiva esecuzione e la correttezza dellÃ¢â‚¬â„¢analisi dipendono dal backend e dal Trusted Notary. Il consorzio ÃƒÂ¨ responsabile della custodia delle riserve e della rotazione delle chiavi, che richiede un intervento amministrativo. La revoca di emergenza puÃƒÂ² sospendere le nuove ammissioni. Le proposte giÃƒÂ  ammesse proseguono e le release giÃƒÂ  autorizzate conservano la propria autorizzazione[cite: 3].

Un reset completo di Hardhat puÃƒÂ² ricreare lo stesso dominio EIP-712 con lo stato dei nonce azzerato. Il nuovo ambiente richiede lÃ¢â‚¬â„¢invalidazione degli artefatti locali precedenti e chiavi notarili dedicate. LÃ¢â‚¬â„¢audit storico dipende dalla disponibilitÃƒÂ  degli artefatti off-chain e dei dati storici della blockchain. Per verificare `reportHash` si applica SHA-256 ai byte canonici originariamente conservati[cite: 3].

**AttivitÃƒÂ  rinviate**

- Definire strutture Solidity, funzioni ABI, eventi e interazioni tra smart contract in [SMART_CONTRACT_INTERFACES.md](design/SMART_CONTRACT_INTERFACES.md). Dopo lÃ¢â‚¬â„¢approvazione delle interfacce, aggiornare il diagramma HLA.
- Definire i modelli REST e Pydantic in [REST_API.md](design/REST_API.md) e lo schema di persistenza delle attestazioni in [DATABASE_SCHEMA.md](design/DATABASE_SCHEMA.md).
- Durante lÃ¢â‚¬â„¢implementazione, generare il Golden Test Vector EIP-712 e verificarne lÃ¢â‚¬â„¢interoperabilitÃƒÂ  tra Python e Solidity. Il vettore non ÃƒÂ¨ ancora stato verificato.
- Eseguire i test applicativi e crittografici, i benchmark prestazionali e le misure di consumo del gas. In questa fase documentale non sono stati eseguiti test applicativi[cite: 3].

### Interface Design Ã¢â‚¬â€ Governance Rules

Il team ha completato la revisione e approvato [GOVERNANCE_RULES.md](design/GOVERNANCE_RULES.md), comprese le precisazioni sulla D-34. Sono completati **4 documenti su 10 (40%)**: API Identity, Canonicalization, Compatibility Checker e Governance Rules. Le decisioni implementative approvate coprono **D-01Ã¢â‚¬â€œD-35**. Il prossimo documento ÃƒÂ¨ [ATTESTATION.md](design/ATTESTATION.md)[cite: 3].

| Decisione approvata | Regola |
|---|---|
| D-24 Ã¢â‚¬â€œ Roles & Access Control | LÃ¢â‚¬â„¢amministratore supervisiona il bootstrap e gestisce Registry e politica. Il Provider propone per la propria API, il Consumer puÃƒÂ² opporsi se avente diritto e il Trusted Notary firma lÃ¢â‚¬â„¢attestazione tecnica. |
| D-25 Ã¢â‚¬â€œ Consumer Dependency Registration | Il consorzio amministra il Consumer Dependency Registry. Le adesioni sono associate allÃ¢â‚¬â„¢identitÃƒÂ  stabile dellÃ¢â‚¬â„¢API. |
| D-26 Ã¢â‚¬â€œ Proposal State Machine | Gli stati sono `Pending`, `Approved` e `Rejected`. Gli ultimi due sono terminali. Ogni API ammette al massimo una proposta `Pending`. |
| D-27 Ã¢â‚¬â€œ Proposal Admission & Fast-Track | Entrambi i percorsi verificano Provider, attestazione, baseline, candidata, politica e slot libero. Dopo lÃ¢â‚¬â„¢ammissione, `hasBreaking=false` comporta approvazione e autorizzazione atomiche con aggiornamento della baseline. Con `true` si apre la finestra. |
| D-28 Ã¢â‚¬â€œ Objection Window Duration | La durata positiva ÃƒÂ¨ configurata al deployment e immutabile per istanza. Sono ammesse opposizioni solo prima della deadline. |
| D-29 Ã¢â‚¬â€œ Objection Threshold | Con `N > 0` servono `floor(N / 2) + 1` opposizioni per il rigetto. La maggioranza assoluta si calcola su tutti gli aventi diritto nello snapshot, senza quorum minimo di partecipazione. |
| D-30 Ã¢â‚¬â€œ Objection Management | Ogni Consumer avente diritto puÃƒÂ² presentare una sola opposizione irrevocabile per proposta. La partecipazione ÃƒÂ¨ facoltativa. |
| D-31 Ã¢â‚¬â€œ Consumer Snapshot | AllÃ¢â‚¬â„¢apertura sono fissati aventi diritto, numerositÃƒÂ , soglia e deadline. Il Notifier usa questo snapshot, che rimane valido anche se il Registry cambia. |
| D-32 Ã¢â‚¬â€œ Proposal Finalization | A partire dalla deadline qualsiasi account puÃƒÂ² finalizzare con una transazione. Fino alla sua esecuzione la proposta resta `Pending`. |
| D-33 Ã¢â‚¬â€œ Zero-Consumer Scenario | Con zero Consumer e flag falso si applica il Fast-Track. Con flag vero la proposta attende la finestra ordinaria con snapshot vuoto e viene approvata alla finalizzazione. |
| D-34 Ã¢â‚¬â€œ Compatibility Policy Authorization | Il consorzio autorizza e versiona on-chain una politica globale, inizialmente Backward/1. Il backend legge strategia e versione insieme o dallo stesso stato della blockchain e usa lÃ¢â‚¬â„¢implementazione delle regole della revisione autorizzata. Se la revisione manca, interrompe il flusso senza fallback nÃƒÂ© attestazione utilizzabile. AllÃ¢â‚¬â„¢ammissione il contratto rifiuta attestazioni obsolete. Le proposte giÃƒÂ  ammesse conservano la politica originaria. |
| D-35 Ã¢â‚¬â€œ Previous Release Authorization | La Current Baseline ÃƒÂ¨ lÃ¢â‚¬â„¢ultima versione approvata per API e guida le analisi successive. Le Authorized Releases conservano tutte le triple approvate `(apiId, version, openApiHash)`, anche per il rollback[cite: 3]. |

Il team ha approvato gli aggiornamenti a [ARCHITECTURE.md](ARCHITECTURE.md), [PATTERNS.md](PATTERNS.md), [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md), [REQUIREMENTS.md](REQUIREMENTS.md), [TECHNOLOGY_STACK.md](TECHNOLOGY_STACK.md), [API_IDENTITY.md](design/API_IDENTITY.md), [CANONICALIZATION.md](design/CANONICALIZATION.md) e [COMPATIBILITY_CHECKER.md](design/COMPATIBILITY_CHECKER.md)[cite: 3].

**Limiti e fiducia.** Il bootstrap e le adesioni prima dello snapshot dipendono dallÃ¢â‚¬â„¢amministrazione del consorzio. La firma permette di verificare la provenienza dellÃ¢â‚¬â„¢attestazione e la politica dichiarata. La corretta esecuzione delle regole dipende dal backend e dal Trusted Notary. Il silenzio di un Consumer non prova una revisione umana. Con pochi Consumer il potere di opposizione ÃƒÂ¨ concentrato, mentre al crescere dellÃ¢â‚¬â„¢elettorato aumenta il costo della copia on-chain. La finalizzazione richiede che qualcuno invii una transazione. Una release obsoleta o vulnerabile puÃƒÂ² restare autorizzata. La continuitÃƒÂ  del servizio dipende anche dal deployment Docker[cite: 3].

**AttivitÃƒÂ  rinviate**

- Definire in [ATTESTATION.md](design/ATTESTATION.md) il formato, la codifica crittografica firmata e la replay protection dellÃ¢â‚¬â„¢attestazione notarile.
- Definire firme ABI, strutture dati ed eventi in [SMART_CONTRACT_INTERFACES.md](design/SMART_CONTRACT_INTERFACES.md). Aggiornare in seguito il diagramma HLA, inclusa lÃ¢â‚¬â„¢etichetta preliminare `castVote()`.
- Specificare come il [Notifier](design/GIT_NOTIFIER.md) recupera lo snapshot e come il [Deployment Gate](design/DEPLOYMENT_GATE.md) verifica la release, gestisce il rollback e si integra nel deployment.
- Eseguire i test applicativi e i benchmark del consumo di gas delle operazioni di scrittura, misurando in particolare il costo dello snapshot al variare del numero di Consumer[cite: 3].

## 5 dicembre 2026

### Interface Design Ã¢â‚¬â€ Compatibility Checker

Il team ha completato la progettazione del Compatibility Checker e ha approvato le decisioni D-14Ã¢â‚¬â€œD-23. Ha approvato anche lÃ¢â‚¬â„¢allineamento di `design/CANONICALIZATION.md`, `ARCHITECTURE.md`, `PATTERNS.md`, `PROJECT_CONTEXT.md` e `TECHNOLOGY_STACK.md`. [Documento approvato](design/COMPATIBILITY_CHECKER.md)[cite: 3]

| Decisione | Regola approvata |
|---|---|
| D-14 Ã¢â‚¬â€œ Modello di analisi | Il Checker confronta staticamente la candidata con lÃ¢â‚¬â„¢ultima baseline approvata on-chain per lo stesso `apiId`. A paritÃƒÂ  di artefatti, strategia e versione della politica, il risultato ÃƒÂ¨ deterministico. |
| D-15 Ã¢â‚¬â€œ Strategie concrete | La configurazione autorizzata seleziona `BackwardCompatibilityStrategy` (predefinita) o `StrictCompatibilityStrategy`. Condividono la classificazione tecnica. Strict richiede revisione anche per le modifiche strutturali classificate `NON_BREAKING`. |
| D-16 Ã¢â‚¬â€œ Breaking rules | Le 20 regole BC-01Ã¢â‚¬â€œBC-20 identificano modifiche `BREAKING` tenendo conto degli effetti su operazioni, input e output. |
| D-17 Ã¢â‚¬â€œ Non-breaking rules | Le 12 regole NBC-01Ã¢â‚¬â€œNBC-12 identificano modifiche `NON_BREAKING` quando sono soddisfatte le rispettive precondizioni. |
| D-18 Ã¢â‚¬â€œ Riferimenti | Il resolver segue i JSON Pointer interni separatamente nella baseline e nella candidata e rileva i cicli. Gli artefatti canonici restano integri. |
| D-19 Ã¢â‚¬â€œ Modifiche non classificabili | Ogni differenza rilevante deve essere documentata. Se il confronto si completa ma una differenza resta fuori catalogo, il report la registra come `UNKNOWN` con posizione e motivo. Entrambe le strategie richiedono lÃ¢â‚¬â„¢Objection Window. Input invalidi o vietati, errori tecnici e analisi interrotte bloccano il flusso prima dellÃ¢â‚¬â„¢attestazione. |
| D-20 Ã¢â‚¬â€œ Compatibility Report | Il report JSON ÃƒÂ¨ deterministico, versionato e immutabile. Distingue la classificazione tecnica di ogni modifica dalla decisione di revisione presa dalla strategia. |
| D-21 Ã¢â‚¬â€œ Significato operativo di `hasBreaking` | Ad analisi conclusa, il flag ÃƒÂ¨ `true` se almeno una modifica ha `requiresReview=true`, anche con zero rotture accertate. LÃ¢â‚¬â„¢esito ÃƒÂ¨ `REQUIRES_REVIEW` e si apre lÃ¢â‚¬â„¢Objection Window. Con `false` lÃ¢â‚¬â„¢esito ÃƒÂ¨ `COMPATIBLE` e la proposta puÃƒÂ² accedere al Fast-Track, subordinato ai controlli on-chain. UnÃ¢â‚¬â„¢analisi fallita non produce un flag utilizzabile. |
| D-22 Ã¢â‚¬â€œ Interfaccia e struttura interna | Nel backend il Context riceve la strategia tramite dependency injection. Il confronto usa comparator, resolver, catalogo di regole e modelli Pydantic. |
| D-23 Ã¢â‚¬â€œ Test e benchmark | Sono previsti test pytest per regole, strategie e integrazione, benchmark del Checker e misure end-to-end. La verifica delle prestazioni resta da eseguire durante lÃ¢â‚¬â„¢implementazione[cite: 3]. |

**Limiti.** Il Checker valuta le specifiche OpenAPI. Il comportamento a runtime e le aspettative non dichiarate dei Consumer restano fuori perimetro. Una proposta con rilievi `UNKNOWN` puÃƒÂ² essere approvata per silenzio-assenso secondo le regole on-chain. Il report conserva lÃ¢â‚¬â„¢incertezza tecnica anche dopo lÃ¢â‚¬â„¢approvazione[cite: 3].

**Decisioni rinviate.** Restano da definire configurazione e autorizzazione della politica, firme Python, dettagli della serializzazione versionata del report (incluso lÃ¢â‚¬â„¢ordinamento a paritÃƒÂ  di posizione) e perimetro esatto dei metadati ammessi. I documenti dedicati preciseranno le regole temporali e decisionali dellÃ¢â‚¬â„¢opposizione, la struttura firmata dellÃ¢â‚¬â„¢attestazione e le interfacce di persistenza e REST[cite: 3].

**Prossima attivitÃƒÂ  Ã¢â‚¬â€ Governance Rules.** Definire le regole di opposizione e finalizzazione delle proposte in [GOVERNANCE_RULES.md](design/GOVERNANCE_RULES.md)[cite: 3].

## 4 dicembre 2026

### Interface Design Ã¢â‚¬â€ OpenAPI Canonicalization

La progettazione di **OpenAPI Canonicalization** ÃƒÂ¨ completata. Il team ha revisionato e approvato il documento che definisce come backend e Deployment Gate ottengono gli stessi byte canonici e la stessa impronta per una specifica. [Documento approvato](design/CANONICALIZATION.md)[cite: 3]

| Decisione | Regola approvata |
|---|---|
| D-07 Ã¢â‚¬â€œ OpenAPI Version Support | Sono ammesse solo specifiche OpenAPI 3.1.x, senza conversioni automatiche. La versione applicativa approvata fa fede on-chain. |
| D-08 Ã¢â‚¬â€œ Supported Input Formats | YAML e JSON in UTF-8 confluiscono nello stesso modello dati JSON tramite parsing sicuro con PyYAML e `json`. Le chiavi duplicate sono rifiutate a ogni livello. |
| D-09 Ã¢â‚¬â€œ Canonicalization Algorithm | La serializzazione JSON deterministica ordina ricorsivamente le chiavi e conserva ordine degli array, stringhe, metadati ed estensioni. Gli hash descrivono la rappresentazione canonica. La compatibilitÃƒÂ  richiede unÃ¢â‚¬â„¢analisi distinta. |
| D-10 Ã¢â‚¬â€œ Reference Management | Le specifiche sono autocontenute. I riferimenti interni tramite JSON Pointer vengono verificati e conservati senza espansione. LÃ¢â‚¬â„¢hash comprende anche `components`. I riferimenti esterni sono esclusi. |
| D-11 Ã¢â‚¬â€œ Document Validation | Sono previsti tre livelli di controllo: parsing, conformitÃƒÂ  OpenAPI e restrizioni ContractChain. Per la validazione offline ÃƒÂ¨ concordata la futura dipendenza `openapi-spec-validator`. Input invalidi, casi non supportati ed errori interrompono il flusso prima di unÃ¢â‚¬â„¢attestazione utilizzabile. |
| D-12 Ã¢â‚¬â€œ Artifact Hashing | `openApiHash` e `reportHash` sono SHA-256 dei byte canonici dei rispettivi artefatti. Il report conservato ÃƒÂ¨ immutabile. Keccak-256 resta dedicato ad `apiId`. |
| D-13 Ã¢â‚¬â€œ Shared Canonicalization Library | ÃƒË† prevista lÃ¢â‚¬â„¢introduzione del package Python `shared/contractchain_openapi/`, indipendente da FastAPI e dalla blockchain. Backend e Deployment Gate useranno la stessa versione per canonicalizzazione e hashing[cite: 3]. |

**Verifiche da svolgere durante lÃ¢â‚¬â„¢implementazione**

- **Strutture YAML cicliche.** Verificare che i cicli introdotti da alias YAML siano rilevati e rifiutati prima della serializzazione JSON. Verificare separatamente gli schemi con un `$ref` interno ricorsivo, che deve essere conservato senza espansione.
- **Precisione numerica.** Verificare i casi limite del parsing e della serializzazione per individuare perdite di precisione. Includere il caso di `1` e `1.0`, che possono avere byte canonici distinti.
- **RiproducibilitÃƒÂ  delle dipendenze.** Verificare che le dipendenze del package siano riproducibili negli ambienti del backend e del Gate. Eseguire gli stessi golden tests su Windows e in Docker Linux e confrontare byte e digest con i valori attesi[cite: 3].

**Decisioni rinviate.** La struttura del Compatibility Report, le strategie di confronto, le breaking changes e i casi non analizzabili saranno definiti nel documento del Compatibility Checker. Campi e codifica firmata dellÃ¢â‚¬â„¢attestazione spettano al [documento sullÃ¢â‚¬â„¢attestazione](design/ATTESTATION.md). Restano per la fase implementativa il packaging, la distribuzione nei container, le interfacce Python e la configurazione di PyYAML e del validatore offline[cite: 3].

**Prossima attivitÃƒÂ  Ã¢â‚¬â€ Compatibility Checker.** Definire le strategie di confronto, i criteri di classificazione degli esiti e la struttura del report. [Documento di progettazione](design/COMPATIBILITY_CHECKER.md)[cite: 3]

## 3 dicembre 2026

Il prototipo dispone della configurazione iniziale di frontend, backend, blockchain e SMTP di test. Nel codice esaminato il percorso dallÃ¢â‚¬â„¢upload di una specifica allÃ¢â‚¬â„¢autorizzazione del rilascio ÃƒÂ¨ ancora da implementare. La configurazione esaminata corrisponde alla revisione `a3ed85b` di `main`[cite: 3].

La raccolta delle informazioni sullÃ¢â‚¬â„¢ambiente di sviluppo ÃƒÂ¨ completata[cite: 3].

### Interface Design

Il team ha completato la revisione e approvato **API Identity & Versioning**. [Documento approvato](design/API_IDENTITY.md)[cite: 3]

| Decisione | Regola approvata |
|---|---|
| D-01 Ã¢â‚¬â€œ Organization Identity | Un indirizzo Ethereum stabile identifica lÃ¢â‚¬â„¢organizzazione (`address` in Solidity). I ruoli Provider e Consumer dipendono dalla singola API. |
| D-02 Ã¢â‚¬â€œ API Identity | LÃ¢â‚¬â„¢identificatore stabile `apiId`, di tipo `bytes32`, ÃƒÂ¨ calcolato con `keccak256(abi.encode(providerAddress, apiName))` sul nome normalizzato. SHA-256 verifica lÃ¢â‚¬â„¢integritÃƒÂ  degli artefatti. |
| D-03 Ã¢â‚¬â€œ API Versioning | La numerazione parte da 1. La candidata ÃƒÂ¨ lÃ¢â‚¬â„¢ultima versione approvata piÃƒÂ¹ uno. Ogni tentativo ha un `proposalId` distinto e resta nello storico anche in caso di rigetto, che lascia invariata la versione approvata. |
| D-04 Ã¢â‚¬â€œ Initial Baseline Registration | LÃ¢â‚¬â„¢amministratore autorizzato supervisiona il bootstrap manuale. Dopo validazione, canonicalizzazione e SHA-256 della specifica, la funzione provvisoriamente denominata `registerBaseline` registra la versione 1 una sola volta per API, con tracciabilitÃƒÂ  on-chain. |
| D-05 Ã¢â‚¬â€œ Baseline Selection | Il Compatibility Checker usa lÃ¢â‚¬â„¢ultima versione approvata on-chain. Il Governance Smart Contract verifica che versione e hash della baseline analizzata siano ancora correnti. Una nuova approvazione aggiorna la baseline indipendentemente dal deployment. |
| D-06 Ã¢â‚¬â€œ Concurrent Proposals | ÃƒË† ammessa al massimo una proposta `Pending` per API. API diverse possono procedere in parallelo. Dopo lÃ¢â‚¬â„¢approvazione o il rigetto si puÃƒÂ² presentare un nuovo tentativo. Una baseline superata comporta il rifiuto anche in fast-track[cite: 3]. |

**Questioni rinviate ai successivi documenti di progettazione**

- Regola esatta di normalizzazione di `apiName`, compreso il trattamento di maiuscole, spazi e Unicode.
- Regole per ottenere i byte canonici della specifica OpenAPI e codifica dellÃ¢â‚¬â„¢attestazione firmata che collega analisi, baseline e candidata.
- Generazione e tipo di `proposalId`, firme ABI ed eventi, endpoint REST e schema SQLite.
- Politica di revoca delle autorizzazioni al rilascio delle versioni precedenti[cite: 3].

**AttivitÃƒÂ  prevista al 3 dicembre Ã¢â‚¬â€ OpenAPI Canonicalization.** Definire come ottenere dalla specifica OpenAPI i byte canonici su cui calcolare SHA-256. [Documento di progettazione](design/CANONICALIZATION.md)[cite: 3]

### Versioni osservate

Le versioni rilevate dallo sviluppatore su Windows sono il riferimento per configurare i PC del team. La colonna Codex Cloud riporta i risultati della precedente verifica[cite: 3].

| Strumento | Ambiente locale Windows | Codex Cloud |
|---|---|---|
| Node.js | 26.10.0 | 24.22.3 |
| npm | 12.2.3 | 11.19.1 |
| Python | 3.13.7 | 3.12.14 |
| Docker | 29.9.3 (build 5457199) | Versione non rilevata |
| Docker Compose | 5.7.1 | Versione non rilevata |
| Mailpit | 1.34.0 (compilato con Go 1.27.4 per `linux/amd64`, eseguito in container) | Nessun container o immagine Mailpit rilevato[cite: 3] |

Docker Hub pubblica il tag `axllent/mailpit:v1.34.0` configurato in `compose.yaml`. Il manifest comprende la piattaforma `linux/amd64`. [Tag su Docker Hub](https://hub.docker.com/v2/repositories/axllent/mailpit/tags/v1.34.0)[cite: 3]

### Configurazione e implementazione

| Area | Configurazione presente | Stato dellÃ¢â‚¬â„¢implementazione |
|---|---|---|
| Frontend | React, TypeScript, Vite, wagmi, viem e TanStack React Query nei file npm. | ÃƒË† presente la pagina di esempio. Restano da realizzare collegamento al wallet, upload, consultazione dei report, proposta e voto. |
| Backend | Dipendenze Python dichiarate e directory per API, schemi, servizi, infrastruttura, artefatti e test. | Le directory contengono segnaposto. Mancano entry point FastAPI, persistenza, API Contract Manager, Compatibility Checker, Notary Engine e integrazione Git e notifiche. |
| Blockchain | Hardhat 3, Solidity, OpenZeppelin, toolbox viem e Ignition configurati. | Contratto, deploy e test riguardano il solo esempio Counter. Consumer Dependency Registry e Governance Smart Contract sono da implementare. |
| Infrastruttura e rilascio | Compose definisce Mailpit per le prove SMTP locali. | Mancano i servizi dimostrativi, il Deployment Gate e lÃ¢â‚¬â„¢integrazione end-to-end[cite: 3]. |

La guida riporta risultati di test per il template blockchain. La verifica di consolidamento ÃƒÂ¨ stata documentale, senza esecuzione di build, test applicativi o benchmark[cite: 3].

### Documentazione

La revisione include le tre correzioni manuali. Il requisito di `pywin32` si applica a Windows, lo stack usa il campo `hasBreaking` e la tabella architetturale associa la sicurezza a QA-03. La directory `docs/adr/` contiene il segnaposto per i futuri registri delle decisioni[cite: 3].


- **Tx & Feedback (I-11.16):** aggiunto `src/lib/txFeedback.ts` (`waitForReceiptWithFeedback`, `formatTxError`), attesa receipt con gestione revert/errori e refresh automatico di API/proposte dopo conferma.
- **Test (I-11.17):** aggiunti `frontend/tests/txFeedback.test.mjs` e `frontend/tests/governancePanels.test.mjs` (5/5 verdi) e script `npm test`.
- **Auth & Identit? (I-11.4):** normalizzazione del token `Bearer` in `apiClient.ts`, helper `isWalletIdentityMatch` e controllo wallet/identit? in `WalletBar.tsx`.
- **Dashboard Provider (I-11.7):** derivazione dell'API attiva in `ProviderPanel.tsx` con riepilogo di `slug`, baseline e `apiId`, mantenendo `oxlint` a 0 warning/0 errore.
