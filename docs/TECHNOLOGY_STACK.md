# TECHNOLOGY STACK AND FRAMEWORKS
Questa sezione descrive le tecnologie e i framework scelti per realizzare il prototipo di ContractChain, indicando per ciascuno la motivazione della scelta e il ruolo che svolge nell’architettura.

La scelta delle tecnologie e dei framework privilegia la coerenza con l’architettura e con la letteratura considerata, l’uso di librerie consolidate per le funzioni critiche e la riproducibilità dell’ambiente in locale. Poiché il perimetro è quello di un prototipo, non si dipende da una blockchain pubblica o da token reali. Le tecnologie sono organizzate in tre gruppi: Core, necessarie al funzionamento del sistema; Support, dedicate a test e documentazione; Optional / To Be Evaluated, da valutare dopo l’implementazione di base.

## CORE
1. OpenAPI
    Motivazione:
    Formato standard che descrive i contratti REST tra i microservizi. Coerente con la letteratura selezionata sulle API e rende possibile confrontare in modo automatico due versioni dello stesso contratto.
    Ruolo:
    Rappresenta API v1/v2 e costituisce l'input del Compatibility Checker. La conformità delle specifiche OpenAPI 3.1.x viene verificata mediante `openapi-spec-validator`, mentre PyYAML e il modulo standard Python `json` gestiscono il parsing dei formati ammessi. La validazione applica il profilo autocontenuto e offline definito in [CANONICALIZATION.md](design/CANONICALIZATION.md).

2. Pydantic + FastAPI
    Motivazione:
    Consentono di sviluppare rapidamente un backend REST modulare, con tipizzazione, validazione automatica e supporto nativo alla generazione di specifiche OpenAPI.
    Ruolo:
    Implementano API Contract Manager, Compatibility Checker, Notary Engine, Consortium Git & Notifier e le API REST consumate dal frontend. Nel microservizio del provider, FastAPI supporta il controllo di autorizzazione all'avvio e la generazione automatica della specifica OpenAPI. FastAPI espone le REST API versionate di ContractChain e gestisce l'autenticazione mediante credenziali API Key trasmesse nell'header Authorization con schema Bearer. Pydantic definisce i modelli di richiesta e risposta, valida gli identificatori blockchain, le versioni dichiarate dal Provider e le rappresentazioni dei dati delle attestazioni.

3. React + TypeScript + Vite
    Motivazione:
    Consentono di sviluppare un frontend leggero e component-based. TypeScript riduce errori nelle interfacce client-server, mentre Vite semplifica build e sviluppo locale.
    Ruolo:
    UI per upload dei contratti, visualizzazione del compatibility report, creazione/consultazione delle proposal on-chain, presentazione delle opposizioni, finalizzazione permissionless dalla deadline e accesso al repository condiviso.

4. wagmi + viem
    Motivazione:
    Librerie per connettere il wallet Web3 dell'organizzazione e costruire e inviare le transazioni dal client, garantendo che le chiavi private rimangano nel wallet.
    Ruolo:
    Nei client di provider e consumer gestiscono la connessione ai wallet Web3, la preparazione e l'invio delle transazioni di governance. La firma crittografica viene eseguita direttamente dai rispettivi wallet.

5. Custom Compatibility Checker
    Motivazione:
     Consente di applicare concretamente lo Strategy Pattern. Verranno gestiti pochi casi significativi di breaking change senza tentare di reimplementare strumenti industriali completi.
    Ruolo:
    Confronta le specifiche API attraverso strategie intercambiabili, classifica le singole modifiche come BREAKING, NON_BREAKING o UNKNOWN e produce il compatibility report. L’indicatore hasBreaking esprime la necessità di revisione secondo la politica autorizzata.

6. Solidity
    Motivazione:
    Linguaggio per implementare la logica on-chain in un ambiente EVM (Ethereum Virtual Machine).
    Ruolo:
    Implementa la logica on-chain relativa al registro delle dipendenze, alla verifica delle attestazioni, alla creazione delle proposte, all'approvazione accelerata, alla finestra di opposizione, alla finalizzazione delle decisioni e alla verifica dell'autorizzazione al rilascio. Emette inoltre eventi per la tracciabilità delle operazioni.

7. Hardhat
    Motivazione:
    Fornisce un ambiente di prototipazione locale per compilare, testare e deployare gli smart contract in Solidity senza dipendere da una blockchain pubblica o da token reali.
    Ruolo:
    Avvia il nodo EVM locale, effettua deploy e test degli smart contract e fornisce account locali.

8. OpenZeppelin Contracts
    Motivazione:
    Librerie consolidate per il controllo degli accessi, che permettono di non riscrivere manualmente primitive di sicurezza comuni; includono anche utility per la verifica delle firme.
    Ruolo:
    Supporta il controllo degli accessi e la gestione dei privilegi amministrativi nel Consumer Dependency Registry. La verfica a livello crittografico delle firme prodotte dal Notary Engine avviene all'interno dello smart contract.

9. SQLite + Filesystem
    Motivazione:
    Consentono di conservare gli artefatti e i dati applicativi off-chain, evitando di memorizzare documenti completi sulla blockchain. SQLite gestisce metadati, riferimenti agli artefatti e storico applicativo; il filesystem conserva le specifiche OpenAPI e i compatibility report.
    Ruolo:
    Il backend utilizza SQLite per checkpoint, indicizzazione degli eventi e attività persistenti di notifica, oltre che per gestire le informazioni associate ai contratti API e alle proposte, compresi gli esiti respinti, e il filesystem per archiviare i relativi documenti. SQLite conserva inoltre i metadati delle credenziali REST, le associazioni tra API Key e indirizzi Ethereum, i record di idempotenza delle richieste HTTP e le associazioni tra analisi, attestazioni e proposte blockchain mediante attestationDigest. L'accesso a SQLite avviene mediante sqlite3 della libreria standard Python, senza ORM, con migrazioni SQL numerate, foreign key abilitate, WAL e transazioni brevi. Gli artefatti sono conservati in forma canonica e deduplicati per ambiente, tipo e hash SHA-256; non si conservano obbligatoriamente gli upload originali. D-77–D-91 in [DATABASE_SCHEMA.md](design/DATABASE_SCHEMA.md) definiscono lo schema, incluse le relazioni 1:1, i vincoli di idempotenza e le proiezioni. Verificare che SQLite collegato a Python supporti STRICT e le funzioni JSON previste dal DDL (versione almeno 3.38). D-105 consolida le tabelle Outbox, pubblicazioni e notifiche, con attività bootstrap senza proposta, soglia temporale blockchain per i reminder, stati persistenti e indici di deduplicazione. Non richiede nuove tecnologie o tabelle.

10. SHA-256
    Motivazione:
    Permette di calcolare impronte crittografiche degli artefatti, utilizzate per verificarne l'integrità. Le specifiche API vengono normalizzate attraverso una procedura deterministica prima del calcolo dell'hash.
    Ruolo:
    Calcola gli hash delle specifiche API e dei compatibility report, successivamente registrati on-chain. Il Deployment Gate utilizza lo stesso procedimento di normalizzazione e hashing per verificare la corrispondenza del contratto API generato a runtime con quello autorizzato. SHA-256 viene inoltre utilizzato per conservare e verificare le API Key casuali ad alta entropia impiegate nell'autenticazione REST. La generazione delle credenziali utilizza il modulo secrets della libreria standard Python, mentre il calcolo delle impronte utilizza hashlib. Questa applicazione è distinta dall'hashing degli artefatti e non costituisce un meccanismo di password hashing.

11. Docker
    Motivazione:
    Consente la riproducibilità dell'ambiente e la simulazione di componenti indipendenti, mantenendo le release precedenti durante la verifica delle candidate.
    Ruolo:
    Docker Compose organizza frontend, backend, nodo Hardhat, Mailpit, Nginx e i servizi dimostrativi Order e Payment. Le release Payment v1/v2 sono container distinti con immagini e configurazioni dedicate; il package Embedded Gate è incluso in entrambe. Il Provider avvia la candidata separatamente, senza sostituire la release attiva. [Deployment Gate](design/DEPLOYMENT_GATE.md)

12. web3.py
    Motivazione:
    Libreria Python per interagire con gli smart contract EVM tramite JSON-RPC. Consente di consultare lo stato on-chain e recuperare gli eventi emessi dagli smart contract, utilizzando la relativa ABI.
    Ruolo:
    Utilizzata dal Listener per acquisire e decodificare i log dei due contratti mediante polling HTTP e dal Notifier per consultare lo snapshot, lo stato della proposta, il tempo blockchain, hasObjected e le autorizzazioni necessarie alla sincronizzazione Git, dal backend tramite Blockchain Adapter per leggere politica globale versionata ed esiti, e dal Deployment Gate per verificare l’autorizzazione della release per API, versione e hash runtime. Le transazioni di proposta e opposizione vengono invece firmate dai wallet delle organizzazioni. Il Gate usa web3.py per verificare chainId, riferimenti pubblici del deployment, presenza del codice del contratto e `isReleaseAuthorized` mediante RPC read-only, con timeout e Fail-Closed. Non custodisce chiavi private Ethereum.

13. eth-account
    Motivazione:
    Libreria Python per la firma crittografica di messaggi compatibili con l'ecosistema Ethereum.
    Ruolo:
    Utilizzata dal Notary Engine per firmare le attestazioni tecniche mediante la chiave di notarizzazione, consentendone la verifica nello smart contract.

14. Git + GitHub
    Motivazione:
    Consentono il versionamento delle specifiche API e la consultazione delle differenze tra versioni mediante pull request.
    Ruolo:
    Utilizzati dal Git Publisher tramite GitHub REST API e httpx, con token limitato a una repository privata separata. Il bootstrap pubblica v1 su main; le proposte ammesse generano branch e Pull Request deterministici. Le PR Approved vengono incorporate, quelle Rejected chiuse senza merge. Gli artefatti leggibili sono verificati per ricanonicalizzazione; Git non autorizza il rilascio. [Git Notifier](design/GIT_NOTIFIER.md)

15. SMTP + Mailpit
    Motivazione:
    Consentono di implementare e verificare l'invio di notifiche in un ambiente di test locale.
    Ruolo:
    Utilizzati dal Notification Service tramite smtplib ed email.message della libreria standard Python per inviare un avviso iniziale ai Consumer dello snapshot e un reminder, prima della deadline, agli aventi diritto che non hanno presentato opposizione. Mailpit permette i test locali. SMTP è best effort: retry per fallimenti temporanei certi, nessun reinvio automatico con esito ambiguo. Nessuna nuova dipendenza.

16. Nginx (Open Source)
    Motivazione:
    Offre un punto di accesso HTTP stabile ai servizi del Provider e permette di modificare l'instradamento senza sostituire la release in esecuzione.
    Ruolo:
    Reverse proxy per il Blue-Green Deployment manuale e per il routing esplicito delle versioni approvate. Il Provider verifica startup, readiness e compatibilità operativa prima di modificare la configurazione; `nginx -t` e reload controllato precedono la verifica HTTP del nuovo routing. Nessun failover automatico tra versioni incompatibili. L'immagine Nginx OSS sarà fissata e verificata durante l'implementazione. [Deployment Gate](design/DEPLOYMENT_GATE.md)

## SUPPORT
1. pytest + Hardhat Tests
    Motivazione:
    Permettono di verificare separatamente logica applicativa e smart contract e di costruire un test end-to-end sul flusso principale. La separazione dei test facilita la manutenzione e individua più rapidamente gli errori.
    Ruolo:
    pytest copre il backend e misura i tempi dell'analisi di compatibilità. Hardhat verifica la logica degli smart contract, incluse autorizzazioni, attestazioni, creazione delle proposte, opposizioni, scadenze e stati finali. Consente inoltre di misurare il gas consumato dalle transazioni di governance. pytest verifica anche il Gate, la canonicalizzazione condivisa, il lifecycle e l'adapter RPC. I test di integrazione Docker/Nginx verificano startup, readiness, routing, rollback e continuità NFR-05. La misurazione del Gate resta distinta dai benchmark del Compatibility Checker.

2. PlantUML + ADR + Markdown
    Motivazione:
    Permettono di redigere diagrammi testuali versionabili e ADR permettono di mantenere allineati architettura, decisioni e codice.
    Ruolo:
    Documentano C&C view, sequence/state diagrams e decisioni.

## OPTIONAL/TO BE EVALUATED
1. oasdiff
    Motivazione:
    È una possibile integrazione futura per confrontare il nostro Custom Compatibility Checker con uno strumento open source esistente, citato nello stato dell'arte.
    Ruolo:
    Da valutare come strumento esterno di confronto e validazione del Custom Compatibility Checker oppure come futura implementazione integrabile mediante un Adapter. L'eventuale integrazione non modifica le due strategie iniziali, BackwardCompatibilityStrategy e StrictCompatibilityStrategy, definite in D-15.
