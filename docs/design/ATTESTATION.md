# Attestazione notarile dell’analisi di compatibilità

## 1. Obiettivo e perimetro

Quando un Provider presenta una candidata, il Governance Smart Contract deve poter verificare **quale analisi** il Trusted Notary ha attestato, **per quale API e politica**, e **se quella firma è ancora ammissibile**. Il Blockchain Oracle Pattern – Inbound Attestation-Based collega il risultato off-chain alla transazione del Provider. Il Checker confronta le specifiche, il Notary Engine firma il risultato, il livello applicativo coordina il flusso e il contratto decide l’ammissione. Il bootstrap manuale della prima baseline resta disciplinato da D-04.

I riferimenti sono [API Identity](API_IDENTITY.md), [Canonicalization](CANONICALIZATION.md), [Compatibility Checker](COMPATIBILITY_CHECKER.md) e [Governance Rules](GOVERNANCE_RULES.md). Le espressioni di codifica descrivono il protocollo. L’ammissione usa `createProposal(Attestation calldata attestation, bytes calldata signature)` secondo [SMART_CONTRACT_INTERFACES.md](SMART_CONTRACT_INTERFACES.md).

## 2. Decisioni implementative D-36–D-45

| Decisione | Regola |
|---|---|
| D-36 – Attestation Data Structure | Una firma copre i dodici campi tipizzati elencati al §3. |
| D-37 – Digital Signature Standard | ECDSA su secp256k1, firma Ethereum di 65 byte e recupero del firmatario con OpenZeppelin. |
| D-38 – Typed Structured Data Encoding | EIP-712, primary type `Attestation`, ordine e tipi dei campi fissi. |
| D-39 – Domain Separation | Il dominio lega il protocollo alla rete e all’istanza del Governance Smart Contract. |
| D-40 – Replay Protection | Ogni attestazione ha un nonce casuale di 32 byte, consumabile una sola volta nell’istanza. |
| D-41 – Attestation Validity & Expiration | Scadenza firmata calcolata dal tempo della blockchain. Ammissione solo prima di `expiresAt`. |
| D-42 – Notary Identity & Key Rotation | Un Trusted Notary logico, al massimo una chiave attiva e fino a due chiavi di riserva. Rotazione e revoca sono amministrative. |
| D-43 – Attestation Generation Workflow | Solo il risultato conclusivo della pipeline autorizzata può essere firmato e consegnato dopo la persistenza. |
| D-44 – On-Chain Attestation Verification | Il contratto verifica firma, firmatario attivo e condizioni di ammissione nella transazione del Provider. |
| D-45 – Attestation Persistence & Auditability | Artefatti e attestazioni complete off-chain. Digest, firmatario recuperato e dati di governance on-chain. |

## 3. Struttura tipizzata dell’attestazione

L’ordine della tabella è anche l’ordine dei membri del primary type. Tutti i campi concorrono allo stesso digest e sono coperti dalla medesima firma.

| Campo | Tipo Solidity | Contenuto firmato |
|---|---|---|
| `apiId` | `bytes32` | Identità stabile dell’API secondo D-02. |
| `provider` | `address` | Indirizzo Ethereum del proprietario dell’API. |
| `baselineVersion` | `uint256` | Versione applicativa approvata usata per l’analisi. |
| `baselineHash` | `bytes32` | SHA-256 della specifica baseline canonica. |
| `candidateVersion` | `uint256` | Versione candidata dichiarata dal Provider nella richiesta REST e validata dal livello applicativo secondo D-66. Deve coincidere con l’ultima versione approvata incrementata di uno. |
| `openApiHash` | `bytes32` | SHA-256 della specifica candidata canonica. |
| `reportHash` | `bytes32` | SHA-256 del Compatibility Report canonico e conservato. |
| `hasBreaking` | `bool` | Esito della politica applicata. Il valore vero richiede l’Objection Window. |
| `strategyId` | `bytes32` | Keccak-256 del nome canonico della strategia in UTF-8. |
| `policyVersion` | `uint256` | Revisione autorizzata delle regole effettivamente applicate. |
| `nonce` | `bytes32` | Identificatore casuale monouso dell’attestazione. |
| `expiresAt` | `uint256` | Timestamp di scadenza esclusivo, in secondi. |

Secondo D-19 e D-21, `hasBreaking=true` comprende le modifiche `BREAKING`, le `UNKNOWN` e le modifiche strutturali `NON_BREAKING` soggette a revisione con StrictCompatibilityStrategy. Il valore falso consente il Fast-Track solo dopo tutti i controlli di ammissione. Un errore tecnico interrompe il flusso prima della firma.

Il report conserva il nome leggibile della strategia. I nomi canonici sono stabili e case-sensitive. Per esempio, `keccak256(bytes("BackwardCompatibilityStrategy"))` e `keccak256(bytes("StrictCompatibilityStrategy"))` identificano due strategie distinte. Il livello applicativo verifica la corrispondenza tra nome canonico, digest del nome, versione della politica e implementazione concreta delle regole. L’identificatore generico consente di aggiungere strategie secondo D-34 e NFR-04 senza introdurre un enum Solidity chiuso.

Specifiche OpenAPI e report completi restano negli archivi off-chain. Il `proposalId` viene assegnato dopo la notarizzazione. Stato della proposta, opposizioni, snapshot e deadline della finestra sono dati della governance. Nessuno di questi elementi appartiene ai dodici campi.

| Tipo | Trasporto JSON | Python | Solidity e input binario della firma |
|---|---|---|---|
| `bytes32` | Stringa `0x` seguita da 64 cifre esadecimali minuscole, con tutti gli zeri iniziali | `bytes` di lunghezza 32 | Esattamente 32 byte. L’encoder usa il valore binario. |
| `address` | Indirizzo Ethereum esadecimale con prefisso `0x`, 20 byte | Indirizzo Ethereum validato | Valore `address` codificato in una parola ABI di 32 byte. |
| `uint256` | Stringa decimale, anche per versioni e timestamp. Nessun passaggio attraverso un JavaScript `Number`. | Intero esatto tra 0 e 2²⁵⁶−1 | Intero senza segno in una parola ABI di 32 byte. |
| `bool` | Booleano JSON | `bool` | `false` o `true`, codificati come 0 o 1 in una parola ABI. |

Le stringhe decimali del trasporto sono convertite in interi esatti prima della codifica tipizzata. Per la firma stessa si trasferiscono i 65 byte come stringa esadecimale con prefisso `0x`. I modelli REST e Pydantic per il trasporto dell’attestazione sono definiti in D-67 e D-72 di [REST_API.md](REST_API.md).

## 4. Standard di firma digitale

SHA-256 verifica gli artefatti canonici secondo D-07–D-13. Keccak-256 produce `apiId` secondo D-02, `strategyId` e gli hash EIP-712. ECDSA su secp256k1 firma il digest EIP-712. Il passaggio alla firma Ethereum conserva i digest SHA-256 degli artefatti nei rispettivi campi.

Il backend usa eth-account. Il contratto riceve la forma tradizionale `r || s || v`, rispettivamente 32, 32 e 1 byte. Accetta la firma di 65 byte nella rappresentazione Ethereum prevista da OpenZeppelin ECDSA, con `v` pari a 27 o 28 e `s` nella metà bassa dell’intervallo. Firme malformate, recupero fallito o firmatario diverso da quello attivo impediscono l’ammissione. Il recupero e i controlli contro la malleabilità spettano alla libreria.

## 5. Codifica EIP-712

Il seguente esempio mostra l’oggetto completo passato a eth-account. Le variabili rappresentano i valori già verificati di una singola emissione. Gli interi hanno precisione esatta. Il frammento descrive il formato e non contiene valori di un Golden Test Vector.

```python
typed_data = {
    "types": {
        "EIP712Domain": [
            {"name": "name",              "type": "string"},
            {"name": "version",           "type": "string"},
            {"name": "chainId",           "type": "uint256"},
            {"name": "verifyingContract", "type": "address"},
        ],
        "Attestation": [
            {"name": "apiId",            "type": "bytes32"},
            {"name": "provider",         "type": "address"},
            {"name": "baselineVersion",  "type": "uint256"},
            {"name": "baselineHash",     "type": "bytes32"},
            {"name": "candidateVersion", "type": "uint256"},
            {"name": "openApiHash",      "type": "bytes32"},
            {"name": "reportHash",       "type": "bytes32"},
            {"name": "hasBreaking",      "type": "bool"},
            {"name": "strategyId",       "type": "bytes32"},
            {"name": "policyVersion",    "type": "uint256"},
            {"name": "nonce",            "type": "bytes32"},
            {"name": "expiresAt",        "type": "uint256"},
        ],
    },
    "primaryType": "Attestation",
    "domain": {
        "name": "ContractChain",
        "version": "1",
        "chainId": chain_id,
        "verifyingContract": governance_contract_address,
    },
    "message": {
        "apiId": api_id,
        "provider": provider,
        "baselineVersion": baseline_version,
        "baselineHash": baseline_hash,
        "candidateVersion": candidate_version,
        "openApiHash": open_api_hash,
        "reportHash": report_hash,
        "hasBreaking": has_breaking,
        "strategyId": strategy_id,
        "policyVersion": policy_version,
        "nonce": nonce,
        "expiresAt": expires_at,
    },
}
```

La stringa di tipo canonica è esattamente questa, senza ritorno a capo finale nella sequenza sottoposta a hash:

```text
Attestation(bytes32 apiId,address provider,uint256 baselineVersion,bytes32 baselineHash,uint256 candidateVersion,bytes32 openApiHash,bytes32 reportHash,bool hasBreaking,bytes32 strategyId,uint256 policyVersion,bytes32 nonce,uint256 expiresAt)
```

Le seguenti formule definiscono tutti i passaggi. `bytes(testo)` indica i byte UTF-8. L’operatore `||` indica la concatenazione di byte. `0x1901` rappresenta i due byte esadecimali 19 e 01.

```text
typeHash = keccak256(bytes(canonicalTypeDefinition))
structHash = keccak256(abi.encode(typeHash, apiId, provider, baselineVersion,
    baselineHash, candidateVersion, openApiHash, reportHash, hasBreaking,
    strategyId, policyVersion, nonce, expiresAt))

domainTypeHash = keccak256(bytes("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"))
domainSeparator = keccak256(abi.encode(domainTypeHash,
    keccak256(bytes("ContractChain")), keccak256(bytes("1")), chainId, verifyingContract))
digest = keccak256(0x1901 || domainSeparator || structHash)
```

Ogni membro statico occupa la propria parola ABI. La codifica dei membri esclude `abi.encodePacked`. Serializzazione del JSON di trasporto e prefissi di `personal_sign` sono estranei al calcolo: si firma una sola volta il digest EIP-712.

In Python, `Account.sign_typed_data(private_key, full_message=typed_data)` accetta il messaggio completo, con membri di `types` espressi come oggetti `name`/`type`. La firma del metodo è stata riscontrata nel sorgente della versione **0.14.0** fissata in `backend/requirements.txt`. In Solidity il Governance Smart Contract usa OpenZeppelin EIP712, costruisce lo `structHash`, ottiene il digest con `_hashTypedDataV4(structHash)` e recupera il firmatario con OpenZeppelin ECDSA. La verifica esecutiva incrociata è descritta al §18. [Sorgente eth-account v0.14.0](https://github.com/ethereum/eth-account/blob/v0.14.0/eth_account/account.py#L932)

## 6. Domain Separation

| Campo | Origine e valore |
|---|---|
| `name` | Costante del protocollo, `ContractChain`. |
| `version` | Versione del protocollo di firma, stringa `"1"`. |
| `chainId` | Identità della rete effettivamente usata. La configurazione di esempio del backend indica 31337 per Hardhat locale. Confermarlo tramite la rete. |
| `verifyingContract` | Indirizzo di deployment dell’effettiva istanza del Governance Smart Contract sulla rete verificata. |

Il backend usa la configurazione autorizzata del consorzio e ne verifica la coerenza con la rete e con il contratto destinatario. Il Provider non può scegliere alcuno dei quattro valori. Sul contratto il dominio dipende dalla rete e dall’istanza in esecuzione. Una firma per un diverso dominio non autorizza la stessa proposta qui.

La **API Version** identifica la versione applicativa di una singola API. La **Policy Version** identifica la revisione delle regole autorizzate. La **Report Version** identifica il formato del report. La **EIP-712 Domain Version** identifica il protocollo di firma. Un aggiornamento della politica o una rotazione notarile lascia invariato il dominio, salvo distinta decisione sul protocollo.

La separazione dei domini non impedisce un secondo uso nello stesso dominio. Inoltre un reset completo di Hardhat può ricreare lo stesso chain ID, indirizzo di contratto e dominio con una tabella dei nonce vuota. Trattare il reset come un nuovo ambiente di test, invalidare gli artefatti locali precedenti e usare chiavi notarili dedicate al nuovo ambiente. Il dominio definito qui ha soltanto i quattro campi in tabella.

## 7. Replay Protection

Per ogni attestazione il backend genera un nonce di 32 byte con un generatore crittograficamente sicuro, per esempio `secrets.token_bytes(32)`. Verifica l’unicità rispetto alle attestazioni conservate anche in presenza di generazioni concorrenti. Una collisione non deve produrre due attestazioni consegnate con lo stesso nonce. Il nonce è incluso nella firma.

Lo stato concettuale `mapping(bytes32 => bool) usedNonces` appartiene all’intera istanza del Governance Smart Contract. All’ammissione si verifica che il nonce sia libero. Il suo consumo e la registrazione della proposta avvengono nella stessa transazione.

| Esito | Stato osservabile del nonce |
|---|---|
| Proposta ammessa in Fast-Track oppure in Pending | Consumato. |
| Successiva approvazione o rigetto | Rimane consumato. |
| Scadenza dell’attestazione, aggiornamento della politica o rotazione notarile | I nonce consumati restano tali. |
| Transazione di ammissione fallita | Il revert annulla ogni scrittura della transazione. Un nonce libero prima del tentativo resta libero. |

Dopo un rigetto il Provider può riproporre la stessa candidata con un nuovo tentativo, una nuova analisi valida e una nuova attestazione con nonce differente. A parità di input e politica il report può restare identico, incluso `reportHash`. Il nonce identifica l’attestazione. Il `proposalId` distingue i tentativi ammessi secondo D-03 e D-35.

## 8. Validità temporale delle attestazioni

Il backend configura un TTL positivo. Il valore predefinito del prototipo è `ATTESTATION_TTL_SECONDS=3600`, una scelta progettuale. In prossimità dell’emissione legge un timestamp affidabile della blockchain e calcola `expiresAt = blockchainTimestamp + attestationTTL`. Il Provider non imposta né prolunga questi valori. Un TTL invalido o un timestamp non recuperabile interrompe la notarizzazione.

| Intervallo | Effetto |
|---|---|
| Prima dell’ammissione | La firma copre `expiresAt`. Il contratto richiede `block.timestamp < expiresAt`. Al secondo esatto della scadenza la richiesta è rifiutata. |
| Dopo l’ammissione | L’eventuale finestra di opposizione ha la propria deadline, calcolata secondo D-28. Una proposta già ammessa prosegue anche oltre `expiresAt`. La finalizzazione non ricontrolla la scadenza dell’attestazione. |

Il contratto verifica il limite temporale firmato senza imporre un TTL massimo. Il rispetto della durata configurata dipende dal Trusted Notary. Dopo la scadenza, il Provider può ripercorrere il workflow autorizzato per ottenere un’attestazione con baseline e politica correnti, esito conclusivo, nuovo nonce, nuova scadenza e firma della chiave attiva. Cambiare il solo timestamp invalida la firma originaria.

## 9. Trusted Notary e gestione delle identità

Un solo Trusted Notary logico opera attraverso il Notary Engine, modulo interno del backend. Il Consortium Administrator già previsto da D-24 gestisce gli indirizzi notarili. Il consorzio assegna account dedicati e verifica la separazione da account amministrativi e wallet delle organizzazioni al provisioning e nelle operazioni sulle chiavi. Il ruolo notarile non attribuisce poteri amministrativi, di proposta o di opposizione. Questa separazione usa le identità e i contratti esistenti.

Il backend custodisce soltanto la chiave privata notarile operativa mediante configurazione sicura e variabili d’ambiente. Le private key delle riserve restano separate e offline. Le chiavi delle organizzazioni restano nei wallet. Il materiale privato è escluso da Git, sorgenti, frontend, risposte REST, log e blockchain. Nel prototipo locale si usano solo chiavi dedicate a sviluppo e test. Gli indirizzi pubblici e la storia delle operazioni sono verificabili on-chain.

## 10. Active Notary + Standby Keys

| Stato dell’indirizzo | Significato | Firma ammissibile |
|---|---|---|
| `Unregistered` | Indirizzo mai registrato. | No |
| `Standby` | Riserva registrata, disponibile per una futura attivazione amministrativa. | No |
| `Active` | Unico indirizzo abilitato all’ammissione, indicato da `activeNotary`. | Sì, se tutti gli altri controlli riescono |
| `Retired` | Ritiro definitivo. Lo storico permane e l’indirizzo non occupa uno slot. | No |

Al deployment si configura una chiave attiva e, facoltativamente, fino a due riserve. Validare configurazione iniziale, indirizzi non zero, unicità e limiti. In esercizio sono ammessi al massimo tre indirizzi operativi, una sola chiave attiva e fino a due riserve. Una chiave ritirata non è riattivabile né nuovamente registrabile. Dopo una revoca di emergenza può temporaneamente mancare l’attiva. Questi sono stati delle chiavi. Gli stati delle proposte restano `Pending`, `Approved`, `Rejected`.

## 11. Rotazione e revoca delle chiavi

| Operazione del Consortium Administrator | Precondizioni ed effetti |
|---|---|
| Registrare una riserva | Indirizzo nuovo, non zero, distinto, entro i limiti. Entra in `Standby`. |
| Ritirare una riserva | Da `Standby` a `Retired`, liberando lo slot operativo. |
| Ruotare l’attiva | Nella stessa transazione verificare amministratore e sostituta `Standby`, ritirare definitivamente la precedente attiva, attivare la sostituta, aggiornare `activeNotary` ed emettere gli eventi. Una rotazione fallita lascia intatta la configurazione precedente. |
| Revocare d’emergenza | Ritirare definitivamente l’attiva anche senza sostituta. In assenza di `activeNotary` l’emissione si sospende e ogni nuova ammissione con attestazione fallisce. |
| Ripristinare il servizio | In assenza di un’attiva, attivare esplicitamente una riserva registrata e riallineare il backend. È possibile registrare prima una nuova riserva nei limiti previsti. |

Rifiutare operazioni amministrative non autorizzate, duplicati, indirizzi zero, superamento dei limiti, attivazioni di indirizzi diversi da Standby e riutilizzo di Retired. Registrazione, attivazione, rotazione, ritiro e revoca d’emergenza sono tracciabili mediante eventi. Le operazioni amministrative e l’ordine dei relativi eventi sono descritti in [Smart Contract Interfaces](SMART_CONTRACT_INTERFACES.md).

Dopo il cambio on-chain l’amministrazione aggiorna la configurazione sicura del backend. Il backend deriva l’indirizzo dalla chiave privata configurata e lo confronta con `activeNotary` sia all’avvio sia prima di ogni generazione. Riprende a firmare solo dopo il riscontro positivo. Chiave assente, disallineamento o lettura impossibile sospendono l’emissione. La rotazione è amministrativa. Un cambio tra la lettura del backend e l’ammissione è intercettato dal controllo on-chain.

| Oggetto al momento del cambio | Conseguenza |
|---|---|
| Attestazione ancora da presentare firmata dalla vecchia chiave | Rifiutata. Un’attestazione della nuova attiva può essere ammessa dopo i normali controlli. |
| Proposta già ammessa | La Pending resta finalizzabile, Approved e Rejected mantengono lo stato terminale. Nessuna nuova verifica della chiave attiva alla finalizzazione. |
| Release autorizzata e nonce consumati | Le autorizzazioni e il controllo del Gate rimangono operativi. I nonce restano consumati. |

La revoca limita l’uso futuro della chiave compromessa. Le attestazioni fraudolente eventualmente già ammesse restano nello storico con gli effetti di governance già prodotti.

## 12. Workflow di generazione dell’attestazione

1. **Contesto.** Il livello applicativo verifica l’identità REST del richiedente secondo D-64 e recupera identità dell’API, Provider proprietario e baseline corrente on-chain. Verifica che il richiedente sia il Provider autorizzato e che la `candidateVersion` dichiarata coincida con la versione approvata incrementata di uno (D-66). Legge strategia e versione autorizzate in un’unica lettura tramite `getCompatibilityPolicy()` (D-34, D-56).
2. **Artefatti.** Recupera baseline e candidata off-chain, le valida e le canonicalizza secondo D-07–D-13. Verifica gli hash, incluso quello della baseline corrente, e l’identità della candidata da analizzare.
3. **Analisi.** Inietta nel Checker l’implementazione dell’esatta revisione. Il Checker produce il risultato conclusivo. Il livello applicativo canonicalizza e conserva il report immutabile e calcola `reportHash` su quei byte. Mantiene insieme identità, versioni, artefatti, politica ed esito della stessa esecuzione. La politica dichiarata nel report è quella effettivamente applicata.
4. **Emissione.** Verificata la disponibilità e la corrispondenza della chiave privata notarile configurata localmente con quella attiva on-chain, il Notary Engine usa un nuovo nonce univoco e la scadenza dal tempo blockchain. Costruisce i dodici campi e il dominio verificato, genera digest e firma EIP-712.
5. **Consegna.** Il livello applicativo conserva l’attestazione completa e i riferimenti agli artefatti. Solo dopo il successo della persistenza rende disponibili al frontend payload, dominio e firma necessari al workflow. Il frontend prepara la transazione del Provider.

Il recupero di un’attestazione già conservata attraverso `GET /api/v1/attestations/{attestationId}` o mediante una richiesta idempotente precedentemente completata non genera una nuova firma, non modifica il nonce e non estende la validità temporale dell’attestazione. Quando è necessaria una nuova attestazione, il Provider deve eseguire nuovamente il workflow autorizzato utilizzando una nuova `Idempotency-Key`, secondo D-67 e D-74 in [REST_API.md](REST_API.md).

Un risultato conclusivo con sole `UNKNOWN`, una `BREAKING` o una revisione richiesta soltanto da Strict è attestabile con flag vero. Input invalido o vietato, baseline mancante, errore di canonicalizzazione o hashing, hash discordanti, politica illeggibile, strategia sconosciuta, revisione non supportata o analisi incompleta interrompono il flusso. Anche errore di dominio, chiave, tempo, firma o persistenza preclude la consegna di un’attestazione utilizzabile. Non esiste fallback silenzioso.

Il Provider non può sottoporre dati arbitrari al Notary, nemmeno attraverso la REST API. Flag, hash, politica, nonce, scadenza e dominio provengono dalla pipeline autorizzata. Un report non può essere combinato con dati di un’altra esecuzione. Il Notary Engine resta interno al backend.

## 13. Verifica crittografica on-chain

Il contratto ricostruisce lo `structHash` dai dodici campi ricevuti e il digest dal proprio dominio. Controlla la rappresentazione della firma e recupera l’indirizzo ECDSA. Richiede che esista una chiave attiva e che l’indirizzo recuperato coincida con `activeNotary`. È un confronto diretto, senza iterazione sul set delle chiavi. Una firma matematicamente valida di un indirizzo estraneo, Standby o Retired fallisce. Lo storico della proposta registra il firmatario **effettivamente recuperato**.

La firma EIP-712 del Notary attesta provenienza e integrità dei dati tecnici dichiarati. La firma della transazione Ethereum, prodotta dal Provider tramite wallet, autorizza la presentazione della proposta e determina `msg.sender`. Servono entrambe. Il backend non firma transazioni per conto delle organizzazioni.

## 14. Controlli applicativi di ammissione

Il Governance Smart Contract applica D-27 a entrambi i percorsi. Richiede l’esistenza dell’API e la corrispondenza di `apiId`, `msg.sender == provider` e `provider` uguale al proprietario registrato. Controlla versione **e** hash della baseline corrente e `candidateVersion == baselineVersion + 1`. Richiede la coppia globale corrente `(strategyId, policyVersion)`, nonce libero, scadenza futura e slot Pending libero per l’API. Per registrazione e autorizzazione usa esclusivamente i corrispondenti valori firmati e verificati. Parametri aggiuntivi non possono sostituirli.

| Risultato dopo i controlli | Effetti atomici della transazione |
|---|---|
| Ammissione con `hasBreaking=false` | Consumo del nonce, registrazione di proposta, digest e firmatario, stato Approved, autorizzazione della tripla della release e aggiornamento della baseline. |
| Ammissione con `hasBreaking=true` | Consumo del nonce, registrazione di proposta, digest e firmatario, stato Pending, snapshot con soglia e deadline. Baseline e autorizzazioni restano in vigore, anche con zero Consumer secondo D-33. |
| Controllo fallito | Revert. Nessuna proposta registrata, nessun consumo definitivo del nonce e nessun cambiamento a snapshot, baseline, autorizzazioni o altri dati della governance. |

## 15. Persistenza e auditabilità

| Sede | Informazioni conservate |
|---|---|
| Filesystem | Specifiche OpenAPI baseline e candidata riconducibili ai byte canonici analizzati e Compatibility Report canonico immutabile. |
| SQLite | Payload completo, dominio originario, firma, digest, firmatario, timestamp di generazione, riferimenti agli artefatti, nonce, scadenza ed eventuale successiva associazione al `proposalId`. |
| Governance Smart Contract | `proposalId`, API, Provider, versioni e hash della baseline e della candidata, `reportHash`, `hasBreaking`, `strategyId`, `policyVersion`, digest EIP-712 accettato, firmatario recuperato, stato dei nonce e dati di governance previsti (stato della proposta, snapshot e opposizioni ove applicabili). |

Ogni nuova emissione conserva un’attestazione logicamente immutabile distinta. Timestamp di generazione, nonce, scadenza, firma e altri metadati variabili restano esterni al report. Più attestazioni possono riferirsi al medesimo `reportHash`. La firma è trasmessa nella transazione e non viene duplicata nello storage Solidity della proposta. Payload e firma restano disponibili nell’archivio off-chain. Il recupero della transazione originaria dipende dai dati storici effettivamente accessibili sulla rete. Un nodo RPC può non conservarli indefinitamente.

D-85 di [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) formalizza una relazione 1:1 fra analisi REST completata e attestazione. Ogni attestazione riferisce esattamente un'analisi e ogni analisi pubblicata ha una sola attestazione. Il record di analisi, l'attestazione e il risultato idempotente sono conservati atomicamente in SQLite dopo la disponibilità degli artefatti canonici nel filesystem. Più attestazioni possono riferirsi al medesimo reportHash tramite analisi distinte, senza duplicare il file. Non è previsto il rinnovo di una firma riutilizzando la precedente analisi. La correlazione con la proposta ammessa è opzionale e verificata per ambiente e digest (D-87).

**Verifica a posteriori**

1. Identificare on-chain la proposta, la transazione di ammissione, i riferimenti firmati, il digest e il firmatario registrati. Recuperare baseline, candidata e report dagli archivi off-chain.
2. Canonicalizzare baseline e candidata secondo le regole approvate e ricalcolare `baselineHash` e `openApiHash`. Per `reportHash` applicare SHA-256 direttamente ai byte canonici del Compatibility Report originariamente conservati, senza rieseguire il Checker né serializzare nuovamente il report. Confrontare le tre impronte con i valori firmati e registrati.
3. Recuperare payload, dominio e firma originari. Ricostruire il digest EIP-712, confrontarlo con quello accettato, verificare la firma e confrontare l’indirizzo recuperato con quello conservato nella proposta.
4. Ricostruire dalle operazioni amministrative e dagli eventi ordinati la chiave attiva e la politica autorizzata **al momento dell’ammissione**, anche in presenza di più operazioni nello stesso blocco. Verificare che coincidano con firmatario e coppia attestata. Il valore attuale di `activeNotary` da solo non dà questa informazione.
5. Seguire eventi e stato della proposta per ricostruire percorso, opposizioni, finalizzazione e autorizzazione della release. Gli hash consentono di rilevare alterazioni degli artefatti reperibili. La disponibilità degli artefatti dipende dagli archivi.

## 16. Scenari completi di notarizzazione

| Scenario | Esito osservabile |
|---|---|
| Fast-Track | La politica Backward autorizzata consente la candidata. Il Notary attivo firma, il Provider presenta prima della scadenza e il contratto registra Approved consumando il nonce. Un secondo invio dello stesso payload fallisce. |
| UNKNOWN, rigetto e nuovo tentativo | Un’analisi conclusiva con una UNKNOWN apre una Pending. Il nonce rimane consumato dopo un rigetto. Una nuova analisi sulla baseline e politica correnti può produrre lo stesso report ma richiede una nuova attestazione e un altro nonce. |
| Cambio durante il workflow | Se cambia la baseline o la politica prima dell’ammissione, il contratto rifiuta il payload ormai obsoleto. Se cambia la chiave, rifiuta la firma precedente anche quando gli artefatti coincidono. La successiva emissione usa il contesto corrente. |
| Due scadenze | Una proposta è ammessa immediatamente prima di `expiresAt`. L’attestazione scade mentre è Pending. Alla deadline della finestra qualsiasi account può finalizzare secondo D-32. |
| Revoca d’emergenza | L’attiva viene ritirata mentre una proposta è già aperta. Nuove ammissioni si fermano. La proposta aperta è finalizzabile e una release già autorizzata continua a superare il controllo del Gate. Dopo attivazione di una riserva e riallineamento del backend, una nuova firma può essere ammessa. |

## 17. Invarianti del sistema

### Pipeline applicativa off-chain

- La provenienza dell’attestazione da un’analisi conclusa con successo e la corrispondenza tra payload, politica, esito e artefatti analizzati dipendono dal corretto funzionamento del backend e del Trusted Notary.
- Il backend costruisce il digest che il contratto deve poter riprodurre per lo stesso dominio e messaggio.
- Il backend non custodisce le chiavi delle organizzazioni né quelle notarili di riserva. Payload, dominio, firma e riferimenti agli artefatti conservati consentono la ricostruzione e la verifica storica.

### Governance Smart Contract on-chain

- Il contratto verifica che la firma copra tutti i dodici campi nel dominio della rete e del contratto. La verifica della firma e del firmatario attivo garantisce autenticità e integrità delle dichiarazioni firmate. Da questa verifica non si può dedurre se l’analisi sia stata effettivamente eseguita o sia corretta.
- `0 <= activeCount <= 1` per gli indirizzi Active.
- `0 <= standbyCount <= 2` per gli indirizzi Standby.
- `activeCount + standbyCount <= 3` per il totale degli indirizzi operativi.
- Dopo una revoca di emergenza, anche con zero chiavi attive il contratto rifiuta la registrazione di una terza Standby. Solo l’attiva al momento dell’ammissione è accettabile. Il ritiro è definitivo.
- Un nonce può essere consumato una sola volta e soltanto con ammissione riuscita. Rotazione, aggiornamento della politica ed esito della proposta ne preservano il consumo.
- Baseline o politica obsolete e attestazioni scadute impediscono l’ammissione. Rotazione e scadenza non hanno effetti retroattivi sulle proposte ammesse. La finalizzazione non richiede una nuova attestazione.

## 18. Testing e Golden Test Vectors

| Area | Scenari e risultato atteso |
|---|---|
| Interoperabilità | Firmare in Python, verificare in Solidity su Hardhat. Confrontare `typeHash`, `structHash`, `domainSeparator`, digest finale e indirizzo recuperato. Rifiutare firma malformata, lunghezza errata e valori di firma che OpenZeppelin non accetta. |
| Integrità | Un test parametrico altera **un campo per volta** tra `apiId`, `provider`, `baselineVersion`, `baselineHash`, `candidateVersion`, `openApiHash`, `reportHash`, `hasBreaking`, `strategyId`, `policyVersion`, `nonce`, `expiresAt`, mantenendo la firma originaria. In tutti i casi l’ammissione deve fallire. Provare anche un Provider mittente diverso dal proprietario attestato. |
| Domain Separation | Cambiare separatamente chain ID, indirizzo del contratto, nome e versione del dominio. La firma non è ammissibile nel dominio diverso. Una configurazione del backend incoerente con la rete blocca l’emissione. |
| Replay | Provare primo uso, riuso, replay dopo approvazione, rigetto, cambio di politica e rotazione. Verificare lo stato del nonce anche quando un altro controllo basta a causare il revert. Far fallire una transazione con nonce libero e controllare che rimanga tale. Dopo un rigetto, ammettere un nuovo tentativo valido con nonce differente. |
| Tempo | Ammissione immediatamente prima di `expiresAt`, rifiuto all’uguaglianza e dopo. Modifica della scadenza con la vecchia firma rifiutata. Far scadere la firma mentre la proposta è Pending e finalizzare dopo la deadline di governance. TTL nullo o negativo e timestamp blockchain illeggibile bloccano l’emissione. |
| Chiavi e privilegi | Provare configurazione iniziale valida e configurazioni con indirizzo zero, duplicato o oltre il limite. Accettare la firma attiva e rifiutare Standby, Retired e indirizzo estraneo. Con una Active e due Standby verificare che la revoca lasci zero Active e due Standby. Tentare di registrare una terza Standby e verificare il revert con conteggi invariati. Registrare e ritirare una riserva, verificare il limite operativo e il rifiuto della nuova registrazione o riattivazione di una Retired. |
| Rotazione e continuità | Provare rotazione autorizzata, mittente non autorizzato e destinazione non Standby. Verificare atomicità, eventi e rifiuto delle firme pendenti della vecchia chiave. Revocare l’attiva senza sostituta, rifiutare nuove attestazioni, ripristinare con una Standby e verificare riallineamento. Controllare nonce consumati, release autorizzate, finalizzazione di una proposta preesistente e audit del firmatario storico. |
| Applicazione e persistenza | Simulare chiave locale corretta, mismatch all’avvio o dopo rotazione, rete irraggiungibile, dominio errato, fallimenti di firma e scrittura. Nessun risultato utilizzabile deve raggiungere il frontend in caso di errore. Verificare il rifiuto di dati arbitrari, il caso conclusivo con sole UNKNOWN e il blocco su errore tecnico. Cambiare baseline, politica e chiave durante il flusso. Due emissioni per lo stesso risultato conservano lo stesso report e record di attestazione separati. |


**Stato del Golden Test Vector — 18 dicembre 2026.**

Durante I-05.10 è stato predisposto il Golden Test Vector condiviso tra Python e Solidity, conservato in [attestation_eip712.json](../../test-vectors/attestation_eip712.json).

Il vettore contiene una chiave privata pubblicamente nota destinata esclusivamente ai test, l'indirizzo notarile atteso, il dominio EIP-712, i dodici campi dell'attestazione, typeHash, domainTypeHash, structHash, domainSeparator, digest finale e firma ECDSA di 65 byte.

| Parametro | Valore |
|---|---|
| Domain Name | ContractChain |
| Domain Version | 1 |
| Chain ID | 31337 |
| Primary Type | Attestation |
| Firma | ECDSA secp256k1, 65 byte |
| Firmatario atteso | `0x7e5f4552091a69125d5dfcb7b8c2659029395bdf` |
| Attestation Digest | `0xa7ad342556d4b21e3d4464513304049d1217909a5f009db54ee1ef58b3570cd5` |

Il criterio di interoperabilità è l'identità dei digest e la validità della firma rispetto al medesimo dominio e messaggio. Due firme ECDSA valide sullo stesso digest possono differire nella rappresentazione binaria.

**Implementazione dei test**

- `backend/tests/test_notary_engine.py`: verifica del Golden Test Vector, della codifica EIP-712, del digest, della firma e del recupero del firmatario mediante eth-account.
- `blockchain/contracts/AttestationInterop.t.sol`: verifica indipendente in Solidity mediante OpenZeppelin EIP712 ed ECDSA.
- `test-vectors/attestation_eip712.json`: fixture comune ai due ambienti di testing.

**Risultati della validazione Solidity**

La compilazione mediante Solidity 0.8.34, il type checking TypeScript e tutti i 14 test Solidity dedicati all'interoperabilità sono stati completati con successo.

Sono stati verificati:

- Attestation Type Hash e Domain Type Hash.
- Struct Hash e Domain Separator.
- Digest EIP-712 finale.
- Recupero del firmatario dalla firma contenuta nel Golden Test Vector.
- Integrità di ciascuno dei dodici campi firmati.
- Domain Separation rispetto a chain ID, indirizzo del contratto, nome e versione del protocollo.
- Rifiuto delle firme di lunghezza errata.
- Rifiuto dei recovery identifier non validi.
- Protezione dalla malleabilità ECDSA mediante il vincolo low-s.

Il contratto di test utilizza un Verification Harness isolato, collocato all'indirizzo prestabilito dal Golden Test Vector mediante la cheatcode vm.etch(). Questa configurazione è limitata all'ambiente di testing.

La verifica Solidity conferma la compatibilità del vettore con OpenZeppelin EIP712 ed ECDSA. La conferma dei risultati della suite Python e delle regressioni complessive rimane da registrare.

L'integrazione con APIGovernance definitivo, inclusi i controlli di ammissione, il consumo del nonce, la verifica della politica corrente e la gestione delle rotazioni notarili, sarà completata durante I-04 e I-14.

## 19. Benchmark previsti

| Ambiente | Misure distinte |
|---|---|
| Off-chain | Durata della generazione completa dell’attestazione, tempo di costruzione del digest EIP-712 e tempo della firma ECDSA. |
| On-chain | Gas per verifica dell’attestazione e per controllo/consumo del nonce, distinguibili dal costo degli altri effetti della proposta. Gas per registrare una riserva, ruotare l’attiva, ritirare una chiave, revocare d’emergenza e attivare una Standby. |

L'implementazione del Notary Engine e i test di interoperabilità costituiscono la base per le successive misurazioni prestazionali.

Non sono ancora disponibili risultati quantitativi relativi alla latenza della notarizzazione completa, alla generazione del digest, alla firma ECDSA o al consumo di gas del Governance Smart Contract.

Le misurazioni saranno eseguite durante la validazione integrata del sistema. Restano applicabili gli obiettivi prestazionali definiti in [REQUIREMENTS.md](../REQUIREMENTS.md).


## 20. Implicazioni per gli altri componenti

| Componente | Responsabilità al confine |
|---|---|
| Compatibility Checker | Restituisce evidenze, esito di politica e report deterministico. Non crea nonce, scadenze o firme. |
| Application Layer | Associa dati on-chain e artefatti, seleziona l’implementazione corretta, coordina Notary e persistenza, consegna il risultato al frontend solo a scrittura riuscita. |
| Notary Engine | Verifica l’allineamento della chiave e firma internamente il messaggio tipizzato proveniente dalla pipeline. |
| Frontend e wallet | Trasportano dati esatti e firma del Notary. Il Provider firma la propria transazione. |
| Governance Smart Contract | Amministra gli indirizzi notarili, ricostruisce il digest, verifica ammissibilità e anti-replay, registra firmatario ed esito. |
| Registry, Notifier e Deployment Gate | Continuano a operare sui dati di governance previsti. Il Gate verifica la tripla autorizzata della release anche dopo un cambio di chiave. |

## 21. Limiti, assunzioni di fiducia e decisioni rinviate

La firma dimostra provenienza e integrità delle dichiarazioni. La correttezza dell’analisi, l’effettiva applicazione della revisione e il rispetto del TTL configurato dipendono dal backend e dal Trusted Notary. L’amministrazione risponde della separazione degli account, della custodia offline e delle operazioni sulle chiavi. Una compromissione può avere effetti prima della revoca. L’audit dipende dalla disponibilità degli archivi e dei dati storici della rete. Il reset del dominio locale richiede le precauzioni del §6.


ABI, strutture Solidity ed eventi sono descritti in [SMART_CONTRACT_INTERFACES.md](SMART_CONTRACT_INTERFACES.md). I modelli REST, la consegna delle attestazioni e il recupero dei dati firmati sono definiti in [REST_API.md](REST_API.md). Lo schema fisico della persistenza, i vincoli 1:1, l'unicità di nonce e digest e la correlazione con le proposte sono definiti in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md).

Il Notary Engine è stato implementato durante I-05 mediante modelli Pydantic immutabili, codifica EIP-712, generazione crittografica del nonce, calcolo della scadenza, gestione della chiave operativa, verifica dell'Active Notary, firma ECDSA e recupero del firmatario.

Il Golden Test Vector è stato predisposto e validato mediante 14 test Solidity eseguiti su Hardhat. La conferma delle verifiche Python, l'integrazione con APIGovernance definitivo e le misurazioni prestazionali rimangono attività di validazione successive.

Il componente riceve dal livello applicativo il dominio autorizzato, l'identità verificata del Provider e il timestamp blockchain. La verifica della rete e dell'istanza del contratto, la selezione della politica corrente, l'unicità persistente del nonce e la consegna dell'attestazione soltanto dopo il commit saranno garantite attraverso l'integrazione con Persistence Layer, Blockchain Adapter e Application Layer.

Le decisioni sul formato EIP-712, sul contenuto firmato e sul ciclo di vita delle chiavi rimangono invariate.
