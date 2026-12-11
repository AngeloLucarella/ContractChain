# Compatibility Checker

## 1. Obiettivo e perimetro

Il Checker risponde a due domande. Quali differenze tra la baseline e la candidata possono incidere sui Consumer esistenti? La politica autorizzata consente di proporre il Fast-Track? La prima risposta riguarda le singole modifiche. La seconda riguarda l’intera proposta ed è utilizzabile solo dopo un’analisi conclusa con successo.

Il confronto è statico, nella direzione **Baseline → Candidate**, tra due specifiche OpenAPI 3.1.x ammesse dal profilo ContractChain. Per le richieste, la candidata dovrebbe accettare tutte le richieste valide per la baseline. Per le risposte, ciò che la candidata può restituire dovrebbe rispettare le garanzie dichiarate dalla baseline. Il bootstrap della versione 1 resta la procedura amministrativa prevista da D-04. [API Identity & Versioning](API_IDENTITY.md) · [Canonicalizzazione e integrità](CANONICALIZATION.md)

## 2. Decisioni implementative D-14–D-23

| Decisione | Applicazione nel prototipo |
|---|---|
| D-14 – Compatibility Analysis Model | Static Backward Compatibility Analysis rispetto all’ultima versione approvata on-chain per lo stesso `apiId`. A parità di artefatti, strategia e versione della politica, l’analisi è deterministica. |
| D-15 – Concrete Compatibility Strategies | Due strategie condividono il confronto tecnico. Il consorzio autorizza nel Governance Smart Contract una politica globale identificata da strategia e versione incrementale (D-34). |
| D-16 – Supported Breaking Changes | Il catalogo iniziale comprende BC-01–BC-20, con regole distinte per operazioni, input e output. |
| D-17 – Supported Non-Breaking Changes | NBC-01–NBC-12 richiedono la verifica delle precondizioni nel contesto effettivo. |
| D-18 – Reference Resolution | Il resolver segue soltanto JSON Pointer interni, anche annidati, tenendo distinti i due documenti. |
| D-19 – Conservative Handling of Unclassified Changes | Ogni differenza rilevante deve essere spiegata. Una differenza rilevata ma non classificabile è `UNKNOWN` e richiede la finestra temporale di opposizione. Un errore interrompe il workflow. |
| D-20 – Compatibility Report Structure | Il report è un artefatto JSON immutabile, deterministico e versionato. Registra evidenze tecniche, identificatore della strategia, versione della politica, esito e `hasBreaking`. (D-66)|
| D-21 – Determination of hasBreaking | Il flag indica se almeno una modifica richiede revisione. È utilizzabile solo per un risultato conclusivo. |
| D-22 – Strategy Interface & Internal Structure | Il livello applicativo seleziona la strategia dalla politica on-chain e la inietta nel Context. Il Context resta indipendente dalla blockchain e usa comparator, resolver, catalogo e modelli Pydantic nel backend a livelli. (D-66)|
| D-23 – Testing & Performance Benchmark | Test pytest per regole, strategie, selezione dalla politica on-chain ed errori di configurazione, con verifiche di integrazione. Benchmark del Checker e misure end-to-end secondo i requisiti approvati. |

## 3. Motivazioni

Un Consumer che invia un valore ammesso ieri può smettere di funzionare se la richiesta diventa più restrittiva. Lo stesso Consumer può fallire se riceve domani un valore che il contratto precedente non prevedeva. Questa asimmetria spiega, per esempio, il trattamento opposto dell’estensione di un enum in input e in output.

Un cambiamento può essere visibile e descritto con precisione anche quando il catalogo non consente di provarne l’impatto. Renderlo visibile nel report permette ai Consumer di esaminarlo. Se invece il confronto fallisce, manca l’evidenza su cui il Notary potrebbe basare un’attestazione.

## 4. Pipeline di analisi

1. Il livello applicativo individua l’ultima baseline approvata per il Provider dell’API (D-05) e consegna al Checker baseline e candidata, con versioni, documenti validati e hash verificati secondo D-07–D-13. La versione candidata (`candidateVersion`) è dichiarata dal Provider nella richiesta REST. Il livello applicativo verifica che coincida con l’ultima versione approvata on-chain incrementata di uno, secondo D-66 in [REST_API.md](REST_API.md). Una versione non coerente interrompe il workflow prima dell’analisi. Il livello applicativo legge identificatore della strategia e `policyVersion` dal Governance Smart Contract tramite Blockchain Adapter e web3.py, in un’unica lettura o con letture riferite allo stesso stato della blockchain (D-34). Se la lettura fallisce o la coppia non è supportata, interrompe il flusso senza fallback e senza attestazione utilizzabile. Per la coppia supportata inietta nel Checker l’implementazione Python che applica le regole della revisione autorizzata.
2. Lo Structural Comparator rileva le differenze nell’intero documento. Abbina le operazioni per `(HTTPMethod, Path)` e i parametri per `(name, in)`, dopo avere composto i parametri del Path Item con le ridefinizioni dell’operazione. La posizione in una lista di parametri non ne stabilisce l’identità.
3. Il Reference Resolver verifica gli effetti indiretti seguendo i JSON Pointer nei due documenti, compresi quelli annidati. Un identico `$ref` può puntare a due definizioni diverse. Una cache distinta per documento riusa le risoluzioni. Tenere traccia delle visite nel ramo corrente consente di distinguere un ciclo da un riuso dello stesso schema. Le viste risolte servono al confronto e preservano specifiche canoniche e hash. Nessun accesso a file esterni o rete e nessuna nuova libreria.
4. Per ciascuna differenza rilevante, applicare una regola nel contesto request o response, oppure registrarne il motivo come `UNKNOWN`. Verificare anche i cambiamenti residui dopo l’applicazione delle regole. Una regola sul contenitore assorbe solo le conseguenze della stessa modifica: la rimozione di un path copre i suoi metodi rimossi, senza nascondere una modifica indipendente altrove. Un singolo cambiamento in uno schema condiviso può invece avere effetti tecnici distinti su input e output.
5. La strategia assegna `requiresReview` alle evidenze, poi calcola contatori, `hasBreaking` e `status`. Rende stabile l’ordine delle modifiche prima della serializzazione. L’applicazione conserva il report immutato e ne calcola l’hash secondo D-12. Un fallimento di una fase impedisce la notarizzazione.

## 5. Strategy Pattern e strategie concrete

| Modifica tecnica | BackwardCompatibilityStrategy (politica iniziale) | StrictCompatibilityStrategy |
|---|---|---|
| Specifiche identiche | Fast-Track | Fast-Track |
| Solo descrizioni o metadati esplicitamente ammessi, incluso `info.version` | Fast-Track | Fast-Track |
| Strutturale, dimostrata `NON_BREAKING` | Fast-Track | Objection Window, classificazione `NON_BREAKING` |
| `BREAKING` oppure `UNKNOWN` | Objection Window | Objection Window |

La scelta tra le strategie riguarda il percorso di governance. Il comparator, il resolver e le regole tecniche sono condivisi ove possibile. Il Provider non può scegliere una strategia meno restrittiva al momento della proposta. Il Consortium Administrator aggiorna la politica globale on-chain. La configurazione iniziale è Backward, versione 1. Ogni aggiornamento effettivo incrementa la versione, anche se la strategia conserva il suo identificatore. [Governance Rules, D-34](GOVERNANCE_RULES.md)

## 6. Catalogo delle breaking changes

Tutte le righe si leggono **Baseline → Candidate**. Gli esempi isolano una differenza in specifiche valide. Per i parametri si confronta la definizione effettiva, per i body la stessa operazione e per le proprietà lo stesso contesto di schema e media type. Per le response si confronta anche lo status code. Le rimozioni di elementi dichiarati sono in parte scelte conservative sulla superficie contrattuale, anche quando uno specifico server potrebbe continuare ad accettarli.

| ID | Modifica e condizioni di applicabilità | Perché incide sul Consumer | Esempio Baseline → Candidate |
|---|---|---|---|
| BC-01 | Rimozione di un intero path dichiarato con operazioni. | Il percorso usato dal client scompare. | `/ordini` con GET e POST → path assente (un solo rilievo). |
| BC-02 | Rimozione di un metodo HTTP da un path che rimane. | L’operazione invocata scompare. | GET e POST su `/ordini` → solo GET. |
| BC-03 | Rimozione di un parametro dichiarato dall’insieme effettivo dell’operazione. | Il contratto ritira il supporto per un input nominato. | Query `lingua` presente → assente. |
| BC-04 | Aggiunta di un parametro effettivo obbligatorio. | Una chiamata prima valida può ometterlo. | Nessun header `X-Tenant` → header richiesto. |
| BC-05 | Stesso parametro da opzionale a obbligatorio. | L’omissione prima consentita diventa invalida. | Query `codice` facoltativa → richiesta. |
| BC-06 | Cambio del tipo di un parametro che esclude valori prima ammessi. | Il client può continuare a inviare quei valori. | Query `q` stringa libera → intero. |
| BC-07 | Aggiunta di un request body obbligatorio o passaggio da facoltativo a obbligatorio. | Una richiesta senza body perde validità. | Body facoltativo → `required: true`. |
| BC-08 | Rimozione dell’intero request body precedentemente supportato. | Viene meno il supporto contrattuale al payload. | POST con body JSON → nessun request body. |
| BC-09 | Aggiunta di una nuova proprietà obbligatoria nell’oggetto di richiesta. | I payload esistenti possono ometterla. | Nessun `clienteId` → nuova proprietà richiesta. |
| BC-10 | Una proprietà di richiesta già dichiarata diventa obbligatoria. | I payload che la omettevano non sono più ammessi. | `email` facoltativa → richiesta. |
| BC-11 | Rimozione di una proprietà dichiarata della richiesta. | Il Consumer perde il supporto dichiarato per quel campo. | `properties.nota` presente → assente. |
| BC-12 | Cambio incompatibile del tipo di una proprietà della richiesta. | Valori ammessi dalla baseline vengono esclusi. | `quantita` number → integer, quando 1.5 era valido. |
| BC-13 | Rimozione di almeno un valore effettivamente ammesso dall’enum della richiesta. | Il client può inviare ancora quel valore. | `[A,B]` → `[A]`. |
| BC-14 | Rimozione di un media type supportato per il request body, che rimane presente. | Il client perde un formato dichiarato per l’invio. | JSON e XML → solo JSON. |
| BC-15 | Rimozione di uno status code di successo esplicitamente supportato dall’operazione. | Il client perde una risposta di successo documentata. | Risposte 200 e 202 → solo 200. |
| BC-16 | Rimozione di una proprietà dichiarata della risposta. | Il client perde un campo documentato, anche quando era facoltativo. | `properties.totale` presente → assente. |
| BC-17 | Cambio del tipo di una proprietà che consente output fuori dal tipo precedente. | Il client può ricevere valori che non può elaborare. | `totale` integer → number che ammette 1.5. |
| BC-18 | Una proprietà obbligatoria della risposta diventa opzionale. | Il client perde la garanzia di presenza. | `id` richiesto → facoltativo. |
| BC-19 | Nuovo valore effettivamente ammesso da un enum di risposta. | Il client può ricevere un caso che non gestisce. | `[APERTO]` → `[APERTO,CHIUSO]`. |
| BC-20 | Rimozione di un media type di risposta per un codice ancora supportato. | Il client perde una rappresentazione documentata. | Risposta 200 con JSON e XML → solo XML. |

## 7. Catalogo delle non-breaking changes

Le precondizioni sono parte della regola. Occorre verificarle anche negli schemi referenziati, negli override e nei vincoli circostanti. Quando emerge una rottura dimostrabile si applica la relativa BC. Se la compatibilità non è dimostrabile con le regole disponibili, la differenza è `UNKNOWN`. Il catalogo iniziale non costituisce una prova generale di compatibilità OpenAPI o JSON Schema.

| ID | Modifica Baseline → Candidate | Precondizione per classificare NON_BREAKING |
|---|---|---|
| NBC-01 | Assente → nuovo endpoint indipendente. | Nessuna interferenza con path o operazioni esistenti, incluse sovrapposizioni con path parametrizzati. |
| NBC-02 | Es. GET → GET e POST sullo stesso endpoint. | Le operazioni preesistenti conservano parametri effettivi, input e garanzie di risposta. |
| NBC-03 | Assente → nuovo parametro opzionale. | Omettendolo, le richieste prima valide restano valide. Nessun conflitto con parametri effettivi o serializzazione. |
| NBC-04 | Parametro obbligatorio → opzionale. | Il parametro continua ad accettare gli stessi valori con la stessa serializzazione. L’omissione è lecita nel contesto OpenAPI. |
| NBC-05 | Request body con una nuova proprietà opzionale. | I vecchi payload restano ammessi, anche se contenevano già quella chiave grazie ad `additionalProperties`. |
| NBC-06 | Proprietà della richiesta obbligatoria → opzionale. | Il campo continua ad accettare i valori precedenti e gli altri vincoli non restringono i payload validi. |
| NBC-07 | Enum della richiesta `[A]` → `[A,B]`. | Tutti i valori già accettati restano accettati nel contesto effettivo. |
| NBC-08 | Assente → nuova proprietà nella response. | Le nuove risposte soddisfano la baseline. Verificare `additionalProperties` e relativi vincoli sul valore: una baseline chiusa può vietare il nuovo campo. |
| NBC-09 | Proprietà della risposta opzionale → obbligatoria. | La baseline ammetteva il campo, e tipo e valori emessi rispettano le garanzie precedenti. |
| NBC-10 | Enum della risposta `[A,B]` → `[A]`. | Ogni valore ancora emettibile è ammesso dalla baseline e le altre garanzie sono preservate. |
| NBC-11 | Cambiano descrizione, summary o metadati riconosciuti. | La modifica interessa soltanto annotazioni esplicitamente ammesse nella loro posizione. Un’omonima proprietà del payload o un’estensione arbitraria non è automaticamente descrittiva. |
| NBC-12 | Cambia il campo radice `info.version`. | Cambia il metadato della specifica. La versione applicativa resta quella della governance secondo D-03 e D-07. |

Esempio di NBC-05 non applicabile: una baseline aperta accetta `nota: 42` come proprietà aggiuntiva. Dichiarare `nota` opzionale ma di tipo stringa esclude quella richiesta. La sola opzionalità non dimostra retrocompatibilità.

## 8. Modifiche UNKNOWN ed errori

| Situazione | Evidenza e trattamento |
|---|---|
| Documento ammesso, differenza rilevata ma fuori catalogo | Registrare `UNKNOWN`, posizione e motivo. Completata la copertura, produrre il report e consentire la notarizzazione con `hasBreaking=true`. |
| Costrutto avanzato invariato | Nessun rilievo per la sola presenza se si può stabilire che il cambiamento non lo coinvolge, neppure tramite riferimenti o vincoli. Se una modifica lo coinvolge e il suo effetto non è classificabile, registrarla come `UNKNOWN`. |
| Ricorsione valida tramite riferimenti interni | Rilevare il ciclo e terminare la visita. Una modifica coinvolta che resta fuori dalla capacità delle regole è `UNKNOWN`, con motivazione. |
| Documento invalido o caratteristica vietata dal profilo di input | Interrompere il workflow. Vale anche per un puntatore invalido o esterno. Nessun risultato attestabile. |
| Errore di parsing, validazione, canonicalizzazione, hashing, resolver o elaborazione, oppure analisi interrotta | Segnalare il fallimento separatamente. Nessun booleano utilizzabile, nessuna attestazione. Un’eccezione non diventa un rilievo `UNKNOWN`. |

Esempi di differenze residue sono vincoli numerici non coperti, requisiti di autenticazione, composizioni `oneOf`/`anyOf`/`allOf`, regex, callback, webhook, serializzazione dei parametri, `readOnly`/`writeOnly` e schemi ricorsivi complessi. Conta la differenza rilevante, non il nome del costrutto. Se il comparator si interrompe prima di poter rendere conto delle differenze, l’analisi è fallita.

Nell’Optimistic Governance una proposta con `UNKNOWN` può essere approvata alla scadenza anche in assenza di opposizioni, secondo le regole on-chain. L’approvazione esprime una decisione del consorzio. La classificazione tecnica nello storico rimane `UNKNOWN`.

## 9. Modello del Compatibility Report ed esempi

| Sezione JSON | Campi e significato |
|---|---|
| `identity` | `reportVersion` identifica il formato, `apiId` l’API. |
| `baseline`, `candidate` | Ciascuna riporta `version`, rappresentata mediante una stringa decimale canonica positiva compatibile con `uint256`, e `openApiHash` della precisa specifica usata. |
| `analysis` | `strategy`, `policyVersion`, `status` e `hasBreaking`. I soli esiti conclusivi sono `COMPATIBLE` e `REQUIRES_REVIEW`. |
| `summary` | `totalChanges`, `breakingChanges`, `nonBreakingChanges`, `unknownChanges` contano le classificazioni tecniche e sono rappresentati mediante interi JSON non negativi. |
| `changes` | Elenco completo delle differenze. Ciascuna ha `ruleId`, `type`, `classification`, `location` (JSON Pointer), `description` e `requiresReview`. Riporta `path`, `method`, `previousValue` e `newValue` quando applicabili. |

La posizione individua l’elemento nel documento pertinente, per esempio nella baseline per una rimozione. Il testo spiega la regola applicata, il motivo di mancata classificazione o, sotto Strict, il motivo della revisione di una modifica retrocompatibile. Per le differenze residue si usa un identificatore generico, illustrato da `UNKNOWN`. Contatori e classificazioni restano tecnici anche se la politica richiede revisione.

A parità di input e politica devono restare stabili sia l'ordine di `changes` sia le descrizioni, indipendentemente dall'ordine di visita. I rilievi sono ordinati lessicograficamente per `location`, quindi per `ruleId` e, in caso di ulteriore parità, per i byte JSON canonici dell'intero rilievo. Le descrizioni sono generate mediante template deterministici associati alle regole. L'ordinamento delle chiavi JSON previsto da D-12 non sostituisce l'ordinamento dell'array `changes`. Un possibile riferimento implementativo potrebbe essere il seguente:

```python
changes.sort(
    key=lambda change: (
        change["location"],
        change["ruleId"],
        canonicalize(change)
    )
)
```

Gli identificatori off-chain `analysisId` e `attestationId`, le API Key e le informazioni relative all’idempotenza delle richieste REST non appartengono al Compatibility Report canonico. Tali informazioni vengono gestite separatamente dal livello applicativo e non partecipano al calcolo di `reportHash`. Precede la proposta on-chain e quindi non contiene `proposalId`. L’applicazione conserva l’artefatto immutato e calcola `reportHash` esternamente sui byte canonici, escludendo il digest dal contenuto. I valori di versione, di tipo e di identità nei quattro esempi illustrano il formato.

La baseline comune agli esempi è la seguente specifica. Le quattro candidate sono alternative indipendenti per la versione applicativa 2. Ciascuna introduce la sola differenza indicata.

```json
{"info":{"title":"Ordini","version":"1"},"openapi":"3.1.0","paths":{"/ordini":{"get":{"parameters":[{"in":"query","name":"codice","required":false,"schema":{"pattern":"^[A-Z]+$","type":"string"}}],"responses":{"200":{"description":"OK"}}}}}}
```

### 9.1 Fast-Track per un aggiornamento di info.version

```json
{
  "identity": {"reportVersion": "1", "apiId": "0xabababababababababababababababababababababababababababababababab"},
  "baseline": {"version": "1", "openApiHash": "0xb2ba318afca59a483aabd7b28a5c8f81ac388205f254ea5efe7453d869db4ed6"},
  "candidate": {"version": "2", "openApiHash": "0xdde1c9ed08c218e5cb002fecca4c2b060e587a4a1dc7e8a6d848a39345802f5e"},
  "analysis": {"strategy": "BackwardCompatibilityStrategy", "policyVersion": "1", "status": "COMPATIBLE", "hasBreaking": false},
  "summary": {"totalChanges": 1, "breakingChanges": 0, "nonBreakingChanges": 1, "unknownChanges": 0},
  "changes": [
    {
      "ruleId": "NBC-12",
      "type": "modified",
      "classification": "NON_BREAKING",
      "location": "/info/version",
      "description": "Aggiornato il metadato info.version.",
      "previousValue": "1",
      "newValue": "2",
      "requiresReview": false
    }
  ]
}
```

### 9.2 Objection Window per un parametro divenuto obbligatorio

```json
{
  "identity": {"reportVersion": "1", "apiId": "0xabababababababababababababababababababababababababababababababab"},
  "baseline": {"version": "1", "openApiHash": "0xb2ba318afca59a483aabd7b28a5c8f81ac388205f254ea5efe7453d869db4ed6"},
  "candidate": {"version": "2", "openApiHash": "0xc46592f0dbd1b448a724fbc94ef755d9ffb110e89eb10f13e3fd4ad1222cc5e4"},
  "analysis": {"strategy": "BackwardCompatibilityStrategy", "policyVersion": "1", "status": "REQUIRES_REVIEW", "hasBreaking": true},
  "summary": {"totalChanges": 1, "breakingChanges": 1, "nonBreakingChanges": 0, "unknownChanges": 0},
  "changes": [
    {
      "ruleId": "BC-05",
      "type": "modified",
      "classification": "BREAKING",
      "path": "/ordini",
      "method": "GET",
      "location": "/paths/~1ordini/get/parameters/0/required",
      "description": "Le richieste che omettono codice erano ammesse.",
      "previousValue": false,
      "newValue": true,
      "requiresReview": true
    }
  ]
}
```

### 9.3 Objection Window per una modifica UNKNOWN

```json
{
  "identity": {"reportVersion": "1", "apiId": "0xabababababababababababababababababababababababababababababababab"},
  "baseline": {"version": "1", "openApiHash": "0xb2ba318afca59a483aabd7b28a5c8f81ac388205f254ea5efe7453d869db4ed6"},
  "candidate": {"version": "2", "openApiHash": "0x9a754c8457942eda8120e9b1bfd95d8da36ec8cc13168dd0f4770968e6bff690"},
  "analysis": {"strategy": "BackwardCompatibilityStrategy", "policyVersion": "1", "status": "REQUIRES_REVIEW", "hasBreaking": true},
  "summary": {"totalChanges": 1, "breakingChanges": 0, "nonBreakingChanges": 0, "unknownChanges": 1},
  "changes": [
    {
      "ruleId": "UNKNOWN",
      "type": "modified",
      "classification": "UNKNOWN",
      "path": "/ordini",
      "method": "GET",
      "location": "/paths/~1ordini/get/parameters/0/schema/pattern",
      "description": "La modifica a pattern è rilevata, ma il catalogo non classifica la relazione tra le regex.",
      "previousValue": "^[A-Z]+$",
      "newValue": "^[A-Z0-9]+$",
      "requiresReview": true
    }
  ]
}
```

### 9.4 Objection Window per una modifica retrocompatibile sotto Strict

```json
{
  "identity": {"reportVersion": "1", "apiId": "0xabababababababababababababababababababababababababababababababab"},
  "baseline": {"version": "1", "openApiHash": "0xb2ba318afca59a483aabd7b28a5c8f81ac388205f254ea5efe7453d869db4ed6"},
  "candidate": {"version": "2", "openApiHash": "0x203eb968a96ac6d3b42818a09832fb5c43151bf048a3984db87f52cd06e41e44"},
  "analysis": {"strategy": "StrictCompatibilityStrategy", "policyVersion": "2", "status": "REQUIRES_REVIEW", "hasBreaking": true},
  "summary": {"totalChanges": 1, "breakingChanges": 0, "nonBreakingChanges": 1, "unknownChanges": 0},
  "changes": [
    {
      "ruleId": "NBC-01",
      "type": "added",
      "classification": "NON_BREAKING",
      "path": "/salute",
      "location": "/paths/~1salute",
      "description": "Endpoint indipendente. La politica Strict richiede revisione per le aggiunte strutturali.",
      "newValue": {"get": {"responses": {"200": {"description": "OK"}}}},
      "requiresReview": true
    }
  ]
}
```

## 10. Determinazione di hasBreaking

Per la strategia Backward vale `hasBreaking = (breakingChanges > 0) OR (unknownChanges > 0)`. Strict include inoltre ogni modifica strutturale che la sua politica sottopone a revisione. Per entrambe vale **`hasBreaking = esiste una modifica con requiresReview=true`**. Con zero modifiche il flag è falso.

| Flag attestabile | Status del report | Percorso richiesto |
|---|---|---|
| `false` | `COMPATIBLE` | Fast-Track, subordinato agli ulteriori controlli on-chain. |
| `true` | `REQUIRES_REVIEW` | Objection Window, anche con zero breaking changes accertate. |

`COMPATIBLE` significa che la politica consente il Fast-Track. `INCOMPATIBLE` non rappresenterebbe tutti i casi di revisione. In caso di errore o interruzione manca un esito conclusivo. La classificazione `UNKNOWN` non richiede un campo on-chain aggiuntivo né uno stato `INDETERMINATE`: la macchina di governance conserva `Pending`, `Approved`, `Rejected`.

## 11. Organizzazione preliminare dei moduli

Nel livello applicativo, sotto `backend/app/services/`, l’organizzazione preliminare è:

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

`CompatibilityChecker` è il Context. Riceve per dependency injection una `CompatibilityStrategy`, interfaccia astratta Python definita con `ABC` e `abstractmethod`. Le implementazioni concrete ricevono le evidenze del confronto condiviso e restituiscono modifiche, classificazioni, decisioni di politica ed esito complessivo. I modelli Pydantic dedicati al risultato conclusivo e al report trovano posto in `backend/app/schemas/`. Gli errori tecnici seguono un percorso distinto. Le firme Python restano da definire. Comparator, resolver e catalogo sono moduli del backend, senza nuovi servizi.

## 12. Invarianti

- Baseline e candidata appartengono allo stesso `apiId`. L’identità di ciascuna specifica comprende versione e `openApiHash`.
- Ogni differenza rilevante ha copertura esplicita, anche indiretta. Un riepilogo vuoto è corretto solo dopo aver verificato l’assenza di differenze rilevanti.
- `totalChanges = len(changes) = breakingChanges + nonBreakingChanges + unknownChanges`. Ogni rilievo conta una volta. Cambiare politica non trasforma una classificazione tecnica in un’altra.
- Ogni `BREAKING` e ogni `UNKNOWN` ha `requiresReview=true`. Sotto Strict può averlo anche un `NON_BREAKING`.
- Un errore non può diventare né un report conclusivo con zero modifiche né una proposta notarizzabile con revisione obbligatoria.
- A parità di input identificati, strategia e versione della politica, devono coincidere report canonico e `reportHash`.

## 13. Scenari di testing e benchmark

**Unit test con pytest.** Parametrizzare tutte le 20 BC e le 12 NBC con coppie Baseline → Candidate e un caso che verifichi il limite di applicabilità. Controllare ruleId, posizione, valori, classificazione, contatori e decisione. Invertire esempi request/response di enum e obbligatorietà. Includere override di parametri, `additionalProperties`, rimozione dell’intero path e più modifiche indipendenti nello stesso schema. Verificare che un cambio sconosciuto accanto a una NBC resti visibile. Coprire JSON Pointer annidati ed escaped, un target modificato a puntatore invariato, riuso, ciclo valido e puntatore invalido. Rieseguire con ordini di visita diversi e verificare identità di report canonico e digest.

| Caso | Backward | Strict |
|---|---|---|
| Specifiche identiche | Fast-Track | Fast-Track |
| Solo descrizione ammessa o `info.version` | Fast-Track | Fast-Track |
| Aggiunta di endpoint indipendente | Fast-Track | Objection Window |
| Una BC | Objection Window | Objection Window |
| Una UNKNOWN | Objection Window | Objection Window |
| Una BC e una UNKNOWN | Objection Window, un rilievo per classe | Objection Window, un rilievo per classe |
| Errore tecnico | Nessuna attestazione | Nessuna attestazione |

**Integrazione.** Con `contractchain_openapi` verificare ammissione delle specifiche, determinismo del report e ricalcolo di `reportHash` dall’artefatto conservato. Per la futura integrazione col Notary Engine usare due casi distinti: analisi completa con sola `UNKNOWN` produce un report attestabile con flag vero; errore di risoluzione o hashing interrompe il flusso senza attestazione utilizzabile. Verificare la selezione di Backward/1 e il passaggio a Strict/2 senza riavvio anche con un aggiornamento concorrente alla lettura. A identificatore invariato, usare un caso che distingua due revisioni e verificare che il Checker applichi le regole autorizzate. Simulare lettura on-chain fallita, identificatore sconosciuto e versione non supportata: in ogni caso l’elaborazione termina senza fallback e senza attestazione utilizzabile.

**Benchmark previsto.** Usare preliminarmente specifiche da 10, 25 e 50 operazioni, cinque richieste concorrenti e almeno 100 analisi per configurazione. Registrare dimensione, strategia, numero di richieste concluse ed errori, media, mediana, 95° percentile dei tempi e utilizzo della memoria. Misurare separatamente il solo Checker su input già validati e il workflow end-to-end REST, includendo in quest’ultimo le fasi applicative effettivamente attraversate. Misurare a parte il recupero del report. L’obiettivo approvato è almeno il 95% delle analisi completate entro 2 s su specifiche fino a 50 operazioni con 5 richieste concorrenti e consultazione del report entro 1 s. Le misure del solo Checker aiutano ad attribuire i costi. Il risultato end-to-end verifica il requisito applicativo. [Requisiti non funzionali](../REQUIREMENTS.md)

## 14. Implicazioni per gli altri componenti

Il livello applicativo fornisce artefatti ammessi e contesto, gestisce persistenza e invoca il Notary dopo il successo. Il Checker non accede direttamente a SQLite, GitHub o blockchain. Frontend e revisori possono distinguere dal report una rottura accertata, una modifica da valutare e una revisione richiesta soltanto da Strict. Il Notary firma anche identificatore e versione della politica applicata insieme agli altri dati attestati, compresi esito e digest del report. All’ammissione il contratto confronta entrambi i valori con la politica corrente anche se è cambiata durante l’analisi o dopo la firma. Il Governance Smart Contract verifica l’attestazione, la baseline ancora corrente (versione e hash) e le altre condizioni di ammissione, anche nel Fast-Track. Obiezioni, finalizzazione e verifica al rilascio restano nei componenti previsti dall’architettura. La persistenza del risultato conclusivo è definita in D-82, D-84 e D-85 di [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md). Il record dell'analisi riferisce gli artefatti canonici di baseline, candidata e report; una nuova richiesta REST intenzionale produce una nuova analisi e una sola attestazione. Analisi differenti possono condividere il medesimo report immutabile se i byte canonici coincidono. I metadati di persistenza e di idempotenza non appartengono al Compatibility Report.

## 15. Limiti e decisioni rinviate

L’analisi osserva i documenti validati. Non esamina codice sorgente, traffico, comportamento effettivo del servizio o aspettative non dichiarate dai Consumer e non esegue Consumer-Driven Contract Testing. Anche una proposta approvata con silenzio-assenso può includere incertezze tecniche esplicite.

Restano da precisare le firme Python definitive, i dettagli di serializzazione versionata del report (compresa la chiave di ordinamento totale a parità di posizione) e il perimetro esatto dei metadati ammessi oltre agli esempi concordati. Fino a un riconoscimento esplicito, una differenza rilevante fuori catalogo ricade in `UNKNOWN`. Le regole di opposizione, finalizzazione e autorizzazione della politica sono definite in [GOVERNANCE_RULES.md](GOVERNANCE_RULES.md). La struttura firmata dell’attestazione è definita in [ATTESTATION.md](ATTESTATION.md). Le interfacce REST, i modelli di trasporto e il workflow applicativo di analisi sono definiti in [REST_API.md](REST_API.md). Lo schema fisico della persistenza off-chain è definito in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md). Le implementazioni dei Repository, le firme Python definitive e le verifiche sperimentali restano attività di implementazione.
