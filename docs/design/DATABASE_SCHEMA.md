# Schema della persistenza off-chain di ContractChain

## 1. Obiettivo e perimetro

Questo documento formalizza le decisioni D-77–D-91 dell'Interface Design. Definisce lo schema fisico SQLite, l'organizzazione dei file canonici, le relazioni, i vincoli referenziali, gli indici, i confini transazionali e le procedure di recupero. Non introduce nuovi smart contract, servizi, endpoint REST o regole di governance. La blockchain rimane la fonte autorevole delle decisioni; SQLite conserva i dati applicativi off-chain e una proiezione ricostruibile della governance.

Riferimenti: [API Identity](API_IDENTITY.md), [Canonicalization](CANONICALIZATION.md), [Compatibility Checker](COMPATIBILITY_CHECKER.md), [Governance Rules](GOVERNANCE_RULES.md), [Attestation](ATTESTATION.md), [Smart Contract Interfaces](SMART_CONTRACT_INTERFACES.md), [REST API](REST_API.md), [Architecture](../ARCHITECTURE.md) e [Requirements](../REQUIREMENTS.md).

Lo schema SQL del §19 è la specifica fisica iniziale, verificata mediante controlli isolati su SQLite. Non è una migrazione già applicata alla repository né un'implementazione applicativa. La pubblicazione Git, le transizioni delle attività e le politiche di retry sono definite in [GIT_NOTIFIER.md](GIT_NOTIFIER.md); il DDL del §19 recepisce D-105; il Deployment Gate è definito in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md) e non usa il database SQLite.

## 2. Decisioni implementative

| Decisione | Regola |
|---|---|
| D-77 – Persistence Architecture | Un database SQLite, driver standard `sqlite3`, filesystem per gli artefatti canonici e Repository interni al backend. Nessun ORM. |
| D-78 – Database Configuration | Foreign key abilitate, WAL, transazioni brevi, migrazioni SQL numerate e una sola scrittura SQLite alla volta. |
| D-79 – Data Types & Identifiers | Rappresentazioni esatte degli identificatori blockchain; `uint256` come TEXT decimale canonico, UUID off-chain e hash uniformi. |
| D-80 – Blockchain Deployment Context | UUID stabile per ambiente, separazione dello storico e verifica del contesto, anche dopo reset Hardhat. |
| D-81 – Credentials & Organization Contacts | Più API Key revocabili per indirizzo Ethereum, una sola email operativa per organizzazione. |
| D-82 – Artifact Storage | Hash e riferimenti in SQLite; soli byte canonici immutabili nel filesystem, deduplicati per ambiente, tipo e SHA-256. |
| D-83 – Baseline Preparation Persistence | Preparazioni amministrative separate dalle registrazioni on-chain; associazione mediante ambiente, API, versione 1 e hash. |
| D-84 – Analysis Persistence | Record conclusivi immutabili, riferimenti ai tre artefatti, politica effettiva e contatori coerenti con il report. |
| D-85 – Attestation Persistence | Relazione 1:1 tra analisi REST completata e attestazione; payload, dominio, firma e digest originali; nonce univoco. |
| D-86 – Governance Projections | Proiezioni locali di API, dipendenze correnti, proposte, release e opposizioni. Letture autorevoli on-chain per i controlli. |
| D-87 – Proposal Correlation | Associazione opzionale 1:1 per digest e ambiente, con verifiche dei dati attestati e gestione delle anomalie. |
| D-88 – Events & Checkpoint Persistence | Log identificati univocamente, checkpoint unico per ambiente, commit atomico di log, proiezioni e attività. |
| D-89 – REST Idempotency Persistence | Riserva univoca per intenzione HTTP, fingerprint, token di tentativo e risultato persistito atomicamente. |
| D-90 – Transactional Outbox Persistence | Outbox, pubblicazioni Git e notifiche individuali separate, con attività deduplicate e operazioni esterne fuori dalla transazione. |
| D-91 – Integrity, Recovery & Testing | Vincoli, indici, conservazione dello storico, backup coordinati, recupero controllato e verifiche. |

## 3. D-77 – Persistence Architecture

| Informazione | Sede / autorità |
|---|---|
| Identità dell'API, proprietario, dipendenze e snapshot | Smart contract; le proiezioni SQLite non attribuiscono diritti. |
| Baseline corrente, stato della proposta, autorizzazioni, politica e chiave attiva | APIGovernance. |
| Contenuto delle specifiche e dei report | Filesystem; integrità verificata rispetto agli hash attesi. |
| Credenziali REST, contatti, preparazioni, analisi e attestazioni complete | SQLite per dati strutturati e riferimenti; filesystem per artefatti. |
| Eventi e checkpoint | SQLite, derivati dai log dei due contratti. |
| Stato delle attività Git e SMTP | SQLite, sulla base degli esiti osservati; GitHub e SMTP rimangono sistemi esterni. |

L'accesso SQL avviene mediante `sqlite3` della libreria standard Python. I Repository eseguono query parametrizzate; il livello applicativo decide il confine transazionale e passa la stessa connessione ai Repository che devono partecipare alla stessa unità di lavoro. Nessun commit implicito per singolo Repository durante una transazione applicativa. Gli endpoint non accedono direttamente alle tabelle, il Checker non accede al database. Nessun SQLAlchemy, Alembic o altro ORM.

Organizzazione prevista, da realizzare durante l'implementazione:

```text
backend/
├── app/
│   └── infrastructure/
│       └── persistence/
│           ├── database.py
│           ├── repositories/
│           └── migrations/
│               └── 001_initial_schema.sql
└── data/
    ├── contractchain.db
    └── artifacts/
```

Il percorso dei dati è configurabile; il database e la directory degli artefatti devono risiedere su storage persistente locale al backend, anche in Docker. Non montare il database WAL su filesystem di rete non compatibili con i lock SQLite. Non versionare dati, backup, file `-wal`/`-shm`, contatti, credenziali o artefatti reali nel repository del codice. Il Gate non utilizza questo database né le API Key REST per autorizzare il rilascio.

## 4. D-78 – Database Configuration

Configurazione iniziale da applicare e verificare:

```sql
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA synchronous = FULL;
PRAGMA busy_timeout = 5000;
```

Impostare `foreign_keys`, `synchronous` e `busy_timeout` per ogni connessione, prima delle transazioni; impostare/verificare WAL all'inizializzazione del file. Il valore di 5000 ms è una scelta configurabile, non un requisito di latenza né una garanzia di successo. WAL favorisce letture concorrenti con il writer, ma SQLite consente un solo writer per volta. Le connessioni sono separate per unità di lavoro e non condivise incontrollatamente tra thread. Usare transazioni esplicite; `BEGIN IMMEDIATE` per le brevi unità che devono acquisire una riserva o effettuare aggiornamenti condizionali. Gestire `SQLITE_BUSY` senza lasciare scritture parziali o restituire risultati non persistiti. Misurare i costi della persistenza nel benchmark REST previsto, senza modificare NFR-06.

Non mantenere aperte transazioni di scrittura durante parsing, analisi, hashing, firma, letture RPC o operazioni GitHub/SMTP. Predisporre i dati necessari prima del commit; ripetere i controlli locali sotto transazione, se dipendono da uno stato concorrente. Eseguire i cicli del Listener e del Worker fuori dal thread che serve le richieste; mantenere una sola istanza logica del Listener e un worker coordinato come in D-60.

### 4.1 Migrazioni

Lo schema consolidato costituisce il riferimento per la migrazione 001 finché nessuna migrazione è stata applicata. Se la 001 precedente fosse già stata registrata, non modificarne il digest: predisporre una nuova migrazione di rebuild delle tabelle D-90, con backup, verifica e trasformazione esplicita dei record esistenti. Non si presume che la migrazione sia già stata applicata. `schema_migrations` conserva numero progressivo, nome, SHA-256 dei byte dello script e momento di applicazione. Applicare le migrazioni in ordine crescente, durante inizializzazione esclusiva prima di servire le richieste e avviare i worker. Una migrazione già registrata con digest diverso è un'anomalia, non deve essere riapplicata. Eseguire DDL e inserimento della riga di migrazione nella stessa transazione; in caso di errore eseguire rollback e non avviare l'applicazione. Tenere conto del comportamento di `sqlite3.executescript()` rispetto alle transazioni: non invocarlo su una transazione già aperta assumendo che la preservi; usare istruzioni eseguite dal runner nella transazione oppure uno script contenente esplicitamente BEGIN, registrazione e COMMIT. I `PRAGMA` di configurazione sono esterni alla migrazione.

La specifica usa `STRICT` e funzioni JSON di SQLite. Verificare all'avvio che la libreria SQLite collegata a Python sia almeno 3.38 e che `json_valid`/`json_type` siano disponibili. Non è una nuova dipendenza Python; se l'ambiente non soddisfa questa condizione, segnalarlo e non degradare silenziosamente i vincoli. Versione effettiva dei container da verificare in implementazione.

## 5. D-79 – Data Types & Identifiers

| Tipo logico | Rappresentazione SQL | Regola |
|---|---|---|
| `bytes32` (apiId, hash, digest, strategyId, nonce, fingerprint) | TEXT | `0x` + 64 caratteri esadecimali minuscoli. |
| `address` | TEXT | `0x` + 40 caratteri esadecimali minuscoli. Normalizzare indirizzi in ingresso dopo validazione; eventuale checksum per display non determina identità. |
| Firma ECDSA | TEXT | `0x` + 130 caratteri esadecimali minuscoli; il formato non sostituisce la verifica EIP-712. |
| `uint256` (chain ID, ID proposta, versioni, timestamp e contatori on-chain, numero blocco) | TEXT | Stringa decimale senza zeri iniziali, eccetto `0`; massimo `2^256-1`. Versioni e ID proposta effettivi positivi. |
| UUID off-chain | TEXT | UUID canonico minuscolo; validare con Python/Pydantic. |
| Booleano | INTEGER | 0 o 1. |
| Contatori locali, dimensione in byte, indici di transazione e log, numero PR | INTEGER | Non negativi e rappresentabili in SQLite signed 64 bit; non troncare valori oltre il range. |
| Timestamp applicativo | TEXT | UTC, ISO 8601 con formato uniforme `YYYY-MM-DDTHH:MM:SS.ffffffZ`, per ordinamento lessicografico. |
| Oggetto JSON | TEXT | JSON valido, oggetto; il significato dei campi è validato dal livello applicativo. |

Conservare il valore on-chain esatto senza passare attraverso `float`, JavaScript `Number` o `CAST(... AS INTEGER)` per i `uint256`. Python usa `int` per il calcolo e riconverte in stringa; TypeScript usa `bigint` prima della codifica Solidity. Il Compatibility Report mantiene la propria serializzazione D-20, indipendentemente dal trasporto REST e dai tipi SQL.

Esempio di ordinamento numerico decrescente:

```sql
SELECT proposal_id, state FROM proposals
WHERE deployment_id = ? AND api_id = ?
ORDER BY length(proposal_id) DESC, proposal_id COLLATE BINARY DESC;
```

Lo stesso ordinamento per lunghezza e testo binario si applica a versioni e blocchi. Gli indici di transazione e log rimangono numerici. I campi nullable rappresentano l'assenza di un valore (es. finalizzazione non avvenuta); il `0` Solidity per `finalizedAt` di una Pending viene tradotto in NULL nella proiezione, e riconvertito secondo il modello REST/ABI richiesto. `deadline='0'` nelle Fast-Track conserva la sentinella Solidity. Le regole relative alle versioni sono controllate in Python con aritmetica esatta e on-chain. I CHECK SQL verificano forma e range, non autenticità dei valori provenienti dalla rete; il livello applicativo verifica UUID, timestamp, indirizzi non zero dove richiesti, slug, contenuti JSON, inclusi caratteri di controllo, e ogni vincolo semantico non esprimibile mediante CHECK.

## 6. D-80 – Blockchain Deployment Context

`deployment_contexts` identifica un ambiente tramite UUID amministrativo stabile. Registra chain ID, indirizzi dei due contratti e numero, hash del blocco e hash della transazione di ciascun deployment. Il contesto è assegnato dopo la verifica della configurazione e del binding reciproco, non generato a ogni riavvio del backend. Non identificare un ambiente mediante il solo chain ID e indirizzo del Governance: Hardhat può riutilizzarli dopo un reset. Lo schema non impone unicità sulla coppia chain ID/indirizzi fra ambienti diversi.

Il manifest pubblico distribuito ai Provider in D-112 di [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md) usa lo stesso deploymentId amministrativo e i riferimenti della creazione di APIGovernance. Il manifest riutilizza i riferimenti di deployment già previsti nella tabella: l'hash del blocco è ricavato e verificato tramite la ricevuta e il blocco effettivi. Il manifest risiede nella configurazione di deployment locale e non richiede colonne, tabelle o endpoint aggiuntivi. Il Gate non legge `deployment_contexts` o `authorized_releases` in SQLite.

| Stato | Significato |
|---|---|
| `ACTIVE` | Ambiente corrente verificato, attività operative consentite. |
| `SUSPENDED` | Incoerenza/indisponibilità da verificare; bloccare attività dipendenti dal contesto non verificato. |
| `ARCHIVED` | Contesto precedente non operativo, conservato per audit. |

Un indice univoco parziale consente un solo contesto non archiviato, anche quando sospeso. L'amministratore può riprendere un ambiente sospeso soltanto dopo verifica oppure archiviarlo e inizializzare un nuovo UUID; mai cambiare l'identità di un ambiente per riutilizzare i record. Prima dell'uso verificare rete, codice/ABI e indirizzi configurati, ricevute/blocchi di deployment, binding reciproco e checkpoint quando presente. Se un reset fosse indistinguibile da tutti i riferimenti osservati, il solo database non potrebbe rilevarlo: la procedura di reset deve dichiarare esplicitamente il nuovo ambiente, invalidare le vecchie emissioni operative e utilizzare chiavi notarili dedicate secondo D-39. Nessuna rielaborazione automatica su una storia non verificata.

Le tabelle di governance, artefatti, analisi, attestazioni, eventi, idempotenza e attività asincrone includono `deployment_id`. Tutte le FK tra questi record includono il contesto, impedendo riferimenti incrociati. Gli identificatori UUID applicativi sono globali; i proposalId sono univoci solo nel loro ambiente. L'anagrafica REST di D-81 è amministrata a parte e può essere mantenuta fra ambienti, ma non attribuisce ruoli on-chain: prima di riattivare un nuovo contesto il consorzio verifica i wallet configurati, i contatti e le credenziali, revocando/sostituendo quelli da non riutilizzare. Le API Key non danno automaticamente accesso allo storico archiviato tramite gli endpoint del contesto corrente.

## 7. D-81 – Credentials & Organization Contacts

- `organizations`: anagrafica off-chain, PK `wallet_address`; nome visualizzato e data di provisioning. Nessun campo ruolo globale. Include gli account ammessi al backend, compreso l'amministratore. Un indirizzo osservato on-chain può non essere ancora presente in questa anagrafica.
- `api_credentials`: PK UUID, FK verso l'anagrafica, digest SHA-256 univoco, flag attivo, timestamp di creazione e revoca. Più chiavi anche contemporaneamente attive per lo stesso indirizzo; generare almeno 32 byte casuali mediante `secrets`, distribuire il valore in modo amministrativo, calcolare l'hash del valore esatto usato come Bearer, non conservarlo in chiaro. Revoca logica irreversibile della singola credenziale; per sostituirla generare una nuova chiave, senza modificare il wallet. Nessun TTL di sessione, SIWE, JWT o endpoint di provisioning. Verificare credenziale e diritti on-chain per ogni richiesta protetta secondo D-64.
- `organization_contacts`: PK UUID, FK verso l'anagrafica, email e stato attivo. Un indice univoco parziale impone al massimo una email operativa per indirizzo; si possono conservare contatti disattivati. Modifica dell'email tramite disattivazione e nuova riga nella stessa transazione, così da preservare lo storico. L'email non è un identificatore di governance e non determina l'eleggibilità; validazione applicativa e amministrativa del recapito.

Nessuna FK obbligatoria dalle proiezioni, dai Consumer di una notifica o dal Provider registrato verso `organizations`: l'assenza di credenziale o contatto non può impedire l'indicizzazione di una decisione valida. Il Notifier conserva una notifica non risolvibile senza inventare un recapito, secondo [GIT_NOTIFIER.md](GIT_NOTIFIER.md). I recapiti non compaiono nelle viste REST pubbliche; conservare e proteggere il database e i backup da accessi indebiti. Le sole chiavi private Ethereum operative del backend restano fuori dal database, in configurazione sicura.

## 8. D-82 – Artifact Storage

Si conservano esclusivamente i byte canonici delle specifiche OpenAPI e dei Compatibility Report secondo D-07–D-13 e D-20. I documenti originali YAML/JSON caricati dal Provider non devono essere conservati. La blockchain registra le impronte degli artefatti e i dati di governance; SQLite conserva hash, dimensione, tipo e riferimenti; i documenti completi restano nel filesystem. Non è possibile ricostruire una specifica partendo dal solo digest.

`artifacts` utilizza un UUID per il riferimento interno e un vincolo UNIQUE su `(deployment_id, artifact_type, sha256)`. Due analisi intenzionali dello stesso documento possono condividere il medesimo file fisico; se il report canonico è identico, condividono anche il relativo file. Gli ID delle analisi e delle attestazioni restano distinti. Non utilizzare il nome originale dell'upload come path. Esempio simbolico:

```text
data/artifacts/
└── <deployment_id>/
    ├── openapi/<64 cifre hex SHA-256 senza 0x>.json
    └── reports/<64 cifre hex SHA-256 senza 0x>.json
```

`relative_path` è relativo alla radice degli artefatti, derivato esclusivamente da contesto, tipo e digest; validare UUID, confinamento del path e assenza di traversal/symlink non autorizzati. Non esporre questa directory come risorsa statica.

### 8.1 Scrittura e pubblicazione

1. Ottenere i byte canonici validati in memoria o in file temporaneo controllato. Calcolare SHA-256 e dimensione.
2. Scrivere il file temporaneo nello stesso filesystem della destinazione, verificare byte/digest, sincronizzare i dati su disco secondo le capacità dell'ambiente.
3. Pubblicare con un'operazione atomica che non sovrascriva un artefatto immutabile già esistente; coordinare scritture concorrenti sulla stessa destinazione. Se esiste già, ricalcolare digest e confrontare i byte. Un contenuto discordante è anomalia d'integrità, non un'autorizzazione alla sostituzione. Verificare il meccanismo atomico/no-overwrite e la durabilità effettiva su Windows e Linux/Docker.
4. Solo dopo la disponibilità dei byte, inserire/riutilizzare il record `artifacts` e i riferimenti applicativi nella transazione SQLite che rende il risultato disponibile. Un rollback può lasciare file orfani, mai una risposta REST di successo non persistita.

Filesystem e SQLite non partecipano alla stessa transazione distribuita. In caso di perdita o corruzione del file dopo il commit, i riferimenti possono rimanere validi sintatticamente ma il recupero fallisce esplicitamente secondo D-69. Non rigenerare un report storico rieseguendo il Checker. Verificare direttamente SHA-256 dei byte canonici conservati, confrontare con l'hash atteso e restituire quegli stessi byte. La firma notarile non sostituisce questa verifica.

La chiave idempotente HTTP utilizza anche l'impronta dei byte originali ricevuti prima della canonicalizzazione; tale impronta serve a identificare la richiesta (D-74), non richiede la conservazione del file originale.

## 9. D-83 – Baseline Preparation Persistence

`baseline_preparations` rappresenta l'operazione `POST /api/v1/baselines/prepare` completata: UUID di preparazione, amministratore autenticato, Provider dichiarato, slug, apiId calcolato, riferimento all'artefatto OPENAPI e timestamp. La versione iniziale è 1 per definizione, senza campo modificabile. L'API può non esistere ancora on-chain e non deve avere FK verso `apis`.

Si possono avere più preparazioni per la stessa API. La registrazione definitiva deriva da `ApiRegistered` e `ReleaseAuthorized` della medesima transazione, non dalla presenza di una preparazione. L'indice conserva la tripla autorizzata; si reperisce il file mediante `(deployment_id, OPENAPI, openapi_hash)` e si verifica il contesto. Un'associazione a una specifica richiesta precedente non è sempre determinabile se più preparazioni condividono lo stesso hash: non inventare tale legame. Le preparazioni sono conservate anche se non seguite da una transazione.

Un bootstrap effettuato direttamente con una transazione valida può non avere l'artefatto disponibile nel backend; registrare comunque la decisione on-chain. Il recupero/analisi che richiedono il documento falliscono se i byte verificabili non sono disponibili. Non introdurre `preparationId` nel protocollo Solidity.

## 10. D-84 – Analysis Persistence

`analyses` conserva il risultato tecnico conclusivo: API, Provider, versioni baseline e candidata, tre riferimenti ad `artifacts` (baseline OPENAPI, candidata OPENAPI, report REPORT), strategia e versione autorizzata, stato tecnico, flag e contatori. `analysis_id` è UUID, distinto da proposalId. I riferimenti hanno FK composta con `deployment_id`. I CHECK verificano i contatori e la relazione fra COMPATIBLE/REQUIRES_REVIEW e `has_breaking`; in caso di `BREAKING` o `UNKNOWN` non è consentito un esito COMPATIBLE. Il livello applicativo verifica anche tipo artefatto, hash dei byte, esatta corrispondenza tra metadati e report, versione candidata dichiarata (ultima approvata + 1), e politica effettiva.

Un'analisi non ha stato Approved/Rejected. I risultati tecnici conclusivi sono immutabili; gli errori tecnici non producono un record conclusivo pubblicato né un'attestazione utilizzabile. Non normalizzare o riserializzare il report con gli schemi REST. I singoli rilievi rimangono nel report; la replica dei contatori supporta le query senza modificare il documento. Il reportHash è l'hash dell'artefatto REPORT, non un campo aggiunto al report.

Non imporre una FK verso `apis`: un'API già registrata on-chain può non essere ancora indicizzata. L'autorizzazione del Provider e l'esistenza dell'API vengono verificate direttamente sulla blockchain secondo D-64/D-66. Il Checker rimane indipendente dalla persistenza. Una nuova analisi intenzionale crea un nuovo UUID anche se i documenti e il risultato canonico coincidono.

## 11. D-85 – Attestation Persistence

Relazione approvata: **1:1 per ogni richiesta REST conclusa con successo**. `attestations.analysis_id` è NOT NULL e UNIQUE, con FK composta verso `analyses`. Il vincolo garantisce una sola attestazione per analisi; l'esistenza di una attestazione per ogni analisi pubblicata è assicurata dal commit congiunto di analisi, attestazione e risultato idempotente (D-89). Non esporre record parziali. Non introdurre un endpoint di riemissione o un meccanismo di rinnovo senza nuova analisi.

`attestations` conserva UUID, analysisId, ambiente, nonce, digest EIP-712, payload JSON con esattamente i dodici campi D-36, dominio JSON originario con i quattro campi D-39, signature di 65 byte, firmatario recuperabile, scadenza esatta e timestamp di emissione applicativo. Payload e dominio sono immutabili; trasporto JSON non equivale alla codifica crittografica EIP-712. Il database valida il formato generale, il livello applicativo verifica tipi, contenuto, firma, dominio, digest, riferimenti agli artefatti e coerenza con l'analisi. Unicità di nonce e digest per ambiente. Una collisione del nonce non deve generare una risposta riuscita: generare un nuovo nonce secondo D-40 e rifirmare prima della pubblicazione, oppure fallire controllatamente. La firma completa non viene conservata nello storage Solidity della proposta.

Non memorizzare `isValid` o `isExpired`: l'ammissibilità dipende dal tempo blockchain, da baseline, politica, chiave attiva, nonce consumato e slot Pending. La validità storica si verifica ricostruendo il dominio e gli eventi al momento di ammissione; non usando soltanto la chiave corrente. La scadenza o il rigetto non cancellano l'attestazione.

| Richiesta intenzionale | Analisi | Attestazione | Report canonico | Proposta |
|---|---|---|---|---|
| Prima emissione scaduta | A01 | T01, nonce N01 | R1 | Nessuna |
| Nuova emissione, rigetto | A02 | T02, nonce N02 | R1 | 1, Rejected |
| Nuovo tentativo, approvazione | A03 | T03, nonce N03 | R1 | 2, Approved |

I simboli rappresentano identificatori distinti e un report identico se input/politica non cambiano. Un replay REST della stessa chiave completata restituisce la precedente emissione, senza nuova firma, nonce o TTL. Dopo scadenza o rigetto, il Provider avvia una nuova richiesta intenzionale con una nuova Idempotency-Key e ripercorre il workflow autorizzato.

## 12. D-86 – Governance Projections

La proiezione è un indice di consultazione, non una seconda autorità. Le letture correnti richieste da D-70 (baseline, stato della proposta, snapshot, politica, chiave attiva e autorizzazioni per risorsa) rimangono letture on-chain. Il Deployment Gate interroga direttamente `isReleaseAuthorized`. Gli elenchi e lo storico usano SQLite con metadati di sincronizzazione. Non esporre l'indice come valido quando il contesto è incoerente; applicare D-70 e D-73.

| Tabella | Informazioni conservate | Aggiornamento |
|---|---|---|
| `apis` | Identità, Provider, slug, ultima baseline indicizzata, riferimento di registrazione | ApiRegistered e ReleaseAuthorized. |
| `consumer_dependencies` | Insieme delle dipendenze correnti per API e informazioni di registrazione | ConsumerRegistered / ConsumerRemoved. |
| `proposals` | Campi immutabili di ammissione, digest/firmatario, stato, contatori, scadenza e transazioni | ProposalCreated, ObjectionWindowOpened, ObjectionSubmitted, ProposalFinalized. |
| `authorized_releases` | Tripla API/versione/hash, eventuale proposalId, transazione | ReleaseAuthorized. |
| `objections` | Un record per Consumer e proposta, posizione del log e timestamp blockchain | ObjectionSubmitted. |

La tabella delle dipendenze correnti rimuove la riga alla rimozione; la storia rimane nei log. `authorized_releases` consente una sola autorizzazione per ambiente/API/versione; nessuna sovrascrittura. La versione 1 non ha proposalId; per ogni versione successiva la FK verifica proposta, API, versione e hash. Durante `ReleaseAuthorized` la proposta può essere ancora Pending nella proiezione perché `ProposalFinalized` segue nello stesso receipt; la coerenza terminale si verifica prima del commit dell'intero intervallo, non imponendo una condizione prematura a ogni singolo log. Non revocare le precedenti release. Uno stesso hash può essere autorizzato per versioni differenti. Una proposta rigettata conserva il proprio esito storico.

Gli snapshot completi dei Consumer non vengono duplicati: si usa `getProposalConsumers` e `isEligibleConsumer` del Governance. `proposals` conserva numerosità, soglia e conteggio, ma non modifica l'elettorato. L'indice univoco parziale su Pending verifica al massimo una Pending per API nel mirror. Per Pending zero Consumer la soglia è 0; per N positivo è floor(N/2)+1. Il livello applicativo verifica la formula con `int` e ricostruisce le transizioni tramite log; nessuna finalizzazione è decisa in SQLite. Il `CHECK` verifica soltanto vincoli strutturali (conteggio non oltre lo snapshot, sentinelle, stato e campi di finalizzazione). Non creare una tabella di stato corrente per politica e chiave notarile: le letture autorevoli sono dirette, la cronologia amministrativa è conservata negli eventi.

Il campo REST `pendingProposalId` restituito nell'elenco delle API viene derivato dalla proiezione `proposals`, individuando l'unica proposta in stato `Pending` per la coppia `(deployment_id, api_id)`. In assenza di una proposta Pending il valore restituito è la stringa `"0"`. Il calcolo avviene nella stessa vista SQLite utilizzata per leggere la proiezione dell'API e il checkpoint. Non è necessario duplicare il campo nella tabella `apis`. Query d'esempio di riferimento:

```sql
SELECT
    a.api_id,
    a.provider_address,
    a.api_name,
    a.latest_approved_version,
    a.latest_approved_hash,
    COALESCE(p.proposal_id, '0') AS pending_proposal_id
FROM apis AS a
LEFT JOIN proposals AS p
    ON p.deployment_id = a.deployment_id
    AND p.api_id = a.api_id
    AND p.state = 'Pending'
WHERE a.deployment_id = ?;
```

Le autorizzazioni REST sono verificate sulla blockchain prima di filtrare e paginare gli elenchi. Il Consumer storico accede alla specifica proposta secondo il suo snapshot, non sulla base della dipendenza locale. Leggere indice e checkpoint nella stessa vista SQLite per le risposte D-70; `synchronized=true` indica allineamento con l'altezza osservata per quella risposta, non finalità della rete né garanzia di assenza di blocchi successivi. La paginazione resta offset/limit, con ordinamento deterministico e PK come discriminante quando necessario.

Per costruire `ObjectionResponse`, il valore storico di `objectionCount` viene recuperato dal payload dell'evento `ObjectionSubmitted` associato alla riga di `objections`, verificando ambiente, contratto emittente, transazione e posizione del log. Non utilizzare il contatore corrente della proposta per rappresentare opposizioni storiche.

## 13. D-87 – Proposal Correlation

`proposal_attestations` associa opzionalmente una proposta a una attestazione locale. PK composta `(deployment_id, proposal_id)`, `attestation_id` UNIQUE. Il digest è ripetuto deliberatamente nell'associazione per permettere FK composte verso entrambe le tabelle e imporre in SQL l'uguaglianza del digest e del contesto. La relazione è 0..1 per ciascun lato, perché un'attestazione può non essere ammessa e una proposta valida può essere priva di archivi locali.

Il Listener recupera con `getProposal(proposalId)` i dati immutabili di ammissione e cerca l'attestazione locale per `(deployment_id, attestation_digest)`. Prima di associare, confronta API, Provider, baseline/versione/hash, candidata/versione/hash, reportHash, politica, flag e firmatario; verifica i riferimenti alla stessa analisi e gli artefatti necessari secondo D-68. Non usare uno stato corrente letto dal contratto come stato storico del log. Non fidarsi di un proposalId fornito arbitrariamente dal frontend. La PK e le FK impediscono doppie associazioni, digest differenti e legami cross-deployment; i controlli semantici restano applicativi.

Se l'attestazione è assente o i riferimenti non sono disponibili, registrare comunque la proposta e lasciare assente l'associazione; `correlation_error_code` può contenere un codice diagnostico sintetico (es. `ATTESTATION_NOT_FOUND`, `ARTIFACT_UNAVAILABLE`, `ATTESTATION_MISMATCH`). Questo campo non è uno stato della governance e non contiene segreti. La riconciliazione successiva completa l'associazione solo dopo verifica, azzera il codice e non modifica gli effetti on-chain. Una discrepanza verificata deve essere tracciata e non considerata valida; se l'anomalia è un errore effettivo di acquisizione/decodifica o di persistenza, applicare D-60 e non avanzare il checkpoint. Le notifiche non devono essere inviate con riferimenti non verificati; il reminder può omettere il link PR e il report non disponibile, usando solo dati di governance verificati e link a ContractChain secondo D-101. L'assenza di una FK verso gli artefatti nelle proiezioni consente di indicizzare correttamente transazioni indipendenti dall'archivio locale.

## 14. D-88 – Events & Checkpoint Persistence

`blockchain_events` contiene un ID locale INTEGER, contesto e chain ID, indirizzo emittente, numero/hash del blocco, hash della transazione, indici di transazione/log, nome, payload ABI decodificato in JSON e momento di acquisizione/commit. Il chain ID ripetuto è vincolato mediante FK verso il contesto. Identità univoca `(deployment_id, contract_address, block_hash, log_index)` come D-60. Verificare gli indirizzi rispetto al contesto e alle ABI, senza fidarsi del solo nome dell'evento. Serializzare i valori `uint256` dei payload in stringhe esatte. Il registro conserva l'ordine storico, anche per gli eventi amministrativi notarili e di politica; gli eventi standard riconosciuti possono non avere un handler di dominio. Non ignorare log applicativi rilevanti sconosciuti.

`event_checkpoints` contiene una riga per ambiente, con ultimo blocco completamente elaborato e hash corrispondente. Prima del primo batch la riga può mancare: partire dal più antico blocco di deployment dei due contratti. Non inizializzare a latest scartando lo storico. Il Listener effettua polling HTTP con intervallo D-60 inizialmente 2 s, batch di blocchi interi, ordinando per `(blockNumber, transactionIndex, logIndex)` con valori numerici esatti. Il checkpoint deve avanzare anche sui blocchi privi di eventi se l'intervallo è stato acquisito e verificato.

### 14.1 Preparazione e applicazione del batch

Prima di `BEGIN IMMEDIATE` recuperare i log, gli header dei blocchi per timestamp/hash, gli eventuali dati immutabili delle proposte tramite getter, e le informazioni dei receipt necessarie per correlare eventi della medesima transazione. Per la ricostruzione delle proiezioni usare i dati dell'evento e le coppie di log della stessa transazione: `ApiRegistered` non contiene l'hash della baseline, che si ricava dal successivo `ReleaseAuthorized` versione 1. Per `ReleaseAuthorized` versione >1, il `proposalId` è ricavato da `ProposalFinalized` nella stessa transazione; verificarne corrispondenza con API, versione e hash. Non cercare genericamente l'ultima proposta con la medesima versione. L'apertura Pending acquisisce soglia e deadline da `ObjectionWindowOpened`; la Fast-Track viene materializzata Approved con i dati immutabili e il riferimento alla finalizzazione dello stesso receipt. Validare l'intera sequenza D-59 prima del commit, senza mostrare stati intermedi incompleti. Il conteggio delle opposizioni è quello risultante dall'evento, non un incremento ripetibile.

Le letture RPC non avvengono sotto lock di scrittura. Verificare che il checkpoint di partenza e il contesto non siano cambiati quando si acquisisce la transazione locale; in caso contrario abbandonare il batch e recuperare nuovamente. Le letture correnti non possono ricostruire uno stato storico arbitrario; usare i log ordinati e dati immutabili, eventuali letture storiche se necessarie e supportate. Se mancano dati necessari alla proiezione, non avanzare. Il prototipo assume l'assenza di chain reorganization nel normale funzionamento Hardhat, secondo D-60.

```plantuml
@startuml
participant "Event Listener" as L
participant "Blockchain RPC" as B
database SQLite as DB
L -> DB : Legge checkpoint
L -> B : Verifica ambiente, hash e recupera intervallo
B --> L : Log, header e dati immutabili
L -> L : Decodifica, valida e ordina
L -> DB : BEGIN IMMEDIATE; ricontrollo checkpoint
L -> DB : INSERT log nuovi; applica proiezioni
L -> DB : Associa attestazioni; INSERT attività outbox
L -> DB : UPDATE checkpoint (ultimo blocco e hash)
alt Tutti gli effetti locali coerenti
  L -> DB : COMMIT
else Errore
  L -> DB : ROLLBACK
end
@enduml
```

```mermaid
sequenceDiagram
    participant L as Event Listener
    participant B as Blockchain RPC
    participant DB@{"type": "database", "alias": "SQLite"}

    L->>DB: Legge checkpoint
    L->>B: Verifica ambiente, hash e recupera intervallo
    B-->>L: Log, header e dati immutabili
    L->>L: Decodifica, valida e ordina
    L->>DB: BEGIN IMMEDIATE#59; ricontrollo checkpoint
    L->>DB: INSERT log nuovi#59; applica proiezioni
    L->>DB: Associa attestazioni#59; INSERT attività outbox
    L->>DB: UPDATE checkpoint (ultimo blocco e hash)

    alt Tutti gli effetti locali coerenti
        L->>DB: COMMIT
    else Errore
        L->>DB: ROLLBACK
    end
```

Il duplicato già registrato non riapplica effetti. Non usare `INSERT OR REPLACE`, che può cancellare e ricreare righe, né ignorare indiscriminatamente errori di integrità: distinguere la violazione della specifica chiave di deduplicazione da un conflitto semantico. Eventi nuovi, proiezioni, associazioni verificabili, attività Outbox e checkpoint sono salvati atomicamente. In caso di errore tornare al checkpoint precedente. Al riavvio verificare hash del checkpoint, altezza corrente e contesto; in caso di incongruenza sospendere Listener e Worker. Nessuna garanzia di finalità per una futura rete distribuita senza politica di conferme adeguata.

## 15. D-89 – REST Idempotency Persistence

`idempotency_requests` registra un UUID `request_id`, contesto, wallet autenticato, operation_scope, Idempotency-Key UUID, fingerprint SHA-256, stato, attempt_token UUID, riferimenti al risultato, status HTTP, response_json e timestamp. La chiave logica è `(deployment_id, wallet_address, operation_scope, idempotency_key)`. Il wallet, non il digest della credenziale, identifica l'intenzione: la sostituzione di una API Key non deve duplicare i risultati dello stesso account. Scope normalizzato: `POST /api/v1/baselines/prepare` o `POST /api/v1/apis/<apiId canonico>/analyses`. Non usare boundary multipart, nome file o ordine dei campi nel fingerprint.

Fingerprint applicativo: SHA-256 dei byte UTF-8 di un oggetto JSON deterministico contenente lo scope, campi validati (provider e apiName per baseline; apiId e candidateVersion per analisi), digest SHA-256 dei byte originali del file. Usare ordinamento delle chiavi e serializzazione senza spazi superflui, preservando la rappresentazione canonica dei tipi. Questo non è l'hash degli artefatti D-12 né un hash EIP-712. L'algoritmo di fingerprint è una convenzione interna da verificare con test.

| Stato | Significato |
|---|---|
| `IN_PROGRESS` | Riserva acquisita, nessun risultato pubblicato. |
| `COMPLETED` | Risultato HTTP 201 e riferimenti completi persistiti atomicamente. Immutabile. |
| `FAILED` | Tentativo concluso senza risultato utilizzabile; eventuale errore sanitizzato, retry controllato. |

Le FK e CHECK impongono che un successo bootstrap abbia soltanto preparation_id; un successo analisi abbia analysis_id e attestation_id coerenti (FK composta verso la coppia nella stessa attestazione). UNIQUE sui riferimenti impedisce che più intenzioni HTTP si attribuiscano lo stesso risultato. Un replay restituisce il risultato originario dopo autenticazione/autorizzazione corrente, non applica di nuovo al risultato storico la validazione della versione o della politica attuale. `response_json` conserva il body originario logico, non credenziali, header Bearer o segreti. Gli header necessari sono ricostruiti secondo REST_API.md; non creare Location non previsto. La risposta di errore non deve contenere input completi o stack trace.

### 15.1 Riserva e completamento

1. Validare credenziale, autorizzazione, scope e fingerprint. In breve transazione `BEGIN IMMEDIATE`, leggere/creare la riga univoca. Fingerprint diverso: 409 IDEMPOTENCY_KEY_REUSED. Successo esistente: 201 originario. IN_PROGRESS: 409 REQUEST_IN_PROGRESS. Nuova riserva: token casuale UUID distinto e commit. Retry di FAILED solo se il precedente tentativo è risolto e il fingerprint coincide, aggiornando condizionatamente stato e token.
2. Fuori dalla transazione eseguire i controlli on-chain per la nuova operazione, canonicalizzazione, analisi e firma. Scrivere/verificare i file canonici prima della pubblicazione dei riferimenti. Nessuna attesa di un RPC o dell'analisi sotto lock di scrittura.
3. In una nuova transazione verificare stato/token attuale, inserire/riutilizzare gli artefatti, inserire preparazione oppure analisi e attestazione, costruire il risultato completo e aggiornare la riserva con una compare-and-set. Esempio per analisi:

```sql
UPDATE idempotency_requests
SET status='COMPLETED', analysis_id=?, attestation_id=?,
    http_status=201, response_json=?, updated_at=?
WHERE request_id=? AND status='IN_PROGRESS' AND attempt_token=?;
```

Verificare `cursor.rowcount == 1`; altrimenti rollback dell'intera transazione. Solo dopo COMMIT restituire la risposta. Il bootstrap usa preparation_id e lascia null gli altri riferimenti. In caso di errore non consegnare dati firmati, registrare FAILED con analoga condizione su token e stato, dopo rollback. Se la risposta HTTP si perde dopo COMMIT, il replay recupera gli stessi ID, nonce, scadenza e firma.

### 15.2 Recovery e fencing

Non far scadere arbitrariamente una riserva IN_PROGRESS mentre la richiesta può essere ancora attiva. Nel prototipo a singola istanza coordinata, al riavvio controllato, prima di accettare richieste, individuare i tentativi del processo precedente ormai cessato; marcarli FAILED senza pubblicare risultati parziali. Se non è accertabile la cessazione, sospendere la ripresa fino a verifica amministrativa. Il nuovo tentativo assegna un nuovo attempt_token; ogni scrittura conclusiva è condizionata a quel token. La chiave logica e il fingerprint restano immutati. Un eventuale tentativo precedente non può sovrascrivere il successo del nuovo, anche se ha prodotto file orfani o elaborato una firma non pubblicata. Non promettere Exactly-Once Execution: il calcolo può ripetersi, il risultato pubblicato per intenzione è unico. Nessuna eliminazione automatica dei record completati durante la vita del contesto dimostrativo. Le politiche di retention future non devono riaprire silenziosamente una chiave completata.

## 16. D-90 – Transactional Outbox Persistence (consolidata da D-105)

Le tre tabelle rimangono distinte. [GIT_NOTIFIER.md](GIT_NOTIFIER.md) definisce trigger, stati, transizioni, invii, recovery e mapping REST. I CHECK del §19 formalizzano i cataloghi degli stati e dei tipi ora concordati, non una seconda macchina a stati di governance.

| Tabella | Responsabilità e vincoli |
|---|---|
| `outbox_tasks` | API obbligatoria; proposta nulla soltanto per PUBLISH_BASELINE. FK composta per ambiente/proposta/API ed evento. UNIQUE ambiente/proposta/tipo, indice univoco parziale per bootstrap. scheduled_at_chain obbligatorio per REMINDER_NOTIFICATION; next_attempt_at UTC locale. |
| `git_publications` | Identità ambiente/API/versione/hash; proposta obbligatoria salvo bootstrap v1. Unicità per proposta, indice parziale per baseline, repository/numero PR univoci. FK composta verso proposta/API/versione/hash; analisi opzionale fino a correlazione verificata. base_commit_sha, commit_sha e merge_commit_sha distinti. |
| `notifications` | Una attività individuale per ambiente/proposta/Consumer/tipo, OPENING_NOTIFICATION o REMINDER_NOTIFICATION. Stati chiusi, contatto nullable in attesa, sent_at soltanto con SENT; codice per FAILED e CANCELLED. Nessuna FK verso anagrafica o Registry corrente. |

Il Listener registra PUBLISH_BASELINE da ReleaseAuthorized v1 correlato ad ApiRegistered; PUBLISH_PROPOSAL da ProposalCreated; SYNC_FINALIZATION da ProposalFinalized; OPENING_NOTIFICATION e REMINDER_NOTIFICATION da ObjectionWindowOpened, tutti nella transazione del checkpoint. Non pubblicare analisi non ammesse. Il bootstrap non richiede proposalId né analysisId; verificare la tripla autorizzata. L'handler verifica la semantica del trigger e la corrispondenza con la proposta/API; le FK non verificano il payload del log. La correlazione candidata/analisi richiede D-87 prima della pubblicazione. Non usare dati Git come autorità della governance.

La soglia chain del reminder è congelata alla registrazione (`deadline - lead`, lead=30 s demo, 1800 s operativo, positivo e inferiore alla durata). Il Worker verifica timestamp blockchain, Pending e snapshot; per reminder verifica anche hasObjected prima della selezione e prima dell'invio. Un avviso non può essere iniziato se la finestra risulta chiusa; la task Git non scade. Non usare `next_attempt_at` come sostituto del tempo blockchain. Non creare avvisi a Consumer già opposti al momento della selezione del reminder; cancellare quelli materializzati ma divenuti obsoleti. I record individuali e il completamento della materializzazione sono atomici. Zero Consumer: nessuna riga individuale. Il contatto mancante non toglie l'eleggibilità; non riscrivere il recapito dei tentativi già eseguiti. Sent indica accettazione SMTP registrata.

Task: PENDING, PROCESSING, RETRY_WAIT, COMPLETED, FAILED, CANCELLED. Pubblicazione: PENDING, BRANCH_CREATED, COMMITTED, PR_OPEN, MERGED, CLOSED, BASELINE_PUBLISHED, FAILED. Notifica: PENDING, WAITING_CONTACT, WAITING_PUBLICATION (solo opening), PROCESSING, RETRY_WAIT, SENT, FAILED, CANCELLED. Una task di avviso COMPLETED indica materializzazione delle righe, non invio riuscito. L'Outbox e i record individuali sono separati. Il Worker usa claim atomico, chiamate esterne fuori dalla transazione, retry limitati e recovery controllato. In caso di esito Git ambiguo riconciliare il remoto; in caso di esito SMTP ambiguo o crash PROCESSING, conservare FAILED con SMTP_OUTCOME_UNKNOWN, senza retry automatico. Perdita occasionale accettabile; reminder indipendente. Sospendere gli effetti esterni quando il contesto non è verificato. Nessuna garanzia Exactly-Once. Per le transizioni e le viste REST si rinvia a D-102–D-105.

## 17. D-91 – Integrity, Recovery & Testing

### 17.1 Integrità, retention e responsabilità

Usare FK con `ON DELETE RESTRICT` per i riferimenti storici; non propagare cancellazioni a cascata. Dati di audit, analisi, attestazioni, proposte, eventi e release rimangono conservati nel prototipo. Le credenziali sono revocate, i contatti disattivati, gli ambienti archiviati. La proiezione delle dipendenze correnti può rimuovere una riga sulla base del log, che resta conservato. Checkpoint e proiezioni sono aggiornabili in base agli eventi; gli altri dati tecnici pubblicati sono immutabili per policy applicativa. Non usare l'immutabilità logica come garanzia contro un amministratore del filesystem/database: la verifica rispetto agli hash on-chain e alle firme rileva alterazioni dei dati reperibili.

| Invariante | Meccanismo |
|---|---|
| Contesto univoco e relazioni nello stesso deployment | PK, FK composte, indice parziale del contesto. |
| Una email attiva per indirizzo, più credenziali | Indice parziale e digest credenziale UNIQUE. |
| Artefatti deduplicati | UNIQUE ambiente/tipo/hash e percorso derivato, verifica byte e scrittura atomica. |
| Analisi e attestazione 1:1 | FK + UNIQUE e commit congiunto per il risultato REST. |
| Correlazione proposta/attestazione | FK composte con digest, UNIQUE, verifica semantica applicativa. |
| Una Pending e una release per API/versione | Indice parziale e PK nel mirror; autorità Solidity. |
| Soglia e validità delle attestazioni | Verifica on-chain; verifica applicativa dei dati replicati con aritmetica esatta e crittografia. |
| Idempotenza HTTP | Vincolo univoco, confronto fingerprint e token, commit atomico. |
| Idempotenza dei log e delle attività | Vincoli univoci, handler, checkpoint atomico. |
| Integrità e immutabilità logica dei file e record storici | Repository, policy di scrittura, verifica SHA-256 e firma; nessuna modifica ordinaria. |

I vincoli SQL non verificano il contenuto del report, i ruoli, l'ammissibilità, la correttezza dell'analisi, il mittente o l'effettiva consegna di un messaggio. Validare nei servizi anche l'immutabilità dei record COMPLETED, dei payload firmati, delle release autorizzate e dei dati immutabili della proposta. Non scrivere arbitrariamente le proiezioni al di fuori della sincronizzazione. Non introdurre trigger che effettuino operazioni di rete. Una futura retention, esportazione o cancellazione dei dati personali richiederà regole esplicite: la conservazione qui indicata è una scelta del prototipo.

### 17.2 Indici e query

PK e UNIQUE generano già indici; il §19 definisce anche gli indici per contesto, API, Provider, Consumer, storico numerico, join degli artefatti, recupero di idempotenza e attività in scadenza. Le query per ID analisi/attestazione, digest, nonce, artefatto per hash e release esatta usano i relativi indici univoci. Per storico delle versioni e proposte utilizzare gli expression index `length(...)` e `COLLATE BINARY`; per log e opposizioni ordinare anche per transaction_index/log_index. Leggere solo colonne necessarie e usare parametri SQL. L'ordinamento dei risultati REST deve essere deterministico e coerente con D-70. Verificare `EXPLAIN QUERY PLAN` su dataset rappresentativi prima di aggiungere ulteriori indici; più indici implicano più spazio e costo di scrittura.

### 17.3 Recovery e backup

| Anomalia | Comportamento |
|---|---|
| File orfano dopo rollback | Non è risultato pubblicato. Pulizia amministrativa solo con backend quiescente, dopo confronto con tutti i riferimenti e gli eventuali tentativi in corso; nessuna cancellazione automatica di file referenziati. |
| File mancante o hash discordante | D-69/D-73: 503 ARTIFACT_UNAVAILABLE o 500 ARTIFACT_INTEGRITY_ERROR; non consegnare byte non verificati e non notarizzare. Ripristinare gli stessi byte da copia verificata. |
| Richiesta interrotta | Procedura D-89; nessuna riemissione automatica di attestazioni completate. |
| Batch di log incompleto | Rollback; rielaborare dal checkpoint. |
| Database indisponibile o migrazione fallita | Bloccare operazioni che richiedono persistenza; nessuna nuova attestazione utilizzabile consegnata. |
| SMTP/GitHub incerti | Git: riconciliare il remoto. SMTP: FAILED/SMTP_OUTCOME_UNKNOWN, nessun reinvio automatico; reminder autonomo. Nessuna retroattività on-chain. |
| Reset o checkpoint incoerente | Sospendere, verificare, ripristinare/archiviare il contesto con D-80; non inviare attività riferite a storico non verificato. |

Per il prototipo adottare backup coordinati in finestra di quiescenza: interrompere nuovi upload, Listener e Worker, attendere la conclusione/rollback delle unità di lavoro, poi usare `sqlite3.Connection.backup()` per ottenere una copia coerente del database; copiare la directory dei file canonici conservati e predisporre un manifest con contesto, checkpoint, versione schema e digest degli artefatti. Una semplice copia del solo `.db` mentre WAL è attivo non è un backup coerente. Conservare il backup protetto, separato dai segreti operativi. Al ripristino eseguire `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, verificare i file referenziati, versione e ambiente blockchain prima di riavviare servizi. Un backup locale non ripristina automaticamente la blockchain o gli effetti GitHub/SMTP; riconciliare eventi mancanti e attività Git prima di riprendere le operazioni; per notifiche SMTP con esito incerto non effettuare reinvii automatici. Un backup arretrato può non contenere tutti gli esiti esterni: evitare reinvii automatici per attività potenzialmente già inviate, secondo recovery amministrativo D-104. Se i dati off-chain sono persi, alcune verifiche storiche possono restare impossibili anche se la blockchain conserva i digest.

### 17.4 Scenari di testing e benchmark previsti

| Area | Verifiche previste |
|---|---|
| Schema/migrazioni | Inizializzazione, rollback DDL, digest di migrazione discordante, restart, FK abilitate per tutte le connessioni. |
| Tipi | `uint256` massimo, overflow, zero iniziale, ordinamento 1/2/10/100, indirizzi/digest/firme malformati, conversioni REST/ABI esatte. |
| Credenziali e contatti | Più chiavi attive, revoca selettiva, una email attiva, sostituzione atomica, assenza di plaintext e ruoli non derivati dall'anagrafica. |
| Artefatti | Deduplicazione, scrittura concorrente, byte corrotti, file mancante, path non valido, rollback con file orfano e crash dopo commit. |
| Analisi e attestazioni | Tipi dei tre artefatti, contatori, politica, 1:1, nonce/digest duplicati, report condiviso, atomicità della consegna. |
| Proiezioni e correlazione | API non ancora indicizzata, proposta senza attestazione, digest incoerente, relazioni cross-deployment, log multipli, Fast-Track, Pending, rigetti, nuove release e snapshot immutato. |
| Idempotenza | Race tra richieste, fingerprint diverso, tentativo recuperato e token obsoleto, errore prima/dopo commit, replay storico e nessun rinnovo. |
| Eventi | Recupero dal deployment, blocchi senza eventi, duplicati, ordine inter-contratto, rollback di log/proiezione/outbox/checkpoint, reset e RPC assente. |
| Worker | Task bootstrap e proposta, apertura/reminder distinti, contatti, tempo blockchain, hasObjected, stati/contatori, deduplicazione, retry e recovery Git, SMTP incerto senza reinvio. |
| Recovery | Backup coerente, ripristino, verifica hash dei file, sospensione su contesto errato e ripresa controllata. |

Eseguire test di integrazione su SQLite file-backed con più connessioni, non soltanto database in memoria. Misurare tempi di acquisizione lock, transazioni, latenza query, recupero artefatti, dimensioni dei dati e costo del Listener durante il benchmark REST previsto da D-23/D-76. Preservare obiettivo del 95% delle analisi entro 2 s (fino a 50 operazioni, cinque richieste concorrenti) e recupero report entro 1 s. Il timeout SQLite non implica il soddisfacimento del requisito. Nessuna nuova soglia prestazionale o quantità di storage promessa.

## 18. Diagramma Entity-Relationship (PlantUML)

Il diagramma rappresenta le 21 tabelle: 20 applicative e una tecnica per le migrazioni. Per leggibilità mostra le chiavi e gli attributi più rilevanti, non tutte le colonne. Le relazioni verso il contesto sono raggruppate; tutte le FK effettive sono definite nel DDL del §19. La relazione analisi–attestazione è 1:0..1 nello schema fisico e 1:1 per ogni operazione REST di successo. Non è una relazione 1:N. Le relazioni verso `apis` da `analyses` e `baseline_preparations` sono logiche, non FK, per non dipendere dal ritardo del Listener.

```plantuml
@startuml
' Entity-relationship diagram: keys and selected attributes. Full attributes in SQL.
title ContractChain — Database Schema (D-77–D-91 / D-105)
left to right direction
skinparam linetype ortho
skinparam shadowing false
skinparam packageStyle rectangle
hide circle
package "Configurazione" {
 entity "schema_migrations" as MIG {
  * version : INTEGER <<PK>>
  --
  script_sha256 : TEXT
 }
 entity "deployment_contexts" as DEP {
  * deployment_id : UUID <<PK>>
  --
  chain_id : uint256 TEXT
  governance_address : TEXT
  registry_address : TEXT
  status : TEXT
 }
}
package "Identità off-chain" {
 entity "organizations" as ORG {
  * wallet_address : TEXT <<PK>>
  --
  display_name : TEXT
 }
 entity "api_credentials" as CRED {
  * credential_id : UUID <<PK>>
  --
  wallet_address : TEXT <<FK>>
  api_key_hash : TEXT <<UQ>>
  is_active : INTEGER
 }
 entity "organization_contacts" as CONT {
  * contact_id : UUID <<PK>>
  --
  wallet_address : TEXT <<FK>>
  email : TEXT
  is_active : INTEGER
 }
}
package "Artefatti e notarizzazione" {
 entity "artifacts" as ART {
  * artifact_id : UUID <<PK>>
  --
  deployment_id : UUID <<FK>>
  artifact_type : TEXT
  sha256 : TEXT
  relative_path : TEXT
 }
 entity "baseline_preparations" as PREP {
  * preparation_id : UUID <<PK>>
  --
  deployment_id : UUID <<FK>>
  prepared_by : TEXT <<FK>>
  api_id : TEXT
  baseline_artifact_id : UUID <<FK>>
 }
 entity "analyses" as AN {
  * analysis_id : UUID <<PK>>
  --
  deployment_id : UUID <<FK>>
  api_id : TEXT
  baseline_artifact_id : UUID <<FK>>
  candidate_artifact_id : UUID <<FK>>
  report_artifact_id : UUID <<FK>>
  policy_version : uint256 TEXT
 }
 entity "attestations" as ATT {
  * attestation_id : UUID <<PK>>
  --
  deployment_id : UUID <<FK>>
  analysis_id : UUID <<FK,UQ>>
  nonce : TEXT
  attestation_digest : TEXT
  payload_json : TEXT
  signature : TEXT
 }
}
package "Proiezioni governance" {
 entity "apis" as API {
  * deployment_id : UUID <<PK,FK>>
  * api_id : TEXT <<PK>>
  --
  provider_address : TEXT
  latest_approved_version : uint256 TEXT
 }
 entity "consumer_dependencies" as CD {
  * deployment_id : UUID <<PK,FK>>
  * api_id : TEXT <<PK,FK>>
  * consumer_address : TEXT <<PK>>
 }
 entity "proposals" as PROP {
  * deployment_id : UUID <<PK,FK>>
  * proposal_id : uint256 TEXT <<PK>>
  --
  api_id : TEXT <<FK>>
  candidate_version : uint256 TEXT
  attestation_digest : TEXT
  state : TEXT
 }
 entity "authorized_releases" as REL {
  * deployment_id : UUID <<PK,FK>>
  * api_id : TEXT <<PK,FK>>
  * version : uint256 TEXT <<PK>>
  --
  proposal_id : uint256 TEXT <<FK,nullable>>
  openapi_hash : TEXT
 }
 entity "objections" as OBJ {
  * deployment_id : UUID <<PK,FK>>
  * proposal_id : uint256 TEXT <<PK,FK>>
  * consumer_address : TEXT <<PK>>
 }
 entity "proposal_attestations" as LINK {
  * deployment_id : UUID <<PK,FK>>
  * proposal_id : uint256 TEXT <<PK,FK>>
  --
  attestation_id : UUID <<FK,UQ>>
  attestation_digest : TEXT <<FK>>
 }
}
package "Eventi" {
 entity "blockchain_events" as EVT {
  * event_id : INTEGER <<PK>>
  --
  deployment_id : UUID <<FK>>
  block_hash : TEXT
  log_index : INTEGER
  event_name : TEXT
 }
 entity "event_checkpoints" as CP {
  * deployment_id : UUID <<PK,FK>>
  --
  last_processed_block : uint256 TEXT
  last_processed_block_hash : TEXT
 }
}
package "Idempotenza REST" {
 entity "idempotency_requests" as IDEM {
  * request_id : UUID <<PK>>
  --
  deployment_id : UUID <<FK>>
  wallet_address : TEXT <<FK>>
  operation_scope : TEXT
  idempotency_key : UUID
  attempt_token : UUID
  preparation_id : UUID <<FK,nullable>>
  analysis_id : UUID <<FK,nullable>>
  attestation_id : UUID <<FK,nullable>>
  status : TEXT
 }
}
package "Attività asincrone" {
 entity "outbox_tasks" as TASK {
  * task_id : UUID <<PK>>
  --
  deployment_id : UUID <<FK>>
  api_id : TEXT <<FK>>
  proposal_id : uint256 TEXT <<FK,nullable>>
  scheduled_at_chain : uint256 TEXT
  source_event_id : INTEGER <<FK>>
  task_type : TEXT
 }
 entity "git_publications" as GIT {
  * publication_id : UUID <<PK>>
  --
  deployment_id : UUID <<FK>>
  api_id : TEXT <<FK>>
  version : uint256 TEXT
  openapi_hash : TEXT
  proposal_id : uint256 TEXT <<FK,nullable>>
  analysis_id : UUID <<FK,nullable>>
  repository : TEXT
  status : TEXT
 }
 entity "notifications" as NOTIF {
  * notification_id : UUID <<PK>>
  --
  deployment_id : UUID <<FK>>
  proposal_id : uint256 TEXT <<FK>>
  consumer_address : TEXT
  notification_type : TEXT
  status : TEXT
 }
}
ORG ||--o{ CRED
ORG ||--o{ CONT
ORG ||--o{ PREP : prepared_by
ORG ||--o{ IDEM
ART ||--o{ PREP
ART ||--o{ AN : baseline
ART ||--o{ AN : candidata
ART ||--o{ AN : report
AN ||--o| ATT : 1:0..1
API ||--o{ CD
API ||--o{ PROP
API ||--o{ REL
PROP o|--o| REL : approva
PROP ||--o{ OBJ
PROP ||--o| LINK
ATT ||--o| LINK
PREP o|--o| IDEM
AN o|--o| IDEM
ATT o|--o| IDEM
EVT ||--o{ TASK
API ||--o{ TASK
API ||--o{ GIT
PROP o|--o{ TASK
PROP o|--o| GIT
AN o|--o{ GIT
PROP ||--o{ NOTIF
DEP ||--o| CP
DEP ||--o{ ART
DEP ||--o{ API
DEP ||--o{ EVT
note bottom of DEP
  Tutte le tabelle con deployment_id hanno FK verso DEP.
  Per leggibilità non sono disegnati tutti i collegamenti ridondanti.
  Le FK tra entità di governance includono deployment_id.
end note
note bottom of AN
  api_id di analisi e preparazioni è un riferimento logico on-chain,
  non una FK verso la proiezione APIS.
  Una analisi REST completata ha esattamente una attestazione.
end note
note bottom of GIT
  Bootstrap: v1, senza proposal_id o analysis_id.
  Proposta: FK API/versione/hash; analisi verificata prima di pubblicare.
  Unicità per proposta; una baseline per API e ambiente.
end note
legend bottom
  PK = primary key; FK = foreign key; UQ = unique
  UUID e uint256 sono memorizzati come TEXT.
  Campi e vincoli completi nella specifica SQL.
  Le frecce verso DEP omesse non indicano assenza di FK.
endlegend
@enduml
```

## 19. Definizioni SQL complete — schema consolidato

La specifica seguente include tutte le tabelle, PK, FK, vincoli UNIQUE, CHECK e indici aggiuntivi. Eseguire in una migrazione transazionale dopo la configurazione del §4. I campi UUID/timestamp e i vincoli semantici indicati nelle sezioni precedenti sono validati dai servizi; i CHECK JSON riguardano il formato generale, non la correttezza delle firme o del contenuto. Gli indici parziali esprimono le cardinalità operative. La versione 001 non viene riapplicata a un database già migrato.

```sql
-- ContractChain — specifica consolidata D-77–D-91 e D-92–D-106, migrazione iniziale di riferimento.
-- Impostare e verificare PRAGMA foreign_keys=ON prima di BEGIN su ogni connessione.
-- SQLite >= 3.38 con JSON disponibile. WAL/configurazione: vedere DATABASE_SCHEMA.md.
-- Il migration runner esegue tutto in una transazione e registra schema_migrations.

CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY CHECK (version > 0),
    name TEXT NOT NULL,
    script_sha256 TEXT NOT NULL CHECK (length(script_sha256) = 66 AND substr(script_sha256,1,2) = '0x' AND substr(script_sha256,3) NOT GLOB '*[^0-9a-f]*'),
    applied_at TEXT NOT NULL
) STRICT;

CREATE TABLE deployment_contexts (
    deployment_id TEXT PRIMARY KEY NOT NULL,
    chain_id TEXT NOT NULL CHECK (length(chain_id) BETWEEN 1 AND 78 AND chain_id NOT GLOB '*[^0-9]*' AND (length(chain_id)=1 OR substr(chain_id,1,1)<>'0') AND (length(chain_id)<78 OR chain_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    governance_address TEXT NOT NULL CHECK (length(governance_address) = 42 AND substr(governance_address,1,2) = '0x' AND substr(governance_address,3) NOT GLOB '*[^0-9a-f]*'),
    registry_address TEXT NOT NULL CHECK (length(registry_address) = 42 AND substr(registry_address,1,2) = '0x' AND substr(registry_address,3) NOT GLOB '*[^0-9a-f]*'),
    governance_deployment_block TEXT NOT NULL CHECK (length(governance_deployment_block) BETWEEN 1 AND 78 AND governance_deployment_block NOT GLOB '*[^0-9]*' AND (length(governance_deployment_block)=1 OR substr(governance_deployment_block,1,1)<>'0') AND (length(governance_deployment_block)<78 OR governance_deployment_block COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    registry_deployment_block TEXT NOT NULL CHECK (length(registry_deployment_block) BETWEEN 1 AND 78 AND registry_deployment_block NOT GLOB '*[^0-9]*' AND (length(registry_deployment_block)=1 OR substr(registry_deployment_block,1,1)<>'0') AND (length(registry_deployment_block)<78 OR registry_deployment_block COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    governance_deployment_tx_hash TEXT NOT NULL CHECK (length(governance_deployment_tx_hash) = 66 AND substr(governance_deployment_tx_hash,1,2) = '0x' AND substr(governance_deployment_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    registry_deployment_tx_hash TEXT NOT NULL CHECK (length(registry_deployment_tx_hash) = 66 AND substr(registry_deployment_tx_hash,1,2) = '0x' AND substr(registry_deployment_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    governance_deployment_block_hash TEXT NOT NULL CHECK (length(governance_deployment_block_hash) = 66 AND substr(governance_deployment_block_hash,1,2) = '0x' AND substr(governance_deployment_block_hash,3) NOT GLOB '*[^0-9a-f]*'),
    registry_deployment_block_hash TEXT NOT NULL CHECK (length(registry_deployment_block_hash) = 66 AND substr(registry_deployment_block_hash,1,2) = '0x' AND substr(registry_deployment_block_hash,3) NOT GLOB '*[^0-9a-f]*'),
    created_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE','SUSPENDED','ARCHIVED')),
    UNIQUE (deployment_id, chain_id),
    CHECK (governance_address <> registry_address)
) STRICT;

CREATE TABLE organizations (
    wallet_address TEXT NOT NULL CHECK (length(wallet_address) = 42 AND substr(wallet_address,1,2) = '0x' AND substr(wallet_address,3) NOT GLOB '*[^0-9a-f]*') PRIMARY KEY,
    display_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (length(trim(display_name)) > 0)
) STRICT;

CREATE TABLE api_credentials (
    credential_id TEXT PRIMARY KEY NOT NULL,
    wallet_address TEXT NOT NULL CHECK (length(wallet_address) = 42 AND substr(wallet_address,1,2) = '0x' AND substr(wallet_address,3) NOT GLOB '*[^0-9a-f]*') REFERENCES organizations(wallet_address) ON DELETE RESTRICT,
    api_key_hash TEXT NOT NULL CHECK (length(api_key_hash) = 66 AND substr(api_key_hash,1,2) = '0x' AND substr(api_key_hash,3) NOT GLOB '*[^0-9a-f]*') UNIQUE,
    is_active INTEGER NOT NULL CHECK (is_active IN (0,1)),
    created_at TEXT NOT NULL,
    revoked_at TEXT,
    CHECK ((is_active=1 AND revoked_at IS NULL) OR (is_active=0 AND revoked_at IS NOT NULL))
) STRICT;

CREATE TABLE organization_contacts (
    contact_id TEXT PRIMARY KEY NOT NULL,
    wallet_address TEXT NOT NULL CHECK (length(wallet_address) = 42 AND substr(wallet_address,1,2) = '0x' AND substr(wallet_address,3) NOT GLOB '*[^0-9a-f]*') REFERENCES organizations(wallet_address) ON DELETE RESTRICT,
    email TEXT NOT NULL,
    is_active INTEGER NOT NULL CHECK (is_active IN (0,1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (length(trim(email)) > 0)
) STRICT;

CREATE TABLE artifacts (
    artifact_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    artifact_type TEXT NOT NULL CHECK (artifact_type IN ('OPENAPI','REPORT')),
    sha256 TEXT NOT NULL CHECK (length(sha256) = 66 AND substr(sha256,1,2) = '0x' AND substr(sha256,3) NOT GLOB '*[^0-9a-f]*'),
    relative_path TEXT NOT NULL UNIQUE,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (deployment_id, artifact_id),
    UNIQUE (deployment_id, artifact_type, sha256),
    CHECK (relative_path = deployment_id || '/' || CASE artifact_type WHEN 'OPENAPI' THEN 'openapi' ELSE 'reports' END || '/' || substr(sha256,3) || '.json')
) STRICT;

CREATE TABLE baseline_preparations (
    preparation_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    prepared_by TEXT NOT NULL CHECK (length(prepared_by) = 42 AND substr(prepared_by,1,2) = '0x' AND substr(prepared_by,3) NOT GLOB '*[^0-9a-f]*') REFERENCES organizations(wallet_address) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    provider_address TEXT NOT NULL CHECK (length(provider_address) = 42 AND substr(provider_address,1,2) = '0x' AND substr(provider_address,3) NOT GLOB '*[^0-9a-f]*'),
    api_name TEXT NOT NULL CHECK (length(api_name) BETWEEN 1 AND 64 AND api_name NOT GLOB '*[^a-z0-9-]*' AND substr(api_name,1,1)<>'-' AND substr(api_name,-1)<>'-' AND instr(api_name,'--')=0),
    baseline_artifact_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (deployment_id, preparation_id),
    FOREIGN KEY (deployment_id, baseline_artifact_id) REFERENCES artifacts(deployment_id, artifact_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE analyses (
    analysis_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    provider_address TEXT NOT NULL CHECK (length(provider_address) = 42 AND substr(provider_address,1,2) = '0x' AND substr(provider_address,3) NOT GLOB '*[^0-9a-f]*'),
    baseline_version TEXT NOT NULL CHECK (length(baseline_version) BETWEEN 1 AND 78 AND baseline_version NOT GLOB '*[^0-9]*' AND (length(baseline_version)=1 OR substr(baseline_version,1,1)<>'0') AND (length(baseline_version)<78 OR baseline_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND baseline_version<>'0'),
    candidate_version TEXT NOT NULL CHECK (length(candidate_version) BETWEEN 1 AND 78 AND candidate_version NOT GLOB '*[^0-9]*' AND (length(candidate_version)=1 OR substr(candidate_version,1,1)<>'0') AND (length(candidate_version)<78 OR candidate_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND candidate_version<>'0'),
    baseline_artifact_id TEXT NOT NULL,
    candidate_artifact_id TEXT NOT NULL,
    report_artifact_id TEXT NOT NULL,
    strategy_id TEXT NOT NULL CHECK (length(strategy_id) = 66 AND substr(strategy_id,1,2) = '0x' AND substr(strategy_id,3) NOT GLOB '*[^0-9a-f]*'),
    strategy_name TEXT NOT NULL,
    policy_version TEXT NOT NULL CHECK (length(policy_version) BETWEEN 1 AND 78 AND policy_version NOT GLOB '*[^0-9]*' AND (length(policy_version)=1 OR substr(policy_version,1,1)<>'0') AND (length(policy_version)<78 OR policy_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND policy_version<>'0'),
    analysis_status TEXT NOT NULL CHECK (analysis_status IN ('COMPATIBLE','REQUIRES_REVIEW')),
    has_breaking INTEGER NOT NULL CHECK (has_breaking IN (0,1)),
    total_changes INTEGER NOT NULL CHECK (total_changes >= 0),
    breaking_changes INTEGER NOT NULL CHECK (breaking_changes >= 0),
    non_breaking_changes INTEGER NOT NULL CHECK (non_breaking_changes >= 0),
    unknown_changes INTEGER NOT NULL CHECK (unknown_changes >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (deployment_id, analysis_id),
    FOREIGN KEY (deployment_id, baseline_artifact_id) REFERENCES artifacts(deployment_id, artifact_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, candidate_artifact_id) REFERENCES artifacts(deployment_id, artifact_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, report_artifact_id) REFERENCES artifacts(deployment_id, artifact_id) ON DELETE RESTRICT,
    CHECK ((analysis_status='COMPATIBLE' AND has_breaking=0) OR (analysis_status='REQUIRES_REVIEW' AND has_breaking=1)),
    CHECK (total_changes = breaking_changes + non_breaking_changes + unknown_changes),
    CHECK (has_breaking=1 OR (breaking_changes=0 AND unknown_changes=0))
) STRICT;

CREATE TABLE attestations (
    attestation_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    analysis_id TEXT NOT NULL UNIQUE,
    nonce TEXT NOT NULL CHECK (length(nonce) = 66 AND substr(nonce,1,2) = '0x' AND substr(nonce,3) NOT GLOB '*[^0-9a-f]*'),
    attestation_digest TEXT NOT NULL CHECK (length(attestation_digest) = 66 AND substr(attestation_digest,1,2) = '0x' AND substr(attestation_digest,3) NOT GLOB '*[^0-9a-f]*'),
    payload_json TEXT NOT NULL CHECK (CASE WHEN payload_json IS NULL THEN 0 WHEN json_valid(payload_json) THEN json_type(payload_json) = 'object' ELSE 0 END),
    domain_json TEXT NOT NULL CHECK (CASE WHEN domain_json IS NULL THEN 0 WHEN json_valid(domain_json) THEN json_type(domain_json) = 'object' ELSE 0 END),
    signature TEXT NOT NULL CHECK (length(signature) = 132 AND substr(signature,1,2) = '0x' AND substr(signature,3) NOT GLOB '*[^0-9a-f]*'),
    notary_signer TEXT NOT NULL CHECK (length(notary_signer) = 42 AND substr(notary_signer,1,2) = '0x' AND substr(notary_signer,3) NOT GLOB '*[^0-9a-f]*'),
    expires_at TEXT NOT NULL CHECK (length(expires_at) BETWEEN 1 AND 78 AND expires_at NOT GLOB '*[^0-9]*' AND (length(expires_at)=1 OR substr(expires_at,1,1)<>'0') AND (length(expires_at)<78 OR expires_at COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND expires_at<>'0'),
    created_at TEXT NOT NULL,
    UNIQUE (deployment_id, attestation_id, attestation_digest),
    UNIQUE (deployment_id, analysis_id, attestation_id),
    UNIQUE (deployment_id, nonce),
    UNIQUE (deployment_id, attestation_digest),
    FOREIGN KEY (deployment_id, analysis_id) REFERENCES analyses(deployment_id, analysis_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE apis (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    provider_address TEXT NOT NULL CHECK (length(provider_address) = 42 AND substr(provider_address,1,2) = '0x' AND substr(provider_address,3) NOT GLOB '*[^0-9a-f]*'),
    api_name TEXT NOT NULL CHECK (length(api_name) BETWEEN 1 AND 64 AND api_name NOT GLOB '*[^a-z0-9-]*' AND substr(api_name,1,1)<>'-' AND substr(api_name,-1)<>'-' AND instr(api_name,'--')=0),
    latest_approved_version TEXT NOT NULL CHECK (length(latest_approved_version) BETWEEN 1 AND 78 AND latest_approved_version NOT GLOB '*[^0-9]*' AND (length(latest_approved_version)=1 OR substr(latest_approved_version,1,1)<>'0') AND (length(latest_approved_version)<78 OR latest_approved_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND latest_approved_version<>'0'),
    latest_approved_hash TEXT NOT NULL CHECK (length(latest_approved_hash) = 66 AND substr(latest_approved_hash,1,2) = '0x' AND substr(latest_approved_hash,3) NOT GLOB '*[^0-9a-f]*'),
    registration_tx_hash TEXT NOT NULL CHECK (length(registration_tx_hash) = 66 AND substr(registration_tx_hash,1,2) = '0x' AND substr(registration_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    registered_at TEXT NOT NULL CHECK (length(registered_at) BETWEEN 1 AND 78 AND registered_at NOT GLOB '*[^0-9]*' AND (length(registered_at)=1 OR substr(registered_at,1,1)<>'0') AND (length(registered_at)<78 OR registered_at COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    PRIMARY KEY (deployment_id, api_id),
    UNIQUE (deployment_id, provider_address, api_name)
) STRICT;

CREATE TABLE consumer_dependencies (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    consumer_address TEXT NOT NULL CHECK (length(consumer_address) = 42 AND substr(consumer_address,1,2) = '0x' AND substr(consumer_address,3) NOT GLOB '*[^0-9a-f]*'),
    registration_tx_hash TEXT NOT NULL CHECK (length(registration_tx_hash) = 66 AND substr(registration_tx_hash,1,2) = '0x' AND substr(registration_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    registered_at TEXT NOT NULL CHECK (length(registered_at) BETWEEN 1 AND 78 AND registered_at NOT GLOB '*[^0-9]*' AND (length(registered_at)=1 OR substr(registered_at,1,1)<>'0') AND (length(registered_at)<78 OR registered_at COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    PRIMARY KEY (deployment_id, api_id, consumer_address),
    FOREIGN KEY (deployment_id, api_id) REFERENCES apis(deployment_id, api_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE proposals (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    proposal_id TEXT NOT NULL CHECK (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0'),
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    provider_address TEXT NOT NULL CHECK (length(provider_address) = 42 AND substr(provider_address,1,2) = '0x' AND substr(provider_address,3) NOT GLOB '*[^0-9a-f]*'),
    baseline_version TEXT NOT NULL CHECK (length(baseline_version) BETWEEN 1 AND 78 AND baseline_version NOT GLOB '*[^0-9]*' AND (length(baseline_version)=1 OR substr(baseline_version,1,1)<>'0') AND (length(baseline_version)<78 OR baseline_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND baseline_version<>'0'),
    baseline_hash TEXT NOT NULL CHECK (length(baseline_hash) = 66 AND substr(baseline_hash,1,2) = '0x' AND substr(baseline_hash,3) NOT GLOB '*[^0-9a-f]*'),
    candidate_version TEXT NOT NULL CHECK (length(candidate_version) BETWEEN 1 AND 78 AND candidate_version NOT GLOB '*[^0-9]*' AND (length(candidate_version)=1 OR substr(candidate_version,1,1)<>'0') AND (length(candidate_version)<78 OR candidate_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND candidate_version<>'0'),
    openapi_hash TEXT NOT NULL CHECK (length(openapi_hash) = 66 AND substr(openapi_hash,1,2) = '0x' AND substr(openapi_hash,3) NOT GLOB '*[^0-9a-f]*'),
    report_hash TEXT NOT NULL CHECK (length(report_hash) = 66 AND substr(report_hash,1,2) = '0x' AND substr(report_hash,3) NOT GLOB '*[^0-9a-f]*'),
    strategy_id TEXT NOT NULL CHECK (length(strategy_id) = 66 AND substr(strategy_id,1,2) = '0x' AND substr(strategy_id,3) NOT GLOB '*[^0-9a-f]*'),
    policy_version TEXT NOT NULL CHECK (length(policy_version) BETWEEN 1 AND 78 AND policy_version NOT GLOB '*[^0-9]*' AND (length(policy_version)=1 OR substr(policy_version,1,1)<>'0') AND (length(policy_version)<78 OR policy_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND policy_version<>'0'),
    has_breaking INTEGER NOT NULL CHECK (has_breaking IN (0,1)),
    attestation_digest TEXT NOT NULL CHECK (length(attestation_digest) = 66 AND substr(attestation_digest,1,2) = '0x' AND substr(attestation_digest,3) NOT GLOB '*[^0-9a-f]*'),
    notary_signer TEXT NOT NULL CHECK (length(notary_signer) = 42 AND substr(notary_signer,1,2) = '0x' AND substr(notary_signer,3) NOT GLOB '*[^0-9a-f]*'),
    correlation_error_code TEXT,
    state TEXT NOT NULL CHECK (state IN ('Pending','Approved','Rejected')),
    eligible_consumer_count TEXT NOT NULL CHECK (length(eligible_consumer_count) BETWEEN 1 AND 78 AND eligible_consumer_count NOT GLOB '*[^0-9]*' AND (length(eligible_consumer_count)=1 OR substr(eligible_consumer_count,1,1)<>'0') AND (length(eligible_consumer_count)<78 OR eligible_consumer_count COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    objection_threshold TEXT NOT NULL CHECK (length(objection_threshold) BETWEEN 1 AND 78 AND objection_threshold NOT GLOB '*[^0-9]*' AND (length(objection_threshold)=1 OR substr(objection_threshold,1,1)<>'0') AND (length(objection_threshold)<78 OR objection_threshold COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    objection_count TEXT NOT NULL CHECK (length(objection_count) BETWEEN 1 AND 78 AND objection_count NOT GLOB '*[^0-9]*' AND (length(objection_count)=1 OR substr(objection_count,1,1)<>'0') AND (length(objection_count)<78 OR objection_count COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    created_at_chain TEXT NOT NULL CHECK (length(created_at_chain) BETWEEN 1 AND 78 AND created_at_chain NOT GLOB '*[^0-9]*' AND (length(created_at_chain)=1 OR substr(created_at_chain,1,1)<>'0') AND (length(created_at_chain)<78 OR created_at_chain COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    deadline TEXT NOT NULL CHECK (length(deadline) BETWEEN 1 AND 78 AND deadline NOT GLOB '*[^0-9]*' AND (length(deadline)=1 OR substr(deadline,1,1)<>'0') AND (length(deadline)<78 OR deadline COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    finalized_at_chain TEXT  CHECK (finalized_at_chain IS NULL OR (length(finalized_at_chain) BETWEEN 1 AND 78 AND finalized_at_chain NOT GLOB '*[^0-9]*' AND (length(finalized_at_chain)=1 OR substr(finalized_at_chain,1,1)<>'0') AND (length(finalized_at_chain)<78 OR finalized_at_chain COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935'))),
    creation_tx_hash TEXT NOT NULL CHECK (length(creation_tx_hash) = 66 AND substr(creation_tx_hash,1,2) = '0x' AND substr(creation_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    finalization_tx_hash TEXT  CHECK (finalization_tx_hash IS NULL OR (length(finalization_tx_hash) = 66 AND substr(finalization_tx_hash,1,2) = '0x' AND substr(finalization_tx_hash,3) NOT GLOB '*[^0-9a-f]*')),
    PRIMARY KEY (deployment_id, proposal_id),
    UNIQUE (deployment_id, proposal_id, attestation_digest),
    UNIQUE (deployment_id, proposal_id, api_id),
    UNIQUE (deployment_id, proposal_id, api_id, candidate_version, openapi_hash),
    UNIQUE (deployment_id, attestation_digest),
    FOREIGN KEY (deployment_id, api_id) REFERENCES apis(deployment_id, api_id) ON DELETE RESTRICT,
    CHECK ((length(objection_count) < length(eligible_consumer_count) OR (length(objection_count) = length(eligible_consumer_count) AND objection_count COLLATE BINARY <= eligible_consumer_count))),
    CHECK ((state='Pending' AND finalized_at_chain IS NULL AND finalization_tx_hash IS NULL) OR (state IN ('Approved','Rejected') AND finalized_at_chain IS NOT NULL AND finalization_tx_hash IS NOT NULL)),
    CHECK (has_breaking=1 OR (state='Approved' AND deadline='0' AND eligible_consumer_count='0' AND objection_threshold='0' AND objection_count='0' AND created_at_chain=finalized_at_chain AND creation_tx_hash=finalization_tx_hash)),
    CHECK (has_breaking=0 OR deadline<>'0'),
    CHECK ((eligible_consumer_count='0' AND objection_threshold='0') OR (eligible_consumer_count<>'0' AND objection_threshold<>'0'))
) STRICT;

CREATE TABLE authorized_releases (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    version TEXT NOT NULL CHECK (length(version) BETWEEN 1 AND 78 AND version NOT GLOB '*[^0-9]*' AND (length(version)=1 OR substr(version,1,1)<>'0') AND (length(version)<78 OR version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND version<>'0'),
    openapi_hash TEXT NOT NULL CHECK (length(openapi_hash) = 66 AND substr(openapi_hash,1,2) = '0x' AND substr(openapi_hash,3) NOT GLOB '*[^0-9a-f]*'),
    proposal_id TEXT  CHECK (proposal_id IS NULL OR (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0')),
    authorization_tx_hash TEXT NOT NULL CHECK (length(authorization_tx_hash) = 66 AND substr(authorization_tx_hash,1,2) = '0x' AND substr(authorization_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    PRIMARY KEY (deployment_id, api_id, version),
    FOREIGN KEY (deployment_id, api_id) REFERENCES apis(deployment_id, api_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, proposal_id, api_id, version, openapi_hash) REFERENCES proposals(deployment_id, proposal_id, api_id, candidate_version, openapi_hash) ON DELETE RESTRICT,
    CHECK ((version='1' AND proposal_id IS NULL) OR (version<>'1' AND proposal_id IS NOT NULL))
) STRICT;

CREATE TABLE objections (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    proposal_id TEXT NOT NULL CHECK (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0'),
    consumer_address TEXT NOT NULL CHECK (length(consumer_address) = 42 AND substr(consumer_address,1,2) = '0x' AND substr(consumer_address,3) NOT GLOB '*[^0-9a-f]*'),
    transaction_hash TEXT NOT NULL CHECK (length(transaction_hash) = 66 AND substr(transaction_hash,1,2) = '0x' AND substr(transaction_hash,3) NOT GLOB '*[^0-9a-f]*'),
    block_number TEXT NOT NULL CHECK (length(block_number) BETWEEN 1 AND 78 AND block_number NOT GLOB '*[^0-9]*' AND (length(block_number)=1 OR substr(block_number,1,1)<>'0') AND (length(block_number)<78 OR block_number COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    transaction_index INTEGER NOT NULL CHECK (transaction_index >= 0),
    log_index INTEGER NOT NULL CHECK (log_index >= 0),
    submitted_at_chain TEXT NOT NULL CHECK (length(submitted_at_chain) BETWEEN 1 AND 78 AND submitted_at_chain NOT GLOB '*[^0-9]*' AND (length(submitted_at_chain)=1 OR substr(submitted_at_chain,1,1)<>'0') AND (length(submitted_at_chain)<78 OR submitted_at_chain COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    PRIMARY KEY (deployment_id, proposal_id, consumer_address),
    FOREIGN KEY (deployment_id, proposal_id) REFERENCES proposals(deployment_id, proposal_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE proposal_attestations (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    proposal_id TEXT NOT NULL CHECK (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0'),
    attestation_id TEXT NOT NULL UNIQUE,
    attestation_digest TEXT NOT NULL CHECK (length(attestation_digest) = 66 AND substr(attestation_digest,1,2) = '0x' AND substr(attestation_digest,3) NOT GLOB '*[^0-9a-f]*'),
    linked_at TEXT NOT NULL,
    PRIMARY KEY (deployment_id, proposal_id),
    FOREIGN KEY (deployment_id, proposal_id, attestation_digest) REFERENCES proposals(deployment_id, proposal_id, attestation_digest) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, attestation_id, attestation_digest) REFERENCES attestations(deployment_id, attestation_id, attestation_digest) ON DELETE RESTRICT
) STRICT;

CREATE TABLE blockchain_events (
    event_id INTEGER PRIMARY KEY,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    chain_id TEXT NOT NULL CHECK (length(chain_id) BETWEEN 1 AND 78 AND chain_id NOT GLOB '*[^0-9]*' AND (length(chain_id)=1 OR substr(chain_id,1,1)<>'0') AND (length(chain_id)<78 OR chain_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    contract_address TEXT NOT NULL CHECK (length(contract_address) = 42 AND substr(contract_address,1,2) = '0x' AND substr(contract_address,3) NOT GLOB '*[^0-9a-f]*'),
    block_number TEXT NOT NULL CHECK (length(block_number) BETWEEN 1 AND 78 AND block_number NOT GLOB '*[^0-9]*' AND (length(block_number)=1 OR substr(block_number,1,1)<>'0') AND (length(block_number)<78 OR block_number COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    block_hash TEXT NOT NULL CHECK (length(block_hash) = 66 AND substr(block_hash,1,2) = '0x' AND substr(block_hash,3) NOT GLOB '*[^0-9a-f]*'),
    transaction_hash TEXT NOT NULL CHECK (length(transaction_hash) = 66 AND substr(transaction_hash,1,2) = '0x' AND substr(transaction_hash,3) NOT GLOB '*[^0-9a-f]*'),
    transaction_index INTEGER NOT NULL CHECK (transaction_index >= 0),
    log_index INTEGER NOT NULL CHECK (log_index >= 0),
    event_name TEXT NOT NULL,
    event_payload TEXT NOT NULL CHECK (CASE WHEN event_payload IS NULL THEN 0 WHEN json_valid(event_payload) THEN json_type(event_payload) = 'object' ELSE 0 END),
    processed_at TEXT NOT NULL,
    UNIQUE (deployment_id, event_id),
    UNIQUE (deployment_id, contract_address, block_hash, log_index),
    FOREIGN KEY (deployment_id, chain_id) REFERENCES deployment_contexts(deployment_id, chain_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE event_checkpoints (
    deployment_id TEXT PRIMARY KEY NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    last_processed_block TEXT NOT NULL CHECK (length(last_processed_block) BETWEEN 1 AND 78 AND last_processed_block NOT GLOB '*[^0-9]*' AND (length(last_processed_block)=1 OR substr(last_processed_block,1,1)<>'0') AND (length(last_processed_block)<78 OR last_processed_block COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    last_processed_block_hash TEXT NOT NULL CHECK (length(last_processed_block_hash) = 66 AND substr(last_processed_block_hash,1,2) = '0x' AND substr(last_processed_block_hash,3) NOT GLOB '*[^0-9a-f]*'),
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE idempotency_requests (
    request_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    wallet_address TEXT NOT NULL CHECK (length(wallet_address) = 42 AND substr(wallet_address,1,2) = '0x' AND substr(wallet_address,3) NOT GLOB '*[^0-9a-f]*') REFERENCES organizations(wallet_address) ON DELETE RESTRICT,
    operation_scope TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    request_fingerprint TEXT NOT NULL CHECK (length(request_fingerprint) = 66 AND substr(request_fingerprint,1,2) = '0x' AND substr(request_fingerprint,3) NOT GLOB '*[^0-9a-f]*'),
    status TEXT NOT NULL CHECK (status IN ('IN_PROGRESS','COMPLETED','FAILED')),
    attempt_token TEXT NOT NULL,
    preparation_id TEXT UNIQUE,
    analysis_id TEXT UNIQUE,
    attestation_id TEXT UNIQUE,
    http_status INTEGER CHECK (http_status BETWEEN 100 AND 599),
    response_json TEXT CHECK (CASE WHEN response_json IS NULL THEN 1 WHEN json_valid(response_json) THEN json_type(response_json) = 'object' ELSE 0 END),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (deployment_id, wallet_address, operation_scope, idempotency_key),
    FOREIGN KEY (deployment_id, preparation_id) REFERENCES baseline_preparations(deployment_id, preparation_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, analysis_id, attestation_id) REFERENCES attestations(deployment_id, analysis_id, attestation_id) ON DELETE RESTRICT,
    CHECK ((status='COMPLETED' AND http_status IS NOT NULL AND http_status=201 AND response_json IS NOT NULL AND ((operation_scope='POST /api/v1/baselines/prepare' AND preparation_id IS NOT NULL AND analysis_id IS NULL AND attestation_id IS NULL) OR (operation_scope GLOB 'POST /api/v1/apis/*/analyses' AND preparation_id IS NULL AND analysis_id IS NOT NULL AND attestation_id IS NOT NULL))) OR (status IN ('IN_PROGRESS','FAILED') AND preparation_id IS NULL AND analysis_id IS NULL AND attestation_id IS NULL AND (status<>'IN_PROGRESS' OR (http_status IS NULL AND response_json IS NULL))))
) STRICT;

CREATE TABLE outbox_tasks (
    task_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    proposal_id TEXT CHECK (proposal_id IS NULL OR (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0')),
    source_event_id INTEGER NOT NULL CHECK (source_event_id >= 0),
    task_type TEXT NOT NULL CHECK (task_type IN ('PUBLISH_BASELINE','PUBLISH_PROPOSAL','OPENING_NOTIFICATION','REMINDER_NOTIFICATION','SYNC_FINALIZATION')),
    status TEXT NOT NULL CHECK (status IN ('PENDING','PROCESSING','RETRY_WAIT','COMPLETED','FAILED','CANCELLED')),
    scheduled_at_chain TEXT CHECK (scheduled_at_chain IS NULL OR (length(scheduled_at_chain) BETWEEN 1 AND 78 AND scheduled_at_chain NOT GLOB '*[^0-9]*' AND (length(scheduled_at_chain)=1 OR substr(scheduled_at_chain,1,1)<>'0') AND (length(scheduled_at_chain)<78 OR scheduled_at_chain COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935'))),
    attempt_count INTEGER NOT NULL CHECK (attempt_count >= 0) DEFAULT 0,
    next_attempt_at TEXT,
    last_error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (deployment_id, proposal_id, task_type),
    FOREIGN KEY (deployment_id, api_id) REFERENCES apis(deployment_id, api_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, proposal_id, api_id) REFERENCES proposals(deployment_id, proposal_id, api_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, source_event_id) REFERENCES blockchain_events(deployment_id, event_id) ON DELETE RESTRICT,
    CHECK ((task_type='PUBLISH_BASELINE' AND proposal_id IS NULL) OR (task_type<>'PUBLISH_BASELINE' AND proposal_id IS NOT NULL)),
    CHECK ((task_type='REMINDER_NOTIFICATION' AND scheduled_at_chain IS NOT NULL) OR (task_type<>'REMINDER_NOTIFICATION' AND scheduled_at_chain IS NULL)),
    CHECK (status<>'CANCELLED' OR task_type IN ('OPENING_NOTIFICATION','REMINDER_NOTIFICATION')),
    CHECK (status<>'RETRY_WAIT' OR next_attempt_at IS NOT NULL)
) STRICT;

CREATE TABLE git_publications (
    publication_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    version TEXT NOT NULL CHECK (length(version) BETWEEN 1 AND 78 AND version NOT GLOB '*[^0-9]*' AND (length(version)=1 OR substr(version,1,1)<>'0') AND (length(version)<78 OR version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND version<>'0'),
    openapi_hash TEXT NOT NULL CHECK (length(openapi_hash) = 66 AND substr(openapi_hash,1,2) = '0x' AND substr(openapi_hash,3) NOT GLOB '*[^0-9a-f]*'),
    proposal_id TEXT CHECK (proposal_id IS NULL OR (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0')),
    analysis_id TEXT,
    repository TEXT NOT NULL CHECK (length(trim(repository))>0),
    branch_name TEXT,
    base_commit_sha TEXT,
    commit_sha TEXT,
    merge_commit_sha TEXT,
    pull_request_number INTEGER CHECK (pull_request_number > 0),
    pull_request_url TEXT,
    status TEXT NOT NULL CHECK (status IN ('PENDING','BRANCH_CREATED','COMMITTED','PR_OPEN','MERGED','CLOSED','BASELINE_PUBLISHED','FAILED')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (deployment_id, proposal_id),
    UNIQUE (repository, pull_request_number),
    FOREIGN KEY (deployment_id, api_id) REFERENCES apis(deployment_id, api_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, proposal_id, api_id, version, openapi_hash) REFERENCES proposals(deployment_id, proposal_id, api_id, candidate_version, openapi_hash) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, analysis_id) REFERENCES analyses(deployment_id, analysis_id) ON DELETE RESTRICT,
    CHECK ((proposal_id IS NULL AND version='1' AND analysis_id IS NULL AND pull_request_number IS NULL AND merge_commit_sha IS NULL AND status IN ('PENDING','BASELINE_PUBLISHED','FAILED')) OR (proposal_id IS NOT NULL AND version<>'1' AND status<>'BASELINE_PUBLISHED')),
    CHECK ((pull_request_number IS NULL)=(pull_request_url IS NULL)),
    CHECK (status NOT IN ('BRANCH_CREATED','COMMITTED','PR_OPEN','MERGED','CLOSED') OR (branch_name IS NOT NULL AND base_commit_sha IS NOT NULL AND analysis_id IS NOT NULL)),
    CHECK (status NOT IN ('COMMITTED','PR_OPEN','MERGED','CLOSED','BASELINE_PUBLISHED') OR commit_sha IS NOT NULL),
    CHECK (status NOT IN ('PR_OPEN','MERGED','CLOSED') OR pull_request_number IS NOT NULL),
    CHECK (status<>'MERGED' OR merge_commit_sha IS NOT NULL)
) STRICT;

CREATE TABLE notifications (
    notification_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    proposal_id TEXT NOT NULL CHECK (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0'),
    consumer_address TEXT NOT NULL CHECK (length(consumer_address) = 42 AND substr(consumer_address,1,2) = '0x' AND substr(consumer_address,3) NOT GLOB '*[^0-9a-f]*'),
    recipient_email TEXT,
    notification_type TEXT NOT NULL CHECK (notification_type IN ('OPENING_NOTIFICATION','REMINDER_NOTIFICATION')),
    status TEXT NOT NULL CHECK (status IN ('PENDING','WAITING_CONTACT','WAITING_PUBLICATION','PROCESSING','RETRY_WAIT','SENT','FAILED','CANCELLED')),
    attempt_count INTEGER NOT NULL CHECK (attempt_count >= 0) DEFAULT 0,
    next_attempt_at TEXT,
    last_error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sent_at TEXT,
    UNIQUE (deployment_id, proposal_id, consumer_address, notification_type),
    FOREIGN KEY (deployment_id, proposal_id) REFERENCES proposals(deployment_id, proposal_id) ON DELETE RESTRICT,
    CHECK ((status='SENT' AND sent_at IS NOT NULL AND recipient_email IS NOT NULL) OR (status<>'SENT' AND sent_at IS NULL)),
    CHECK (status NOT IN ('PROCESSING','RETRY_WAIT','SENT') OR recipient_email IS NOT NULL),
    CHECK (status<>'RETRY_WAIT' OR next_attempt_at IS NOT NULL),
    CHECK (status NOT IN ('FAILED','CANCELLED') OR (last_error_code IS NOT NULL AND length(trim(last_error_code))>0)),
    CHECK (status<>'WAITING_PUBLICATION' OR notification_type='OPENING_NOTIFICATION')
) STRICT;

-- Un solo contesto non archiviato, anche quando sospeso.
CREATE UNIQUE INDEX ux_deployment_live ON deployment_contexts((1)) WHERE status <> 'ARCHIVED';
CREATE UNIQUE INDEX ux_contact_active ON organization_contacts(wallet_address) WHERE is_active=1;
CREATE UNIQUE INDEX ux_proposal_pending ON proposals(deployment_id, api_id) WHERE state='Pending';
CREATE INDEX ix_credentials_wallet ON api_credentials(wallet_address);
CREATE INDEX ix_contacts_wallet ON organization_contacts(wallet_address);
CREATE INDEX ix_preparations_api ON baseline_preparations(deployment_id, api_id, created_at, preparation_id);
CREATE INDEX ix_analyses_api ON analyses(deployment_id, api_id, created_at, analysis_id);
CREATE INDEX ix_analyses_baseline ON analyses(deployment_id, baseline_artifact_id);
CREATE INDEX ix_analyses_candidate ON analyses(deployment_id, candidate_artifact_id);
CREATE INDEX ix_analyses_report ON analyses(deployment_id, report_artifact_id);
CREATE INDEX ix_preparations_artifact ON baseline_preparations(deployment_id, baseline_artifact_id);
CREATE INDEX ix_apis_provider ON apis(deployment_id, provider_address, api_id);
CREATE INDEX ix_dependencies_consumer ON consumer_dependencies(deployment_id, consumer_address, api_id);
CREATE INDEX ix_proposals_api_order ON proposals(deployment_id, api_id, length(proposal_id) DESC, proposal_id COLLATE BINARY DESC);
CREATE INDEX ix_proposals_api_state ON proposals(deployment_id, api_id, state, length(proposal_id) DESC, proposal_id COLLATE BINARY DESC);
CREATE INDEX ix_releases_version ON authorized_releases(deployment_id, api_id, length(version) DESC, version COLLATE BINARY DESC);
CREATE INDEX ix_releases_proposal ON authorized_releases(deployment_id, proposal_id);
CREATE INDEX ix_objections_order ON objections(deployment_id, proposal_id, length(block_number), block_number COLLATE BINARY, transaction_index, log_index);
CREATE INDEX ix_events_order ON blockchain_events(deployment_id, length(block_number), block_number COLLATE BINARY, transaction_index, log_index);
CREATE INDEX ix_events_kind ON blockchain_events(deployment_id, event_name, length(block_number), block_number COLLATE BINARY, transaction_index, log_index);
CREATE INDEX ix_idempotency_recovery ON idempotency_requests(deployment_id, status, updated_at);
CREATE INDEX ix_outbox_due ON outbox_tasks(deployment_id, status, next_attempt_at, task_id);
CREATE INDEX ix_outbox_event ON outbox_tasks(deployment_id, source_event_id);
CREATE UNIQUE INDEX ux_outbox_baseline ON outbox_tasks(deployment_id, api_id, task_type) WHERE proposal_id IS NULL;
CREATE UNIQUE INDEX ux_git_baseline ON git_publications(deployment_id, api_id, version) WHERE proposal_id IS NULL;
CREATE INDEX ix_outbox_api ON outbox_tasks(deployment_id, api_id, task_type, status);
CREATE INDEX ix_git_api_version ON git_publications(deployment_id, api_id, length(version), version COLLATE BINARY);
CREATE INDEX ix_git_analysis ON git_publications(deployment_id, analysis_id);
CREATE INDEX ix_notifications_due ON notifications(deployment_id, status, next_attempt_at, notification_id);
CREATE INDEX ix_notifications_scope ON notifications(deployment_id, proposal_id, notification_type, status);
```

## 20. Catalogo delle chiavi e relazioni

| Tabella | PK | Vincoli di relazione principali |
|---|---|---|
| schema_migrations | version | Registro tecnico indipendente. |
| deployment_contexts | deployment_id | Un solo contesto non archiviato. |
| organizations | wallet_address | Identità amministrata off-chain. |
| api_credentials | credential_id | FK organizations; hash univoco, più chiavi per wallet. |
| organization_contacts | contact_id | FK organizations; al massimo un contatto attivo per wallet. |
| artifacts | artifact_id | FK deployment; UNIQUE ambiente/tipo/hash. |
| baseline_preparations | preparation_id | FK deployment, prepared_by verso organizations, FK artefatto nello stesso ambiente. Nessuna FK verso apis. |
| analyses | analysis_id | FK deployment e tre artefatti nello stesso ambiente; nessuna FK verso apis. |
| attestations | attestation_id | FK deployment/analysis; UNIQUE analysis_id, nonce e digest per ambiente. |
| apis | deployment_id, api_id | FK deployment, UNIQUE ambiente/provider/slug. |
| consumer_dependencies | deployment_id, api_id, consumer_address | FK API. Nessuna FK verso organizations. |
| proposals | deployment_id, proposal_id | FK API; digest univoco per ambiente, una Pending per API. |
| authorized_releases | deployment_id, api_id, version | FK API; FK composta opzionale verso proposta con API/versione/hash coerenti. |
| objections | deployment_id, proposal_id, consumer_address | FK proposta; una opposizione per Consumer. |
| proposal_attestations | deployment_id, proposal_id | FK proposta/digest e attestazione/digest; UNIQUE attestation_id. |
| blockchain_events | event_id | FK deployment/chain ID; UNIQUE ambiente/emittente/block hash/log index. |
| event_checkpoints | deployment_id | FK deployment; al massimo un checkpoint. |
| idempotency_requests | request_id | FK deployment, wallet, preparazione o coppia analisi/attestazione nello stesso contesto; scope univoco. |
| outbox_tasks | task_id | FK API, evento e proposta opzionale nello stesso ambiente; UNIQUE ambiente/proposta/tipo e indice parziale bootstrap. |
| git_publications | publication_id | FK API e proposta/API/versione/hash, analisi opzionale; unicità per proposta e bootstrap; numero PR per repository. |
| notifications | notification_id | FK proposta; UNIQUE ambiente/proposta/Consumer/tipo; nessuna FK obbligatoria verso contatti. |

## 21. Esito delle verifiche documentali

Il DDL precedente alla revisione D-105 è stato eseguito mediante Python `sqlite3`, con database temporaneo file-backed, SQLite 3.46.1, foreign key abilitate, WAL e synchronous FULL. I controlli isolati comprendono creazione delle 21 tabelle, vincoli di unicità, riferimenti cross-deployment, valori `uint256`, cardinalità 1:1, associazione per digest, proposte senza attestazione locale, coerenza dei riferimenti release, idempotenza, deduplicazione delle attività, rollback e controlli d'integrità. I dati dei test sono fixture sintetiche: non rappresentano firme EIP-712 valide o transazioni reali.

**Verifica storica D-77–D-91 — SQLite 3.46.1: 31 controlli superati**
- Secondo contesto non archiviato: OK
- Più credenziali attive per indirizzo: OK
- Digest credenziale duplicato: OK
- Secondo contatto attivo: OK
- Artefatto duplicato nello stesso ambiente: OK
- Analisi prima della proiezione API: OK
- FK artefatto in altro ambiente: OK
- uint256 oltre massimo: OK
- uint256 con zero iniziale: OK
- uint256 massimo conservato esattamente: OK
- Cardinalità 1:1 analisi-attestazione: OK
- Nonce duplicato: OK
- Digest duplicato: OK
- Seconda Pending sulla stessa API: OK
- Conteggio opposizioni oltre snapshot: OK
- Correlazione con digest errato: OK
- Proposta ammessa senza attestazione locale: OK
- Riferimento release discordante: OK
- Chiave idempotente duplicata nello scope: OK
- Completamento con attestazione di altra analisi: OK
- Completamento coerente analisi-attestazione: OK
- Completamento senza risultati: OK
- Rollback atomico evento, task e checkpoint: OK
- Log duplicato: OK
- Outbox duplicato: OK
- Notifica duplicata per Consumer: OK
- Cancellazione artefatto referenziato: OK
- Ordinamento numerico senza cast: OK
- 21 tabelle create: OK
- foreign_key_check vuoto: OK
- integrity_check ok: OK

**Verifica consolidata D-105 — SQLite 3.46.1: 34 controlli superati.** DDL completo eseguito nuovamente su database temporaneo file-backed, WAL e foreign key abilitate. Controlli mirati: bootstrap senza proposalId e unicità, tipi task/soglia chain, FK ambiente/API, pubblicazioni e hash, stati SMTP, due notifiche distinte, rollback task, numero tabelle e integrità. Fixture sintetiche. Non sono stati rieseguiti integralmente i 31 controlli storici.

Non sono stati eseguiti test FastAPI, Hardhat, EIP-712, notifiche reali, prove concorrenti di più processi o benchmark end-to-end. Il diagramma ER è fornito come sorgente PlantUML, non renderizzato in questa sessione. Le proprietà che richiedono l'implementazione dei Repository e dei servizi non sono dimostrate dai test SQL. Il DDL è da installare e verificare nella futura implementazione, non è stato applicato al database di progetto.

## 22. Limiti, assunzioni e decisioni rinviate

SQLite è appropriato al prototipo con un backend modulare e una sola istanza logica del Listener; il writer serializzato e il costo degli indici possono limitare il throughput. Filesystem e database non hanno atomicità distribuita. Le API Key dipendono dal provisioning, l'audit dalla disponibilità degli archivi e dei dati blockchain; l'indice può essere arretrato. I vincoli di deduplicazione non rendono atomiche le operazioni con sistemi esterni. Un reset indistinguibile dai riferimenti osservati richiede comunque una procedura amministrativa esplicita. Il modello non introduce un secondo meccanismo decisionale o revoche di release.

Il rilascio e il rollback sono definiti in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md); nessun dato di routing o stato runtime deve essere replicato in SQLite.

| Documento/fase | Decisioni ancora aperte |
|---|---|
| Implementazione | Migration runner, Repository, configurazione dei volumi e dei processi, procedura atomica dei file, verifica compatibilità SQLite nei container, test di concorrenza, integrità, interoperabilità, recupero e benchmark. |

Le precisazioni fisiche aggiunte nel DDL (FK composte per contesto e digest, indici parziali, sentinelle, controllo dei range, token di tentativo e riferimenti atomici) completano le decisioni approvate senza cambiare il protocollo Solidity o REST. Restano da verificare durante la revisione del team. Gli allineamenti ai documenti precedenti sono raccolti in un registro di lavoro separato; PROGRESS.md va aggiornato soltanto dopo approvazione della specifica e delle correzioni.
