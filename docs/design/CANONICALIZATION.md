# Canonicalizzazione OpenAPI e integrità degli artefatti

## 1. Obiettivo e perimetro

Il backend e il Deployment Gate devono ottenere lo stesso `openApiHash` dalla specifica caricata dal Provider e da quella generata dal microservizio a runtime, quando entrambe hanno la stessa rappresentazione canonica. Il documento definisce anche i byte su cui calcolare `reportHash`. Identità dell’API, versione approvata e selezione della baseline seguono D-01–D-06. [API Identity & Versioning](API_IDENTITY.md)

## 2. Decisioni implementative

**D-07 – OpenAPI Version Support.** ContractChain accetta esclusivamente OpenAPI 3.1.x. Swagger 2.0, OpenAPI 3.0.x e le altre versioni sono fuori perimetro. Il sistema rifiuta questi input senza convertirli. Il campo `openapi` identifica la versione dello standard. Il campo `info.version` fa parte dei metadati della specifica. Per il versionamento applicativo fa fede la versione approvata on-chain.

**D-08 – Supported Input Formats.** Sono ammessi YAML (`.yaml`, `.yml`) e JSON (`.json`) in UTF-8. PyYAML per YAML e la libreria standard Python `json` per JSON devono produrre lo stesso modello in memoria: oggetti con chiavi stringa, array, stringhe, numeri finiti, booleani e `null`. Il parsing deve essere sicuro e rilevare le chiavi duplicate a ogni livello, prima che la costruzione dell’oggetto possa sovrascrivere un valore. Il successo del parsing consente di iniziare la validazione.

**D-09 – Canonicalization Algorithm.** Il parser YAML richiede una configurazione esplicita compatibile con il modello JSON. Le date senza virgolette e gli scalari testuali `on`, `off`, `yes`, `no` rimangono stringhe. Gli scalari senza virgolette `true` e `false` sono booleani. I numeri non finiti, inclusi NaN e Infinity, i set YAML, i valori binari e le chiavi diverse da stringhe devono essere rifiutati. Lo stesso vale per ogni valore la cui conversione in JSON altererebbe il significato. La canonicalizzazione non applica coercizioni per rendere questi valori serializzabili.

Il riferimento implementativo preliminare è `json.dumps` con `sort_keys=True`, `separators=(",", ":")`, `ensure_ascii=False` e `allow_nan=False`. Le chiavi degli oggetti sono ordinate lessicograficamente a ogni livello. I commenti YAML scompaiono nel parsing, mentre la serializzazione elimina indentazione e spazi di formattazione. Conserva l’ordine degli array, il contenuto delle stringhe, inclusi gli spazi significativi, e tutti i campi della specifica, compresi descrizioni, metadati ed estensioni. Il testo JSON risultante viene codificato direttamente in UTF-8.

La garanzia riguarda l’equivalenza di rappresentazione nel modello supportato. La semantica generale di OpenAPI va oltre questo confronto. La procedura non implementa integralmente RFC 8785 (JSON Canonicalization Scheme): per esempio, `1` e `1.0` possono produrre byte differenti. La compatibilità resta responsabilità del Compatibility Checker.

Il parsing dei valori numerici deve evitare conversioni silenziose con perdita di precisione o significato. I valori interi sono conservati mediante int Python. Per i valori decimali, verificare la rappresentabilità nel modello numerico adottato prima della serializzazione canonica. Rifiutare i valori non finiti e quelli per i quali il parsing o la serializzazione producono una perdita del valore numerico originario. La configurazione concreta dei parser JSON e YAML deve applicare la stessa regola.

**D-10 – Reference Management.** La specifica deve essere autocontenuta. Sono ammessi riferimenti interni tramite `$ref` e JSON Pointer, per esempio `#/components/schemas/Ordine`. Si controllano sintassi del puntatore ed esistenza della destinazione nel documento. Riferimenti a file esterni o risorse remote, `$dynamicRef` e modifiche dell’URI di base tramite `$id` sono fuori perimetro. Validazione e risoluzione operano senza accessi esterni. La canonicalizzazione conserva il riferimento e include l’intero documento, anche `components`, nell’hash. Il Checker può seguire i puntatori interni necessari all’analisi evitando espansioni ricorsive incontrollate.

**D-11 – Document Validation.** Si distinguono tre livelli. La *Parsing Validation* verifica sintassi, unicità delle chiavi e conformità al modello dati. La *OpenAPI Validation* usa la dipendenza concordata `openapi-spec-validator` per verificare la conformità a OpenAPI 3.1. La *ContractChain Validation* applica i controlli specifici del prototipo, compresi quelli sui riferimenti. Le restrizioni che impediscono accessi esterni si verificano **prima** di qualsiasi operazione del validatore che potrebbe risolvere riferimenti. Tutta la validazione avviene offline. Per un documento ammesso, una differenza rilevata ma fuori catalogo è classificabile come `UNKNOWN` secondo D-19.

**D-12 – Artifact Hashing.** Le impronte sono definite sui byte canonici:

- `openApiHash = SHA256(Canonicalize(OpenAPI))`
- `reportHash = SHA256(Canonicalize(CompatibilityReport))`

Per la specifica si usa l’output UTF-8 di D-09. Anche il Compatibility Report è serializzato in JSON deterministico. Ciascun digest è calcolato sul contenuto dell’artefatto escluso il valore del digest stesso. Il report prodotto è conservato immutato. Una modifica dà origine a un nuovo artefatto con la relativa impronta. Keccak-256 mantiene la funzione stabilita da D-02 per `apiId = keccak256(abi.encode(providerAddress, apiName))`. SHA-256 verifica l’integrità di specifiche e report.

|  Contesto  |                       Rappresentazione di `openApiHash` e `reportHash`                      |
|------------|---------------------------------------------------------------------------------------------|
|   Python   |                                  `bytes` di lunghezza 32.                                   |
|  REST API  |             Stringa con prefisso `0x` seguito da 64 cifre esadecimali minuscole.            |
| TypeScript | Tipo compatibile con `0x${string}` e verifica a runtime di prefisso, lunghezza e caratteri. |
|   SQLite   |                    Stringa esadecimale in formato uniforme e minuscolo.                     |
|  Solidity  |                                        `bytes32`.                                           |

**D-13 – Shared Canonicalization Library.** Backend e Deployment Gate usano la stessa implementazione Python di canonicalizzazione e hashing, distribuita nella stessa versione in entrambi gli ambienti. Il package è indipendente da FastAPI e dalla blockchain ed è utilizzato direttamente dai due processi, senza un microservizio dedicato.

## 3. Motivazioni

L’ordinamento delle chiavi e il parsing comune rendono riproducibile il confronto tra upload YAML e output JSON del microservizio. Conservare descrizioni, estensioni e schemi in `components` rende rilevabili anche le modifiche a queste parti dell’artefatto. Il rifiuto dei duplicati evita che due lettori selezionino valori diversi. I riferimenti locali mantengono l’hash indipendente dal filesystem e dalla rete, evitano accessi a risorse indicate dall’input e semplificano l’elaborazione degli schemi ricorsivi.

## 4. Pipeline

1. Decodificare l’input in UTF-8 ed eseguire il parsing sicuro. Rilevare duplicati e valori non rappresentabili prima di perdere informazione.
2. Verificare la versione dello standard e controllare i riferimenti prima di attivare operazioni di risoluzione.
3. Validare il documento OpenAPI offline e completare i controlli ContractChain, inclusa la validità dei puntatori interni. Solo il superamento di tutti i controlli ammette il documento.
4. Serializzare l’intera specifica secondo D-09, codificare in UTF-8 e calcolare `openApiHash`.
5. Nel flusso di proposta, confrontare la candidata con l’ultima baseline approvata on-chain. A conclusione dell’analisi, serializzare il report, calcolare `reportHash` e conservare l’artefatto corrispondente. A elaborazione riuscita, anche un report con modifiche `UNKNOWN` è attestabile. La politica richiede in quel caso la finestra di opposizione.

## 5. Esempi di equivalenza e differenza

Questi due documenti hanno gli stessi byte canonici.

```yaml
openapi: 3.1.0
paths: {}  # Nessun percorso esposto
info:
  version: "1"
  title: Città
```

```json
{"info": {"title": "Città", "version": "1"}, "paths": {}, "openapi": "3.1.0"}
```

Il risultato è la seguente riga JSON, codificata in UTF-8 senza aggiungere il ritorno a capo del blocco illustrativo:

```json
{"info":{"title":"Città","version":"1"},"openapi":"3.1.0","paths":{}}
```

I 70 byte producono `openApiHash` pari a `0x44e2df73a65f61c6e09ffe4b7ef1a722c7ff48de7a806b0256e9ddbc0867813a`.

Cambiare il titolo da `Città` a `Città estesa` cambia i byte. Anche invertire gli elementi di un array, per esempio da `["a","b"]` a `["b","a"]` in un’estensione, cambia l’impronta. Nessuna delle due differenze, da sola, determina una breaking change.

## 6. Errori e casi non supportati

|                      Esito                       |                    Conseguenza per il workflow                      |
|--------------------------------------------------|---------------------------------------------------------------------|
| Documenti ammessi, politica favorevole al fast-track | L’analisi conclusa con successo può produrre un’attestazione con `hasBreaking=false`, soggetta ai controlli di governance. |
| Documenti ammessi, politica che richiede revisione | Una modifica `BREAKING`, una `UNKNOWN` o una modifica strutturale retrocompatibile soggetta a Strict comporta `hasBreaking=true`. Dopo un’analisi completa è possibile la notarizzazione per la finestra di opposizione. |
|              Specifica invalida                  | Un errore di sintassi, una chiave duplicata o una violazione OpenAPI interrompe il flusso. Il sistema non classifica l’errore come breaking change.                                           |
| Caratteristica vietata dal profilo di input | Una versione fuori perimetro, un tipo YAML escluso o un riferimento esterno impedisce l’ammissione. Nessun esito di compatibilità. |
|         Errore di elaborazione o analisi         | Un errore di validazione tecnica, canonicalizzazione, hashing o analisi interrompe il flusso senza attribuire un valore di compatibilità.                                                        |

Per documenti invalidi, caratteristiche vietate dal profilo di input ed errori non si produce alcuna attestazione notarile utilizzabile per creare una proposta. Un’analisi incompleta non abilita il fast-track.

## 7. Invarianti

- Gli stessi dati supportati, con la stessa rappresentazione canonica, producono gli stessi byte e lo stesso SHA-256 in backend e Gate.
- Il calcolo include ogni campo del documento OpenAPI e conserva i riferimenti interni senza espanderli.
- Il report conservato deve consentire di ricalcolare il `reportHash` associato a quella analisi.
- Una differenza di hash segnala una differenza dell’artefatto. La decisione di compatibilità richiede il confronto del Checker. Una modifica `UNKNOWN` in un’analisi conclusa richiede revisione; un errore tecnico impedisce di emettere un booleano attestabile.

## 8. Organizzazione preliminare del package condiviso

Struttura prevista per la fase implementativa:

```text
shared/
└── contractchain_openapi/
    ├── __init__.py
    ├── parser.py
    ├── validator.py
    ├── canonicalizer.py
    └── hashing.py
```

`parser.py` legge YAML e JSON con le regole di D-08 e D-09. `validator.py` coordina validazione OpenAPI offline e restrizioni applicative. `canonicalizer.py` produce i byte canonici. `hashing.py` calcola SHA-256.

## 9. Scenari di testing e golden tests

I golden tests assoceranno ogni input di riferimento ai **byte canonici e al digest attesi**, fissati come valori di confronto. Gli stessi vettori saranno eseguiti su Windows e in Docker Linux. Il primo vettore è l’esempio della sezione 5.

|                               Scenario                           |             Risultato da verificare                   |
|------------------------------------------------------------------|-------------------------------------------------------|
| YAML e JSON equivalenti, chiavi annidate riordinate, commenti, formattazione e caratteri Unicode | Entrambi gli input riproducono esattamente i byte e il digest del vettore. |
| Data senza virgolette, `on/off/yes/no`, `true/false` e stringa quotata `"true"` | Date e valori testuali restano stringhe. I booleani restano distinti dalle stringhe. |
| Chiave duplicata anche annidata, chiave non stringa, numero non finito, set o binario YAML | Interruzione prima dell’hashing. I duplicati sono rilevati in entrambi i formati. |
| Puntatore interno valido, destinazione assente, riferimento esterno, schema autoreferenziale | Riferimento valido preservato, destinazione assente rilevata, riferimento esterno bloccato senza accessi, nessuna espansione incontrollata. |
| Array riordinato, descrizione modificata o modifica in `components` a parità di `$ref` | I byte e il digest riflettono la modifica. Il vettore numerico distingue anche `1` da `1.0`. |
| Report conservato e copia con contenuto modificato | Il primo riproduce il digest atteso, la copia ha una propria impronta. |
| Analisi conclusa con una modifica `UNKNOWN` | Report attestabile con `hasBreaking=true` e finestra di opposizione. |
| Input invalido o vietato, errore tecnico o analisi interrotta | Nessun booleano attestabile e nessuna attestazione utilizzabile. |
| Numeri decimali ad alta precisione, overflow e underflow | Rifiuto dei valori che non possono essere serializzati senza perdita del valore numerico; nessuna conversione silenziosa. |

## 10. Implicazioni per gli altri componenti

Il backend usa il package per le specifiche caricate e fornisce al Notary Engine le impronte e l’esito di politica dopo un’analisi conclusa, anche in presenza di modifiche `UNKNOWN`. Al bootstrap la prima specifica segue validazione, canonicalizzazione e SHA-256 prima della registrazione amministrativa. Il Governance Smart Contract continua a verificare versione e hash della baseline corrente anche nel fast-track.

Gli endpoint REST di recupero degli artefatti definiti in D-69 di [REST_API.md](REST_API.md) restituiscono i byte canonici originariamente conservati dopo averne verificato l'integrità mediante SHA-256. I modelli REST e le convenzioni di serializzazione delle risposte applicative non devono alterare la rappresentazione canonica degli artefatti né i relativi digest.

D-82 di [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) conserva nel filesystem soltanto i byte canonici immutabili delle specifiche e dei report. SQLite registra hash, tipo, dimensione e percorso relativo; il riferimento è deduplicato per ambiente, tipo e SHA-256. Gli upload originali YAML/JSON non devono essere conservati. La pubblicazione atomica dei file precede il commit dei riferimenti SQLite; il recupero verifica i byte effettivi. L'impronta dei byte originali usata per l'idempotenza REST rimane distinta dal digest canonico.

La copia JSON indentata pubblicata su GitHub secondo D-94 di [GIT_NOTIFIER.md](GIT_NOTIFIER.md) è una rappresentazione di consultazione. Il Git Publisher verifica che la ricanonicalizzazione della copia riproduca il digest SHA-256 della specifica originale; il file Git leggibile non sostituisce i byte canonici conservati nel filesystem e restituiti dagli endpoint D-69. Non modificare la canonicalizzazione per adattarla al diff GitHub.

L'Embedded Deployment Gate applica lo stesso package e le stesse versioni delle dipendenze del backend alla specifica generata dall'istanza FastAPI effettivamente da avviare, tramite `app.openapi()` dopo la registrazione dei router. Invalida l'eventuale cache OpenAPI obsoleta prima del controllo, valida l'oggetto runtime secondo il profilo e canonicalizza senza mutare i contenuti. Gli endpoint infrastrutturali come `/health` sono esclusi dallo schema; non vengono esclusi endpoint applicativi. I prefissi di routing Nginx sono alias infrastrutturali e non modificano i path interni governati. Il Gate calcola SHA-256 e verifica on-chain l'autorizzazione della tripla `(apiId, version, runtimeHash)` anche per versioni approvate precedenti alla baseline corrente. Se la specifica è invalida, l'hash non coincide o la verifica è impossibile, il Gate impedisce lo startup. [Deployment Gate](DEPLOYMENT_GATE.md), D-108–D-115 e D-118.

## 11. Limiti e decisioni rinviate

- Il profilo JSON deterministico lascia distinti alcuni valori numericamente equivalenti. In fase implementativa andranno verificati i casi limite di precisione, evitando conversioni con perdita di significato.
- La struttura del report, le strategie, la classificazione delle breaking changes e il trattamento distinto di modifiche non classificabili ed errori spettano a [COMPATIBILITY_CHECKER.md](COMPATIBILITY_CHECKER.md). La codifica e i campi dell’attestazione spettano a [ATTESTATION.md](ATTESTATION.md).
- L'organizzazione del package condiviso e il suo utilizzo nell'Embedded Gate sono definiti in D-108 e D-111 di [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md). Packaging effettivo, installazione nelle immagini, interfacce Python definitive, configurazione concreta di PyYAML e del validatore offline e verifica dei golden tests restano attività implementative. La normalizzazione di `apiName`, definita in D-48 di [SMART_CONTRACT_INTERFACES.md](SMART_CONTRACT_INTERFACES.md), rimane distinta dalla canonicalizzazione dei documenti OpenAPI.
