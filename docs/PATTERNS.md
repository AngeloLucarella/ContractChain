# ARCHITECTURAL PATTERNS AND APPROACHES
Questa sezione presenta i principali pattern e approcci progettuali adottati nell'architettura di ContractChain, descrivendone il ruolo e le modalità di applicazione all'interno del sistema.

La loro selezione deriva dalle caratteristiche del dominio applicativo, dagli attributi di qualità individuati e dagli stili architetturali adottati. In particolare, i pattern supportano la separazione delle responsabilità, l'integrazione tra componenti on-chain e off-chain, la gestione del ciclo di vita delle proposte e il controllo delle autorizzazioni al rilascio.

Gli elementi individuati sono organizzati in due categorie: Core Patterns, che supportano le funzionalità principali del sistema, e Complementary Patterns and Approaches, che riguardano prevalentemente la sicurezza, la governance e l'integrazione tra componenti.

## CORE PATTERNS
1. Blockchain Oracle Pattern (Inbound Attestation-Based)
    Ruolo:
    Permettere allo smart contract di conoscere il risultato dell'analisi tecnica fatta sui contratti OpenAPI.
    Funzione:
    Il Compatibility Checker confronta le specifiche API e produce un report di compatibilità. Il Notary Engine genera e firma un'attestazione contenente gli hash degli artefatti e l'indicatore hasBreaking. Lo smart contract verifica la firma e la corrispondenza del firmatario con l'indirizzo autorizzato alla notarizzazione prima di registrare la proposta.

2. Off-Chain Storage & Hash Anchoring
    Ruolo:
    Evitare di salvare file pesanti direttamente sulla blockchain, consentendo di rilevare eventuali manomissioni.
    Funzione:
    Le specifiche API e i report tecnici vengono conservati off-chain tramite filesystem, mentre SQLite gestisce i relativi metadati. Le specifiche vengono inoltre pubblicate sul repository Git condiviso. La copia Git leggibile, derivata dalla rappresentazione canonica, viene pubblicata dopo l'ammissione o il bootstrap e deve riprodurre lo stesso SHA-256 dopo ricanonicalizzazione. Il filesystem conserva i byte canonici originali. Sulla blockchain vengono registrate le impronte crittografiche SHA-256 degli artefatti, calcolate sulla rappresentazione canonica nel caso delle specifiche API, insieme ai dati necessari alla governance. La persistenza concreta adotta artefatti canonici immutabili indirizzati per hash SHA-256 nel filesystem e riferimenti in SQLite; analisi distinte possono condividere gli stessi byte canonici. La specifica fisica è definita in [DATABASE_SCHEMA.md](design/DATABASE_SCHEMA.md), D-82.

3. State Machine Pattern (Smart Contract Design)
    Ruolo:
    Gestire in modo rigido e sicuro il ciclo di vita di una proposta API, impedendo operazioni fuori sequenza.
    Funzione:
    Lo smart contract implementa una macchina a stati finiti Pending, Approved, Rejected. Per le proposte ammesse, hasBreaking=false consente il Fast-Track. Con hasBreaking=true la proposta rimane in Pending durante la finestra di opposizione, anche quando il report indica una modifica UNKNOWN o una modifica retrocompatibile soggetta a revisione secondo Strict. La proposta resta Pending anche dopo la deadline finché una transazione valida la finalizza.

4. Fail-Fast / Startup Guard (Pre-Flight Check)
    Ruolo:
    Subordinare l'avvio di una nuova versione del microservizio alla verifica dell'autorizzazione registrata on-chain.
    Funzione:
    L'Embedded Deployment Gate è invocato nel lifespan della stessa istanza FastAPI da avviare. Genera la specifica runtime, applica il package condiviso di validazione/canonicalizzazione e calcola SHA-256. Verifica contesto blockchain e tripla `(apiId, version, runtimeHash)` tramite `isReleaseAuthorized` in sola lettura. Una risposta false o l'impossibilità di verificare produce Fail-Closed: il processo termina senza rendere disponibili gli endpoint. Non utilizza copie cache di autorizzazioni, GitHub o SQLite. [Deployment Gate](design/DEPLOYMENT_GATE.md)

5. Strategy Pattern
    Ruolo:
    Rendere il motore di confronto tra le versioni OpenAPI v1 e v2 ordinato, modulare ed estendibile.
    Funzione:
    Il Compatibility Checker delega l'analisi a strategie intercambiabili che implementano un'interfaccia comune. Ogni strategia applica un insieme di regole di compatibilità secondo la politica di analisi selezionata.

## COMPLEMENTARY PATTERNS AND APPROACHES
1. Non-Custodial Client-Side Signing
    Ruolo:
    Il backend non gestisce mai le chiavi private degli utenti. Le transazioni di proposta e opposizione vengono firmate direttamente dal wallet dell'organizzazione, consentendo allo smart contract di verificare l'indirizzo del mittente e le relative autorizzazioni. L'autenticazione mediante API Key utilizzata per le interfacce REST rimane distinta dal Client-Side Signing. La credenziale REST identifica il richiedente presso il backend, ma non conferisce la capacità di firmare transazioni blockchain per conto dell'organizzazione.

2. On-Chain Registry Pattern
    Ruolo:
    Il Consumer Dependency Registry separa la gestione delle organizzazioni autorizzate dalla logica di governance dello smart contract principale, permettendo di determinare l'elettorato e le informazioni necessarie all'applicazione della soglia di opposizione.

3. Optimistic Governance (Time-Bounded Objection)
    Ruolo:
    Il contratto registra solo opposizioni esplicite. Dalla deadline qualsiasi account può finalizzare. Il rigetto richiede più della metà degli aventi diritto nello snapshot, senza quorum di partecipazione. Negli altri casi, incluso lo snapshot vuoto, la transazione approva per silenzio-assenso.

4. Event-Driven Notification (Git-Based Collaboration)
    Ruolo:
        L'ammissione on-chain di una proposta attiva la pubblicazione Git e la creazione della Pull Request tramite ProposalCreated, non il semplice upload. ObjectionWindowOpened genera le attività di avviso iniziale e reminder per i Consumer dello snapshot; il reminder è destinato a chi non ha ancora presentato opposizione. Il meccanismo ispirato al Transactional Outbox Pattern registra in SQLite eventi, proiezioni, attività e checkpoint nella stessa transazione. Il Worker esegue GitHub e SMTP fuori da tale transazione, sincronizza main tramite merge delle proposte Approved e chiusura senza merge delle Rejected. Le operazioni Git vengono riconciliate dopo crash; le notifiche SMTP sono best effort e gli esiti incerti non vengono reinviati automaticamente. Nessuna notifica o review GitHub modifica lo stato on-chain. [Git Notifier](design/GIT_NOTIFIER.md) · [Database Schema](design/DATABASE_SCHEMA.md)

5. Blue-Green Deployment (Traffic Switching)
    Ruolo:
    Preservare la release operativa durante la verifica di una nuova versione, rendendo il passaggio reversibile.
    Funzione:
    Docker Compose esegue container distinti per le release. Nginx instrada verso Blue finché Green non ha superato l'Embedded Deployment Gate, readiness e smoke test. Il Provider effettua lo switch manuale solo per Consumer compatibili o già migrati; il routing per versione consente la coesistenza di release autorizzate con contratti non retrocompatibili. Il rollback ripristina il routing precedente senza modificare la governance. Il proxy non verifica autorizzazioni e non ripete automaticamente richieste verso release differenti. [Deployment Gate](design/DEPLOYMENT_GATE.md)
