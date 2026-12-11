# Interfacce REST del backend di ContractChain

## 1. Obiettivo e perimetro

Il backend FastAPI espone le operazioni off-chain necessarie al frontend React/TypeScript: preparazione della baseline, analisi di compatibilità, produzione e recupero delle attestazioni, consultazione degli artefatti, dello storico di governance e delle attività di pubblicazione e notifica. Le operazioni che modificano lo stato dei due smart contract restano transazioni firmate dai wallet delle organizzazioni.

La specifica formalizza D-62–D-76 ed è subordinata alle regole già definite in [API Identity](API_IDENTITY.md), [Canonicalization](CANONICALIZATION.md), [Compatibility Checker](COMPATIBILITY_CHECKER.md), [Governance Rules](GOVERNANCE_RULES.md), [Attestation](ATTESTATION.md) e [Smart Contract Interfaces](SMART_CONTRACT_INTERFACES.md). I requisiti verificabili rimangono quelli di [REQUIREMENTS.md](../REQUIREMENTS.md). Le interfacce qui descritte sono contratti progettuali, non endpoint già implementati o verificati.

## 2. Decisioni implementative

| Decisione | Regola |
|---|---|
| D-62 – REST API Responsibilities | REST per elaborazione e consultazione off-chain; wallet per scritture on-chain. |
| D-63 – API Versioning & Conventions | Prefisso `/api/v1`, JSON camelCase, interi blockchain esatti, multipart per i file, paginazione offset/limit. |
| D-64 – Authentication & Authorization | API Key amministrata dal consorzio e associata a un indirizzo Ethereum; verifica dei privilegi on-chain. Nessuna sessione, SIWE o JWT. |
| D-65 – Baseline Preparation | Preparazione off-chain riservata all'amministratore, successiva registrazione della v1 tramite wallet. |
| D-66 – Candidate Upload & Analysis | Il Provider dichiara la versione candidata; il backend la valida rispetto alla baseline corrente ed esegue analisi e notarizzazione sincrone. |
| D-67 – Attestation Delivery | Consegna del payload EIP-712, dominio e firma dopo persistenza riuscita; letture senza nuova emissione. |
| D-68 – Proposal Synchronization | Correlazione mediante attestationDigest ed eventi, senza conferma obbligatoria del frontend. |
| D-69 – Artifact Retrieval | Accesso autorizzato agli artefatti, verifica SHA-256 e restituzione dei byte canonici originali. |
| D-70 – Governance Query API | Letture autorevoli on-chain e indice SQLite per elenchi e storico, con indicazione della sincronizzazione. |
| D-71 – Notification & Git Status | Consultazione separata dello stato delle attività esterne, senza effetti sulla governance. |
| D-72 – Request & Response Models | Schemi Pydantic tipizzati, indipendenti dalla persistenza; tipi riutilizzabili. |
| D-73 – Error Handling | Errori JSON uniformi e codici HTTP coerenti; BREAKING e UNKNOWN conclusivi non sono errori REST. |
| D-74 – Idempotency & Concurrency | Idempotency-Key per le creazioni; concorrenza off-chain distinta dall'ammissione atomica on-chain. |
| D-75 – API Security & Input Limits | Limiti configurabili, protezione delle credenziali, validazione rigorosa e accessi controllati. |
| D-76 – API Documentation & Testing | OpenAPI generata da FastAPI, test pytest e benchmark secondo i requisiti approvati. |

## 3. D-62 – REST API Responsibilities

| Operazione | Backend REST | Wallet / smart contract |
|---|---|---|
| Preparare la specifica iniziale | Valida, canonicalizza, conserva e restituisce hash e identità | `registerBaseline(provider, apiName, baselineHash)` |
| Analizzare la candidata | Valida, confronta, conserva e notarizza | — |
| Presentare una proposta | Fornisce attestazione e firma notarile | `createProposal(attestation, signature)` |
| Gestire dipendenze | Consultazione | `registerConsumer`, `removeConsumer` |
| Opporsi | Consultazione dei diritti e del report | `submitObjection(proposalId)` |
| Finalizzare | Consultazione di stato e deadline | `finalizeProposal(proposalId)` |
| Gestire politica e chiavi notarili | Consultazione | Funzioni amministrative di D-56 e D-57 |
| Verificare autorizzazione al rilascio | Consultazione informativa | Il Deployment Gate interroga direttamente `isReleaseAuthorized(apiId, version, runtimeHash)` in sola lettura |

Il backend non offre endpoint per inviare transazioni per conto delle organizzazioni, né custodisce le loro chiavi private Ethereum. Il Notary Engine firma soltanto le attestazioni tecniche previste da D-36–D-45; il suo ruolo non autorizza la firma di transazioni applicative. Gli endpoint non costituiscono un proxy di scrittura blockchain. Il Listener e il Notification Worker di D-60 operano indipendentemente dal ciclo richiesta/risposta REST.

```mermaid
flowchart TD
    F[Frontend React / TypeScript] -->|HTTPS in produzione; HTTP locale| R[REST API FastAPI]
    F -->|Wallet: transazioni firmate| G[APIGovernance e ConsumerDependencyRegistry]
    R --> A[Application Layer]
    A --> C[Contract Manager / Compatibility Checker]
    A --> N[Notary Engine: firma EIP-712]
    A --> S[(SQLite e filesystem)]
    A -->|Letture via Blockchain Adapter| G
    G -->|Log acquisiti via RPC| L[Event Listener interno]
    L --> S
    S --> W[Notification Worker interno]
    W --> X[Consortium Git & Notifier]
```

Il diagramma rappresenta responsabilità logiche interne, non nuovi servizi da distribuire.

## 4. D-63 – API Versioning & Conventions

Tutte le interfacce applicative utilizzano `/api/v1`. Le risorse hanno nomi al plurale, salvo operazioni specifiche come `/baselines/prepare` e `/auth/me`. La versione REST non coincide con la versione OpenAPI, la versione dell'API governata, la policyVersion, la reportVersion o la versione del dominio EIP-712.

| Aspetto | Convenzione |
|---|---|
| Trasporto ordinario | `application/json`, UTF-8 |
| File in ingresso | `multipart/form-data`, un solo campo `file` |
| Campi REST | camelCase; attributi Python snake_case mediante alias Pydantic |
| `bytes32` | `0x` seguito da 64 cifre esadecimali minuscole |
| Indirizzo Ethereum | `0x` e 40 cifre esadecimali, validato e normalizzato per il confronto sui 20 byte; output minuscolo |
| `uint256` blockchain | Stringa decimale canonica, senza segno o zeri iniziali salvo `"0"` |
| Identificatori off-chain | UUID testuali (preparationId, analysisId, attestationId) |
| Timestamp blockchain | Secondi Unix come stringhe decimali nelle rappresentazioni REST tipizzate |
| Timestamp applicativi | ISO 8601 UTC, ad esempio `2026-12-09T12:00:00Z` |
| Conteggi applicativi e paginazione | Interi JSON non negativi; offset da 0, limit positivo |
| Risorsa creata | HTTP 201; Location quando esiste un getter per la risorsa |
| Lettura riuscita | HTTP 200 |

Le convenzioni si applicano agli envelope e ai modelli REST, mentre gli artefatti conservano il formato canonico definito nelle rispettive specifiche. D-20 prevede identity, baseline, candidate, analysis, summary e changes, con versioni della baseline e della candidata rappresentate mediante stringhe decimali canoniche compatibili con uint256, analogamente a policyVersion. I contatori delle classificazioni tecniche rimangono interi JSON non negativi. Il report conservato deve essere restituito senza riserializzazione o conversione dei suoi campi. Il client non deve ricostruire l'hash a partire da una rappresentazione che possa aver alterato la precisione dei valori numerici. Le versioni necessarie per costruire transazioni sono convertite in bigint nel frontend.

## 5. D-64 – Authentication & Authorization

### 5.1 API Key e identità Ethereum

Il consorzio effettua un provisioning amministrativo delle credenziali e associa ciascuna API Key a un indirizzo Ethereum. L'indirizzo rimane l'identità operativa dell'organizzazione secondo D-01: la credenziale REST è un mezzo aggiuntivo di autenticazione off-chain, non un nuovo identificatore on-chain.

Generare credenziali casuali ad alta entropia con `secrets` (almeno 32 byte casuali, codificabili in formato URL-safe). Consegnarle al titolare tramite un canale amministrativo separato. Conservare solo SHA-256 del valore della credenziale e i metadati associati; non conservarla o registrarla in chiaro lato server. SHA-256 è adatto a questo caso di segreti casuali ad alta entropia, non è una proposta di password hashing. La credenziale è revocabile tramite procedura amministrativa locale; non sono previsti endpoint pubblici di registrazione, generazione o revoca delle chiavi REST.

```http
Authorization: Bearer <api_key>
```

Per ogni richiesta protetta il backend verifica la credenziale, recupera l'indirizzo associato e verifica che la credenziale sia attiva. Non accetta come identità del richiedente un indirizzo fornito nel body o in un header arbitrario. La validità non dipende da un TTL di sessione: la chiave è utilizzabile fino a revoca. Lo schema fisico delle credenziali è definito in D-81 di [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) tramite `organizations` e `api_credentials`. Più credenziali possono essere attive per lo stesso indirizzo Ethereum; ciascuna è revocabile separatamente e il relativo hash è univoco. I contatti del Notifier sono separati dalle credenziali e prevedono al massimo una email operativa per organizzazione. Il provisioning e la revoca non richiedono transazioni blockchain.

Il frontend acquisisce la chiave dall'operatore, la mantiene in memoria e chiama `GET /auth/me`. Non inserirla nel bundle Vite, in variabili frontend pubbliche, in localStorage, nei parametri URL o nei log. La rimozione dalla memoria realizza il logout locale; non equivale alla revoca della credenziale. Prima delle azioni associate all'identità REST il frontend verifica la coincidenza del wallet con l'indirizzo restituito da `/auth/me` e disabilita le azioni in caso di disallineamento. È un controllo di coerenza UX, non una prova crittografica per il backend.

### 5.2 Autorizzazione per risorsa

Verificare il privilegio amministrativo mediante `hasRole(DEFAULT_ADMIN_ROLE, address)` sul contratto pertinente; per la preparazione e per l'accesso amministrativo ai dati di governance usare APIGovernance. Non assumere che un account amministrativo su un contratto disponga automaticamente del ruolo sull'altro. Il Provider è il proprietario restituito da APIGovernance, il Consumer corrente è quello registrato nel Registry, il Consumer storico è l'indirizzo incluso nello snapshot della proposta. Non assegnare un ruolo Provider/Consumer globale a una credenziale.

| Risorsa o azione | Administrator Governance | Provider proprietario | Consumer corrente | Consumer nello snapshot storico ma non più iscritto | Altro account autenticato |
|---|---|---|---|---|---|
| Preparazione baseline | Sì | No, salvo sia anche amministratore | No | No | No |
| Nuova analisi / notarizzazione | Solo se proprietario | Sì | No | No | No |
| Dati API, baseline, release approvate, dipendenze correnti e storico API | Sì | Sì | Sì | No come diritto generale | No |
| Analisi e attestazioni per ID, incluse non ammesse | Sì | Sì, per la propria API | No | No | No |
| Proposta ammessa, report, candidata, snapshot, opposizioni, pubblicazione | Sì | Sì | Sì, per l'API consumata | Sì, soltanto per la proposta del proprio snapshot | No |
| Stato notifiche | Sì | Sì | Solo proprio stato se destinatario | Solo proprio stato per la proposta pertinente | No |
| Identità REST, politica globale e configurazione notarile pubblica | Sì | Sì | Sì | Sì | Sì |

I diritti si sommano se un indirizzo ricopre più ruoli compatibili. Il diritto storico riguarda una specifica proposta e non estende l'accesso alle analisi non ammesse, alle altre proposte o alle release dell'API. Nel catalogo attuale il Consumer storico accede direttamente mediante proposalId già noto (ad esempio da una notifica o dal proprio storico): non è prevista una ricerca globale REST di tutte le proposte dei propri snapshot. Il Consumer corrente può consultare lo storico dell'API consumata, ma ciò non gli attribuisce diritto di opposizione sulle proposte in cui non è eleggibile. I dati dei contatti, le credenziali e i messaggi diagnostici interni non sono esposti nelle risposte.

Gli elenchi sono filtrati prima della paginazione e del calcolo del totale. Per le autorizzazioni che dipendono da uno stato corrente, usare le letture on-chain e non un'associazione locale obsoleta. Se non è possibile verificare un diritto necessario, negare la consegna (503 per indisponibilità della fonte autorevole). La blockchain mantiene letture pubbliche a chi ha accesso alla rete; il controllo REST protegge gli artefatti e le rappresentazioni del backend, non rende privati i dati on-chain o i documenti pubblicati su GitHub. I permessi del repository condiviso devono essere coerenti con il perimetro del consorzio.

`finalizeProposal` resta permissionless a livello Solidity anche per account privi di API Key o di accesso agli artefatti: il controllo REST non modifica questa proprietà.

### 5.3 Endpoint di autenticazione

| Metodo | Path relativo a `/api/v1` | Risposta |
|---|---|---|
| GET | `/auth/me` | 200 `IdentityResponse`; 401 se credenziale mancante, invalida o revocata |

```json
{
  "walletAddress": "0x1111111111111111111111111111111111111111",
  "isGovernanceAdmin": false,
  "isRegistryAdmin": false
}
```

I flag sono informazioni correnti, ricavate dai ruoli dei due contratti; non costituiscono autorizzazioni permanenti. L'esempio non identifica un account realmente configurato. Non sono previsti `/auth/challenge`, `/auth/verify` o `/auth/logout`.

## 6. D-65 – Baseline Preparation

`POST /api/v1/baselines/prepare` è riservato al Consortium Administrator autenticato per APIGovernance.

| Campo multipart | Tipo | Obbligatorio |
|---|---|---|
| provider | EthereumAddress non nullo | Sì |
| apiName | ApiName | Sì |
| file | UploadFile OpenAPI JSON/YAML | Sì |

Richiedere Idempotency-Key secondo D-74. Verificare binding operativo, ruolo amministrativo, Provider e slug; calcolare apiId con keccak256(abi.encode(provider, apiName)), coerente con computeApiId. Calcolare il fingerprint della richiesta e consultare il registro di idempotenza secondo D-89. Se esiste un risultato COMPLETED con la stessa chiave e lo stesso fingerprint, restituire il risultato originario dopo la verifica delle autorizzazioni correnti, anche se la baseline è stata nel frattempo registrata on-chain. Soltanto per una nuova operazione o un retry autorizzato di un tentativo fallito verificare che l'API non esista già. Validare il documento secondo D-07–D-13, canonicalizzarlo, calcolare SHA-256 e conservare immutabilmente i byte canonici e i metadati della preparazione. Nessuna proposta ordinaria o attestazione EIP-712 per il bootstrap.

Risposta HTTP 201 `BaselinePreparationResponse` (esempio schematico: `H` e `A` nelle descrizioni successive indicano hash completi, non valori utilizzabili):

```json
{
  "preparationId": "550e8400-e29b-41d4-a716-446655440000",
  "apiId": "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "provider": "0x1111111111111111111111111111111111111111",
  "apiName": "orders-api",
  "baselineVersion": "1",
  "baselineHash": "0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
}
```

Gli hash ripetuti sono segnaposto sintatticamente validi, non digest calcolati. Non esiste un getter separato della preparazione: il recupero della risposta avviene mediante replay idempotente della richiesta originale. Non restituire Location verso un endpoint inesistente.

Il frontend amministrativo presenta i dati ricevuti al wallet per chiamare `registerBaseline(provider, apiName, baselineHash)`. Solo il successo della transazione crea la v1 e la sua autorizzazione. Il Listener acquisisce `ApiRegistered` e `ReleaseAuthorized` e associa l'artefatto mediante ambiente, apiId, versione 1 e hash. Una preparazione non seguita da transazione non compare tra le API registrate. In caso di registrazione concorrente il contratto respinge il secondo bootstrap. Non sostituire un artefatto preparato con un file diverso avente lo stesso nome.

## 7. D-66 – Candidate Upload & Analysis

`POST /api/v1/apis/{apiId}/analyses` crea una nuova analisi completa e la relativa attestazione; è riservato al Provider proprietario dell'API. Richiede `Idempotency-Key` e un body multipart con i seguenti campi.

| Parametro | Posizione | Tipo | Origine |
|---|---|---|---|
| apiId | Path | Bytes32Hex | Provider, identifica una API registrata |
| candidateVersion | Form | Uint256String positivo | Provider, dichiarazione della versione candidata |
| file | Form | UploadFile | Provider, specifica OpenAPI candidata |

Il Provider dichiara esplicitamente la propria versione. Il backend non assegna né corregge automaticamente il numero. Verifica che `candidateVersion == latestApprovedVersion + 1` secondo D-03. Una versione sintatticamente valida ma non coerente con la baseline corrente produce HTTP 409 `INVALID_CANDIDATE_VERSION`. Un valore malformato o fuori dal range ammesso produce 422. Se la baseline è v3, la sola candidata ammissibile è v4; dopo il rigetto della v4 è ancora possibile proporre v4 con una nuova analisi e attestazione.

La stringa `info.version` del documento può seguire un diverso schema software, ad esempio `"2.1.0"`, mentre candidateVersion è `"4"`. Non imporre uguaglianza, non sovrascrivere il documento e non interpretare `info.version` come versione di governance. Il campo `openapi` indica la versione dello standard (3.1.x).

Il client non sceglie baselineVersion, baselineHash, strategyId, policyVersion, hasBreaking, nonce, scadenza, dominio o firmatario. Eventuali campi estranei al contratto della richiesta sono rifiutati.

### 7.1 Workflow sincrono

1. Autenticare la credenziale, identificare il Provider, verificare proprietà dell'API e acquisire l'operazione idempotente.
2. Leggere API, baseline e politica autorizzata in modo coerente (riferimento allo stesso stato blockchain per i dati dell'analisi). Validare la versione candidata dichiarata. Per una nuova operazione verificare preliminarmente lo slot Pending: se occupato, rifiutare con 409 `PENDING_PROPOSAL_EXISTS`. Il controllo non è una prenotazione on-chain e non impedisce analisi concorrenti iniziate quando lo slot è libero.
3. Recuperare la baseline per versione e hash, verificare i byte conservati, validare e canonicalizzare la candidata secondo D-07–D-13 e calcolare gli hash SHA-256.
4. Selezionare l'implementazione Python per l'esatta coppia (strategyId, policyVersion). Nessun fallback in caso di coppia sconosciuta. Iniettare la strategia nel Compatibility Checker indipendente dalla blockchain.
5. Eseguire il confronto. Costruire il report conclusivo deterministico secondo D-20 e conservarne i byte canonici. Calcolare reportHash su questi byte.
6. Verificare l'allineamento della chiave notarile, utilizzare il dominio autorizzato e il tempo blockchain, costruire nonce, expiresAt e payload EIP-712 secondo D-36–D-43, senza modificare la versione dichiarata e validata. Persistenza di artefatti, report, analisi, attestazione e risultato idempotente prima della consegna.
7. Restituire HTTP 201 con `AnalysisResponse` (§8). Nessuna transazione di proposta viene inviata dal backend.

L'analisi è sincrona dal punto di vista HTTP: non sono previsti job di Compatibility Checking o endpoint di polling per la loro esecuzione. Il codice CPU-bound e le integrazioni sincrone non devono bloccare l'event loop; usare modalità di esecuzione FastAPI coerenti con un thread pool e concorrenza controllata. Non mantenere transazioni SQLite aperte durante RPC o il confronto. Se baseline o politica cambiano durante il workflow, non mescolare dati di contesti differenti. Se il cambiamento viene rilevato prima della consegna, interrompere con conflitto e richiedere una nuova analisi; in ogni caso l'ammissione definitiva controlla nuovamente tutti i dati e può rifiutare un'attestazione diventata obsoleta nel frattempo.

BREAKING, UNKNOWN e NON_BREAKING soggette a Strict sono esiti conclusivi attestabili con hasBreaking=true. Un errore tecnico interrompe il flusso senza consegnare un'attestazione utilizzabile. Un hash del file identico a quello della baseline non comporta automaticamente un divieto di analisi: non si introducono restrizioni sulle ripetizioni dell'hash oltre alle regole già approvate.

## 8. D-67 – Attestation Delivery

`AnalysisResponse` è restituita dalla creazione e da `GET /analyses/{analysisId}`. Contiene identificativi off-chain, metadati dell'analisi e attestazione conservata. `GET /attestations/{attestationId}` restituisce il sottoinsieme `AttestationResponse`: analysisId, attestationId, attestation, domain, signature, attestationDigest, notarySigner. Non rigenera la firma.

```json
{
  "analysisId": "550e8400-e29b-41d4-a716-446655440000",
  "attestationId": "71d0d733-5689-4c75-a60d-a4ca11dbbf75",
  "analysis": {
    "strategy": "BackwardCompatibilityStrategy",
    "policyVersion": "1",
    "status": "REQUIRES_REVIEW",
    "hasBreaking": true
  },
  "summary": {
    "totalChanges": 3,
    "breakingChanges": 1,
    "nonBreakingChanges": 2,
    "unknownChanges": 0
  },
  "attestation": {
    "apiId": "0x...",
    "provider": "0x...",
    "baselineVersion": "1",
    "baselineHash": "0x...",
    "candidateVersion": "2",
    "openApiHash": "0x...",
    "reportHash": "0x...",
    "hasBreaking": true,
    "strategyId": "0x...",
    "policyVersion": "1",
    "nonce": "0x...",
    "expiresAt": "1800003600"
  },
  "domain": {
    "name": "ContractChain",
    "version": "1",
    "chainId": "31337",
    "verifyingContract": "0x..."
  },
  "signature": "0x...",
  "attestationDigest": "0x...",
  "notarySigner": "0x..."
}
```

Esempio illustrativo: i valori `0x...` sono abbreviati deliberatamente e non superano la validazione reale; timestamp, firme e digest non sono un Golden Test Vector. L'envelope contiene esattamente i dodici campi firmati nel membro attestation. Nessun identificativo off-chain o metadato aggiunto modifica D-36. Il dominio è quello EIP-712 originario; tutti i valori ridondanti nell'envelope derivano dallo stesso risultato e sono coerenti con il report e la firma.

Restituire `Location: /api/v1/analyses/{analysisId}` al successo della creazione. Il frontend converte i valori uint256 in bigint e invoca `createProposal(attestation, signature)` mediante il wallet. Il recupero storico di un'attestazione è consentito anche quando non è più ammissibile; non dichiararne l'attuale validità sulla base del solo successo della GET. Una nuova emissione dopo scadenza, rotazione, cambio di politica o rigetto richiede il workflow D-66 con nuova Idempotency-Key, nuovo nonce e controllo della versione dichiarata. Non esiste un endpoint di firma arbitraria o di rinnovo della sola scadenza.

D-85 di [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) stabilisce la relazione 1:1 fra analisi REST completata e attestazione. Il commit di analisi, attestazione e risultato idempotente è congiunto; un replay non genera nuove firme. Una nuova emissione intenzionale richiede una nuova analisi e una nuova Idempotency-Key, anche se il report canonico coincide con quello già conservato.

## 9. D-68 – Proposal Synchronization

| Identificatore | Origine | Significato |
|---|---|---|
| preparationId | Backend | Preparazione della baseline, prima del bootstrap |
| analysisId | Backend | Esecuzione di un'analisi conclusiva |
| attestationId | Backend | Record immutabile di emissione |
| nonce | Notary Engine | Identificatore crittografico monouso |
| attestationDigest | EIP-712 | Digest di dominio e messaggio firmato |
| proposalId | APIGovernance | Tentativo ammesso, uint256 progressivo |

Non usare il solo reportHash per correlare un tentativo: emissioni differenti possono avere report identici. Non assegnare proposalId prima della transazione. Il frontend legge l'ID da `ProposalCreated` nel receipt riuscito del contratto configurato; il risultato di una simulazione non è una prenotazione.

Il Listener, elaborando `ProposalCreated`, interroga `getProposal(proposalId)` per acquisire i dati immutabili di ammissione, incluso attestationDigest e firmatario. Correla l'attestazione conservata nell'ambiente pertinente verificando digest, API, Provider, versioni, hash, politica, flag e firmatario. L'associazione è univoca per proposta e idempotente. Il valore di stato corrente eventualmente letto non è lo stato storico al momento di ProposalCreated: l'indice ricostruisce le transizioni tramite l'ordine degli eventi di D-59/D-60.

Se il record off-chain non è presente, registrare comunque la proposta on-chain nell'indice, con correlazione mancante o non risolta. Non inventare report o attestazioni, non annullare la proposta e non inviare notifiche prive di riferimenti verificati. La riconciliazione potrà essere ripresa quando gli artefatti diventano disponibili. Un'incoerenza di digest o dati non deve essere trattata come associazione valida; conservare l'anomalia e applicare D-60 per gli errori effettivi di elaborazione.

D-87 di [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) definisce l'associazione opzionale `proposal_attestations`, univoca per proposta e attestazione e vincolata allo stesso ambiente e digest. L'indice può conservare la proposta senza associazione; il codice diagnostico di correlazione è distinto dallo stato on-chain.

```mermaid
sequenceDiagram
    participant P as Provider / frontend
    participant B as Backend REST
    participant G as APIGovernance
    participant L as Event Listener
    participant S as SQLite
    P->>B: POST /apis/{apiId}/analyses (versione, file)
    B->>G: lettura baseline, politica, chiave
    B->>S: conserva analisi e attestazione
    B-->>P: 201 payload, dominio, firma
    P->>G: createProposal(attestation, signature) via wallet
    G-->>P: receipt con ProposalCreated
    L->>G: recupero log e getProposal(id)
    L->>S: associa per digest, aggiorna indice e checkpoint
```

Il backend non richiede un endpoint di conferma della proposta dal Provider. Le proiezioni SQLite sono eventualmente consistenti: una transazione riuscita può essere visibile on-chain prima del relativo aggiornamento locale. Una lettura puntuale deve distinguere proposta inesistente da dati off-chain non ancora sincronizzati.

## 10. D-69 – Artifact Retrieval

| Endpoint GET | Risorsa e fonte del riferimento | Autorizzazione |
|---|---|---|
| `/apis/{apiId}/baseline` | Byte canonici della baseline da `getBaseline` | Accesso API |
| `/apis/{apiId}/versions/{version}/specification` | Specifica di release da `getAuthorizedRelease` | Accesso API |
| `/analyses/{analysisId}/report` | Report identificato dal record dell'analisi | Provider proprietario / amministratore |
| `/analyses/{analysisId}/candidate` | Candidata identificata dal record dell'analisi | Provider proprietario / amministratore |
| `/proposals/{proposalId}/report` | Report corrispondente a reportHash della proposta | Accesso proposta |
| `/proposals/{proposalId}/specification` | Candidata corrispondente a openApiHash della proposta | Accesso proposta |

Gli endpoint `/analyses/{analysisId}` e `/attestations/{attestationId}` restituiscono invece modelli di metadati (§8). Per le risorse degli artefatti restituire HTTP 200 con body `application/json` costituito direttamente dai byte canonici conservati, senza envelope JSON, pretty-printing, conversione di versione, aggiunta di campi o nuova serializzazione. Le specifiche YAML vengono conservate e recuperate nella rappresentazione JSON canonica prevista da D-09. Esporre l'hash verificato nell'header `X-Artifact-SHA256` (formato Bytes32Hex) e usare un Content-Disposition sicuro se si offre il download. I nomi di file non costituiscono chiavi di lookup né percorsi richiesti dal client.

Il backend determina l'hash atteso dalla fonte indicata, verifica SHA-256 sui byte effettivi e consegna gli stessi byte verificati. Per il report applicare SHA-256 direttamente ai byte originariamente conservati; non rieseguire il Checker. Un'entità non esistente (o una release mai autorizzata) genera 404; se l'entità esiste ma i suoi artefatti non sono disponibili, distinguere 503 `ARTIFACT_UNAVAILABLE` da 500 `ARTIFACT_INTEGRITY_ERROR` in caso di digest discordante. Non restituire contenuti non verificati. Non pubblicare la directory degli artefatti come cartella statica.

La specifica candidata di una proposta rigettata è recuperabile per proposalId, senza trasformarla in release autorizzata. Se la stessa versione è stata riproposta, ciascun tentativo rimane distinguibile. L'audit può confrontare i byte restituiti con gli hash firmati e on-chain; la verifica non garantisce la disponibilità degli archivi.

## 11. D-70 – Governance Query API

Gli endpoint di consultazione forniscono al frontend le informazioni necessarie per costruire dashboard e viste di dettaglio. Le query puntuali che rappresentano lo stato corrente leggono direttamente i contratti. Gli elenchi e lo storico usano le proiezioni SQLite costruite dal Listener D-60.

| Endpoint GET | Risposta | Fonte |
|---|---|---|
| `/apis` | PaginatedResponse<ApiResponse> | Indice delle API registrate, filtrato con autorizzazioni correnti |
| `/apis/{apiId}` | ApiResponse | APIGovernance, `getApi` |
| `/apis/{apiId}/consumers` | PaginatedResponse<ConsumerResponse> | Registry, `getConsumers` |
| `/apis/{apiId}/proposals` | PaginatedResponse<ProposalResponse> | Indice storico, stato riferito al checkpoint |
| `/apis/{apiId}/releases` | PaginatedResponse<ReleaseResponse> | Indice delle autorizzazioni da ReleaseAuthorized |
| `/proposals/{proposalId}` | ProposalResponse | APIGovernance, `getProposal` |
| `/proposals/{proposalId}/consumers` | PaginatedResponse<ConsumerResponse> | APIGovernance, `getProposalConsumers` |
| `/proposals/{proposalId}/objections` | PaginatedResponse<ObjectionResponse> | Log ObjectionSubmitted e indice SQLite |
| `/governance/policy` | CompatibilityPolicyResponse | APIGovernance, `getCompatibilityPolicy` |
| `/governance/notaries` | NotaryConfigurationResponse | APIGovernance, `activeNotary`, `getStandbyNotaries` |

Il Registry restituisce un insieme senza ordinamento stabile. Prima di paginare i Consumer correnti o lo snapshot, ordinare gli indirizzi in modo deterministico. Per lo storico delle proposte ordinare per proposalId decrescente; per le release per version decrescente; per le opposizioni per posizione di emissione del log crescente. Ordinare gli elenchi delle API per apiId. Queste convenzioni riguardano le viste REST, non alterano l'ordine degli insiemi on-chain. I confronti degli identificatori numerici devono essere numerici e non lessicografici.

L'API non è considerata registrata sulla base della sola preparazione off-chain. L'eventuale indice delle release contiene la versione 1 e le release approvate, mai una candidata Pending o Rejected come nuova autorizzazione. Una proposta storicamente Rejected rimane tale anche se la stessa versione e lo stesso hash vengono approvati in un tentativo successivo.

Ogni elemento dello storico delle opposizioni restituisce il conteggio risultante dall'evento `ObjectionSubmitted` corrispondente. Il valore è recuperato dal registro persistente degli eventi e non rappresenta necessariamente il conteggio corrente della proposta.

### 11.1 Paginazione e sincronizzazione

Le query di elenco accettano `offset` (default 0, non negativo) e `limit` (default 20, intervallo 1–100). Il totale conta esclusivamente gli elementi autorizzati prima della paginazione. Un offset oltre l'ultimo elemento restituisce un array vuoto. Per liste provenienti dal Registry o dallo snapshot il backend può paginare in memoria gli array restituiti dai getter; non introdurre nuovi getter Solidity. Il limite HTTP non elimina il costo RPC dell'enumerazione completa (D-61).

Esempio di elenco derivato dall'indice:

```json
{
  "items": [],
  "pagination": {
    "offset": 0,
    "limit": 20,
    "total": 0
  },
  "sync": {
    "lastProcessedBlock": "150",
    "latestObservedBlock": "152",
    "synchronized": false
  }
}
```

Il checkpoint e le righe dell'indice usate per una risposta devono essere letti da una vista SQLite coerente. `synchronized=true` indica che il checkpoint verificato coincide con l'altezza osservata per la risposta; non garantisce assenza di nuovi blocchi successivi. Se il Listener non ha ancora un checkpoint, `lastProcessedBlock` è null; se la testa non è osservabile, `latestObservedBlock` è null e `synchronized` è false. In caso di ambiente incoerente o sospeso secondo D-60, non presentare le proiezioni come valide: HTTP 503 `BLOCKCHAIN_CONTEXT_UNAVAILABLE`. In ogni caso una verifica di autorizzazione corrente non disponibile impedisce la restituzione dei dati riservati.

Per le letture puntuali on-chain e le liste derivate direttamente da un getter, `sync` è assente: non si tratta di proiezioni del Listener. Le informazioni dello stesso modello devono essere ottenute in maniera coerente; per le letture multiple utilizzare lo stesso riferimento di blocco quando necessario. Il frontend non deve interpretare una vista di storico arretrata come prova che la proposta non esista o non sia stata finalizzata. Può usare il receipt e una GET puntuale dopo una transazione riuscita. Paginazione offset/limit non garantisce una fotografia immutabile attraverso richieste HTTP successive durante gli aggiornamenti dell'indice; l'utente può aggiornare la vista.

Non introdurre cache locali come fonte di autorizzazione, di politica o di chiave notarile corrente. Il Deployment Gate continua a leggere `isReleaseAuthorized` direttamente dalla blockchain. Le autorizzazioni applicative REST della sezione 5 non cambiano la visibilità o l'access control Solidity.

Il workflow di deployment è definito in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md). L'Embedded Gate non richiede API Key, endpoint REST o consultazione di proiezioni SQLite. Il Provider gestisce Blue-Green Deployment e Nginx direttamente nella propria infrastruttura; non sono previsti endpoint ContractChain per avviare container, modificare il routing o richiedere rollback.

## 12. D-71 – Notification & Git Status

La pubblicazione delle specifiche nel repository Git condiviso e la creazione delle Pull Request, il recupero dei contatti e l'invio SMTP sono operazioni off-chain asincrone. Il contratto REST ne espone la consultazione senza accoppiarle alla transazione di governance.

| Endpoint GET | Risposta | Autorizzazione |
|---|---|---|
| `/proposals/{proposalId}/publication` | PublicationResponse | Accesso proposta |
| `/proposals/{proposalId}/notifications` | NotificationStatusResponse | Accesso proposta, visibilità filtrata secondo D-64 |

Per `GET /apis` il campo `pendingProposalId` è derivato dalla proiezione locale delle proposte Pending, coerentemente con il checkpoint restituito. Per `GET /apis/{apiId}` il medesimo campo proviene direttamente da `getApi(apiId)` on-chain.

Esempi di risposte HTTP 200:

```json
{
  "proposalId": "12",
  "status": "PUBLISHED",
  "commitSha": "abc123...",
  "pullRequestUrl": "https://github.com/example/specifications/pull/12"
}
```

```json
{
  "proposalId": "12",
  "scope": "ALL",
  "status": "TRACKED",
  "total": 8,
  "sent": 5,
  "pending": 1,
  "failed": 1,
  "cancelled": 1,
  "byType": {
    "opening": {"total": 5, "sent": 3, "pending": 0, "failed": 1, "cancelled": 1},
    "reminder": {"total": 3, "sent": 2, "pending": 1, "failed": 0, "cancelled": 0}
  }
}
```

I riferimenti Git sono illustrativi. `PublicationResponse.status` è una vista sintetica: UNAVAILABLE per record assente, PENDING per PENDING/BRANCH_CREATED/COMMITTED, PUBLISHED per PR_OPEN/MERGED/CLOSED, FAILED per FAILED. I riferimenti commitSha e pullRequestUrl sono null finché non verificati; PUBLISHED non significa Approved. BASELINE_PUBLISHED riguarda il bootstrap senza proposalId e non compare in questo endpoint.

`NotificationStatusResponse.scope` vale ALL per Provider proprietario e Administrator, SELF per Consumer autorizzato. `status` distingue UNAVAILABLE (dati locali non ancora acquisiti), NOT_APPLICABLE (nessuna finestra o nessun destinatario nello scope), TRACKED (attività tracciate, anche se le righe non sono ancora materializzate). I contatori total, sent, pending, failed, cancelled sono tutti null per UNAVAILABLE, tutti zero per NOT_APPLICABLE, e contano esclusivamente le righe materializzate visibili nello scope per TRACKED. `byType.opening` e `byType.reminder` riportano gli stessi cinque contatori separatamente. Per ogni gruppo e per l'aggregato total = sent + pending + failed + cancelled; l'aggregato è la somma dei due tipi. Non sono conteggi di destinatari unici o di email garantite.

Mapping: PENDING, WAITING_CONTACT, WAITING_PUBLICATION e PROCESSING confluiscono in pending; RETRY_WAIT e FAILED in failed (ultimo esito fallito anche se ritentabile); SENT in sent; CANCELLED in cancelled. SENT significa accettazione SMTP registrata, non prova di consegna o lettura. FAILED include gli esiti SMTP incerti per i quali non è previsto un reinvio automatico. I contatori non espongono recapiti. Si applicano D-100–D-105 di [GIT_NOTIFIER.md](GIT_NOTIFIER.md).

Una proposta può essere Pending o terminale indipendentemente dallo stato Git/SMTP. Non trasformare un errore di pubblicazione in un rigetto. Il Worker usa lo snapshot, verifica stato e tempo blockchain e pianifica un reminder (30 secondi prima della deadline nel demo, 30 minuti nello scenario operativo) soltanto per i Consumer che non hanno ancora presentato opposizione. Non esiste voto favorevole esplicito. Non contare gli avvisi programmati ma non ancora materializzati, né creare nuove notifiche obsolete dopo la deadline. Fast-Track non produce ObjectionWindowOpened e non genera avvisi. SMTP è best effort; la perdita occasionale è accettabile e il reminder è indipendente dalla prima notifica.

Le strutture persistenti `outbox_tasks`, `git_publications` e `notifications` sono definite in D-90, consolidata da D-105, di [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md). La pubblicazione dopo l'ammissione, il merge/close secondo esito on-chain, gli stati persistenti, il mapping REST, la pianificazione dei reminder, la riconciliazione Git e il retry sono definiti in [GIT_NOTIFIER.md](GIT_NOTIFIER.md). Le viste REST non introducono stati di governance o endpoint di retry manuale.

## 13. D-72 – Request & Response Models

Gli schemi pubblici Pydantic validano i dati di ingresso e definiscono le rappresentazioni di uscita. Separare i modelli REST dai modelli applicativi e dai record di persistenza. Le risorse che restituiscono byte canonici costituiscono l'eccezione alla normale serializzazione delle risposte: il body non passa attraverso un'ulteriore serializzazione Pydantic.

### 13.1 Tipi condivisi

| Tipo | Rappresentazione REST e vincoli |
|---|---|
| EthereumAddress | Stringa `0x` + 40 cifre hex; confronto sui byte, output minuscolo. Per identità operative non nulle rifiutare address(0); dove il getter usa zero come sentinella rappresentarlo esplicitamente come null secondo il modello. |
| Bytes32Hex | Stringa `0x` + 64 cifre hex minuscole; validazione della lunghezza e del contenuto senza perdita degli zeri iniziali. |
| SignatureHex | Stringa `0x` + 130 cifre hex, firma ECDSA r/s/v di 65 byte. |
| Uint256String | Stringa conforme a `^(0|[1-9][0-9]*)$`, valore 0–2²⁵⁶−1. Validare il range prima della conversione ABI. |
| PositiveUint256String | Uint256String maggiore di zero, per versioni e ID di proposta esistenti. |
| ApiName | Slug ASCII canonico, 1–64 caratteri e regex D-48. |
| AnalysisId, AttestationId, PreparationId | UUID testuali, distinti semanticamente. |
| ProposalState | Enum JSON: `Pending`, `Approved`, `Rejected`. Mappatura esplicita dell'enum Solidity, mai inferire esistenza dal valore zero. |
| AnalysisStatus | `COMPATIBLE`, `REQUIRES_REVIEW`, secondo D-20/D-21. |
| UtcDateTime | Timestamp applicativo ISO 8601 UTC. |
| ArtifactBytes | Byte UTF-8 canonici JSON, hash verificato, nessuna nuova serializzazione. |

Per i campi JSON applicativi usare validazione rigorosa (ad esempio booleani reali, non stringhe convertite implicitamente). I campi form sono testuali per natura: candidateVersion viene validata con le regole del tipo numerico testuale. Non usare un enum chiuso per gli identificatori di strategia: nuove strategie devono poter essere aggiunte senza cambiare la REST API (NFR-04). La mappatura di `strategy` al relativo strategyId è responsabilità del livello applicativo.

### 13.2 Modelli di richiesta

| Modello | Campi obbligatori | Uso |
|---|---|---|
| BaselinePreparationRequest | provider: EthereumAddress non nullo; apiName: ApiName; file: UploadFile | Multipart baseline prepare |
| CandidateAnalysisRequest | apiId: Bytes32Hex (path); candidateVersion: PositiveUint256String (form); file: UploadFile | Multipart analisi |
| PaginationQuery | offset: int >= 0 (default 0); limit: int 1–100 (default 20) | Query string dei soli endpoint di elenco |
| IdempotencyKey | UUID testuale in header Idempotency-Key | POST di preparazione e analisi |

I parametri path proposalId e version hanno tipo PositiveUint256String; analysisId e attestationId hanno i rispettivi tipi UUID. Non esiste un campo body per l'identità autenticata. Il body multipart contiene solo i campi dichiarati, con una sola occorrenza per campo.

### 13.3 Modelli di risposta

Nella seguente specifica `?` indica un campo nullable (presente con valore null salvo omissioni espressamente previste), `[]` una lista, U256 un Uint256String e B32 un Bytes32Hex. I tipi elencati si riferiscono alla rappresentazione REST, non al layout fisico SQLite. Tutti i campi non nullable elencati sono obbligatori nella relativa risposta.

| Modello | Campi |
|---|---|
| IdentityResponse | walletAddress: EthereumAddress; isGovernanceAdmin: bool; isRegistryAdmin: bool |
| BaselinePreparationResponse | preparationId: UUID; apiId: B32; provider: EthereumAddress; apiName: ApiName; baselineVersion: U256 ("1"); baselineHash: B32 |
| AnalysisMetadata | strategy: string; policyVersion: U256; status: AnalysisStatus; hasBreaking: bool |
| CompatibilitySummary | totalChanges, breakingChanges, nonBreakingChanges, unknownChanges: interi non negativi |
| AttestationPayload | I 12 campi D-36 descritti nella tabella successiva |
| Eip712Domain | name: string (ContractChain); version: string ("1"); chainId: U256; verifyingContract: EthereumAddress |
| AttestationResponse | analysisId: UUID; attestationId: UUID; attestation: AttestationPayload; domain: Eip712Domain; signature: SignatureHex; attestationDigest: B32; notarySigner: EthereumAddress |
| AnalysisResponse | Tutti i campi di AttestationResponse, più analysis: AnalysisMetadata e summary: CompatibilitySummary |
| ApiResponse | apiId: B32; provider: EthereumAddress; apiName: ApiName; latestApprovedVersion: U256; latestApprovedHash: B32; pendingProposalId: U256 ("0" se assente) |
| ProposalResponse | Campi della tabella seguente, dati di ammissione e stato della proposta |
| ConsumerResponse | consumer: EthereumAddress |
| ObjectionResponse | proposalId: U256; consumer: EthereumAddress; objectionCount: U256 (conteggio risultante nell'evento); blockNumber: U256; transactionHash: B32; logIndex: U256 |
| ReleaseResponse | apiId: B32; version: U256; openApiHash: B32 |
| CompatibilityPolicyResponse | strategyId: B32; policyVersion: U256 |
| NotaryConfigurationResponse | activeNotary: EthereumAddress?; standbyNotaries: EthereumAddress[] |
| PublicationResponse | proposalId: U256; status: PublicationStatus (§12); commitSha: string?; pullRequestUrl: string? |
| NotificationCounts | total, sent, pending, failed, cancelled: int? non negativi; semantica dei null/zeri secondo §12 |
| NotificationStatusResponse | proposalId: U256; scope: ALL/SELF; status: NotificationTrackingStatus (§12); tutti i campi di NotificationCounts; byType: oggetto con opening: NotificationCounts e reminder: NotificationCounts |
| PaginationMetadata | offset: int; limit: int; total: int |
| SyncMetadata | lastProcessedBlock: U256?; latestObservedBlock: U256?; synchronized: bool |
| PaginatedResponse<T> | items: T[]; pagination: PaginationMetadata; sync: SyncMetadata, presente solo per le proiezioni SQLite |
| ErrorResponse | error: ErrorDetail (§14) |

`activeNotary=null` indica la revoca senza sostituta; gli indirizzi Standby sono restituiti ordinati per indirizzo. Il nome leggibile di una strategia, se necessario nella UI, si ricava dalla mappatura autorizzata disponibile, non da una conversione arbitraria dell'hash. `CompatibilitySummary.totalChanges` è la somma delle tre classificazioni tecniche e non il numero di cambiamenti che richiedono revisione. `hasBreaking` è derivato dalla politica e può essere true anche se breakingChanges è zero. I modelli non includono credenziali di accesso, chiavi private, percorsi filesystem o dettagli SMTP riservati.

**AttestationPayload (ordine e tipi logici D-36).**

| Campo | Tipo REST | Tipo EIP-712 / Solidity |
|---|---|---|
| apiId | Bytes32Hex | bytes32 |
| provider | EthereumAddress | address |
| baselineVersion | PositiveUint256String | uint256 |
| baselineHash | Bytes32Hex | bytes32 |
| candidateVersion | PositiveUint256String | uint256 |
| openApiHash | Bytes32Hex | bytes32 |
| reportHash | Bytes32Hex | bytes32 |
| hasBreaking | bool | bool |
| strategyId | Bytes32Hex | bytes32 |
| policyVersion | PositiveUint256String | uint256 |
| nonce | Bytes32Hex | bytes32 |
| expiresAt | Uint256String | uint256 |

Il modello ha esattamente dodici campi. L'ordine della serializzazione JSON non sostituisce l'ordine tipizzato EIP-712. Domain e signature sono esterni. Prima dell'encoding ABI/EIP-712 usare interi esatti e i valori binari dei digest.

**ProposalResponse.** Il getter Solidity contiene `exists`, che il backend verifica prima di costruire la risposta. Non restituire un modello di proposta inesistente riempito di zeri.

| Campi | Tipo REST |
|---|---|
| proposalId | PositiveUint256String |
| apiId | Bytes32Hex |
| provider | EthereumAddress |
| baselineVersion, candidateVersion | PositiveUint256String |
| baselineHash, openApiHash, reportHash | Bytes32Hex |
| hasBreaking | bool |
| strategyId | Bytes32Hex |
| policyVersion | PositiveUint256String |
| attestationDigest | Bytes32Hex |
| notarySigner | EthereumAddress |
| state | ProposalState |
| createdAt, deadline, finalizedAt | Uint256String, secondi Unix |
| eligibleConsumerCount, objectionThreshold, objectionCount | Uint256String |

I valori zero per deadline, finalizedAt e conteggi conservano la semantica D-49: il Fast-Track ha deadline zero, finalizedAt uguale a createdAt e nessuno snapshot; una Pending non finalizzata ha finalizedAt zero. Una Pending oltre deadline rimane Pending finché non avviene una finalizzazione. Non introdurre lo stato Expired. Una proposta approvata con zero Consumer tramite Objection Window resta distinguibile dal Fast-Track tramite flag e deadline.

### 13.4 Organizzazione prevista del backend

```text
backend/app/
├── api/
│   ├── dependencies.py           # autenticazione e dipendenze condivise
│   └── v1/
│       ├── router.py
│       └── endpoints/
│           ├── auth.py
│           ├── baselines.py
│           ├── apis.py
│           ├── analyses.py
│           ├── attestations.py
│           ├── proposals.py
│           └── governance.py
├── schemas/
│   ├── common.py
│   ├── auth.py
│   ├── api.py
│   ├── analysis.py
│   ├── compatibility.py
│   ├── attestation.py
│   ├── proposal.py
│   ├── notification.py
│   └── errors.py
├── services/                     # servizi già previsti
└── infrastructure/               # persistenza e adapter già previsti
```

L'organizzazione è indicativa e non introduce file implementati. Gli endpoint coordinano validazione e servizi applicativi tramite dipendenze; il Checker resta indipendente da FastAPI, SQLite e blockchain. Gli schemi del Compatibility Report e la sua canonicalizzazione rimangono quelli di D-20/D-12, non vengono sostituiti dai modelli di risposta della REST API.

## 14. D-73 – Error Handling

### 14.1 Formato uniforme

```json
{
  "error": {
    "code": "INVALID_CANDIDATE_VERSION",
    "message": "La versione candidata non è coerente con la baseline corrente.",
    "details": {
      "latestApprovedVersion": "3",
      "expectedCandidateVersion": "4",
      "providedCandidateVersion": "5"
    },
    "requestId": "req-83ac"
  }
}
```

`ErrorDetail` contiene code: string, message: string, details: object o null, requestId: string. Il campo details è un oggetto strutturato, non alternativamente array o stringa. Per errori di validazione usare, ad esempio, `details.violations: [{"location":"/paths/orders","reason":"Definizione non valida"}]`. Non includere l'input completo, segreti o stack trace. Il client interpreta code, non message. Usare exception handler FastAPI per uniformare anche gli errori di validazione delle richieste; restituire `WWW-Authenticate: Bearer` in caso di 401 e `Retry-After` quando applicabile a 429/503. requestId permette correlazione con log privi di segreti.

| HTTP | Codice applicativo | Condizione |
|---:|---|---|
| 400 | INVALID_REQUEST | Richiesta o multipart malformato |
| 401 | AUTHENTICATION_REQUIRED | API Key assente, invalida o revocata |
| 403 | INSUFFICIENT_PERMISSIONS | Identità autenticata priva del diritto necessario |
| 404 | API_NOT_FOUND | API inesistente |
| 404 | PROPOSAL_NOT_FOUND | Proposta inesistente secondo APIGovernance |
| 404 | RELEASE_NOT_FOUND | Nessuna release approvata per API e versione |
| 404 | ANALYSIS_NOT_FOUND / ATTESTATION_NOT_FOUND | Record off-chain inesistente o inaccessibile al richiedente |
| 409 | API_ALREADY_REGISTERED | Bootstrap già effettuato |
| 409 | INVALID_CANDIDATE_VERSION | Versione valida sintatticamente, ma non pari a baseline+1 |
| 409 | BASELINE_CHANGED / POLICY_CHANGED | Contesto diventato obsoleto durante la preparazione dell'analisi |
| 409 | PENDING_PROPOSAL_EXISTS | Slot Pending già occupato al controllo preliminare di una nuova analisi |
| 409 | IDEMPOTENCY_KEY_REUSED | Stessa chiave con contenuto differente |
| 409 | REQUEST_IN_PROGRESS | Operazione con la stessa chiave in elaborazione |
| 413 | FILE_TOO_LARGE | Superamento del limite di byte |
| 415 | UNSUPPORTED_MEDIA_TYPE | Formato o Content-Type non supportato |
| 422 | VALIDATION_ERROR | Campi assenti, non validi, duplicati o fuori range, header Idempotency-Key invalido/mancante |
| 422 | INVALID_OPENAPI_DOCUMENT | Parsing o validazione OpenAPI falliti |
| 422 | UNSUPPORTED_OPENAPI_PROFILE | Documento fuori dal profilo ammesso di D-07–D-11 |
| 429 | RATE_LIMIT_EXCEEDED | Limite configurato di frequenza raggiunto |
| 500 | INTERNAL_ERROR | Errore applicativo, Checker o firma inatteso |
| 500 | PERSISTENCE_ERROR | Persistenza fallita senza risultato utilizzabile |
| 500 | ARTIFACT_INTEGRITY_ERROR | Digest dei byte conservati discordante |
| 503 | BLOCKCHAIN_UNAVAILABLE | Lettura RPC necessaria fallita |
| 503 | BLOCKCHAIN_CONTEXT_UNAVAILABLE | Binding, rete o ambiente di deployment non verificabili/coerenti |
| 503 | NOTARY_UNAVAILABLE | Attiva assente, chiave locale disallineata o tempo di firma non verificabile |
| 503 | UNSUPPORTED_ACTIVE_POLICY | Coppia corrente strategia/versione non supportata |
| 503 | ARTIFACT_UNAVAILABLE | Entità presente, artefatto o correlazione necessaria non disponibile |

I codici descrivono la superficie REST, non sostituiscono il catalogo dei Custom Errors Solidity. Per l'ammissione, il frontend decodifica il revert attraverso l'ABI di D-59; non lo rappresenta come risposta del backend a una transazione che il backend non ha eseguito. Non convertire un errore RPC in un semplice 404 o 403; se non è possibile verificare un diritto necessario, non consegnare dati. Per le risorse off-chain identificate da UUID (analisi, attestazioni e relativi artefatti), restituire lo stesso 404 generico in caso di assenza o inaccessibilità, senza esporre metadati. Per le risorse on-chain esistenti, i cui identificatori sono consultabili sulla rete, restituire 403 se manca il diritto applicativo. Un errore di verifica RPC rimane 503. Verificare questa distinzione nei test.

### 14.2 Successo tecnico e esito di governance

| Risultato dell'analisi | HTTP | Attestazione |
|---|---:|---|
| COMPATIBLE | 201 | hasBreaking=false |
| REQUIRES_REVIEW per BREAKING | 201 | hasBreaking=true |
| REQUIRES_REVIEW per UNKNOWN conclusiva | 201 | hasBreaking=true |
| REQUIRES_REVIEW per politica Strict | 201 | hasBreaking=true |
| Documento invalido o fuori profilo | 422 | Nessuna |
| Errore tecnico o confronto incompleto | 500 | Nessuna utilizzabile |
| Politica, chiave o rete indisponibile | 503 | Nessuna utilizzabile |

Un risultato conclusivo non equivale a una proposta ammessa. Anche una risposta 201 con hasBreaking=false non autorizza il rilascio senza una transazione di successo. Il report non contiene l'esito futuro della governance.

## 15. D-74 – Idempotency & Concurrency

Le due operazioni di creazione richiedono un header `Idempotency-Key` contenente un UUID generato dal frontend una volta per intenzione di richiesta. Il frontend riusa la stessa chiave per retry di trasporto della stessa operazione; genera una nuova chiave per una nuova analisi intenzionale o una nuova emissione dopo una scadenza, un cambio di contesto o un rigetto.

```http
Idempotency-Key: 550e8400-e29b-41d4-a716-446655440000
```

L'ambito logico della chiave comprende ambiente di deployment, indirizzo Ethereum autenticato, metodo e operazione REST (incluso apiId del path, dove presente). Non usare la chiave API in chiaro come identificatore persistito. Calcolare un fingerprint deterministico della richiesta validata, includendo i campi applicativi (provider e apiName per il bootstrap, apiId e candidateVersion per l'analisi) e SHA-256 dei byte originali del file ricevuto. Escludere boundary multipart, ordine dei campi, nome locale del file e altri elementi non semantici del trasporto. Il fingerprint di richiesta non sostituisce il digest canonico dell'artefatto. Due file formattati diversamente ma semanticamente equivalenti possono quindi avere lo stesso hash canonico e fingerprint di richiesta differenti.

| Caso | Comportamento |
|---|---|
| Chiave nuova | Riserva atomica ed esecuzione dell'operazione |
| Stessa chiave, stesso fingerprint, successo già persistito | Restituzione del risultato originale, stessi ID, nonce, dominio, firma e status HTTP 201 |
| Stessa chiave, stesso fingerprint, richiesta in corso | 409 REQUEST_IN_PROGRESS; il client può ritentare la stessa richiesta |
| Stessa chiave, fingerprint diverso | 409 IDEMPOTENCY_KEY_REUSED |
| Chiave diversa, stessa candidata e versione | Nuova analisi legittima, subordinata alle regole correnti |
| Operazione precedente fallita senza risultato utilizzabile | Retry della stessa richiesta possibile solo dopo risoluzione del tentativo fallito, mantenendo lo stesso fingerprint |

Verificare sempre autenticazione e diritto corrente di accesso prima di restituire un risultato idempotente. Il replay di un risultato già completato non riesegue l'analisi né applica di nuovo al risultato storico la validazione della versione rispetto alla baseline attuale: restituisce l'emissione originaria, che può non essere più ammissibile. Il client deve interpretarla come tale e richiedere esplicitamente una nuova analisi se necessario. Non aggiornare automaticamente nonce, scadenza o politica.

Usare un vincolo univoco persistente per la riserva e transazioni brevi per impedire che due richieste concorrenti possano entrambe completare la stessa operazione logica. Registrare il successo idempotente e i riferimenti all'analisi/attestazione nella stessa transazione SQLite che rende il risultato disponibile. I byte canonici devono essere conservati prima del commit che pubblica i riferimenti; il filesystem non partecipa alla transazione SQLite. Eventuali file orfani dopo un errore non costituiscono risultati validi. L'implementazione deve gestire la ripresa controllata delle riserve rimaste in corso dopo un arresto, senza rendere disponibile due volte un risultato e senza consentire a un'esecuzione precedente ancora attiva di completare un tentativo già recuperato. D-89 di [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) definisce `idempotency_requests`, gli stati IN_PROGRESS, COMPLETED e FAILED, il vincolo di unicità per ambiente/wallet/operazione/chiave, il token di tentativo e il completamento condizionale nella stessa transazione del risultato. Il recupero dei tentativi interrotti è controllato; i risultati completati rimangono immutabili e non sono eliminati automaticamente durante la vita del contesto dimostrativo. L'implementazione e i test di concorrenza restano da realizzare. Non promettere Exactly-Once Execution dell'analisi in presenza di crash: l'invariante è l'unicità del risultato reso disponibile per operazione idempotente.

### 15.1 Concorrenza tra analisi e proposte

Due richieste con chiavi differenti possono analizzare candidate per la stessa API rispetto alla medesima baseline, ottenendo attestazioni distinte. L'analisi non riserva lo slot Pending. Se una proposta entra Pending, nessuna seconda ammissione per la stessa API riesce fino alla finalizzazione; se viene approvata, le attestazioni costruite sulla baseline precedente diventano obsolete. Un rigetto conserva la versione corrente, ma il nuovo tentativo segue il workflow autorizzato con un'emissione distinta. È il contratto a decidere atomicamente l'ammissione; un precheck REST non offre garanzia di successo della successiva transazione. API differenti non condividono uno slot Pending.

| Meccanismo | Scopo |
|---|---|
| Idempotency-Key | Deduplicazione delle intenzioni di richiesta REST |
| nonce EIP-712 | Consumo monouso dell'attestazione all'ammissione |
| pendingProposalId | Al massimo una Pending per API |
| proposalId | Identità univoca di un tentativo ammesso |
| attestationDigest | Correlazione verificabile tra emissione e proposta |

L'idempotenza delle richieste REST è separata dall'idempotenza del Listener e delle attività di notifica di D-60. Non riutilizzare indiscriminatamente la stessa chiave logica tra i tre meccanismi.

## 16. D-75 – API Security & Input Limits

| Configurazione iniziale | Valore |
|---|---|
| Dimensione massima di ogni file OpenAPI | 5 MiB (5 × 1024 × 1024 byte), configurabile |
| Numero file per richiesta | 1 |
| Formati ammessi | OpenAPI 3.1.x in JSON (.json) o YAML (.yaml/.yml), UTF-8, secondo D-07–D-11 |
| Paginazione default / massimo | 20 / 100 |
| API Key | Segreto casuale revocabile, nessuna sessione o challenge |
| TTL attestazione | 3600 s, configurazione D-41 già approvata, non TTL di autenticazione |
| Rate limiting | Configurabile per operazioni sensibili; soglie da determinare con i test |

Le 50 operazioni OpenAPI e le 5 richieste concorrenti di NFR-06 definiscono il perimetro del benchmark, non un tetto arbitrario agli input o un limite di concorrenza già approvato. Le soglie di questa sezione sono configurazioni iniziali del prototipo, non nuovi requisiti quantitativi.

Controllare la dimensione effettivamente ricevuta durante la lettura del file, senza fidarsi del solo Content-Length o dell'estensione. Applicare limiti anche al parsing multipart e ai campi non file; il limite del body deve tenere conto dell'overhead multipart. Non fidarsi del filename come percorso filesystem. Non interpretare contenuti come codice eseguibile; usare il parser sicuro, rifiutare duplicate keys, tipi non rappresentabili, riferimenti esterni e costrutti vietati dal profilo approvato. Rilevare cicli ed evitare espansioni YAML incontrollate o esaurimento di risorse. Se l'analisi non può concludersi per limiti tecnici, non produrre una attestazione con UNKNOWN a titolo di fallback.

Applicare rate limiting alle analisi e ai tentativi con credenziali invalide (anche prima che sia nota l'identità), controllare la concorrenza delle operazioni pesanti, configurare timeout delle integrazioni, limitare le origini CORS al frontend previsto e consentire soltanto gli header necessari, inclusi Authorization e Idempotency-Key. Esporre X-Artifact-SHA256 per i client autorizzati. Per risposte riservate usare Cache-Control: no-store; evitare la conservazione persistente delle API Key nel browser. Configurazioni, header, log e messaggi di errore non devono contenere API Key, chiavi private Ethereum, token GitHub o credenziali SMTP. La documentazione interattiva non deve incorporare credenziali di esempio utilizzabili.

Il prototipo può operare su HTTP locale con accesso limitato alla macchina/ambiente di test. Non esporre tale configurazione su una rete non fidata; una futura installazione operativa richiede HTTPS, gestione sicura del provisioning e della revoca, protezione del repository e del nodo RPC. La chiave REST è una credenziale bearer: chi la possiede può esercitare le autorizzazioni REST associate fino a revoca. Non consente di firmare transazioni con il wallet dell'organizzazione, ma la sua compromissione può consentire accesso indebito agli artefatti e richieste di analisi. Il consorzio resta fidato per l'associazione credenziale–indirizzo. Queste limitazioni devono essere esplicite nel modello di fiducia.

## 17. Catalogo complessivo delle REST API

Tutte le 23 operazioni applicative richiedono la credenziale REST. I path sono relativi a `/api/v1`. Le sigle A = amministratore APIGovernance, P = Provider proprietario, API = accesso API secondo D-64, PROP = accesso proposta secondo D-64, AUTH = qualsiasi identità autenticata. Gli errori comuni di autenticazione, autorizzazione, validazione, contesto e indisponibilità si applicano secondo §14; i codici di risorsa mancanti e i conflitti sono determinati dalla semantica descritta nelle decisioni precedenti.

| # | Metodo | Path | Accesso | Successo / modello |
|---:|---|---|---|---|
| 1 | GET | `/auth/me` | AUTH | 200 IdentityResponse |
| 2 | POST | `/baselines/prepare` | A | 201 BaselinePreparationResponse |
| 3 | GET | `/apis` | AUTH, risultati filtrati API | 200 PaginatedResponse<ApiResponse> |
| 4 | GET | `/apis/{apiId}` | API | 200 ApiResponse |
| 5 | GET | `/apis/{apiId}/baseline` | API | 200 ArtifactBytes |
| 6 | GET | `/apis/{apiId}/consumers` | API | 200 PaginatedResponse<ConsumerResponse> |
| 7 | GET | `/apis/{apiId}/proposals` | API | 200 PaginatedResponse<ProposalResponse> |
| 8 | GET | `/apis/{apiId}/releases` | API | 200 PaginatedResponse<ReleaseResponse> |
| 9 | GET | `/apis/{apiId}/versions/{version}/specification` | API | 200 ArtifactBytes |
| 10 | POST | `/apis/{apiId}/analyses` | P | 201 AnalysisResponse |
| 11 | GET | `/analyses/{analysisId}` | P / A | 200 AnalysisResponse |
| 12 | GET | `/analyses/{analysisId}/report` | P / A | 200 ArtifactBytes |
| 13 | GET | `/analyses/{analysisId}/candidate` | P / A | 200 ArtifactBytes |
| 14 | GET | `/attestations/{attestationId}` | P / A | 200 AttestationResponse |
| 15 | GET | `/proposals/{proposalId}` | PROP | 200 ProposalResponse |
| 16 | GET | `/proposals/{proposalId}/consumers` | PROP | 200 PaginatedResponse<ConsumerResponse> |
| 17 | GET | `/proposals/{proposalId}/objections` | PROP | 200 PaginatedResponse<ObjectionResponse> |
| 18 | GET | `/proposals/{proposalId}/report` | PROP | 200 ArtifactBytes |
| 19 | GET | `/proposals/{proposalId}/specification` | PROP | 200 ArtifactBytes |
| 20 | GET | `/proposals/{proposalId}/publication` | PROP | 200 PublicationResponse |
| 21 | GET | `/proposals/{proposalId}/notifications` | PROP, visibilità per ruolo | 200 NotificationStatusResponse |
| 22 | GET | `/governance/policy` | AUTH | 200 CompatibilityPolicyResponse |
| 23 | GET | `/governance/notaries` | AUTH | 200 NotaryConfigurationResponse |

Per i due POST sono obbligatori Idempotency-Key e i rispettivi campi multipart. Le sole GET di elenco accettano offset/limit. Le GET non firmano attestazioni, non inviano transazioni, non attivano retry Git/SMTP e non modificano decisioni di governance. Non sono previsti endpoint per l'autenticazione tramite firma, le sessioni, il logout server-side, la creazione on-chain delle proposte, la finalizzazione, la modifica delle dipendenze o la gestione on-chain di politica e chiavi.

## 18. D-76 – API Documentation & Testing

### 18.1 OpenAPI del backend

Usare la specifica OpenAPI generata da FastAPI e le viste `/docs` (Swagger UI), `/redoc` e `/openapi.json` nell'ambiente locale di sviluppo. Non contare queste tre risorse di documentazione fra i 23 endpoint applicativi. Documentare il prefisso v1, lo schema HTTP Bearer utilizzato per la credenziale REST (non OAuth/JWT), campi multipart, Idempotency-Key, tipi con vincoli, esempi, risposte ed errori. Per gli artefatti descrivere correttamente il body JSON canonico e l'header di integrità, anche se la risposta runtime usa direttamente i byte conservati. La specifica OpenAPI del backend ContractChain è distinta dalle specifiche analizzate e da quella generata dal microservizio del Provider per il Deployment Gate.

### 18.2 Testing previsto

Usare pytest con le funzionalità di test FastAPI e HTTPX già previste nello stack, separando test degli endpoint, test dei servizi e integrazione con il nodo Hardhat. Mock/fake del Blockchain Adapter e della persistenza possono isolare i casi REST; non sostituiscono la verifica di integrazione delle interfacce reali.

| Area | Casi da verificare |
|---|---|
| Autenticazione | API Key valida, assente, malformata, non riconosciuta e revocata; associazione all'indirizzo corretto; nessuna sessione; credenziali assenti da risposte e log. |
| Autorizzazione | Admin Governance, Provider proprio/estraneo, Consumer corrente, Consumer storico rimosso ma incluso nello snapshot, account estraneo; filtri prima della paginazione; ruolo amministrativo diverso tra contratti; letture RPC fallite; nessun affidamento sull'indirizzo dichiarato dal client. |
| Bootstrap | File JSON/YAML valido, slug invalido, Provider nullo, API già esistente, binding incompleto, concorrente già registrato; nessun effetto on-chain dalla sola preparazione. |
| Versione candidata | Versione esatta, precedente o successiva alla versione attesa, fuori range, valore malformato, campo mancante, info.version indipendente; retry della stessa versione dopo rigetto. |
| Analisi | COMPATIBLE, BREAKING, UNKNOWN conclusiva e Strict; politica non supportata, confronto incompleto, baseline mancante o corrotta; cambi di baseline e politica; nessun fallback. |
| Attestazione | Dodici campi e tipi, dominio, firma e digest, nonce, TTL, persistenza prima della consegna; chiave revocata o ruotata; GET senza nuova emissione; compatibilità con createProposal e interoperabilità D-36–D-45. |
| Sincronizzazione | Receipt valido; proposta presente prima dell'indicizzazione; correlazione per digest, due report identici con attestazioni diverse, dati off-chain mancanti, evento duplicato, ordine degli eventi, checkpoint arretrato o incoerente. |
| Artefatti | Recupero byte per byte, SHA-256, tentativi rigettati, versioni approvate, report originale non riserializzato; file alterato, mancante o non autorizzato. |
| Query | Stato corrente da RPC, storico da checkpoint; ordinamenti, offset oltre il totale, limit invalido, filtri per accesso, sincronia osservata, assenza proposta, slot zero. |
| Pubblicazione / notifiche | Stato non ancora disponibile, riferimenti PR, scope ALL/SELF, nessuna esposizione di contatti, Fast-Track senza notifiche di apertura, zero Consumer, errori Git/SMTP non alterano governance. |
| Errori | Forma uniforme, codici HTTP, requestId, no segreti; 201 anche per UNKNOWN conclusiva; nessuna falsa dichiarazione di approvazione. |
| Idempotenza | Stessa chiave e stesso fingerprint, cambiamento file/versione con stessa chiave, retry dopo risposta persa, richieste simultanee, errore prima del commit, ripresa controllata dopo crash, replay di un'emissione obsoleta senza rinnovo. |
| Sicurezza e input | Limite 5 MiB e boundary, campi multipart duplicati, un solo file, CORS, rate limiting, riferimenti esterni, chiavi duplicate, parser sicuro e cicli, precisione uint256 oltre 2⁵³−1. |
| Documentazione | Coerenza dello schema OpenAPI generato con i 23 endpoint, modelli, status code, sicurezza Bearer e risposte raw JSON. |

I test REST devono rispettare anche D-60/D-61 per la sincronizzazione degli eventi e non assumere un finalizzatore automatico. I casi Hardhat e il Golden Test Vector EIP-712 rimangono quelli previsti nei documenti precedenti. Questa fase non contiene risultati di test eseguiti.

Verificare il mapping D-105 dei contatori aggregati e per tipo, incluso cancelled, scope ALL/SELF, RETRY_WAIT e SMTP_OUTCOME_UNKNOWN, UNAVAILABLE con contatori null e NOT_APPLICABLE con zero. Verificare che un reminder non materializzato non aumenti total e che i due tipi non siano confusi con il numero di Consumer. Nessun GET avvia operazioni Git o SMTP.

### 18.3 Benchmark

Preservare NFR-06 senza reinterpretare il suo obiettivo: il 95% delle analisi di compatibilità su specifiche fino a 50 operazioni deve completarsi entro 2 s con 5 richieste concorrenti; consultazione di un report entro 1 s. Usare gli insiemi di prova di dimensione nota previsti in D-23 (ad esempio 10, 25 e 50 operazioni, almeno 100 analisi per configurazione). Rilevare media, mediana, p95, uso delle risorse e fallimenti. Non confondere la durata del Checker con quella dell'intero endpoint.

Misurare separatamente: canonicalizzazione e confronto, latenza RPC, persistenza, notarizzazione, tempo end-to-end di POST /analyses e recupero dei report con verifica dell'hash. I benchmark end-to-end includono l'autenticazione, i controlli di autorizzazione, l'idempotenza e la concorrenza con le attività interne quando rappresentativi dell'uso reale. Usare chiavi idempotenti distinte per misurare nuove analisi, non risultati già conservati. Misurare i replay separatamente. Non sostituire i test di gas D-61 con le misure REST e non introdurre nuove soglie quantitative. Se i risultati end-to-end evidenziano criticità, riportarle prima di proporre modifiche ai requisiti o all'architettura.

## 19. Scenari completi di interazione

| Scenario | Flusso e risultato |
|---|---|
| Bootstrap | Admin autenticato prepara v1; il wallet esegue registerBaseline; il Listener associa l'artefatto per apiId e hash. Nessuna autorizzazione prima della transazione. |
| Fast-Track | Provider invia versione 2 e file; riceve analisi e firma con hasBreaking=false; il wallet presenta la proposta e il contratto, dopo tutti i controlli, approva. Il frontend legge l'ID dal receipt. |
| Objection Window | Provider riceve hasBreaking=true; il contratto apre Pending; Listener e worker preparano notifiche per lo snapshot; Consumer autorizzati consultano il report e firmano le opposizioni. |
| Rigetto e nuova analisi | Dopo la deadline la maggioranza assoluta delle opposizioni determina Rejected. Il Provider ripete la versione candidata con una nuova chiave di idempotenza e nuova attestazione. Il tentativo precedente resta consultabile. |
| Cambio di politica o attiva | Una firma precedente può essere ancora recuperata tramite GET ma non è più ammissibile. Il Provider esegue una nuova analisi autorizzata. Le proposte già ammesse non sono riesaminate. |
| Ritardo dell'indice | Il receipt contiene un ID riuscito; la GET puntuale consulta APIGovernance mentre lo storico SQLite può essere arretrato. Il frontend distingue le due fonti. |
| Accesso storico | Un Consumer rimosso dopo l'apertura conserva accesso alla proposta del proprio snapshot e, fino alla deadline, il diritto on-chain di opposizione; non acquisisce accesso generale alle nuove analisi. |
| Retry HTTP | La prima risposta 201 viene persa dopo il commit. Il retry con la stessa chiave recupera gli stessi ID e firma, senza creare un nuovo nonce. |
| Guasto off-chain | Un fallimento SMTP o l'indisponibilità di un artefatto non annullano una transazione riuscita. La UI distingue lo stato della governance dallo stato dei componenti off-chain. |

## 20. Invarianti del sistema

**Off-chain.** Una API Key attiva identifica un solo indirizzo Ethereum associato dal provisioning. L'autorizzazione per risorsa viene verificata prima delle operazioni riservate; i dati locali non sostituiscono le verifiche autorevoli. Il Provider dichiara candidateVersion e il backend non la modifica. Il report e l'attestazione provengono dalla stessa analisi conclusiva. Nessuna attestazione viene consegnata prima della persistenza richiesta. Il recupero di un risultato non genera nuove firme. Gli artefatti vengono restituiti solo se il loro hash coincide con quello atteso. L'idempotenza impedisce la pubblicazione duplicata di risultati della stessa intenzione HTTP; il Listener conserva gli invarianti di D-60. Gli stati della pubblicazione e delle notifiche non sono stati di governance.

**On-chain.** La REST API non può ammettere, approvare, rigettare o finalizzare una proposta. Le transazioni sono autorizzate dai wallet e dai controlli Solidity. Baseline, candidateVersion, politica, firma, nonce, deadline e slot Pending seguono le interfacce già approvate. L'autorizzazione al rilascio e la finalizzazione permissionless non dipendono dalla disponibilità o dall'autenticazione REST. Gli errori off-chain non modificano decisioni blockchain già registrate.

## 21. Limiti, assunzioni di fiducia e decisioni rinviate

Il provisioning centralizzato delle API Key semplifica il prototipo e aggiunge fiducia nell'amministrazione per l'accesso off-chain: non prova il possesso del wallet e non è un sistema di identità legale. Il frontend può verificare il matching degli indirizzi solo come controllo di coerenza. Le verifiche on-chain mantengono le proprie garanzie; la correttezza dell'analisi resta affidata al backend e al Trusted Notary. HTTP locale non è una configurazione sicura per reti non fidate.

Il recupero di un'attestazione conservata non implica che sia ancora presentabile. La concorrenza può rendere obsoleta una risposta dopo la sua generazione. L'indice SQLite è eventualmente consistente, il polling può ritardare le notifiche e l'accesso agli artefatti dipende dalla loro disponibilità. Il backend non garantisce l'invio Exactly-Once di email, né una finestra di opposizione sufficiente se le integrazioni esterne falliscono. Il Gate conserva il comportamento Fail-Closed già approvato.

Lo schema fisico SQLite, i riferimenti agli artefatti, le chiavi e gli indici, l'atomicità locale e le procedure di recupero sono definiti in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md). I dettagli operativi ancora da definire sono riportati nella tabella seguente.

Identità runtime, verifica diretta e orchestrazione del rilascio sono definiti in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md), senza estendere il catalogo REST.

| Documento o fase | Dettagli da definire |
|---|---|
| Implementazione | Modelli Pydantic effettivi, router, adapter, provisioning delle API Key, soglie di rate limiting e limiti di parsing, gestione operativa dei retry, verifica dell'OpenAPI generata, test end-to-end, Golden Test Vector e benchmark. |

La presente specifica non modifica le firme Solidity, i campi EIP-712, i cataloghi di compatibilità o le soglie di governance. Le precisazioni di allineamento necessarie nei documenti precedenti devono essere revisionate insieme a questa specifica prima del consolidamento e dell'aggiornamento di PROGRESS.md.
