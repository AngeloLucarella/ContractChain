# Deployment Gate e strategia di rilascio

## 1. Obiettivo e perimetro

Il Deployment Gate è il controllo pre-avvio della release del Provider. Verifica che il contratto OpenAPI generato dall'applicazione effettivamente da avviare corrisponda alla tripla autorizzata on-chain `(apiId, version, runtimeHash)`. L'autorizzazione e il rilascio operativo sono operazioni distinte: una proposta Approved non avvia automaticamente un servizio e un avvio fallito non modifica l'esito della governance.

Il prototipo adotta **Embedded Deployment Gate + Docker Compose + Blue-Green Deployment + Nginx Reverse Proxy**. Le organizzazioni sono amministrativamente indipendenti e cooperative nel rispetto del protocollo di deployment. Sono possibili disaccordi sulla governance e errori di sviluppo/configurazione, ma il contrasto alle manomissioni intenzionali dell'infrastruttura del Provider non è nel perimetro.

Riferimenti: [API Identity](API_IDENTITY.md), [Canonicalization](CANONICALIZATION.md), [Governance Rules](GOVERNANCE_RULES.md), [Attestation](ATTESTATION.md), [Smart Contract Interfaces](SMART_CONTRACT_INTERFACES.md), [REST API](REST_API.md), [Database Schema](DATABASE_SCHEMA.md), [Git Notifier](GIT_NOTIFIER.md). Requisiti: NFR-01, NFR-05, NFR-09 in [REQUIREMENTS.md](../REQUIREMENTS.md).

Questo documento è una specifica progettuale, non un'implementazione già funzionante. I frammenti di configurazione sono riferimenti per la futura implementazione; non costituiscono un ambiente Compose completo.

## 2. Decisioni implementative D-107–D-121

| ID | Decisione | Regola |
|---|---|---|
| D-107 | Deployment Gate Responsibilities | Verifica pre-avvio autonoma e read-only on-chain; nessuna decisione di governance o dipendenza dal backend. |
| D-108 | Gate Integration & Packaging | Libreria Python Embedded Gate, integrata nell'istanza FastAPI del Provider. |
| D-109 | Release Identity & Configuration | Provider, slug e versione positiva dichiarati per release; derivazione locale di apiId. |
| D-110 | Runtime OpenAPI Generation | Generazione da `app.openapi()` dopo la registrazione dei router, senza usare un file approvato come input al Gate. |
| D-111 | Runtime Canonicalization & Hashing | Stesso package e stessa versione delle dipendenze del backend, SHA-256 dei byte canonici. |
| D-112 | Blockchain Connectivity & Trust | RPC diretto, chain ID, istanza e manifest di deployment verificati, senza chiavi di firma. |
| D-113 | Release Authorization Verification | `isReleaseAuthorized(apiId, version, runtimeHash)`; soltanto true consente lo startup. |
| D-114 | Fail-Fast Startup Lifecycle | Controllo nel lifespan FastAPI prima del completamento dello startup; Uvicorn con un worker e lifespan on. |
| D-115 | Error Handling & Fail-Closed | Qualunque errore o risposta negativa blocca lo startup; timeout, nessun retry automatico aggiuntivo, nessun bypass. |
| D-116 | Docker Deployment Architecture | Container distinti per release, rete Compose, Nginx davanti ai servizi del Provider. |
| D-117 | Release Deployment Workflow | Blue-Green Deployment manuale; candidata isolata dal traffico operativo fino al controllo e alla readiness. |
| D-118 | Nginx Reverse Proxy & Traffic Management | Endpoint stabile, switch controllato, routing per versione per le migrazioni esplicite; nessun failover automatico tra release. |
| D-119 | Rollback Management | Ripristino del routing o riavvio di release autorizzata, senza nuova governance né modifica della baseline. |
| D-120 | Security & Observability | Consorzio cooperativo con governance indipendente, configurazione fidata, log strutturati; verifica del contratto, non dell'intero eseguibile. |
| D-121 | Testing & Demonstration Scenario | Test unitari, integrazione EVM, scenario Order/Payment, verifica della continuità via Nginx e benchmark dello startup. |

## 3. D-107 – Responsabilità e confini

| Componente | Responsabilità | Non è responsabile di |
|---|---|---|
| API Contract Manager / Compatibility Checker | Gestione degli artefatti e analisi della candidata | Avvio del servizio |
| Notary Engine | Firma EIP-712 del risultato conclusivo | Autorizzazione operativa del container |
| APIGovernance | Decisione di governance e conservazione delle release autorizzate | Avvio, arresto o instradamento dei container |
| Consortium Git & Notifier | Pubblicazione Git e notifiche | Autorizzazione al rilascio |
| Embedded Deployment Gate | Verifica della release durante ogni nuovo startup | Analisi di compatibilità, scritture on-chain o routing |
| Docker Compose | Build ed esecuzione dei container distinti | Decisione di governance o cutover automatico |
| Nginx | Instradamento HTTP verso release già avviate e pronte | Verifica blockchain, scelta autonoma della release o autorizzazione |
| Provider | Configurazione, avvio, readiness, cutover e rollback | Modifica unilaterale delle autorizzazioni on-chain |

Il Gate non usa SQLite, REST API di ContractChain, GitHub, SMTP, attestazioni locali o proiezioni degli eventi. Non ha un database proprio, non firma transazioni e non richiede ETH. Le letture RPC avvengono direttamente sull'istanza APIGovernance configurata. Non utilizza la presenza di una PR o lo stato della pubblicazione come criterio di avvio.

Una release approvata può essere avviata se il Gate verifica positivamente la tripla anche quando il backend, GitHub o Mailpit sono indisponibili. Il guasto della blockchain durante un nuovo startup produce invece Fail-Closed.

## 4. D-108 – Integrazione e packaging

Il Gate è una libreria Python riutilizzabile, separata dalla business logic ma eseguita nel processo FastAPI del servizio da proteggere. La medesima istanza `app` genera la specifica e serve le richieste dopo il controllo. Non si introduce un sidecar, un servizio Gate centralizzato o un entrypoint che verifichi un'applicazione differente da quella poi avviata.

Struttura preliminare (da creare in implementazione):

```text
shared/
  contractchain_openapi/      # D-13: parser, validator, canonicalizer, hashing
  contractchain_gate/
    __init__.py
    config.py                  # validazione identità e riferimenti di deployment
    guard.py                   # coordinamento verifica
    blockchain_adapter.py      # sole letture RPC
    exceptions.py              # errori tipizzati
    abi/                       # ABI pubblica ricavata dagli artefatti compilati
    tests/
demo_services/
  order_service/              # Consumer dimostrativo
  payment_service/            # sorgenti/build distinti per release
    v1/
    v2/
deployment/
  nginx/
    conf.d/                   # directory con configurazione attiva
  manifests/                  # manifest pubblico del deployment locale
compose.yaml
```

La libreria dipende dal package `contractchain_openapi` approvato in D-13 e da web3.py, già nello stack. Non duplica parser, validatore, serializzatore o hashing. Il core del Gate può ricevere la funzione di generazione della specifica e l'adapter blockchain come dipendenze per i test; il servizio FastAPI ne realizza l'integrazione nel lifespan. Non si introduce un nuovo framework di Dependency Injection.

Backend e Gate installano la medesima revisione del package condiviso, con dipendenze riproducibili. Le immagini del Provider includono librerie e ABI pubblica al momento della build; non montano il codice sorgente in modalità di sviluppo con reload automatico. Il contesto di build Docker deve consentire la copia del package condiviso senza includere credenziali o dati del backend. La struttura definitiva dei file e il packaging saranno implementati e verificati successivamente.

L'ABI deve essere derivata dall'artefatto compilato della versione di APIGovernance effettivamente distribuita. È sufficiente includere le dichiarazioni pubbliche necessarie alla lettura; non duplicare manualmente l'interfaccia Solidity con tipi differenti.

## 5. D-109 – Identità e configurazione della release

Il Provider dichiara la versione nel workflow REST (D-66); la stessa versione applicativa deve essere associata all'immagine da distribuire. Non ricavarla dalla Current Baseline o da `info.version`. L'avvio di una release storica autorizzata rimane possibile.

| Variabile | Obbligatoria | Vincolo / valore demo |
|---|---|---|
| `API_PROVIDER_ADDRESS` | Sì | Ethereum address di 20 byte, non zero |
| `API_NAME` | Sì | slug ASCII canonico D-48, 1–64 caratteri |
| `API_VERSION` | Sì | decimale canonico positivo, <= 2^256−1 |
| `BLOCKCHAIN_RPC_URL` | Sì | URL HTTP(S) autorizzato; `http://hardhat:8545` nel container |
| `CHAIN_ID` | Sì | intero positivo; 31337 nella demo |
| `GOVERNANCE_CONTRACT_ADDRESS` | Sì | address non zero, coerente col manifest |
| `DEPLOYMENT_MANIFEST_PATH` | Sì | percorso del manifest pubblico, montato in sola lettura |
| `GATE_RPC_TIMEOUT_SECONDS` | No | 5, positivo e finito |
| `GATE_VERIFICATION_TIMEOUT_SECONDS` | No | 20, positivo e finito, >= timeout per singola chiamata |

Esempio di configurazione della v2 (indirizzi segnaposto non validi):

```dotenv
API_PROVIDER_ADDRESS=0x...
API_NAME=payment-api
API_VERSION=2
BLOCKCHAIN_RPC_URL=http://hardhat:8545
CHAIN_ID=31337
GOVERNANCE_CONTRACT_ADDRESS=0x...
DEPLOYMENT_MANIFEST_PATH=/app/config/deployment.json
GATE_RPC_TIMEOUT_SECONDS=5
GATE_VERIFICATION_TIMEOUT_SECONDS=20
```

Calcolare `apiId = keccak256(abi.encode(providerAddress, apiName))`, non `abi.encodePacked`, secondo D-02 e D-48. In Python utilizzare la codifica ABI standard disponibile nello stack web3.py/eth-abi, seguita da Keccak-256. Non usare SHA-256 per apiId né `hashlib.sha3_256` al posto di Keccak. Convertire gli indirizzi nel formato richiesto da web3.py solo dopo validazione; l'identità binaria resta invariata. In fase di test confrontare il risultato con `computeApiId` dello smart contract. La derivazione non richiede una lettura RPC aggiuntiva in produzione.

Il `runtimeHash` non è un valore configurabile: è prodotto dal Gate. Non accettare una configurazione che sostituisca la generazione runtime con un hash atteso. Eventuali manifest di build o tag/digest dell'immagine servono a documentare la release, non ad autorizzarla. Le identità configurate per le due release sono uguali per provider e nome ma differiscono per `API_VERSION`. Non modificare la versione di un'immagine già pubblicata per eludere il workflow.

## 6. D-110 – Generazione OpenAPI runtime

Il Provider esporta la specifica dalla candidata effettivamente sviluppata, con la stessa configurazione applicativa e le stesse dipendenze della futura immagine. L'upload al backend conserva la rappresentazione canonica secondo D-07–D-13. Il Gate rigenera indipendentemente la specifica dall'istanza FastAPI al momento dell'avvio.

1. Costruire l'applicazione e registrare tutti i router e modelli applicativi.
2. Completare prima del controllo le inizializzazioni che possono influenzare lo schema.
3. Invalidare l'eventuale cache `app.openapi_schema` e chiamare `app.openapi()` una sola volta per la verifica; conservarne la stessa rappresentazione esposta dall'applicazione.
4. Validare, canonicalizzare e calcolare l'hash. Nessun endpoint applicativo aggiunto o schema modificato dopo il controllo.

Non leggere il file approvato dal repository Git né quello inviato in precedenza. Non consentire un override di `app.openapi()` che restituisca una specifica statica scollegata dai router. Assumere generazione standard FastAPI nel prototipo, con eventuali personalizzazioni coerenti con il codice e stabili per l'intera vita del processo.

La specifica deve rispettare OpenAPI 3.1.x e il profilo ContractChain. Metadata, `servers`, operationId, configurazione di root_path e versione delle librerie devono essere stabili tra export e runtime. Nel prototipo usare root_path vuoto e non generare `servers` differenti in funzione del proxy o della richiesta; non modificare lo schema a seguito di richieste HTTP. I prefissi di routing esterni sono documentati separatamente (§14), non modificano i path interni governati. Evitare che la documentazione interattiva esposta dietro prefissi esterni alteri lo schema: non pubblicarla sul proxy demo; l'esportazione avviene dal servizio/build.

L'endpoint tecnico `/health` è escluso da OpenAPI mediante `include_in_schema=False`. Questa esclusione è limitata a risorse infrastrutturali; gli endpoint applicativi devono rimanere nel contratto. Nessuna rotta applicativa o schema viene aggiunto dopo lo startup. La verifica non dimostra l'equivalenza del comportamento interno del servizio con la specifica.

## 7. D-111 – Canonicalizzazione e hashing

La specifica runtime è un oggetto Python già costruito dall'applicazione. Applicare validazione OpenAPI e profilo, restrizioni sui riferimenti e controllo della rappresentabilità JSON, quindi usare la medesima funzione di canonicalizzazione del backend. I controlli specifici di parsing YAML/JSON (chiavi duplicate, encoding) si applicano agli upload; non occorre reinterpretare il dizionario runtime come YAML. Non risolvere riferimenti per cambiare i byte canonici e non accedere alla rete durante la validazione della specifica.

```python
# Pseudocodice: nomi delle funzioni da fissare nell'implementazione
app.openapi_schema = None
runtime_spec = app.openapi()
validate_openapi(runtime_spec)
canonical_bytes = canonicalize(runtime_spec)
runtime_hash = hashlib.sha256(canonical_bytes).digest()
```

`runtime_hash` ha tipo bytes di lunghezza 32, equivalente al `bytes32` Solidity. Per log e trasporto usare `0x` seguito da 64 cifre esadecimali minuscole. JSON indentato su GitHub e JSON canonico locale producono la stessa impronta soltanto se la rappresentazione ricanonicalizzata coincide. Non ignorare metadata, array, numeri o campi aggiuntivi per far coincidere artificialmente gli hash.

Una modifica non breaking (anche solo descrittiva) può modificare l'hash: deve essere approvata come release secondo la politica, eventualmente Fast-Track. Il Gate non decide se una differenza è tollerabile. Golden tests D-13 condivisi su Windows e Linux Docker; il Gate deve riprodurre i byte canonici e SHA-256 attesi, inclusi casi validi, invalidi e differenze intenzionali.

## 8. D-112 – Connettività blockchain e manifest di deployment

Il Gate usa HTTP JSON-RPC e web3.py. All'interno di Compose il nome `hardhat` è risolvibile sulla rete del progetto; da host usare `http://127.0.0.1:8545` se pubblicato. Il Gate non richiede chiave privata, wallet, API Key REST, database, token GitHub o credenziali SMTP. Il nodo RPC e i dati amministrativamente distribuiti sono fidati nel modello cooperativo.

Il Consortium Administrator produce un manifest pubblico dopo il deployment dei contratti e il binding. Derivare i riferimenti di creazione dalla ricevuta reale di APIGovernance e distribuirli alle organizzazioni con la relativa ABI. Il manifest non è un'attestazione EIP-712 né una nuova struttura on-chain.

```json
{
  "deploymentId": "550e8400-e29b-41d4-a716-446655440000",
  "chainId": "31337",
  "governanceAddress": "0x...",
  "governanceDeploymentBlock": "2",
  "governanceDeploymentBlockHash": "0x...",
  "governanceDeploymentTxHash": "0x..."
}
```

Esempio illustrativo: il numero del blocco non è fisso; i valori abbreviati non sono validi in esecuzione. Il `deploymentId` coincide con l'identità amministrativa di D-80, resta stabile tra riavvii e cambia per un nuovo ambiente. Il Gate non consulta `deployment_contexts` in SQLite. L'UUID non è di per sé verificabile sulla blockchain: è un riferimento off-chain. Il manifest è un file locale read-only e deve essere aggiornato esclusivamente durante un cambio di ambiente amministrativamente verificato.

### Protocollo di verifica del contesto

| Passo | Verifica |
|---|---|
| 1 | Validare formato dei campi, UUID, chain ID, address, block number, hash di blocco e transazione. Verificare coerenza con le variabili locali. |
| 2 | Leggere `eth_chainId` dal nodo, senza cache autorevole, e confrontare con il valore atteso. |
| 3 | Leggere il blocco di deployment e confrontarne l'hash con il manifest. |
| 4 | Leggere la ricevuta della transazione di deployment. Richiedere status riuscito, blockNumber/blockHash e transactionHash corrispondenti, contractAddress uguale a governanceAddress. |
| 5 | Verificare che il nodo esponga codice non vuoto all'indirizzo governance. |
| 6 | Usare l'ABI dell'istanza configurata per il controllo della tripla (§9). |

Per rendere coerente l'osservazione, l'adapter fissa l'ultimo blocco osservato per `get_code` e `eth_call` e ne verifica l'hash al termine; non riutilizzare letture storiche precedentemente salvate. Nel prototipo Hardhat si assume assenza di riorganizzazioni durante lo startup; una incoerenza osservata blocca la verifica. Non introdurre conferme o un protocollo di consenso aggiuntivo.

Un reset Hardhat può riutilizzare chainId e indirizzo, per questo la verifica include i riferimenti della creazione. Se tutti i riferimenti si riproducono identicamente, la procedura non può distinguere in assoluto i due ambienti: applicare la gestione amministrativa del reset D-39/D-80, nuovo deploymentId, chiavi notarili nuove e aggiornamento coordinato dei manifest. Il Gate non è un light client che prova crittograficamente la correttezza di un RPC non fidato. Non è previsto un nuovo campo on-chain o una modifica all'ABI per questo controllo.

## 9. D-113 – Verifica autorizzazione

Interfaccia esistente D-55, D-58:

```solidity
function isReleaseAuthorized(
    bytes32 apiId,
    uint256 version,
    bytes32 runtimeHash
) external view returns (bool);
```

```python
# Pseudocodice: adapter web3.py, lettura nello stato osservato
allowed = governance.functions.isReleaseAuthorized(
    api_id, api_version, runtime_hash
).call(block_identifier=observed_block_number)
if allowed is not True:
    raise DeploymentGateError("RELEASE_NOT_AUTHORIZED")
```

L'adapter distingue una risposta booleana `False` validamente decodificata da una risposta malformata, non decodificabile o mancante (errore tecnico). Nessuna transazione, firma o gas pagato dal mittente; resta il costo computazionale e di rete della lettura RPC. Non usare `getBaseline()`, stato dell'ultima proposta, Git main, SQLite, report o attestazioni come condizione di autorizzazione. Non ricalcolare la politica attuale e non verificare nuovamente la chiave notarile: D-35 conserva le autorizzazioni precedenti.

| Tripla richiesta | Stato registrato | Risposta attesa |
|---|---|---|
| Payment, 1, H1 | Bootstrap approvato | true |
| Payment, 2, H2 | Proposta Pending, nessuna autorizzazione della tripla | false |
| Payment, 2, H2 | Rejected, nessuna approvazione successiva della tripla | false |
| Payment, 2, H2b | Approvata dopo rigetto della precedente candidata | true |
| Payment, 2, H2 | Hash diverso da H2b autorizzato | false |
| Payment, 1, H1 | Baseline corrente v2, v1 ancora autorizzata | true |
| Altra API, 2, H2b | Tripla non autorizzata | false |
| Payment, 3, H2b | Tripla non autorizzata | false |

Se due tentativi per la stessa versione e lo stesso hash hanno esiti differenti, il Gate verifica l'autorizzazione attuale della tripla, non l'identificatore del tentativo rigettato. Questo è coerente con D-35 e D-55. L'ABI esistente non viene modificata.

## 10. D-114 – Lifecycle Fail-Fast

L'integrazione avviene tramite lifespan FastAPI; Uvicorn deve attendere il completamento dello startup. Il Gate verifica l'istanza effettiva una volta per ogni avvio del processo. Un esito negativo solleva un'eccezione prima del `yield` e il processo non inizia a gestire richieste.

```python
# Esempio concettuale, non codice applicativo già implementato
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from contractchain_gate import DeploymentGate

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.ready = False
    try:
        gate = DeploymentGate.from_config()
        await gate.verify(app)
        app.state.release_config = gate.config
        # eventuali inizializzazioni residue, che non alterano lo schema
        app.state.ready = True
        yield
    finally:
        app.state.ready = False

app = FastAPI(lifespan=lifespan)

@app.get("/health", include_in_schema=False)
async def health():
    if not getattr(app.state, "ready", False):
        raise HTTPException(status_code=503, detail="not ready")
    release_config = app.state.release_config
    return {"status": "ready", "apiName": release_config.api_name,
            "version": str(release_config.api_version)}

# Registrare tutti i router prima dello startup.
```

`release_config` rappresenta la stessa configurazione validata e immutabile usata dal Gate. Le risorse eventualmente acquisite prima del fallimento devono essere rilasciate; non convertire le eccezioni in warning seguiti da `yield`. Il codice dimostrativo deve usare la stessa configurazione per readiness e verifica.

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --lifespan on
```

Disabilitare reload automatico e restart automatico dei container demo. I processi non avviati con il lifespan obbligatorio non rappresentano una configurazione ammessa. In produzione multiprocess ogni worker dovrebbe verificare il proprio avvio; non si introduce tale variante nel prototipo. Le operazioni RPC bloccanti devono essere eseguite tramite adapter asincrono o in thread controllato; verificare i timeout anche per le chiamate sincrone sottostanti. Un risultato tardivo non può impostare readiness dopo che la verifica è fallita.

### Diagramma di sequenza – Startup

```mermaid
sequenceDiagram
    participant U as Uvicorn
    participant A as FastAPI app
    participant G as Embedded Gate
    participant C as Shared OpenAPI Library
    participant B as EVM RPC / APIGovernance

    U->>A: startup / lifespan on
    A->>A: ready=false
    A->>G: verify(app)
    G->>A: app.openapi() (schema rigenerato)
    A-->>G: runtime specification
    G->>C: validate, canonicalize, SHA-256
    C-->>G: runtimeHash
    G->>B: verifica contesto, codice e manifest

    alt contesto valido
        G->>B: isReleaseAuthorized(apiId, version, runtimeHash)
        B-->>G: bool
    else contesto non verificabile
        B-->>G: errore
    end

    alt true e nessun errore
        G-->>A: autorizzato
        A->>A: ready=true
        A-->>U: startup complete
    else false, errore o timeout
        G-->>A: DeploymentGateError
        A-->>U: startup failed
        U->>U: exit non zero
    end
```

## 11. D-115 – Errori, timeout e Fail-Closed

| Codice | Condizione | Risultato |
|---|---|---|
| `INVALID_RELEASE_CONFIGURATION` | Identità, variabili o manifest non validi | ERROR, exit non zero |
| `INVALID_RUNTIME_OPENAPI` | Specifica runtime invalida/fuori profilo o generazione fallita | ERROR, exit non zero |
| `CANONICALIZATION_FAILED` | Impossibile canonicalizzare o calcolare SHA-256 | ERROR, exit non zero |
| `BLOCKCHAIN_UNAVAILABLE` | Connessione o lettura RPC non disponibile | ERROR, exit non zero |
| `CHAIN_ID_MISMATCH` | Rete differente | ERROR, exit non zero |
| `DEPLOYMENT_CONTEXT_MISMATCH` | Ricevuta/blocco/manifest discordanti o incoerenza osservata | ERROR, exit non zero |
| `GOVERNANCE_CONTRACT_UNAVAILABLE` | Assenza di codice all'indirizzo atteso | ERROR, exit non zero |
| `AUTHORIZATION_CHECK_FAILED` | Errore ABI, revert, risposta malformata o inattesa | ERROR, exit non zero |
| `VERIFICATION_TIMEOUT` | Budget complessivo esaurito | ERROR, exit non zero |
| `RELEASE_NOT_AUTHORIZED` | Risposta bool false valida | DENIED, exit non zero |
| `INTERNAL_GATE_ERROR` | Errore inatteso non classificato | ERROR, exit non zero |

Default: 5 s per RPC, 20 s di budget complessivo del controllo, zero retry automatici aggiuntivi. Impostare timeout finiti, disabilitare retry/caching impliciti del provider web3.py e verificare l'opzione effettiva nella versione fissata. Usare un deadline monotono per l'intero controllo; ogni chiamata usa al più il budget residuo. Se il budget è esaurito non si autorizza lo startup, anche se una risposta positiva arriva tardivamente. Un timeout del thread non implica necessariamente la sua interruzione immediata: nessun risultato tardivo può sbloccare il servizio; la puntualità effettiva della terminazione va verificata in integrazione. Non presentare questi valori come SLA o nuovo NFR.

Nessun fallback su una risposta positiva precedente, nessun flag `SKIP_DEPLOYMENT_GATE`, nessun retry illimitato. Docker demo usa `restart: "no"`. Il Provider ripete esplicitamente l'avvio dopo aver risolto il problema. Un guasto dopo startup non revoca l'autorizzazione già verificata; non effettuare recheck periodici del Gate. Dopo ogni riavvio, anche di una vecchia release, il Gate verifica nuovamente la blockchain.

## 12. D-116 – Architettura Docker

Nella demo le release `payment-v1` e `payment-v2` sono servizi Compose distinti con immagini/configurazioni indipendenti. Il nome della release non è un alias mobile che sovrascrive il container attivo. Entrambe integrano lo stesso Gate. Blue e Green sono ruoli operativi, non identificatori blockchain: dopo un cutover la v2 può essere la release attiva; la successiva candidata potrà usare un nuovo servizio/versione. Non arrestare o ricreare l'attuale release durante il tentativo di avviare la candidata.

| Servizio Compose | Ruolo | Porta interna | Porta host demo indicativa |
|---|---|---:|---|
| `frontend` | UI ContractChain | 5173 | 127.0.0.1:5173 |
| `backend` | FastAPI ContractChain | 8000 | 127.0.0.1:8000 |
| `hardhat` | EVM locale | 8545 | 127.0.0.1:8545 (wallet/host) |
| `mailpit` | SMTP e UI | 1025 / 8025 | 127.0.0.1:1025 / 8025 |
| `nginx` | Reverse Proxy Payment API | 80 | 127.0.0.1:8080 |
| `order-service` | Consumer dimostrativo | 8000 | 127.0.0.1:8003 (se necessario) |
| `payment-v1` | Release iniziale | 8000 | Nessuna |
| `payment-v2` | Release candidata | 8000 | Nessuna |

Otto servizi nello scenario completo, non otto microservizi della piattaforma. Container payment espongono la porta soltanto sulle reti interne, senza pubblicarla sull'host. Prevedere rete `provider` condivisa da Nginx e dalle release; rete `consumer` condivisa da Order e Nginx; rete `governance` per Hardhat, backend e i servizi che devono eseguire il Gate. Il Consumer chiama Payment attraverso `http://nginx:80`, non tramite DNS/porta privata dei payment. Il browser usa le porte pubblicate sull'host; non usa i nomi DNS Compose. La separazione delle reti riduce accessi accidentali e non è un meccanismo di isolamento contro amministratori dell'host.

Il Gate è applicato ai servizi sottoposti a governance: nello scenario minimo entrambe le release Payment sono governate; Order è il Consumer dimostrativo, non richiede bootstrap di una sua API per funzionare. Se in futuro anche la sua API viene governata, integrare lo stesso package e registrare la sua identità.

Il nodo Hardhat deve essere già avviato, con contratto distribuito, binding effettuato e manifest disponibile; non basta che un container RPC sia running. `depends_on` non sostituisce la verifica di autorizzazione. Evitare restart/reset del nodo durante i test di continuità. Montare manifest/ABI necessari in sola lettura (ABI preferibilmente nell'immagine). Nginx monta una directory di configurazione read-only nel container, aggiornata amministrativamente sull'host; evitare il mount di un singolo file che possa non seguire una sostituzione atomica sul filesystem.

### Diagramma dei componenti runtime

```mermaid
flowchart LR
    subgraph OrgB["Organization B"]
        O["Order Service<br/>Consumer"]
    end

    subgraph OrgA["Organization A - Docker Compose"]
        N["Nginx<br/>Reverse Proxy"]

        subgraph Container1["payment-v1 container"]
            A1["FastAPI v1"]
            G1["Embedded Gate"]
            A1 -->|lifespan| G1
        end

        subgraph Container2["payment-v2 container"]
            A2["FastAPI v2"]
            G2["Embedded Gate"]
            A2 -->|lifespan| G2
        end

        N -->|route attiva v1| A1
        N -.->|solo dopo readiness<br/>e cutover autorizzato| A2
    end

    B["Hardhat / APIGovernance"]

    O -->|HTTP| N
    G1 -->|eth_call| B
    G2 -->|eth_call| B
```

### Frammento Compose illustrativo

Il seguente estratto descrive esclusivamente i servizi di runtime; Hardhat, backend, frontend, Mailpit, Order, immagini, manifest e configurazioni devono essere predisposti prima di eseguirlo. I nomi delle immagini sono locali, non immagini già pubblicate. La versione/digest dell'immagine Nginx OSS sarà fissata e verificata durante l'implementazione (non utilizzare un tag `latest` in un ambiente riproducibile).

```yaml
services:
  payment-v1:
    image: contractchain/payment:v1
    env_file: [./deployment/payment-v1.env]
    volumes:
      - ./deployment/manifests/deployment.json:/app/config/deployment.json:ro
    networks: [provider, governance]
    restart: "no"
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).close()"]
      interval: 2s
      timeout: 3s
      retries: 5
      start_period: 25s
  payment-v2:
    image: contractchain/payment:v2
    env_file: [./deployment/payment-v2.env]
    volumes:
      - ./deployment/manifests/deployment.json:/app/config/deployment.json:ro
    networks: [provider, governance]
    restart: "no"
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).close()"]
      interval: 2s
      timeout: 3s
      retries: 5
      start_period: 25s
  nginx:
    image: ${NGINX_IMAGE:?set a pinned nginx image}
    ports: ["127.0.0.1:8080:80"]
    volumes:
      - ./deployment/nginx/conf.d:/etc/nginx/conf.d:ro
    networks: [consumer, provider]
    restart: "no"
networks:
  consumer: {}
  provider: {}
  governance: {}
```

L'immagine Nginx include un `nginx.conf` principale che carica `conf.d/*.conf`; sostituire la configurazione default mediante il mount della directory. La configurazione iniziale non contiene riferimenti a container non avviati. Il check Docker verifica l'esito HTTP di `/health`; il Provider verifica anche corpo, apiName e versione prima dello switch. L'intervallo, timeout e start_period sono valori iniziali per i test, non nuovi requisiti quantitativi.

## 13. D-117 – Blue-Green Deployment

La scelta è Blue-Green semplificato, manuale, senza Docker Swarm, Kubernetes, CI/CD obbligatoria o Docker socket nel backend. Recreate non è adeguato perché arresta la v1 prima della verifica della v2; Rolling e Canary possono mescolare versioni incompatibili e richiedono coordinamento/metriche ulteriori. Blue-Green consente di avviare e verificare la candidata senza traffico operativo, con cutover separato e reversibile.

### Procedura di rilascio

1. Il Provider sviluppa la candidata e genera la specifica dalla stessa release/configurazione destinata all'immagine.
2. Dichiara `candidateVersion` nella richiesta REST, riceve analisi e attestazione. Firma `createProposal` dal wallet. Se necessaria, attende la finalizzazione dopo la deadline.
3. Predispone l'immagine candidata immutabile (la build può avvenire prima dell'approvazione), la configurazione di identità e il manifest. Conserva l'immagine/configurazione della release attiva.
4. Mantiene avviati Nginx e la release Blue; non cambia le route. Avvia esclusivamente la candidata Green con Compose.
5. Il Gate della Green verifica lo stato on-chain. Se fallisce, Green termina con exit code non zero; Blue e routing rimangono invariati.
6. Se lo startup riesce, il Provider verifica la readiness interna e l'identità restituita; esegue smoke test applicativi della candidata prima di esporla ai Consumer.
7. Solo dopo esito positivo il Provider decide se effettuare lo switch del traffico compatibile o aggiungere una route versionata per la migrazione esplicita (§14).
8. Applica la configurazione Nginx con procedura di validazione, reload e verifica effettiva. Mantiene Blue disponibile per traffico residuo, migrazione e rollback.

Esempio di comandi (quando build context e Compose completo saranno implementati):

```bash
docker compose build payment-v2
docker compose up -d --no-deps payment-v2
docker compose ps -a payment-v2
docker compose logs payment-v2
docker compose exec payment-v2 python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).read().decode())"
```

Il comando `build` presuppone che il servizio finale includa `build:` o una configurazione di build equivalente; il frammento di §12 mostra invece l'uso di immagini già costruite. Se l'immagine è già costruita, usare `up` senza build. La riuscita di `docker compose up -d` non dimostra readiness: controllare lo stato, l'eventuale exit code e la risposta interna. Non usare `docker compose down`, un `up` non mirato o la ricreazione della release attiva durante il rollout.

Nessuna operazione di GitHub, email o backend è un prerequisito al Gate; la PR può essere ancora non sincronizzata pur essendo on-chain Approved. Per la demo è ammesso tentare l'avvio di una candidata Pending/Rejected proprio per dimostrare il blocco. Il normale workflow tenta il rilascio dopo l'approvazione, ma il controllo è comunque obbligatorio.

```mermaid
flowchart TD
    Start((Start)) --> A["Blue attiva, Nginx su Blue"]
    A --> B["Provider prepara immagine e configurazione Green"]
    B --> C["Avvia soltanto il container Green"]
    C --> D{"Gate autorizza?"}

    D -->|sì| E["Completa startup e readiness"]
    D -->|no| F["Green termina con errore"]
    F --> G["Mantieni routing Blue"]

    E --> H{"Readiness e smoke test positivi?"}
    H -->|sì| I{"Consumer compatibili o già migrati?"}
    H -->|no| G

    I -->|sì| J["Configura switch controllato"]
    I -->|no| K["Mantieni route precedente"]
    K --> L["Aggiungi route v2 esplicita"]

    J --> M["Verifica e reload Nginx"]
    L --> M

    M --> N{"Routing verificato?"}
    N -->|sì| O["Mantieni Blue per drain / rollback"]
    N -->|no| P["Ripristina configurazione precedente"]

    O --> Stop((Stop))
    P --> Stop
    G --> Stop
```

## 14. D-118 – Nginx, readiness e routing

Nginx OSS è il reverse proxy HTTP della Payment API. Un endpoint stabile per la demo (`http://nginx:80/payments`, da host `http://127.0.0.1:8080/payments`) è inizialmente instradato a v1. L'autorizzazione di una nuova versione non produce automaticamente una modifica di Nginx. Il Provider è responsabile dello switch; nessun componente backend scrive direttamente la configurazione.

### Readiness

`GET /health` del servizio restituisce HTTP 200 solo dopo il completamento dello startup e readiness positiva, con JSON:

```json
{"status":"ready","apiName":"payment-api","version":"2"}
```

Prima del completamento dello startup Uvicorn non accetta richieste applicative; un processo terminato non restituisce alcuna risposta HTTP. Se una readiness successivamente diventa falsa, il relativo handler restituisce 503. La readiness locale non interroga periodicamente la blockchain e non richiede la disponibilità di ContractChain. Non equivale a una prova di correttezza funzionale; il Provider esegue anche smoke test. La v1 già avviata continua a funzionare in assenza RPC, assumendo che la business logic non ne dipenda.

### Configurazione iniziale (Blue)

Il file `deployment/nginx/conf.d/payment.conf` è montato nella directory `conf.d`. Limitare le route della demo ai path applicativi governati e alla readiness; non esporre indiscriminatamente documentazione o altri endpoint tecnici.

```nginx
server {
    listen 80;
    proxy_http_version 1.1;
    proxy_next_upstream off;
    proxy_connect_timeout 3s;
    proxy_read_timeout 10s;
    location = /payments {
        proxy_pass http://payment-v1:8000;
    }
    location = /health {
        proxy_pass http://payment-v1:8000;
    }
    location = /v1/payments {
        proxy_pass http://payment-v1:8000/payments;
    }
    location = /v1/health {
        proxy_pass http://payment-v1:8000/health;
    }
    location / { return 404; }
}
```

Questo esempio è limitato all'operazione `/payments` della demo e non vuole essere una regola generica di esposizione di tutti i router. Per ulteriori path governati aggiungere route esplicite coerenti con il contratto, senza alterare metodi, body o query applicativi. I timeout proxy sono iniziali, da verificare. Disabilitare `proxy_next_upstream` per non ripetere automaticamente richieste verso una release diversa (specialmente POST di pagamento). Nessun load balancing tra release incompatibili o retry applicativo implicito.

### Configurazione dopo switch compatibile

Con v2 autorizzata, pronta e compatibile con i Consumer interessati, cambiare esclusivamente le due route non versionate verso v2; mantenere v1 esplicita finché avviata. Esempio completo:

```nginx
server {
    listen 80;
    proxy_http_version 1.1;
    proxy_next_upstream off;
    proxy_connect_timeout 3s;
    proxy_read_timeout 10s;
    location = /payments { proxy_pass http://payment-v2:8000; }
    location = /health { proxy_pass http://payment-v2:8000; }
    location = /v1/payments { proxy_pass http://payment-v1:8000/payments; }
    location = /v1/health { proxy_pass http://payment-v1:8000/health; }
    location = /v2/payments { proxy_pass http://payment-v2:8000/payments; }
    location = /v2/health { proxy_pass http://payment-v2:8000/health; }
    location / { return 404; }
}
```

### Breaking change approvata – coesistenza versionata

Un esito Approved non implica retrocompatibilità: una modifica breaking può essere approvata per silenzio-assenso. In questo caso mantenere le route non versionate verso v1; aggiungere `/v2/payments` e `/v2/health` verso v2 pronta. I Consumer migrati chiamano esplicitamente la route v2, gli altri continuano a usare v1. Non commutare tutti i Consumer soltanto sulla base di Approved o della mancanza di opposizioni. L'eventuale switch del default avviene quando il Provider ha verificato la compatibilità/migrazione dei Consumer interessati; non è deducibile automaticamente dalla blockchain. Le route versionate sono alias infrastrutturali: Nginx rimuove il prefisso mediante `proxy_pass` con URI esplicita, mantenendo il path interno `/payments`. Il contratto governato è quello generato dal microservizio; il contratto pubblico di routing va comunicato separatamente ai Consumer. Non rappresentare i prefissi esterni come modifica automatica del file OpenAPI canonico.

| Stato Green | Routing preesistente | Azione ammessa |
|---|---|---|
| Pending/Rejected e tripla non autorizzata | Blue | Nessuna route verso Green |
| Approved, ma container non avviato/pronto | Blue | Nessuna route verso Green |
| Approved e pronta, compatibile | Blue | Switch manuale a Green, Blue mantenuta |
| Approved e pronta, breaking | Blue | Route v2 esplicita per i Consumer migrati; non switch indiscriminato |
| Green startup fallito o healthcheck negativo | Blue | Nessun cambiamento |

### Procedura operativa di switch

Serializzare le modifiche della configurazione Nginx (un solo operatore/processo di rilascio per il prototipo). Conservare la versione precedente in un percorso non incluso da `*.conf`. Preparare la nuova configurazione fuori dal glob, sostituire atomicamente il file attivo nella directory montata e verificare:

```bash
docker compose exec nginx nginx -t
docker compose exec nginx nginx -s reload
```

Eseguire il secondo comando soltanto se il primo riesce. Il reload permette ai worker precedenti di concludere ordinatamente il lavoro; non equivale a un cutover istantaneo di tutte le connessioni. Controllare i log del master e le richieste reali a `/health` e `/payments` attraverso il proxy, verificando la versione attesa. Il solo exit code del comando di reload non è prova che il nuovo routing sia operativo. Se test, reload o verifica del routing falliscono, ripristinare il file precedente, verificare e ricaricare la configurazione precedente e confermare la risposta della Blue. Non arrestare la release precedente finché esistono route verso di essa o richieste in corso. Per la demo mantenerla in esecuzione anche dopo lo switch, per rendere possibile il rollback.

Nginx risolve i nomi dei servizi Compose durante il caricamento della configurazione statica; una ricreazione di un container può modificarne l'IP. Non inserire upstream verso una candidata non avviata. Dopo ricreazione di un servizio attualmente referenziato, verificarne readiness e riapplicare/reload della configurazione in modo controllato per risolvere di nuovo il nome; non promettere failover automatico o DNS dinamico. La strategia demo non richiede moduli Nginx Plus.

```mermaid
sequenceDiagram
    participant P as Provider
    participant D as Docker Compose
    participant B as Blue v1
    participant G as Green v2 (Embedded Gate)
    participant N as Nginx
    participant C as Order Service

    C->>N: POST /payments
    N->>B: POST /payments
    P->>D: up --no-deps payment-v2
    D->>G: startup

    alt Gate fallisce
        G-->>D: exit non zero
        C->>N: POST /payments
        N->>B: POST /payments
    else Gate riesce
        G-->>P: readiness + smoke test
        P->>N: nginx -t / reload dopo verifica

        alt compatibile / migrazione completata
            C->>N: POST /payments
            N->>G: POST /payments
        else breaking / migrazione non completata
            C->>N: POST /payments
            N->>B: POST /payments
            C->>N: POST /v2/payments (client migrato)
            N->>G: POST /payments
        end
    end
```

## 15. D-119 – Rollback e continuità

D-35 conserva tutte le release autorizzate: il rollback non richiede proposta, nuova attestazione o modifica della Current Baseline. Distinguere rollback operativo da rollback delle decisioni blockchain (non previsto).

| Caso | Procedura |
|---|---|
| Blue ancora in esecuzione e pronta | Ripristinare le route precedenti tramite test/reload Nginx e confermare risposta; nessun nuovo startup. |
| Blue arrestata | Avviare la sua immagine/configurazione senza interrompere Green; Gate ripete la verifica. Solo con readiness positiva ripristinare il routing. |
| RPC indisponibile e Blue arrestata | Nuovo startup bloccato; non instradare verso Blue non pronta. |
| RPC indisponibile ma Blue ancora operativa | Può continuare a servire traffico; nessun recheck continuo. |
| Green breaking e Consumer già migrati | Non rimappare indiscriminatamente il percorso v2 su un contratto v1 incompatibile; coordinare migrazione inversa o sospensione della route interessata. |

Rollback del default solo se i Consumer che lo utilizzano sono compatibili con la release di destinazione. Conservare configurazione, immagini per tag non sovrascritti/digest, ABI e identità del deployment. Se si decide di fermare una release, eliminare prima le route ad essa associate e attendere la conclusione delle richieste; il prototipo non richiede lo spegnimento della Blue dopo lo switch. Nessun rollback automatico delle transazioni applicative, database di business o migrazioni irreversibili: Payment e Order della demo sono servizi simulati con comportamento deterministico, senza pagamenti reali o migrazioni di dati persistenti tra release.

Esempio: v2 è l'ultima approvata, v1 torna a essere operativa. La Current Baseline resta v2 e la candidata successiva deve essere v3; le autorizzazioni v1 e v2 sono entrambe conservate. Non utilizzare Git main come rappresentazione della release effettivamente in servizio. Non esiste un campo di deployment attivo nello smart contract o in SQLite.

## 16. D-120 – Modello fiduciario, sicurezza e osservabilità

Il sistema assume che le organizzazioni del consorzio adottino correttamente il protocollo di deployment concordato e integrino il Deployment Gate nelle proprie infrastrutture. Il controllo garantisce, sotto tale assunzione e con RPC/configurazione corretti, la corrispondenza tra il contratto OpenAPI generato all'avvio e una release autorizzata on-chain. La verifica del comportamento interno del codice eseguibile e il contrasto a manomissioni intenzionali dell'infrastruttura non rientrano nel perimetro del prototipo.

La governance indipendente non è sinonimo di un ambiente applicativo totalmente ostile. Nginx e la procedura del Provider non attribuiscono fiducia supplementare a GitHub o al backend. Configurazioni, manifest, ABI e immagini devono essere distribuiti correttamente; nessuna chiave privata nel Gate o nel proxy, nessun segreto del backend copiato nelle immagini dei servizi. HTTP su localhost/rete demo è ammesso; in un ambiente operativo proteggere l'accesso RPC e le comunicazioni di servizio mediante configurazioni di rete e TLS adeguate. La rete Hardhat locale non rappresenta una rete consortile realmente distribuita.

### Log strutturati

Il Gate registra almeno un esito conclusivo per tentativo di startup (salvo arresti imprevisti del processo), con UTC, deploymentId, chainId, governanceAddress, apiId, apiName, versione, runtimeHash quando calcolato, esito e codice d'errore eventuale. Distinguere `AUTHORIZED`, `DENIED`, `ERROR`. Una risposta false è una negazione della tripla; un errore RPC non è un rigetto di governance. Non loggare credenziali RPC o payload con segreti.

```json
{
  "event": "DEPLOYMENT_AUTHORIZATION",
  "deploymentId": "550e8400-e29b-41d4-a716-446655440000",
  "apiName": "payment-api",
  "version": "2",
  "runtimeHash": "0x...",
  "chainId": "31337",
  "result": "DENIED",
  "errorCode": "RELEASE_NOT_AUTHORIZED"
}
```

Log di esempio abbreviato; in implementazione gli identificatori/hash devono essere completi. Registrare, in eventi distinti, startup riuscito, readiness e fallimenti operativi successivi alla verifica; `AUTHORIZED` non equivale a `READY`. I log Docker e Nginx costituiscono evidenza operativa locale; non sono un audit immutabile on-chain e non richiedono nuove tabelle SQLite. Per lo switch annotare versione precedente e destinazione, esito readiness, configurazione selezionata e verifica HTTP. Conservare i log dei test prima di rimuovere i container. Non introdurre uno stack di monitoring aggiuntivo.

## 17. D-121 – Scenario dimostrativo

Il Provider (Organizzazione A) sviluppa Payment Service. Il Consumer (Organizzazione B) esegue Order Service e invia richieste a Payment attraverso Nginx. Il Consorzio registra la baseline v1 e l'unico Consumer avente diritto per questa API. Le organizzazioni usano wallet distinti; il backend usa la sola chiave notarile operativa.

Per rendere riproducibile il confronto dimostrativo, utilizzare modelli di richiesta con proprietà aggiuntive vietate (`additionalProperties: false`) in tutte le release e mantenere stabile il resto della specifica. La variante v2b aggiunge una proprietà opzionale con comportamento predefinito coerente con v1. Verificare mediante una fixture del Compatibility Checker che le differenze effettivamente generate siano riconosciute dal catalogo approvato. Non assumere il Fast-Track sulla base della sola opzionalità del campo.

### Contratti applicativi minimi

`POST /payments` v1: `orderId` intero e `amount` numero, entrambi obbligatori. Risposta dimostrativa HTTP 200 stabile con esito del pagamento simulato. v2a aggiunge `currency` obbligatoria (BC-09), a parità delle altre condizioni; non usare un'operazione reale di pagamento.

```json
{"orderId":123,"amount":59.90}
```

```json
{"orderId":123,"amount":59.90,"currency":"EUR"}
```

Per il secondo tentativo v2b rendere `currency` opzionale, preservare la semantica delle richieste precedenti (default coerente EUR) e mantenere stabile il resto dello schema. Applicare le precondizioni NBC-05: se l'aggiunta restringe valori precedentemente ammessi o altre differenze non sono classificabili, l'analisi non deve essere dichiarata compatibile arbitrariamente. Verificare con i test del Checker lo schema concreto; la variante Fast-Track vale solo se il risultato autorizzato è `hasBreaking=false`. Se il risultato richiede revisione, completare la finestra e finalizzare prima del rilascio. Non cambiare le regole del Checker per adattarlo alla demo.

### Scenario A – Rigetto e continuità

1. Preparare e registrare v1, iscrivere il Consumer e avviare payment-v1 con Gate positivo; avviare Nginx con routing Blue.
2. Iniziare un flusso di richieste sequenziali/concorrenza controllata alla route `/payments` del proxy, usando payload v1. Registrare status e contenuto atteso, latenza e versione osservata (readiness/log della release).
3. Caricare v2a dichiarando versione 2; verificare report e attestazione; presentare proposta. Il flag true apre la finestra. Tentare lo startup di v2a Pending: deve fallire, senza cambiare Nginx.
4. Verificare PR e opening notification; il Consumer si oppone. Soglia assoluta per N=1: 1. Il reminder non deve essere inviato a chi ha già presentato opposizione. Dopo 120 s demo (o avanzamento controllato del tempo Hardhat) finalizzare Rejected mediante transazione permissionless. Il Notifier chiude la PR senza merge; il risultato Git non è prerequisito del Gate.
5. Tentare nuovamente startup v2a Rejected; verificare exit non zero e assenza di readiness. Continuare richieste a v1 prima, durante e dopo il tentativo fallito, senza cambiare routing o ricreare v1.

### Scenario B – Approvazione e Blue-Green

1. Ripresentare versione 2 con v2b, nuova analisi, nuovo nonce e nuovo proposalId. Usare l'effettivo esito del Checker (Fast-Track quando compatibile, altrimenti finestra e finalizzazione).
2. Dopo approvazione avviare Green; verificare hash, readiness e smoke test con payload vecchio e nuovo. v1 continua a ricevere traffico.
3. Per la variante retrocompatibile effettuare switch del default su v2 tramite Nginx, mantenere route v1 e verificare risposte prima/durante/dopo il reload. Per una variante breaking approvata per silenzio-assenso mantenere il default v1 e aggiungere route v2 per migrazione esplicita.
4. Dimostrare rollback del routing alla v1 pronta. Dimostrare separatamente che un riavvio di v1 con blockchain disponibile passa il Gate pur avendo baseline v2. Non modificare la Current Baseline.

### Scenario C – Fail-Closed e indipendenza

Avviare una release autorizzata e pronta. Rendere irraggiungibile l'RPC per un nuovo startup (ad esempio usare un endpoint RPC non raggiungibile nella configurazione di prova della candidata). Tentare avvio: deve fallire, mentre la release già in esecuzione risponde attraverso Nginx. Verificare separatamente il guasto del nodo effettivo senza ricreare i servizi: lo startup deve fallire e la business logic già operativa continua. Ripristinare la rete senza modificare autorizzazioni. Non resettare Hardhat come sostituto della simulazione di indisponibilità; un reset è un caso distinto. Con backend/GitHub/SMTP indisponibili ma RPC valido, una release autorizzata deve poter avviarsi.

## 18. Matrice di test e requisiti

| Livello | Test | Risultato atteso |
|---|---|---|
| pytest config | address zero, slug invalido, versione zero/negativa/malformata, overflow uint256, max valido, campi mancanti | Rifiuto input invalido; precisione esatta |
| pytest identity | confronto apiId Python/Solidity/TypeScript per slug validi, provider diversi | Stessa codifica ABI e Keccak |
| pytest schema | router registrati, cache obsoleta invalidata, health esclusa, schema stabile, metadata alterati | Hash runtime corretto o blocco |
| pytest canonicalization | golden tests D-13, YAML/JSON upload vs oggetto runtime, `$ref` invalido, schema fuori profilo, UTF-8 | Stessi byte per contenuto canonico identico; errore non autorizza |
| pytest RPC adapter | chain ID errato, codice vuoto, receipt assente o fallito, blocco/tx discordanti, timeout, revert, risposta non bool | Fail-Closed, codice di errore coerente |
| pytest guard | true, false, errore, budget esaurito, risultato tardivo | Solo true verificato entro il budget autorizza |
| pytest lifespan | errore prima del yield, risorse rilasciate, readiness non impostata | Nessuna disponibilità applicativa |
| Hardhat + web3.py | bootstrap, Pending, Rejected, Approved, hash errato, API/versione errati, autorizzazione storica | Risposta esatta per tripla; nessuna transazione del Gate |
| Hardhat + web3.py | policy aggiornata, chiave notarile ruotata/revocata dopo approvazione | Autorizzazioni persistenti non invalidate |
| Hardhat + web3.py | reset e nuovi riferimenti, manifest discordante | Blocco in caso di incoerenza rilevata |
| Docker startup | v2 non autorizzata e RPC irraggiungibile, exit code e logs | Container non pronto, v1 invariata |
| Nginx | config con upstream assente, errore di sintassi, reload non riuscito | Nessuno switch operativo; ripristino configurazione |
| Nginx | switch valido, route versionate, richieste in corso, rollback | Instradamento atteso, nessun retry automatico verso altra release |
| Nginx | ricreazione della candidata, nuovo IP | Rilettura controllata della configurazione prima di usarla |
| E2E | Approval con GitHub non sincronizzato o backend indisponibile | Startup indipendente se tripla verificata |
| E2E | Proposta breaking approvata, client non migrato | Default v1 invariato; v2 solo esplicita |
| E2E | Rigetto, tentativo fallito e successivo riavvio autorizzato | NFR-05 verificato, rollback non modifica baseline |

Per test automatici del lifespan usare un client di test che esegua effettivamente startup/shutdown (ad es. TestClient come context manager); verificare il codice di uscita con processo Uvicorn reale in integrazione. Per Nginx non basta il test sintattico: verificare route, richieste in corso, versione di risposta e mancato inoltro alla candidata fallita. Testare con immagini e configurazione definitive, non con una copia statica del file OpenAPI.

| Requisito | Verifica |
|---|---|
| NFR-01 | Dopo registrazione, alterare un elemento della specifica runtime senza autorizzare il nuovo hash; startup fallisce. Mantenere anche i test di integrità degli artefatti e firma già previsti. |
| NFR-05 | Eseguire richieste ripetute alla stessa route v1 attraverso Nginx prima, durante e dopo il tentativo fallito di avvio v2. Conteggiare richieste inviate e risposte HTTP/applicative valide; target 100% nel test controllato, senza interrompere v1. |
| NFR-09 | Rendere impossibile la verifica RPC per un nuovo startup; osservare exit non zero e mancata readiness, mentre la release già in esecuzione continua a servire richieste. |

Registrare il numero di richieste, intervalli temporali, payload, expected status/body, versione servita, errori e latenza. Percentuale di successo = risposte valide / richieste inviate × 100, distinguere timeout e errori di trasporto; non eliminare dal denominatore le richieste fallite. Usare pagamenti simulati ripetibili. La verifica NFR-05 riguarda un tentativo fallito di avviare una candidata, non una dimostrazione di disponibilità assoluta anche durante guasti del proxy, dell'host o dell'applicazione. Il test di switch riuscito è un test operativo complementare, non una nuova soglia NFR.

## 19. Benchmark dello startup

| Misura | Perimetro |
|---|---|
| Generazione OpenAPI | Tempo di `app.openapi()` da cache invalidata |
| Validazione e canonicalizzazione | Validazione profilo + serializzazione canonica |
| SHA-256 | Calcolo sui byte canonici |
| RPC | Latenza delle singole letture e totale verifica contesto/autorizzazione |
| Gate end-to-end | Dall'inizio del controllo all'esito |
| Startup container | Dall'avvio al readiness HTTP positiva o alla terminazione |
| Continuità | Rapporto successo e latenza richieste alla Blue durante startup fallito |
| Switch/rollback | Tempo di reload e conferma effettiva del routing; eventuali errori in transito |

Usare timer monotoni per durate locali e registrare dimensione della specifica, configurazione software/host e stato EVM. Ripetere su release autorizzate e negate, specifiche di dimensione nota e RPC locale; riportare distribuzione, media, mediana, p95 e campioni. Separare tempi Docker build/pull da startup. Non attribuire gas di una transazione al Gate; misurare latenza RPC e numero delle chiamate. Non estendere il requisito NFR-06 del Compatibility Checker al Gate e non inventare soglie o dati. Nessuna misurazione applicativa eseguita in fase documentale.

## 20. Invarianti e conclusione dell'Interface Design

- La blockchain rimane fonte autorevole delle autorizzazioni; il Gate usa esclusivamente la tripla esatta e non modifica lo stato on-chain.
- Il Gate verifica a ogni startup l'istanza applicativa e il contesto configurato; soltanto un true valido consente lo startup. Il Gate non richiede la disponibilità di backend/SQLite/GitHub/SMTP.
- Canonicalizzazione e SHA-256 sono identici a quelli del backend (D-07–D-13). Il Gate non accetta un file approvato come sostituto della specifica runtime.
- Nessuna route operativa nuova verso una release prima di startup verificato e readiness; Nginx non determina la governance e non implementa failover tra versioni.
- Un avvio fallito della candidata non modifica il routing o arresta la precedente. La coesistenza consente migrazione esplicita per breaking changes e rollback controllato.
- Il rollback non altera Current Baseline, proposte o autorizzazioni. La riattivazione di un container fermo richiede nuova verifica.
- Le garanzie valgono per il protocollo di deployment concordato e il modello cooperativo; non certificano la correttezza dell'eseguibile o la disponibilità assoluta.

Le decisioni D-107–D-121 completano il perimetro progettuale previsto. Con l'approvazione del documento e degli allineamenti, i dieci documenti dell'Interface Design coprono D-01–D-121. Restano attività implementative, non decisioni di governance aggiuntive: packaging dei package condivisi, ABI e manifest dal deployment reale, pin dell'immagine Nginx e delle dipendenze, Dockerfile/Compose effettivi, router dimostrativi, golden tests, test unitari, integrazione e benchmark. Nessuna modifica a strutture EIP-712, Solidity ABI, schema SQLite, catalogo REST o policy di compatibilità è richiesta.

## 21. Riferimenti tecnici e stato delle verifiche

- [FastAPI – Lifespan](https://fastapi.tiangolo.com/advanced/events/) e [OpenAPI customization/cache](https://fastapi.tiangolo.com/how-to/extending-openapi/): ciclo di startup e generazione dello schema.
- [Uvicorn – Settings](https://www.uvicorn.org/settings/): workers e lifespan.
- [Docker Compose – Networking](https://docs.docker.com/compose/how-tos/networking/) e [Services](https://docs.docker.com/reference/compose-file/services/): risoluzione dei nomi e healthcheck.
- [Nginx – Controlling nginx](https://nginx.org/en/docs/control.html) e [Command-line parameters](https://nginx.org/en/docs/switches.html): test e reload della configurazione.
- [Nginx – proxy module](https://nginx.org/en/docs/http/ngx_http_proxy_module.html): proxy_pass, URI e proxy_next_upstream.

I riferimenti esterni supportano le funzionalità tecniche generali, non attestano un'implementazione di ContractChain. Verificare le esatte API e le versioni fissate durante l'implementazione. Il documento e i diagrammi PlantUML sono specifiche; lo stato delle verifiche locali dei frammenti è riportato nel registro di consegna. Non sono stati eseguiti test EVM, Docker o benchmark end-to-end in questa fase.
