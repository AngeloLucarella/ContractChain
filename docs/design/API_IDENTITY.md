# Identità e versionamento delle API

## 1. Obiettivo e perimetro

Identificare la stessa API lungo la sua evoluzione e stabilire quale specifica API usare per ogni confronto. Le decisioni si applicano dal bootstrap della versione 1 all’approvazione o al rigetto delle proposte successive.

## 2. Decisioni implementative

**D-01 – Organization Identity.** L’indirizzo pubblico Ethereum del wallet identifica l’organizzazione. In Solidity viene utilizzato `address`. Il prototipo assume un indirizzo Ethereum stabile per organizzazione, che costituisce la sua identità operativa. Il wallet autorizza le transazioni blockchain, mentre l’accesso alle REST API del backend avviene mediante una API Key associata all’indirizzo Ethereum tramite provisioning amministrativo, secondo D-64 in [REST_API.md](REST_API.md). La stessa organizzazione può essere Provider per un’API e Consumer per un’altra.

**D-02 – API Identity.** Ogni API ha un identificatore univoco di tipo `bytes32`, calcolato come `apiId = keccak256(abi.encode(providerAddress, apiName))`. Il valore stabile di `apiName` è uno slug ASCII già canonico di 1–64 caratteri conforme a `^[a-z0-9]+(?:-[a-z0-9]+)*$`. Il contratto valida il nome senza trasformarlo. L’evoluzione della specifica conserva lo stesso `apiId`. Keccak-256 identifica l’API a partire da Provider e nome. SHA-256 verifica l’integrità degli artefatti e, per una specifica OpenAPI, si applica ai suoi byte canonici.

**D-03 – API Versioning.** La versione applicativa dell’API è rappresentata da un intero positivo di tipo `uint256`, a partire dalla versione 1. Il Provider dichiara esplicitamente `candidateVersion` nella richiesta REST secondo D-66. Il backend e il Governance Smart Contract verificano che la versione candidata coincida con l’ultima versione approvata on-chain incrementata di uno. Ogni tentativo ammesso ha un `proposalId` globale progressivo di tipo `uint256`. Il valore zero è riservato per indicare l’assenza di una proposta. Un rigetto lascia invariata la versione approvata. Il tentativo successivo può quindi proporre lo stesso numero di versione. Lo storico conserva entrambe le proposte e i rispettivi esiti.

**D-04 – Initial Baseline Registration.** La versione 1 viene registrata con una procedura manuale supervisionata dall’amministratore autorizzato del consorzio. Prima della registrazione, la specifica OpenAPI viene validata, canonicalizzata e sottoposta a SHA-256. Una funzione dedicata del Governance Smart Contract, denominata `registerBaseline(provider, apiName, baselineHash)` e utilizzabile dopo il binding, registra la prima baseline. L’operazione richiede autorizzazione, è tracciabile on-chain e può riuscire una sola volta per `apiId`. Ogni ulteriore invocazione per la stessa API deve fallire, così la baseline esistente è protetta da sovrascrittura e ogni versione successiva segue la governance ordinaria. La preparazione off-chain della baseline avviene attraverso l’endpoint amministrativo `POST /api/v1/baselines/prepare`, definito in D-65. La registrazione effettiva rimane subordinata al successo della transazione blockchain firmata dall’amministratore.

Nel prototipo il team esercita il ruolo amministrativo con un account blockchain dedicato. Il bootstrap assume che l’amministratore associ all’API corretta l’hash della specifica iniziale validata. Questa responsabilità rientra nella procedura del Governance Smart Contract esistente.

**D-05 – Baseline Selection.** Il Compatibility Checker confronta la candidata con l’ultima versione approvata on-chain per lo stesso `apiId`. Un upload o una proposta in stato `Pending` o `Rejected` lascia in vigore la baseline corrente. Quando una nuova versione è approvata, diventa subito il riferimento per le analisi successive. All’ammissione della proposta, il Governance Smart Contract verifica che **sia la versione sia l’hash** della baseline usata nell’analisi coincidano con quelli correnti on-chain. L’approvazione è una decisione di governance. Il deployment è un’operazione distinta del Provider, soggetta al Deployment Gate.

**D-06 – Concurrent Proposals.** Per ciascuna API è ammessa al massimo una proposta `Pending`. Finché è aperta, una seconda proposta per la stessa API non è ammessa. API differenti possono avere proposte simultanee. Dopo `Approved` o `Rejected` si può presentare un nuovo tentativo sulla baseline corrente. Il controllo di D-05 vale anche per il fast-track: un esito compatibile riferito a una baseline superata deve essere rifiutato.

## 3. Motivazioni

L’indirizzo del wallet rende riconoscibile l’organizzazione nei diversi ruoli per via della sua univocità. Provider e nome stabile permettono di ritrovare un’API anche quando il contenuto cambia. Separare versione e tentativo consente di ricostruire i rigetti senza creare salti nella numerazione. Il bootstrap fornisce il primo termine di confronto. Il limite per API e il controllo della baseline impediscono che due decisioni usino stati incompatibili, lasciando indipendenti le API diverse.

## 4. Modello concettuale dei dati

|      Dato     |                                                        Significato                                                             |
|---------------|--------------------------------------------------------------------------------------------------------------------------------|
|    `apiId`    | Identità stabile dell’API, condivisa da tutte le sue versioni e proposte.                                                      |
|   `version`   | Posizione numerica nell’evoluzione di una singola API. Più tentativi possono candidarsi alla stessa posizione.                 |
|  `proposalId` | Identità di un singolo tentativo. Collega API, baseline analizzata, candidata ed esito nello storico.                          |
| `openApiHash` | Digest SHA-256 di una specifica OpenAPI canonica. Permette di individuare il contenuto esatto usato come baseline o candidata. | 

Per un dato `apiId`, la baseline corrente è descritta dalla coppia approvata `(version, openApiHash)`. Una proposta si riferisce sia alla coppia usata come baseline sia alla coppia candidata.

## 5. Esempio di evoluzione di un’API

Per la stessa API, le lettere indicano tentativi distinti e gli hash sono simbolici.

|                                                          Passaggio                                                   |                  Baseline dopo il passaggio                |
|----------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------|
| L’amministratore registra la versione 1 con hash H1.                                                                 |                           (1, H1)                          |
| A propone la versione 2 con hash H2a. A entra in `Pending` e poi viene rigettata.                                    |                 (1, H1) in entrambi i momenti              |
| B propone una versione 2 rivista, con hash H2b. B viene approvata. A resta nello storico come `Rejected`.            | (2, H2b), anche se il Provider esegue ancora la versione 1 |
| Arriva un tentativo fast-track analizzato rispetto a (1, H1). Il contratto lo rifiuta perché la baseline è superata. |                           (2, H2b)                         |

La successiva candidata è la versione 3 e il Checker deve confrontarla con la specifica di hash H2b.

## 6. Invarianti del sistema

- Ogni `apiId` ammette una sola registrazione iniziale riuscita.
- Dopo il bootstrap, solo l’approvazione della candidata fa avanzare la baseline, di una versione alla volta.
- Due tentativi con la stessa versione candidata mantengono `proposalId` distinti e sono distinguibili nello storico.
- Per ogni API il numero di proposte `Pending` è zero o uno.
- Una discordanza della versione **o** dell’hash di baseline impedisce l’ammissione della proposta, anche in fast-track.

## 7. Implicazioni per gli altri componenti

Il Consumer Dependency Registry fornisce le adesioni per API. Per ciascuna proposta aperta valgono i diritti fissati nello snapshot. Il frontend usa il wallet dell’organizzazione e distingue i tentativi tramite `proposalId`. Il livello applicativo fornisce al Checker la specifica off-chain corrispondente alla baseline on-chain. L’attestazione del Notary Engine deve permettere al Governance Smart Contract di ricondurre l’analisi alla baseline effettivamente usata.

Lo storico off-chain conserva anche i riferimenti agli artefatti delle proposte rigettate. Prima dell’avvio del servizio, il Deployment Gate verifica on-chain l’autorizzazione della tripla `(apiId, version, runtimeHash)` e impedisce l’avvio se la verifica fallisce.

D-109 in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md) definisce l'identità operativa della release mediante `API_PROVIDER_ADDRESS`, `API_NAME` e `API_VERSION` configurati per l'immagine del Provider. Il Gate deriva localmente `apiId` dalla codifica ABI approvata; non ricava la versione da `info.version` o dalla Current Baseline. L'avvio e il routing di una release precedente non alterano la numerazione delle versioni approvate.

## 8. Riferimenti alle specifiche correlate

- **Artefatti e attestazioni.** La rappresentazione canonica delle specifiche e il calcolo delle impronte crittografiche sono definiti in [CANONICALIZATION.md](CANONICALIZATION.md). La struttura e la codifica EIP-712 che collegano API, baseline, candidata, report di compatibilità e politica autorizzata sono definite in [ATTESTATION.md](ATTESTATION.md).
- **Interfacce e persistenza.** Identificatori, dichiarazioni ABI ed eventi sono specificati in [SMART_CONTRACT_INTERFACES.md](SMART_CONTRACT_INTERFACES.md). Gli endpoint REST e i relativi modelli di trasporto sono definiti in [REST_API.md](REST_API.md). Lo schema fisico della persistenza off-chain, le preparazioni della baseline e le proiezioni delle API e delle release sono definiti in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md), D-80, D-83 e D-86.
- **Autorizzazioni di rilascio.** D-35 conserva le autorizzazioni delle release approvate, inclusa la baseline iniziale, senza revoca nel prototipo. La lettura on-chain usa `isReleaseAuthorized(apiId, version, runtimeHash)`. Identità e configurazione runtime, Embedded Gate, Fail-Closed e rollback sono definiti in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md), D-107–D-121. La Current Baseline non coincide necessariamente con la release in esecuzione. [Governance Rules](GOVERNANCE_RULES.md)
