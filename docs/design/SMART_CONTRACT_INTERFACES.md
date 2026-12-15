# Interfacce Solidity e protocollo degli eventi blockchain

## 1. Obiettivo e perimetro

Questa specifica descrive ciò che un chiamante può inviare ai due contratti, gli effetti osservabili di una transazione e il modo in cui il backend ricostruisce le modifiche di stato. Le dichiarazioni Solidity descrivono l’interfaccia progettata. Il JSON ABI del compilatore, i test di contratto e le misure di gas appartengono alla fase implementativa.

Identità e versioni seguono [API Identity](API_IDENTITY.md), gli hash degli artefatti [Canonicalization](CANONICALIZATION.md), il significato di `hasBreaking` il [Compatibility Checker](COMPATIBILITY_CHECKER.md). Ammissione, maggioranza e autorizzazioni seguono [Governance Rules](GOVERNANCE_RULES.md). Dominio, firma e dodici campi seguono [Attestation](ATTESTATION.md).

## 2. Decisioni implementative

| Decisione | Regola |
| --- | --- |
| D-46 – Smart Contract Responsibilities | Governance custodisce identità, proposte e release. Registry custodisce le dipendenze correnti. |
| D-47 – Contract Binding & Deployment | Registry distribuito per primo e collegato una sola volta al Governance. |
| D-48 – API Identity & Registration | Slug ASCII validato ed identità derivata dal Provider. Bootstrap amministrativo della v1. |
| D-49 – Solidity Data Structures | Tipi espliciti, esistenza separata dallo stato e identificatori globali progressivi. |
| D-50 – Consumer Dependency Registry Interface | Accesso amministrativo alle dipendenze, appartenenza ed enumerazione tramite EnumerableSet. |
| D-51 – Proposal Admission Interface | Una sola operazione di ammissione per entrambi i percorsi. |
| D-52 – Consumer Snapshot Management | Copia atomica degli indirizzi e indice di eleggibilità per proposta. |
| D-53 – Objection Interface | Opposizione individuale irrevocabile entro la finestra. |
| D-54 – Finalization Interface | Finalizzazione permissionless dalla deadline, con ramo esplicito per elettorato vuoto. |
| D-55 – Release Authorization Interface | Autorizzazioni persistenti per API e versione con confronto esatto dell’hash. |
| D-56 – Compatibility Policy Interface | Lettura coerente e aggiornamento versionato della politica globale. |
| D-57 – Notary Key Management Interface | Una chiave attiva e fino a due riserve. Ritiro definitivo. |
| D-58 – Read & Query Interfaces | Getter puntuali e predicati, storico indicizzato dai log. |
| D-59 – Smart Contract Events & Custom Errors | Eventi ordinati, custom errors e azioni degli handler. |
| D-60 – Blockchain Event Processing | Polling, checkpoint verificato e attività di notifica persistenti. |
| D-61 – Storage, Gas & Testing | Costi, invarianti e verifiche previste per contratti e backend. |

## 3. Responsabilità dei due contratti

**APIGovernance** è la fonte autorevole per API, proprietario, baseline, attestazioni accettate, nonce consumati, proposte, opposizioni, release, politica e chiavi notarili. **ConsumerDependencyRegistry** registra, rimuove ed enumera gli aderenti attuali. Per una proposta già aperta decide l’eleggibilità esclusivamente lo snapshot del Governance.

Organizzazione prevista, senza ulteriori contratti da distribuire:

```text
blockchain/
└── contracts/
    ├── APIGovernance.sol
    ├── ConsumerDependencyRegistry.sol
    └── interfaces/
        ├── IAPIGovernance.sol
        └── IConsumerDependencyRegistry.sol
```

Le due interfacce espongono le letture necessarie in entrambe le direzioni. OpenZeppelin Contracts 5.6.1 (lockfile) fornisce AccessControl per i privilegi, EnumerableSet.AddressSet per gli insiemi, EIP712 per il dominio ed ECDSA per il recupero del firmatario. Le organizzazioni firmano con il wallet. Il backend conserva soltanto la privata notarile attiva.

## 4. Interazioni e One-Time Binding

Il Registry nasce con il riferimento al Governance nullo. Il costruttore del Governance riceve l’indirizzo del Registry e lo mantiene immutabile. Durante il binding l’amministratore del Registry fornisce un Governance non nullo con codice. Il Registry interroga `getRegistryAddress()` e accetta solo il proprio indirizzo come risposta. Un secondo binding riuscito è impossibile. Entrambi i getter degli indirizzi sono accessibili prima del collegamento. Il bootstrap, le modifiche delle dipendenze e l’ammissione richiedono collegamento completo. Le chiamate di verifica e di binding non hanno quella precondizione.

## 5. Configurazione iniziale e deployment

I costruttori e le loro firme sono riportati nel catalogo (§17). Validare amministratore e Registry, presenza di codice nel Registry, durata positiva, una chiave attiva non nulla e al massimo due riserve distinte, non nulle e diverse dall’attiva. Applicare la separazione delle identità di D-42. Durata immutabile per istanza: demo 120 s, esempio operativo 72 h. Dopo il binding leggere riferimenti reciproci, politica Backward/1, attiva e riserve. Usare le ricevute di deployment per conservare indirizzi, numeri e hash dei blocchi iniziali.

Dopo il binding il Consortium Administrator predispone il manifest pubblico D-112 di [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md), ricavando dalla ricevuta di creazione di APIGovernance indirizzo, numero/hash del blocco e hash della transazione, insieme a chainId e deploymentId amministrativo. Il manifest e l'ABI pubblica vengono distribuiti ai Provider tramite il provisioning dell'ambiente; nessuna nuova interfaccia Solidity è necessaria.

```mermaid
sequenceDiagram
    actor Admin
    participant R as ConsumerDependencyRegistry
    participant G as APIGovernance

    Admin->>R: deploy(admin)
    Admin->>G: deploy(admin, R, durata, attiva, riserve)
    Admin->>R: bindGovernance(G)
    R->>G: getRegistryAddress()
    G-->>R: R
    R-->>Admin: GovernanceBound
    Admin->>R: getGovernanceAddress()
    Admin->>G: getRegistryAddress(), getCompatibilityPolicy()
    Admin->>G: activeNotary(), getStandbyNotaries()

```

## 6. Identità e registrazione

Il nome canonico è uno slug ASCII lungo 1–64 caratteri conforme a `^[a-z0-9]+(?:-[a-z0-9]+)*$`. Per esempio `ordini-v2` è valido, mentre `Ordini`, `ordini--v2`, underscore, Unicode, spazi e trattini terminali o iniziali causano revert. Frontend e backend adottano lo stesso controllo. Il contratto verifica senza correggere l’input. Questa regola riguarda il nome stabile, indipendente dalla versione della specifica.

`computeApiId` verifica indirizzo Provider non nullo e slug valido e calcola `keccak256(abi.encode(provider, apiName))`. Nessun packing. A parità di nome Provider diversi identificano API distinte. L’amministratore registra una sola volta la baseline validata, canonicalizzata, archiviata e sottoposta a SHA-256 off-chain. Il contratto deriva l’ID, fissa proprietario e versione 1, autorizza la tripla iniziale senza proposta ordinaria né firma EIP-712. Il proprietario è immutabile.

## 7. Strutture dati Solidity

```solidity
struct Api {
    bool exists;
    address provider;
    string apiName;
    uint256 latestApprovedVersion;
    bytes32 latestApprovedHash;
    uint256 pendingProposalId;
}

mapping(bytes32 => Api) private apis;

enum ProposalState {
    Pending,
    Approved,
    Rejected
}

uint256 private nextProposalId = 1;

struct Attestation {
    bytes32 apiId;
    address provider;
    uint256 baselineVersion;
    bytes32 baselineHash;
    uint256 candidateVersion;
    bytes32 openApiHash;
    bytes32 reportHash;
    bool hasBreaking;
    bytes32 strategyId;
    uint256 policyVersion;
    bytes32 nonce;
    uint256 expiresAt;
}

struct Proposal {
    bool exists;
    uint256 proposalId;

    bytes32 apiId;
    address provider;

    uint256 baselineVersion;
    bytes32 baselineHash;

    uint256 candidateVersion;
    bytes32 openApiHash;
    bytes32 reportHash;

    bool hasBreaking;
    bytes32 strategyId;
    uint256 policyVersion;

    bytes32 attestationDigest;
    address notarySigner;

    ProposalState state;

    uint256 createdAt;
    uint256 deadline;
    uint256 finalizedAt;

    uint256 eligibleConsumerCount;
    uint256 objectionThreshold;
    uint256 objectionCount;
}

mapping(uint256 => Proposal) private proposals;

mapping(bytes32 => bool) private usedNonces;

mapping(uint256 => address[])
    private proposalConsumers;

mapping(uint256 => mapping(address => bool))
    private snapshotEligibility;

mapping(uint256 => mapping(address => bool))
    private objections;

struct ReleaseAuthorization {
    bool authorized;
    bytes32 openApiHash;
}

mapping(
    bytes32 => mapping(
        uint256 => ReleaseAuthorization
    )
) private authorizedReleases;

struct CompatibilityPolicy {
    bytes32 strategyId;
    uint256 policyVersion;
}

enum NotaryKeyStatus {
    Unregistered,
    Standby,
    Active,
    Retired
}

mapping(address => NotaryKeyStatus)
    private notaryKeys;

address public activeNotary;
```

La presenza è esplicita: il valore di default dell’enum Pending non dimostra l’esistenza di una proposta. Zero è la sentinella per lo slot libero. Ogni ammissione assegna il prossimo ID globale da 1, anche per tentativi successivi della stessa versione. Il revert non consuma l’ID. Nel Fast-Track `createdAt == finalizedAt`; deadline, numerosità, soglia e opposizioni sono zero e lo snapshot è assente. Nella Pending `createdAt = block.timestamp`, `finalizedAt = 0` e il conteggio iniziale è zero. La proposta conserva digest e indirizzo recuperato. Firma completa e documenti restano negli archivi off-chain.

Lo storage conserva inoltre la politica `CompatibilityPolicy private currentPolicy` e la durata `uint256 public immutable objectionWindowDuration`. Gli snapshot e le opposizioni restano consultabili dopo la finalizzazione.

## 8. Consumer Dependency Registry Interface

L’amministratore modifica `mapping(bytes32 => EnumerableSet.AddressSet) consumersByApi`. Prima di iscrivere o rimuovere consulta l’esistenza dell’API nel Governance. All’iscrizione consulta anche il proprietario per escludere l’autoiscrizione. Un indirizzo non nullo può appartenere una sola volta all’insieme. Una rimozione richiede dipendenza esistente. Appartenenza, elenco e conteggio sono leggibili senza privilegi. L’ordine dell’insieme non è stabile: identificare il Consumer tramite indirizzo. Queste modifiche influiscono solo sulle aperture successive.

## 9. Proposal Admission Interface

Il Provider invoca `createProposal(attestation, signature)`. Il contratto verifica binding, API esistente, uguaglianza fra mittente, proprietario e Provider attestato, versione e hash della baseline corrente, candidata pari alla baseline più uno, politica e revisione correnti, slot Pending libero. Verifica dominio e firma EIP-712, attiva presente e corrispondente al firmatario recuperato, nonce libero e `block.timestamp < expiresAt`. Nessun parametro esterno sostituisce un campo firmato.

Una sola transazione assegna ID, consuma definitivamente il nonce, registra digest, firmatario e proposta. Con flag falso approva subito, autorizza la release e aggiorna la baseline. Con flag vero acquisisce lo snapshot e occupa lo slot. Se una fase fallisce, nessun effetto persiste. Nessun rigetto applicativo per una richiesta invalida. Il frontend estrae l’ID effettivo da ProposalCreated nella ricevuta riuscita del contratto configurato; il valore simulato con eth_call non riserva l’ID.

## 10. Consumer Snapshot Management

Solo all’apertura Pending, APIGovernance legge `getConsumers(apiId)` dal Registry collegato, copia gli indirizzi in `proposalConsumers[id]` e marca `snapshotEligibility[id][consumer]`. Nella stessa transazione fissa numerosità, soglia e deadline. La rimozione successiva di un Consumer conserva il suo diritto, l’aggiunta successiva non lo estende. L’array serve per enumerare i destinatari, il mapping per verificare in tempo costante. Nessuno snapshot parziale può sopravvivere al revert.

## 11. Objection Interface

`submitObjection(proposalId)` identifica il Consumer tramite msg.sender. Richiede proposta esistente e Pending, timestamp strettamente prima della deadline, appartenenza allo snapshot e nessuna precedente opposizione. Marca `objections[id][sender]`, incrementa una volta il contatore ed emette ObjectionSubmitted. L’opposizione è irrevocabile. Raggiungere la soglia non chiude anticipatamente la finestra. Non sono previsti voto favorevole, modifica, ritiro o motivazione obbligatoria.

## 12. Finalization Interface

Chiunque può chiamare `finalizeProposal` dalla deadline inclusa. Controllare proposta esistente e Pending, slot riferito alla stessa proposta e baseline ancora coerente. Non occorre riesaminare politica o firma notarile correnti. La soglia fissata all’apertura è 0 se N=0, altrimenti `(N / 2) + 1` con divisione intera. Il rigetto richiede `N > 0 && objectionCount >= objectionThreshold`. Non esiste quorum di partecipazione. Nessuna finalizzazione automatica o anticipata.

| N | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 10 | 20 | 100 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Soglia | 0¹ | 1 | 2 | 2 | 3 | 3 | 4 | 6 | 11 | 51 |

¹ Lo snapshot vuoto attende l’intera finestra e viene approvato alla finalizzazione. Entrambi gli esiti fissano finalizedAt, liberano lo slot e sono irreversibili. L’approvazione aggiorna baseline e autorizzazione. Il rigetto conserva entrambe, incluso lo storico dei tentativi. Gli eventi sono descritti al §18.

## 13. Release Authorization Interface

La coppia (apiId, version) individua un record con flag authorized e digest. Può esistere un solo hash approvato per coppia. Il Gate chiede direttamente `isReleaseAuthorized(apiId, version, runtimeHash)`. Occorrono autorizzazione esistente e hash esatto. La release iniziale e tutte quelle approvate restano utilizzabili, anche per rollback. Aperture, rigetti, rotazioni e cambi politica preservano le autorizzazioni precedenti. La versione in esecuzione può differire dalla Current Baseline.

Il Gate è incorporato in ciascuna release FastAPI e verifica contesto, specifica runtime e tripla durante il lifespan. D-107–D-115 in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md) specificano l'uso diretto della funzione in sola lettura e il comportamento Fail-Closed, anche per timeout o errori RPC. La readiness e il routing Nginx sono responsabilità off-chain del deployment; nessuna ulteriore transazione o evento è necessario per lo switch o il rollback.

## 14. Compatibility Policy Interface

Al deployment la politica globale è `keccak256(bytes("BackwardCompatibilityStrategy"))`, revisione 1. Il setter amministrativo riceve solo lo strategyId. Ogni chiamata valida incrementa la revisione, anche a identificatore invariato. Il getter restituisce entrambi i valori da un singolo stato. La configurazione globale, la versione dell’API e quella del software Python sono concetti distinti.

| Operazione | Coppia letta on-chain | Implementazione esemplificativa |
| --- | --- | --- |
| Deployment | Backward/1 | BackwardCompatibilityStrategyV1 |
| Cambio strategia | Strict/2 | StrictCompatibilityStrategyV1 |
| Revisione regole | Strict/3 | StrictCompatibilityStrategyV2 |
| Ritorno a Backward | Backward/4 | BackwardCompatibilityStrategyV1 |

Il livello applicativo mappa la coppia esatta alla revisione autorizzata, anche quando due versioni riusano la stessa implementazione. Inietta la strategia nel Checker, che rimane indipendente dalla rete. Nessun fallback su coppia sconosciuta. Il cambio tra politiche già supportate non richiede riavvio. Nuovo codice Python può richiedere un aggiornamento applicativo. Le attestazioni obsolete sono rifiutate all’ammissione. Le proposte ammesse mantengono le condizioni storiche.

## 15. Notary Key Management Interface

Solo l’amministratore registra Unregistered→Standby, ritira Standby→Retired, ruota Active→Retired e Standby→Active atomicamente, revoca l’attiva anche senza sostituta o attiva una Standby se activeNotary è zero. Registrazione con indirizzo non nullo, distinto, mai ritirato e nel limite. Le riserve sono un insieme enumerabile; la cardinalità viene dall’insieme. Invarianti separati: `0 <= activeCount <= 1`, `0 <= standbyCount <= 2` e `activeCount + standbyCount <= 3`. Anche dopo la revoca è vietata la terza riserva. Solo la chiave attiva al momento dell’ammissione è accettabile. Nonce consumati, stato delle proposte e autorizzazioni delle release sopravvivono al cambio. Verifica e custodia restano quelle di D-42.

## 16. Read & Query Interfaces

Tutte le letture sono prive di privilegi. Il comportamento per entità mancanti e i valori sentinella sono specificati per funzione nel catalogo seguente. Interrogare la blockchain per stato autorevole e SQLite per l’indice consultabile tramite API. Gli eventi permettono di trovare ID da usare nelle query puntuali. Non sono previsti getter globali che enumerino tutte le API, proposte, release o opposizioni storiche. Le interfacce REST di consultazione, definite in D-70 di [REST_API.md](REST_API.md), utilizzano la blockchain per recuperare lo stato autorevole e SQLite per gli elenchi e lo storico indicizzato. L’autenticazione REST mediante API Key e l’autorizzazione applicativa per risorsa non modificano i privilegi delle interfacce Solidity. In particolare, `finalizeProposal` rimane un’operazione permissionless anche per account privi di credenziali REST.

## 17. Catalogo ABI complessivo

**G** indica APIGovernance, **R** ConsumerDependencyRegistry. **A** indica il Consortium Administrator autorizzato mediante AccessControl del contratto emittente. Per questa specifica il privilegio amministrativo è DEFAULT_ADMIN_ROLE, assegnato ad admin al deployment di ciascuna istanza. Ogni scrittura A può fallire con AccessControlUnauthorizedAccount. Il costruttore inizializza il ruolo senza richiedere un ruolo preesistente. Le letture sono permissionless, non cambiano lo stato e non producono log. Le operazioni prive di indicatore view/pure sono nonpayable, inclusi i costruttori (privi di visibilità ABI). Le dichiarazioni indicano la superficie esterna; i getter automatici hanno la stessa firma esterna di una funzione view. Interfacce minime reciproche: G usa getGovernanceAddress/getConsumers, R usa getRegistryAddress/apiExists/getApiProvider.

| Contratto | Dichiarazione | Accesso, condizioni ed effetto o risposta per assenza | Eventi in caso di successo | Errori applicabili (§19) |
| --- | --- | --- | --- | --- |
| R | `constructor(address admin);` | A iniziale non zero → assegna ruolo amministrativo; riferimento nullo | RoleGranted | ZeroAddress |
| G | `constructor(address admin, address registryAddress, uint256 objectionWindowDuration, address initialNotary, address[] memory standbyNotaries);` | A e Registry validi, durata positiva, chiavi valide (§5) → inizializza riferimenti, durata, politica e chiavi | RoleGranted, inizializzazione §18 | ZeroAddress, InvalidConfiguration, InvalidNotaryKeyStatus, StandbyLimitReached |
| R | `function bindGovernance(address governanceAddress) external;` | A, binding libero, codice e riferimento reciproco → collegamento definitivo | GovernanceBound | ZeroAddress, AlreadyBound, InvalidBinding |
| G | `function getRegistryAddress() external view returns (address);` | Sempre disponibile; indirizzo immutabile del Registry | — | — |
| R | `function getGovernanceAddress() external view returns (address);` | Sempre disponibile; zero prima del binding | — | — |
| G | `function computeApiId(address provider, string calldata apiName) external pure returns (bytes32);` | Provider non zero e nome valido → ID calcolato anche per API non registrate | — | ZeroAddress, InvalidApiName |
| G | `function registerBaseline(address provider, string calldata apiName, bytes32 baselineHash) external returns (bytes32 apiId);` | A, binding completo, Provider valido, slug valido, ID libero → crea v1, baseline e release | ApiRegistered, ReleaseAuthorized | NotBound, ZeroAddress, InvalidApiName, ApiAlreadyRegistered |
| R | `function registerConsumer(bytes32 apiId, address consumer) external;` | A, binding completo, API esistente, indirizzo valido, distinto dal Provider e assente → aggiunge | ConsumerRegistered | NotBound, ApiNotFound, ZeroAddress, ProviderAsConsumer, DuplicateConsumer |
| R | `function removeConsumer(bytes32 apiId, address consumer) external;` | A, binding completo, API esistente e adesione presente → rimuove | ConsumerRemoved | NotBound, ApiNotFound, DependencyNotFound |
| R | `function isConsumer(bytes32 apiId, address consumer) external view returns (bool);` | Appartenenza corrente. Assenza di dipendenza o API → false, anche prima del binding | — | — |
| R | `function getConsumers(bytes32 apiId) external view returns (address[] memory);` | API esistente → indirizzi correnti, anche array vuoto. Prima del binding o API assente → revert | — | NotBound, ApiNotFound |
| R | `function getConsumerCount(bytes32 apiId) external view returns (uint256);` | API esistente → cardinalità, anche zero. Prima del binding o API assente → revert | — | NotBound, ApiNotFound |
| G | `function createProposal(Attestation calldata attestation, bytes calldata signature) external returns (uint256 proposalId);` | Provider proprietario; tutti i controlli del §9 → ammissione atomica e ID assegnato | Fast-Track o Pending, §18 | NotBound, ApiNotFound, UnauthorizedProvider, PendingProposalExists, InvalidBaseline, InvalidCandidateVersion, InvalidCompatibilityPolicy, NoActiveNotary, InvalidNotarySignature, NonceAlreadyUsed, AttestationExpired |
| G | `function getProposalConsumers(uint256 proposalId) external view returns (address[] memory);` | Richiede proposta esistente → copia dello snapshot; Fast-Track o zero aventi diritto → array vuoto | — | ProposalNotFound |
| G | `function isEligibleConsumer(uint256 proposalId, address consumer) external view returns (bool);` | Membership nello snapshot. Proposta assente, Fast-Track o indirizzo assente → false | — | — |
| G | `function submitObjection(uint256 proposalId) external;` | Consumer eleggibile, Pending, finestra aperta, prima opposizione → marca e incrementa | ObjectionSubmitted | ProposalNotFound, InvalidProposalState, ObjectionWindowClosed, ConsumerNotEligible, DuplicateObjection |
| G | `function hasObjected(uint256 proposalId, address consumer) external view returns (bool);` | Presenza di opposizione registrata. Proposta o opposizione assente → false | — | — |
| G | `function finalizeProposal(uint256 proposalId) external;` | Qualsiasi account, Pending coerente, deadline raggiunta → stato terminale, slot libero e, se approvata, nuova autorizzazione | ReleaseAuthorized solo se approvata, poi ProposalFinalized | ProposalNotFound, InvalidProposalState, InvalidBaseline, ObjectionWindowStillOpen |
| G | `function isReleaseAuthorized(bytes32 apiId, uint256 version, bytes32 runtimeHash) external view returns (bool);` | Restituisce true solo per tripla esatta autorizzata; API/versione/hash assenti → false | — | — |
| G | `function getAuthorizedRelease(bytes32 apiId, uint256 version) external view returns (bool authorized, bytes32 openApiHash);` | Coppia approvata → (true, hash); assente → (false, bytes32(0)) | — | — |
| G | `function setCompatibilityPolicy(bytes32 newStrategyId) external;` | A → imposta la strategia e incrementa la revisione anche se lo strategyId rimane uguale | CompatibilityPolicyUpdated | accesso A |
| G | `function getCompatibilityPolicy() external view returns (bytes32 strategyId, uint256 policyVersion);` | Sempre → coppia globale corrente nella stessa lettura | — | — |
| G | `function registerStandbyNotary(address key) external;` | A, indirizzo dedicato non zero, Unregistered, capacità disponibile → Standby | NotaryKeyRegistered | ZeroAddress, InvalidNotaryKeyStatus, StandbyLimitReached |
| G | `function retireStandbyNotary(address key) external;` | A, Standby → Retired, rimuove dall’insieme | NotaryKeyRetired | InvalidNotaryKeyStatus |
| G | `function rotateNotary(address newKey) external;` | A, attiva presente e sostituta Standby → ritira vecchia e attiva sostituta | NotaryKeyRetired, NotaryKeyActivated, NotaryRotated | NoActiveNotary, InvalidNotaryKeyStatus |
| G | `function revokeActiveNotary() external;` | A, attiva presente → Retired, activeNotary zero | NotaryKeyRetired, NotaryRevoked | NoActiveNotary |
| G | `function activateStandbyNotary(address key) external;` | A, nessuna attiva, sostituta Standby → Active | NotaryKeyActivated | InvalidNotaryKeyStatus |
| G | `function activeNotary() external view returns (address);` | Getter automatico; indirizzo attivo, zero in emergenza | — | — |
| G | `function getNotaryKeyStatus(address key) external view returns (NotaryKeyStatus);` | Indirizzo sconosciuto → Unregistered; altrimenti stato registrato | — | — |
| G | `function getStandbyNotaries() external view returns (address[] memory);` | Elenco delle riserve correnti; vuoto se assenti | — | — |
| G | `function getStandbyCount() external view returns (uint256);` | Cardinalità delle riserve; zero se assenti | — | — |
| G | `function apiExists(bytes32 apiId) external view returns (bool);` | ID sconosciuto → false | — | — |
| G | `function getApi(bytes32 apiId) external view returns (Api memory);` | Record completo; ID sconosciuto → revert | — | ApiNotFound |
| G | `function getApiProvider(bytes32 apiId) external view returns (address);` | Proprietario immutabile; ID sconosciuto → revert | — | ApiNotFound |
| G | `function getBaseline(bytes32 apiId) external view returns (uint256 version, bytes32 openApiHash);` | Versione e hash approvati; ID sconosciuto → revert | — | ApiNotFound |
| G | `function getPendingProposalId(bytes32 apiId) external view returns (uint256);` | API esistente → ID aperto o zero se slot libero; ID API sconosciuto → revert | — | ApiNotFound |
| G | `function getProposal(uint256 proposalId) external view returns (Proposal memory);` | Record del tentativo storico; ID zero o sconosciuto → revert | — | ProposalNotFound |
| G | `function isNonceUsed(bytes32 nonce) external view returns (bool);` | Nonce consumato → true; sconosciuto → false | — | — |
| G | `function objectionWindowDuration() external view returns (uint256);` | Getter automatico della durata positiva immutabile | — | — |

**Superficie ereditata.** Su entrambi i contratti AccessControl espone `DEFAULT_ADMIN_ROLE() → bytes32` (getter), `hasRole(bytes32,address) → bool`, `getRoleAdmin(bytes32) → bytes32` e `supportsInterface(bytes4) → bool` come letture pubbliche. L’assenza di assegnazione dà false; il ruolo amministratore di default è zero. `grantRole(bytes32,address)` e `revokeRole(bytes32,address)` sono pubbliche nonpayable riservate all’amministratore del ruolo. Emettono RoleGranted/RoleRevoked solo per un cambio effettivo. `renounceRole(bytes32,address)` è pubblica nonpayable e richiede conferma del proprio indirizzo; rimuove la propria assegnazione ed emette RoleRevoked se presente. Si applicano gli errori standard di accesso e conferma. Su G, EIP712 espone `eip712Domain() public view returns (bytes1 fields,string name,string version,uint256 chainId,address verifyingContract,bytes32 salt,uint256[] extensions)` per consultare i campi del dominio secondo IERC5267, senza privilegi o effetti. Il dominio firmato resta quello a quattro campi di D-39. ECDSA ed EnumerableSet sono librerie interne.

## 18. Eventi Solidity

| Emittente | Firma Solidity | Operazione, condizione e dati | Handler o componente interessato |
| --- | --- | --- | --- |
| R | `event GovernanceBound(address indexed governance);` | Binding riuscito, una volta. Governance identifica il peer permanente. | Verificare e indicizzare il legame. |
| R | `event ConsumerRegistered(bytes32 indexed apiId,address indexed consumer);` | Adesione aggiunta al Registry. | Aggiungere la dipendenza corrente. |
| R | `event ConsumerRemoved(bytes32 indexed apiId,address indexed consumer);` | Adesione rimossa; snapshot preesistenti invariati. | Rimuovere la dipendenza corrente. |
| G | `event ApiRegistered(bytes32 indexed apiId,address indexed provider,string apiName);` | Bootstrap; API, proprietario e slug registrati. | Indicizzare identità e Provider; correlare al ReleaseAuthorized v1 dello stesso receipt. |
| G | `event ProposalCreated(uint256 indexed proposalId,bytes32 indexed apiId,address indexed provider,uint256 candidateVersion,bytes32 openApiHash,bool hasBreaking);` | Ogni ammissione; identifica il tentativo, l'API, il Provider, la versione candidata, il suo hash OpenAPI e il percorso di governance. Il digest dell'attestazione viene recuperato tramite `getProposal(proposalId)`. | Indicizzare la proposta, correlare attestazione e registrare PUBLISH_PROPOSAL; il frontend legge l'ID dal receipt. |
| G | `event ObjectionWindowOpened(uint256 indexed proposalId,bytes32 indexed apiId,uint256 eligibleConsumerCount,uint256 objectionThreshold,uint256 deadline);` | Solo Pending; emette cardinalità, soglia e termine fissati. | Registrare OPENING_NOTIFICATION e REMINDER_NOTIFICATION, con soglia temporale chain del reminder. |
| G | `event ObjectionSubmitted(uint256 indexed proposalId,address indexed consumer,uint256 objectionCount);` | Opposizione valida; mittente e nuovo totale. | 	Sincronizzare opposizione e conteggio; il Worker ricontrolla hasObjected per gli eventuali reminder. |
| G | `event ProposalFinalized(uint256 indexed proposalId,bytes32 indexed apiId,ProposalState finalState,uint256 objectionCount);` | Fast-Track o finalizzazione; stato terminale e conteggio conclusivo. | 	Aggiornare esito, registrare SYNC_FINALIZATION e impedire avvisi obsoleti. |
| G | `event ReleaseAuthorized(bytes32 indexed apiId,uint256 indexed version,bytes32 openApiHash);` | Bootstrap o approvazione; nuova tripla autorizzata. | Aggiornare indice release; per v1 correlata ad ApiRegistered creare PUBLISH_BASELINE. Per versioni successive la sincronizzazione Git deriva da ProposalFinalized. Il Gate consulta il contratto. |
| G | `event CompatibilityPolicyUpdated(bytes32 indexed previousStrategyId,uint256 previousVersion,bytes32 indexed newStrategyId,uint256 newVersion);` | Costruttore con coppia precedente (0,0), poi setter con coppia sostituita ed effettiva. | Registrare l'aggiornamento nello storico degli eventi e verificare il supporto applicativo della coppia strategia/versione corrente mediante lettura on-chain. |
| G | `event NotaryKeyRegistered(address indexed key);` | Deployment o registrazione di un indirizzo operativo nuovo. | Registrare la storia della chiave. |
| G | `event NotaryKeyActivated(address indexed key);` | Prima attiva, sostituzione o ripristino; key è la nuova attiva. | Registrare l'evento nello storico delle operazioni notarili e verificare l'allineamento della configurazione del backend mediante lettura diretta di `activeNotary()`. |
| G | `event NotaryKeyRetired(address indexed key);` | Ritiro definitivo esplicito, rotazione o revoca. | Chiudere l’intervallo di operatività. |
| G | `event NotaryRotated(address indexed previousKey,address indexed newKey);` | Rotazione completata tra i due indirizzi. | Correlare le transizioni della stessa transazione. |
| G | `event NotaryRevoked(address indexed previousKey);` | Revoca d’emergenza completata senza attiva. | Correlare il ritiro e segnalare la sospensione. |

**Ordine dei log applicativi nella stessa transazione**

| Operazione | Sequenza |
|---|---|
| Deployment G | CompatibilityPolicyUpdated per Backward/1, NotaryKeyRegistered e NotaryKeyActivated per la prima attiva, NotaryKeyRegistered per ciascuna riserva nell’ordine iniziale. La ricevuta del costruttore distingue inizializzazione e amministrazione successiva. |
| Bootstrap | ApiRegistered → ReleaseAuthorized |
| Fast-Track | ProposalCreated → ReleaseAuthorized → ProposalFinalized |
| Apertura Pending | ProposalCreated → ObjectionWindowOpened |
| Opposizione | ObjectionSubmitted |
| Approvazione alla finalizzazione | ReleaseAuthorized → ProposalFinalized |
| Rigetto | Solo ProposalFinalized |
| Rotazione | NotaryKeyRetired → NotaryKeyActivated → NotaryRotated |
| Revoca di emergenza | NotaryKeyRetired → NotaryRevoked |

Le altre operazioni della matrice emettono il solo evento indicato. Gli eventi di riepilogo notarile completano le transizioni individuali, senza raddoppiarne gli effetti. Nessun log applicativo sopravvive al revert. Ogni evento applicativo ha al massimo tre argomenti indexed. Per i topic ABI l’enum ProposalState è uint8. RoleGranted, RoleRevoked, RoleAdminChanged e gli eventuali eventi standard della libreria di dominio restano distinti dai trigger applicativi. I dati dei log non sostituiscono le letture on-chain di politica, chiave attiva e release.

## 19. Custom Errors

| Dichiarazione | Funzioni interessate | Condizione e significato per il frontend |
| --- | --- | --- |
| `error ApiNotFound(bytes32 apiId);` | Operazioni riguardanti API e getter specifici | API sconosciuta. |
| `error ApiAlreadyRegistered(bytes32 apiId);` | registerBaseline | Identità già registrata; escluso un secondo bootstrap. |
| `error UnauthorizedProvider(address sender);` | createProposal | Mittente, proprietario e Provider attestato discordano. |
| `error ProposalNotFound(uint256 proposalId);` | getProposal, getProposalConsumers, submitObjection, finalizeProposal | Proposta inesistente, incluso ID zero. |
| `error PendingProposalExists(bytes32 apiId);` | createProposal | Slot Pending già occupato. |
| `error InvalidBaseline();` | createProposal, finalizeProposal | Versione o hash usati discordano dalla baseline. |
| `error InvalidCandidateVersion();` | createProposal | Versione diversa dalla successiva ammessa. |
| `error InvalidCompatibilityPolicy();` | createProposal | Strategia o revisione attestata obsoleta. |
| `error InvalidNotarySignature();` | createProposal | Firma malformata, dominio errato o signer recuperato diverso dall’attiva. Utilizzare il recupero sicuro OpenZeppelin. |
| `error NoActiveNotary();` | createProposal, rotateNotary, revokeActiveNotary | Manca una chiave attiva. |
| `error NonceAlreadyUsed(bytes32 nonce);` | createProposal | Attestazione già consumata. |
| `error AttestationExpired(uint256 expiresAt);` | createProposal | Timestamp del blocco maggiore o uguale alla scadenza. |
| `error ConsumerNotEligible(address consumer);` | submitObjection | Mittente assente dallo snapshot. |
| `error DuplicateObjection();` | submitObjection | Mittente già opposto. |
| `error ObjectionWindowClosed();` | submitObjection | Deadline raggiunta. |
| `error ObjectionWindowStillOpen();` | finalizeProposal | Deadline non raggiunta. |
| `error InvalidNotaryKeyStatus();` | Costruttore G e amministrazione chiavi | Stato o combinazione non consentita, inclusa riattivazione o attivazione con sostituzione impropria. |
| `error StandbyLimitReached();` | Costruttore G, registerStandbyNotary | Limite delle riserve o del set operativo superato. |
| `error ZeroAddress();` | Costruttori, binding, computeApiId, bootstrap, iscrizione e registrazione chiavi | È richiesto un indirizzo non nullo. |
| `error NotBound();` | Bootstrap, scritture Registry, getter Registry che richiedono API esistente, createProposal | Configurazione reciproca incompleta. |
| `error AlreadyBound();` | bindGovernance | Il collegamento è definitivo. |
| `error InvalidBinding();` | bindGovernance | Peer senza codice, getter assente o riferimento reciproco errato. |
| `error InvalidConfiguration();` | Costruttore G | Registry privo di codice o durata non positiva. |
| `error InvalidApiName();` | computeApiId, registerBaseline | Slug o lunghezza non ammessi. |
| `error ProviderAsConsumer();` | registerConsumer | Proprietario della stessa API. |
| `error DuplicateConsumer();` | registerConsumer | Dipendenza già presente. |
| `error DependencyNotFound();` | removeConsumer | Dipendenza assente. |
| `error InvalidProposalState();` | submitObjection, finalizeProposal | Stato terminale o slot incoerente con la proposta da finalizzare. |

Tutti gli errori annullano l’intera operazione, inclusi nonce, ID, contatori, release e log. Il client può decodificare il selettore e gli argomenti con l’ABI del contratto emittente. Per AccessControl usare `AccessControlUnauthorizedAccount(address account,bytes32 neededRole)` e `AccessControlBadConfirmation()`. Nessuna precedenza prescritta fra violazioni indipendenti.

## 20. Blockchain Event Listener

Il livello infrastrutturale del backend acquisisce i log dei due contratti in sola lettura tramite polling HTTP JSON-RPC e web3.py, indipendentemente da richieste REST e frontend. Usare intervalli espliciti da fromBlock a toBlock inclusi con `w3.eth.get_logs(filter_params)`, filtrando gli indirizzi configurati e decodificando con l’ABI associata a ogni emittente. Il metodo è presente nel [sorgente web3.py v8.0.0](https://github.com/ethereum/web3.py/blob/v8.0.0/web3/eth/eth.py). Intervallo positivo configurabile, inizialmente `EVENT_POLL_INTERVAL_SECONDS=2`. La dimensione dei batch dipenderà dalle verifiche implementative.

Al primo avvio partire dal primo blocco di deployment pertinente (ricevute registrate insieme alla configurazione dell’ambiente). Verificare rete, chain ID, indirizzi, deployment e corrispondenza ABI. Un topic coincidente da un altro indirizzo non autorizza il log. Un solo Listener logico per checkpoint e un’elaborazione coordinata delle attività per ambiente. Avvio e arresto sono gestiti con il lifecycle del backend; i processi FastAPI non avviano ciascuno un consumatore indipendente dello stesso checkpoint.

```text
backend/
└── app/
    ├── services/
    │   ├── compatibility/
    │   ├── notary/
    │   └── notifier/
    └── infrastructure/
        └── blockchain/
            ├── adapter.py
            ├── event_listener.py
            ├── event_dispatcher.py
            └── event_handlers.py
```

```mermaid
flowchart TD
    subgraph Backend["Backend FastAPI"]
        L["Listener"]
        D["Dispatcher"]
        H["Handlers"]
        W["Notification Worker"]
        N["Consortium Git & Notifier"]

        L --> D
        D --> H
        W --> N
    end

    DB[("SQLite")]
    G["Registry e Governance"]
    E["GitHub e SMTP"]

    G -->|log via web3.py| L
    H -->|eventi, indici, outbox, checkpoint| DB
    DB -->|attività| W
    N --> E

```

## 21. Event Dispatcher ed Event Handlers

Unire i log dei due contratti e ordenarli per `(blockNumber, transactionIndex, logIndex)` prima del dispatch. Il dispatcher usa emittente e tipo decodificato per scegliere l’handler del §18. Un handler aggiorna gli indici o registra attività persistenti. Gli effetti esterni sono riservati al worker. Gli eventi standard riconosciuti possono non richiedere un’azione di dominio. Un log applicativo rilevante sconosciuto o indecodificabile sospende il batch senza avanzare.

Durante l’elaborazione di `ProposalCreated`, il relativo handler recupera i dati immutabili della proposta tramite `getProposal(proposalId)` e associa la proposta all’attestazione conservata off-chain mediante `attestationDigest`, verificando anche l’ambiente blockchain, l’identità dell’API, il Provider e gli altri dati attestati, secondo D-68.

L’associazione viene conservata in SQLite in maniera idempotente. Qualora l’attestazione off-chain non sia disponibile, la proposta on-chain viene comunque indicizzata, segnalando la correlazione non risolta. La riconciliazione successiva non modifica lo stato della governance.

D-86 e D-87 di [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) definiscono le proiezioni e la tabella `proposal_attestations`. La correlazione opzionale usa FK composte che impongono lo stesso ambiente e digest per proposta e attestazione, oltre alle verifiche applicative dei dati attestati. L'assenza dell'associazione non impedisce l'indicizzazione di una proposta valida.

```mermaid
sequenceDiagram
    participant Governance
    participant Listener
    participant Dispatcher
    participant SQLite@{"type": "database"}
    participant Worker
    participant Notifier

    Governance->>Governance: ProposalCreated, ObjectionWindowOpened
    Listener->>Governance: get_logs(intervallo)
    Listener->>Dispatcher: log ordinati
    Dispatcher->>SQLite: proposta, pubblicazione, apertura, reminder e checkpoint (commit)
    Worker->>SQLite: recupera attività dovute
    Worker->>Governance: stato, deadline, getProposalConsumers(id)
    Worker->>Notifier: pubblicazione PR / avviso iniziale

    Note over Governance,Notifier: soglia chain del reminder

    Worker->>Governance: stato, tempo, hasObjected(id, consumer)
    Worker->>Notifier: reminder se ancora eleggibile
    Notifier-->>Worker: esito esterno
    Worker->>SQLite: registra esito

```

## 22. Checkpoint, ordinamento e idempotenza

Il checkpoint identifica ambiente di deployment, rete, istanze, numero e hash dell’ultimo blocco completamente elaborato. Conservare per evento chain_id, contract_address, block_number, block_hash, transaction_hash, transaction_index, log_index, event_name ed event_payload. L’identità logica univoca comprende ambiente, contratto, block hash e log index. Il duplicato già registrato non riapplica effetti su proposte, opposizioni, release o attività.

Acquisire e decodificare un intervallo gestibile. In una transazione SQLite salvare eventi, aggiornamenti locali e attività conseguenti e infine checkpoint con hash dell’ultimo blocco interamente coperto. Un intervallo valido senza log avanza comunque. Un errore RPC, di decodifica, handler o persistenza lascia il checkpoint precedente; in caso di errore nella transazione tutti gli aggiornamenti locali sono annullati.

L’idempotenza dell’elaborazione degli eventi blockchain è distinta dall’idempotenza delle richieste HTTP definita in D-74 di [REST_API.md](REST_API.md). La prima impedisce la duplicazione degli effetti off-chain dei log, mentre la seconda impedisce la duplicazione dei risultati associati alla medesima intenzione di richiesta REST. Entrambe sono distinte dalla Replay Protection delle attestazioni EIP-712.

D-88 di [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) formalizza `blockchain_events` ed `event_checkpoints`, con un checkpoint per ambiente dei due contratti. Log, header dei blocchi, dati immutabili e riferimenti dei receipt necessari al batch vengono acquisiti prima della transazione SQLite. Le proiezioni rispettano l'ordine dei log; `ApiRegistered` e `ReleaseAuthorized` della medesima transazione identificano la baseline iniziale, mentre `ReleaseAuthorized` per una versione successiva si correla al `ProposalFinalized` dello stesso receipt. La transazione locale registra log, proiezioni, associazioni e attività Outbox insieme al checkpoint, dopo averne ricontrollato il contesto e il valore iniziale.

```mermaid
flowchart TD
    Start((Start)) --> A["Leggi checkpoint e verifica hash"]
    A --> B["Recupera log e ordina"]
    B --> C["BEGIN SQLite"]
    C --> D["Inserisci eventi nuovi, aggiorna indici e attività"]
    D --> E{"Tutto l’intervallo elaborato?"}

    E -->|sì| F["Salva checkpoint e COMMIT"]
    E -->|no| G["ROLLBACK e ripresa dal checkpoint precedente"]

    F --> Stop((Stop))
    G --> Stop

```

## 23. Transactional Outbox, pubblicazioni e attività di notifica

D-95 e D-100 di [GIT_NOTIFIER.md](GIT_NOTIFIER.md) definiscono i trigger: ReleaseAuthorized v1 correlato ad ApiRegistered genera PUBLISH_BASELINE; ProposalCreated genera PUBLISH_PROPOSAL anche per Fast-Track; ObjectionWindowOpened genera OPENING_NOTIFICATION e REMINDER_NOTIFICATION; ProposalFinalized genera SYNC_FINALIZATION. Tutte le attività sono registrate atomicamente con log, proiezioni e checkpoint. Non pubblicare analisi non ammesse. Non introdurre nuovi eventi o funzioni Solidity.

Le tabelle outbox_tasks, git_publications e notifications sono definite in D-90 consolidata da D-105 in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md). Il Worker usa il tempo blockchain, verifica che la proposta sia Pending e la finestra ancora aperta, consulta getProposalConsumers e, per il reminder, hasObjected. La soglia temporale chain è deadline meno anticipo configurato (30 s demo, 1800 s operativo); next_attempt_at regola l'esecuzione locale. Il reminder non presuppone che la notifica iniziale sia stata ricevuta e può omettere il link PR se non disponibile. Il Registry corrente non determina i destinatari. Zero Consumer: nessun invio individuale.

Le operazioni Git/SMTP avvengono fuori dalla transazione SQLite. Git è riconciliato dopo esiti incerti; SMTP è best effort, con esito ambiguo registrato FAILED/SMTP_OUTCOME_UNKNOWN e nessun reinvio automatico. Non garantire Exactly-Once o consegna. Per Approved sincronizzare merge, per Rejected chiusura senza merge, senza effetti sulla decisione blockchain. La finestra non viene estesa a causa di ritardi off-chain. Gli endpoint GET D-71 di [REST_API.md](REST_API.md) espongono lo stato delle attività senza mutazioni.

## 24. Disconnessioni e reset

Al riavvio controllare l’hash del checkpoint prima di proseguire. Con blocco 102 completato e altezza 105, recuperare 103–105 inclusi. Un errore RPC lascia il cursore a 102. Un errore SQLite annulla l’unità corrente. Un esito GitHub incerto richiede riconciliazione remota; un errore SMTP temporaneo certo può essere ritentato entro la deadline, mentre un esito SMTP ambiguo è registrato senza reinvio automatico secondo D-103/D-104. Una proposta già terminale o una finestra conclusa impedisce notifiche obsolete.

Su Hardhat locale si assumono blocchi disponibili senza attese di conferme ulteriori. Hash discordante, checkpoint oltre la testa, contratti inattesi o reset impongono sospensione del Listener e degli invii riferiti allo storico dubbio. Riallineamento o inizializzazione del nuovo contesto sono controllati; chain ID e indirizzi possono coincidere dopo reset. Applicare D-39 anche alle chiavi e agli artefatti. Una rete distribuita richiederà regole specifiche di finalità. Il prototipo non esegue riconciliazione automatica generale delle riorganizzazioni.

```mermaid
sequenceDiagram
    participant Backend
    participant SQLite@{"type": "database"}
    participant RPC

    Backend->>SQLite: checkpoint 102, hash H
    Backend->>RPC: hash(102), head

    alt hash corretto e head = 105
        Backend->>RPC: get_logs(103..105)
        Backend->>SQLite: commit effetti e checkpoint 105
    else hash discordante o head #60; 102
        Backend->>Backend: sospendi elaborazione e avvisi
    end

```

## 25. Scenari completi di interazione

| Scenario | Comportamento osservabile |
| --- | --- |
| Bootstrap e Fast-Track | Dopo il binding il consorzio registra v1. Il Provider presenta una candidata v2 ammessa con flag falso. Il client ricava l’ID da ProposalCreated. Il Gate può verificare sia v2 sia v1. Nessuna notifica di apertura. |
| Finestra e adesioni | Quattro Consumer allo snapshot, soglia 3. Una rimozione successiva conserva il diritto originario. Due opposizioni permettono approvazione alla finalizzazione dalla deadline; tre provocano rigetto. |
| Rigetto e nuovo tentativo | Il rigetto libera lo slot. Un nuovo tentativo sulla stessa candidata richiede nuova analisi valida, attestazione e nonce differente. L’ID precedente resta nello storico. |
| Cambio amministrativo | Un cambio di politica o attiva prima dell’ammissione invalida l’attestazione obsoleta. Una proposta già ammessa si finalizza con le proprie condizioni. |
| Crash e recupero | Se il backend è spento, la chain prosegue. Al riavvio il Listener recupera i blocchi mancanti, il worker ignora finestre chiuse e riprende le attività ancora valide. Una transazione riuscita rimane valida anche se nessuna email è consegnata. |

## 26. Storage e complessità

Le mappe indicizzano direttamente API, proposte, opposizioni, autorizzazioni e nonce. Il Registry usa EnumerableSet per combinare appartenenza ed enumerazione. I contatori e i dati persistenti della proposta rendono la finalizzazione indipendente dalla dimensione dello snapshot.

| Operazione                          | Complessità rispetto ai Consumer |
| ----------------------------------- | -------------------------------- |
| Ricerca API                         | O(1)                             |
| Recupero baseline                   | O(1)                             |
| Registrazione Consumer              | O(1)                             |
| Rimozione Consumer                  | O(1)                             |
| Verifica appartenenza al Registry   | O(1)                             |
| Enumerazione Consumer               | O(N)                             |
| Creazione Fast-Track                | O(1)                             |
| Creazione Pending                   | O(N)                             |
| Enumerazione snapshot               | O(N)                             |
| Verifica appartenenza allo snapshot | O(1)                             |
| Presentazione opposizione           | O(1)                             |
| Finalizzazione                      | O(1)                             |
| Verifica autorizzazione release     | O(1)                             |
| Rotazione chiave notarile           | O(1)                             |

Le classi di costo sono rispetto al numero di Consumer, a dimensione degli altri input fissata. Una chiamata eth_call su array grandi comporta comunque elaborazione e trasferimento. La copia storica degli indirizzi e degli indici di eleggibilità cresce linearmente e rimane nello storage. Un’apertura oltre il gas disponibile fallisce interamente e può impedire nuove Pending per quell’API. Il limite pratico si misura; non è previsto un tetto arbitrario.

## 27. Invarianti

**On-chain.** Binding definitivo e anagrafica unica in G. Identità e Provider immutabili. ID assegnato non nullo e distinto per tentativo ammesso. Al massimo una Pending per API e presenza verificata separatamente dallo stato. Solo un’approvazione avanza la baseline; il rigetto conserva versione e release già autorizzate. Firma EIP-712, politica e attiva correnti, scadenza esclusiva e consumo del nonce valgono all’ammissione. Le successive operazioni amministrative non modificano proposte e autorizzazioni storiche. Elettorato, soglia e deadline fissati all’apertura. Una opposizione per avente diritto e conteggio ≤ numerosità. Finalizzazione dalla deadline, mai anticipata, stati terminali immutabili. I limiti Active/Standby valgono anche senza attiva.

**Off-chain.** Checker e Trusted Notary garantiscono la provenienza dell’analisi secondo D-43. Il Listener dipende da RPC, ABI e contesto corretti. Il cursore può avanzare solo su blocchi completamente elaborati insieme a eventi, indici e attività. Una nuova lettura degli stessi log non duplica gli effetti locali. Le chiavi delle organizzazioni restano nei wallet. Guasti a indici o notifiche non annullano decisioni on-chain. Nessun modulo backend finalizza automaticamente.

## 28. Testing previsto

| Area Hardhat | Casi da verificare |
| --- | --- |
| Deployment e Binding | Deployment valido. Parametri iniziali invalidi. Binding autorizzato. Binding non autorizzato. Tentativo di secondo binding. Indirizzo privo di codice. Governance associato a un Registry differente. Operazioni applicative prima del binding. Verifica del collegamento reciproco. |
| API Identity | Nomi validi. Nomi invalidi. Lunghezze limite. Coerenza di apiId tra Solidity, Python e TypeScript. Registrazione amministrativa. Registrazione duplicata. Bootstrap non autorizzato. Autorizzazione della release iniziale. |
| Consumer Registry | Registrazione e rimozione. Dipendenza duplicata. Dipendenza inesistente. API inesistente. Provider registrato come proprio Consumer. Operazioni non autorizzate. Enumerazione e appartenenza. |
| Proposal Admission | Fast-Track. Pending. Attestazione valida. Firma invalida. Firma di Notary non autorizzato. Nonce già consumato. Attestazione scaduta. Baseline obsoleta. Politica obsoleta. Versione candidata errata. Provider non proprietario. Slot Pending già occupato. Revert senza modifiche parziali. Proposte indipendenti relative ad API differenti. |
| Snapshot | Snapshot corretto. Snapshot con zero Consumer. Registrazione di un Consumer dopo l'apertura. Rimozione di un Consumer dopo l'apertura. Preservazione dello snapshot dopo la finalizzazione. Coerenza tra array e mapping. Soglia immutabile. |
| Opposizioni | Opposizione valida. Opposizione duplicata. Mittente non eleggibile. Proposta inesistente. Proposta terminale. Opposizione prima della deadline. Opposizione esattamente alla deadline. Opposizione dopo la deadline. Ulteriori opposizioni dopo il raggiungimento della soglia, ma prima della deadline. |
| Finalizzazione | Finalizzazione permissionless. Finalizzazione anticipata rifiutata. Finalizzazione esattamente alla deadline. Opposizioni per la maggioranza assoluta dello snapshot, pari a `floor(N / 2) + 1` per N > 0, dove N è il numero dei Consumer presenti nello snapshot. Zero Consumer. Zero opposizioni. Doppia finalizzazione. Liberazione dello slot Pending. Nessuna verifica retroattiva di politica, chiave notarile o scadenza dell'attestazione. |
| Release Authorization | Release iniziale autorizzata. Nuova release approvata. Candidata Pending non autorizzata. Candidata rigettata non autorizzata. Hash errato. Versione errata. API errata. Conservazione delle autorizzazioni precedenti. Rollback. Nessuna sovrascrittura delle autorizzazioni. |
| Compatibility Policy | Inizializzazione Backward versione 1. Cambio strategia. Incremento automatico della versione. Nuova revisione della stessa strategia. Ritorno a una strategia precedente. Rifiuto di aggiornamenti non autorizzati. Rifiuto delle attestazioni obsolete. Conservazione delle condizioni delle proposte già ammesse. |
| Events & Custom Errors | Correttezza delle firme degli eventi. Valori degli argomenti. Parametri indexed. Ordine di emissione. Eventi del deployment. Eventi del Fast-Track. Eventi della Objection Window. Eventi di finalizzazione. Eventi amministrativi. Assenza di eventi applicativi persistenti a seguito di revert. Decodifica dei Custom Errors attraverso l'ABI. |
| Interoperabilità | Confrontare apiId in Solidity/Python/TypeScript sullo stesso Provider e slug; verificare revert sui nomi invalidi. Conservare i controlli su digest, firma e dodici campi di D-36–D-45. |

**pytest, integrazione off-chain.** Validare emittenti, ABI e decodifica partendo dal deployment. Simulare eventi multipli nella stessa transazione e transazioni di entrambi i contratti nello stesso blocco, batch vuoti, ripetizioni, errori RPC, SQLite e handler. Verificare rollback atomico e ripresa senza perdite al riavvio. Simulare le task bootstrap, pubblicazione, apertura, reminder e finalizzazione; PR temporaneamente assente, errore GitHub/SMTP, riconciliazione Git dopo crash, esito SMTP ambiguo senza reinvio, zero Consumer, modifica Registry dopo apertura, reminder prima/alla/dopo soglia chain, Consumer già opposto, finestra scaduta e proposta finalizzata prima dell'invio. Verificare l'indipendenza della notifica reminder dalla ricezione dell'opening e la possibilità di omettere il link PR non disponibile. Verificare l’arresto su hash incoerente, reset o checkpoint oltre altezza. In ogni scenario le anomalie off-chain preservano lo stato di governance.

Questi scenari non sono stati eseguiti. Il Golden Test Vector EIP-712 resta da generare e verificare.

## 29. Benchmark previsti

Ripetere le misure con 0, 1, 5, 10, 25, 50 e 100 Consumer. Registrare separatamente il gas delle ricevute per deployment dei due contratti, binding, bootstrap, iscrizione e rimozione, Fast-Track, Pending, opposizione, finalizzazione con ciascun esito, aggiornamento politica e operazioni sulle chiavi. Per la Pending confrontare apertura e dimensione dello snapshot. Distinguere il totale della transazione dai contributi di verifica firma, consumo nonce e copia, specificando quando un contributo è soltanto stimato. Per le letture RPC misurare latenza e dimensione della risposta separatamente dal gas pagato dal mittente nelle scritture. Integrare le misure off-chain di firma e digest previste in ATTESTATION.md. Nessuna misura eseguita o nuova soglia quantitativa.

## 30. Limiti, assunzioni e decisioni rinviate

Il consorzio è fidato per bootstrap, adesioni, amministrazione delle chiavi e politica. La firma dimostra autenticità dei dati attestati, mentre l’esecuzione del confronto resta off-chain. La disponibilità degli artefatti e di dati RPC storici condiziona l’audit. Il polling può ritardare un avviso. La mancata partecipazione non garantisce una revisione umana e per finalizzare occorre comunque una transazione.

La configurazione del Gate, il rollback e la strategia Docker/Nginx sono definiti in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md).

| Documento o fase | Decisioni ancora aperte |
|---|---|
| Implementazione | Compilazione delle interfacce, ABI generate, batch size, test end-to-end, interoperabilità e benchmark del gas. |

Per revisione del team: il catalogo esplicita i nomi degli errori aggiuntivi, gli argomenti indexed degli eventi amministrativi, l’ordine dei log iniziali e notarili e la semantica dei getter con elementi assenti. Queste convenzioni completano la superficie ABI senza introdurre nuove transizioni di governance.
