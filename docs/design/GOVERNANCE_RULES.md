# Governance delle proposte e autorizzazioni di rilascio

## 1. Obiettivo e perimetro

Il Governance Smart Contract decide se autorizzare una versione contrattuale di un’API. Il Consumer Dependency Registry conserva le adesioni dalle quali deriva il diritto di opposizione. Nel modello **Optimistic Governance / Time-Bounded Objection** una proposta ammessa segue il Fast-Track oppure resta aperta per una finestra di durata certa. La scadenza chiude la raccolta delle opposizioni. Una transazione di finalizzazione applica l’esito.

Identità, numerazione delle versioni e bootstrap seguono [API Identity](API_IDENTITY.md). Gli hash identificano gli artefatti canonici secondo [Canonicalization](CANONICALIZATION.md). Il significato di `hasBreaking` e la distinzione tra un esito conclusivo e un errore derivano dal [Compatibility Checker](COMPATIBILITY_CHECKER.md). APIGovernance e ConsumerDependencyRegistry sono collegati mediante One-Time Binding dopo il deployment. Firme, storage, eventi e sequenze delle transazioni sono specificati in [SMART_CONTRACT_INTERFACES.md](SMART_CONTRACT_INTERFACES.md).

## 2. Decisioni implementative D-24–D-35

| Decisione | Regola |
|---|---|
| D-24 – Roles & Access Control | Il consorzio amministra anche le chiavi notarili. Provider e Consumer hanno ruoli per API. Il Trusted Notary usa la sola chiave attiva (D-42). |
| D-25 – Consumer Dependency Registration | Il consorzio amministra le dipendenze per identità stabile dell’API. |
| D-26 – Proposal State Machine | Tre soli stati. Una richiesta che fallisce l’ammissione non entra nello storico delle proposte. |
| D-27 – Proposal Admission & Fast-Track | Entrambi i percorsi richiedono la firma della chiave notarile attiva all’ammissione e gli stessi controlli. Il Fast-Track registra e autorizza in una transazione. |
| D-28 – Objection Window Duration | Durata positiva stabilita al deployment, immutabile per istanza. |
| D-29 – Objection Threshold | Per un elettorato non vuoto il rigetto richiede la maggioranza assoluta degli aventi diritto. |
| D-30 – Objection Management | Una sola opposizione esplicita e irrevocabile per avente diritto e proposta. |
| D-31 – Consumer Snapshot | Elettorato, numerosità, soglia e deadline sono fissati all’apertura. |
| D-32 – Proposal Finalization | Dalla deadline qualsiasi account può invocare la finalizzazione. Il contratto calcola l’esito. |
| D-33 – Zero-Consumer Scenario | Con snapshot vuoto una proposta soggetta a revisione attende l’intera finestra. |
| D-34 – Compatibility Policy Authorization | Il consorzio autorizza on-chain una politica globale versionata. Il backend la applica off-chain. |
| D-35 – Previous Release Authorization | Una sola baseline corrente per API. Ogni release approvata conserva la propria autorizzazione. |

## 3. Ruoli e matrice delle autorizzazioni

Il Consortium Administrator è rappresentato nel prototipo da un account blockchain dedicato. Per i privilegi amministrativi si prevede OpenZeppelin `AccessControl`. Il Provider e il Consumer sono identificati dai rispettivi indirizzi Ethereum e firmano le proprie transazioni con MetaMask. I ruoli dipendono dall’API secondo D-01. Un’organizzazione può fornire un’API e consumarne un’altra.

La matrice seguente descrive le autorizzazioni relative alle operazioni di governance. L'accesso alle funzionalità applicative off-chain è disciplinato separatamente da D-64 in [REST_API.md](REST_API.md), mediante API Key associate agli indirizzi Ethereum e verifica dei privilegi on-chain. L'autenticazione REST non modifica le autorizzazioni Solidity né il carattere permissionless della finalizzazione.

| Operazione | Chi può eseguirla | Limite verificabile |
|---|---|---|
| Autorizzare la prima registrazione dell’API e della baseline | Consortium Administrator | Procedura manuale supervisionata D-04, una sola volta per API. Nessuna sovrascrittura. |
| Registrare o rimuovere una dipendenza | Consortium Administrator | Solo nel Registry e per API già registrate. |
| Aggiornare la politica globale | Consortium Administrator | Ogni aggiornamento effettivo incrementa la versione e genera un evento. |
| Gestire gli indirizzi notarili | Consortium Administrator | Registra e ritira riserve, ruota o revoca l’attiva, attiva una Standby in assenza di un’attiva. Le transizioni e gli eventi seguono D-42. |
| Presentare una proposta | API Provider proprietario | Firma con il proprio wallet e presenta un’attestazione valida per la propria API. Non sceglie politica, durata o aventi diritto. |
| Presentare un’opposizione | API Consumer incluso nello snapshot | Firma con il proprio wallet, una volta per proposta durante la finestra. |
| Produrre e firmare l’attestazione tecnica | Trusted Notary | Il backend custodisce solo la privata attiva. Le riserve restano offline. Sono attestabili solo analisi concluse con successo. |
| Finalizzare una proposta scaduta | Qualsiasi account | Operazione permissionless. Il mittente non può scegliere l’esito. |
| Consultare politica, dipendenze, proposte e autorizzazioni | Qualsiasi account con accesso in lettura alla rete | La lettura dello stato on-chain non attribuisce privilegi di scrittura. |

L’amministratore non può imporre un esito. Il Trusted Notary è privo di privilegi amministrativi, non presenta proposte o opposizioni per conto delle organizzazioni e non decide la governance. La finalizzazione permissionless non assegna alcun compito operativo al Notary Engine.

La separazione delle identità notarili, amministrative e operative delle organizzazioni è garantita dal provisioning amministrativo degli account dedicati, secondo D-42. Il ruolo notarile non attribuisce di per sé alcun diritto di opposizione. Il consorzio non registra gli indirizzi notarili come Provider o Consumer e non assegna loro privilegi amministrativi. Il contratto verifica il diritto di opposizione mediante lo snapshot della proposta; non implementa un vincolo globale di incompatibilità tra tutte le identità del consorzio.

## 4. Consumer Dependency Registry

Per ogni `apiId` il Registry associa un insieme di indirizzi Ethereum, comune a tutte le versioni dell’API. Sono previste registrazione, rimozione, verifica di appartenenza e consultazione dell’insieme. Scrive soltanto l’amministrazione autorizzata del consorzio tramite il proprio account, senza votazioni amministrative. Il Provider non può escludere un Consumer dalla propria proposta.

L’API deve esistere. Il Registry rifiuta l’indirizzo zero, le iscrizioni duplicate e l’iscrizione del Provider come Consumer della propria API. Registrazioni e rimozioni generano eventi on-chain. Il consorzio è responsabile della correttezza delle adesioni prima dell’apertura di una proposta. Dopo l’apertura valgono i diritti fissati nello snapshot (§10).

## 5. Macchina a stati delle proposte

| Origine | Condizione | Stato risultante |
|---|---|---|
| Richiesta di creazione | Controllo di ammissione fallito | Revert. Nessuna proposta registrata. |
| Richiesta ammessa | `hasBreaking=false` | `Approved` nella transazione di creazione |
| Richiesta ammessa | `hasBreaking=true` | `Pending` con snapshot e deadline |
| `Pending` | Finalizzazione dalla deadline, soglia di rigetto raggiunta con elettorato non vuoto | `Rejected` |
| `Pending` | Finalizzazione dalla deadline, soglia non raggiunta oppure elettorato vuoto | `Approved` |

`Approved` e `Rejected` sono terminali e irreversibili. Una proposta ammessa non può essere cancellata. Scadenza, raggiungimento della soglia e aggiornamento della politica non sono transizioni. Fino alla finalizzazione una proposta scaduta occupa ancora l’unico slot `Pending` dell’API. Le altre API possono procedere indipendentemente.

## 6. Controlli di ammissione e Fast-Track

Prima di usare `hasBreaking`, il Governance Smart Contract verifica per entrambi i percorsi:

1. L’API esiste, la sua identità coincide con quella attestata e il mittente è il Provider proprietario.
2. La firma EIP-712 è valida nel dominio del contratto e il firmatario recuperato coincide con l’attuale `activeNotary`. In assenza di un’attiva l’ammissione fallisce. Si usano i dati firmati, si verificano nonce libero e `block.timestamp < expiresAt`. Solo l’ammissione riuscita consuma il nonce e registra digest e firmatario. [Attestazione, D-40–D-44](ATTESTATION.md)
3. Versione **e** hash della baseline attestata coincidono con quelli correnti on-chain. La versione candidata è l’ultima approvata più uno. Per lo stesso `apiId` non esiste un’altra proposta `Pending`.
4. Identificatore della strategia e versione della politica attestati coincidono con entrambi i valori globali correnti on-chain.

Un fallimento causa revert anche nel Fast-Track. Il Provider ottiene una nuova analisi e attestazione se sono superate la baseline o la politica. Ogni tentativo ammesso ha un proprio `proposalId`.

Con **`hasBreaking=false`** il contratto registra la proposta, la approva, autorizza la release candidata e aggiorna la baseline, conservando lo storico ed emettendo gli eventi pertinenti nella stessa transazione atomica. Con **`hasBreaking=true`** registra la proposta `Pending`, acquisisce lo snapshot e stabilisce soglia e deadline. La candidata non riceve una nuova autorizzazione e la baseline resta quella approvata.

Il flag attesta che almeno una modifica richiede revisione quando vale `true`. Vi rientrano ogni `BREAKING`, ogni `UNKNOWN` e le modifiche strutturali `NON_BREAKING` soggette a Strict. Un errore tecnico impedisce di produrre un flag o un’attestazione utilizzabili. Al Notary compete l’esito tecnico della politica applicata. Al contratto compete la decisione di governance.

## 7. Objection Window e gestione temporale

La durata `objectionWindowDuration` è positiva, configurata al deployment e immutabile per quella istanza del Governance Smart Contract. Il Provider non può scegliere una durata per proposta, né l’amministratore cambiarla dopo il deployment. La durata di riferimento per la demo universitaria è **120 secondi**. **72 ore** sono un esempio operativo di progetto, senza valore di requisito di uno standard.

| Istante on-chain | Operazione ammessa su una proposta Pending |
|---|---|
| Apertura | `createdAt = block.timestamp` e `deadline = createdAt + objectionWindowDuration` |
| `block.timestamp < deadline` | Un avente diritto può opporsi. La finalizzazione è prematura. |
| `block.timestamp >= deadline` | La raccolta è chiusa. Si può finalizzare, anche nel blocco con timestamp uguale alla deadline. |

I due intervalli sono disgiunti. Nei test il tempo è quello della blockchain locale Hardhat, che può essere avanzato fino al confine esatto.

## 8. Soglia a maggioranza assoluta

Per `N = eligibleConsumerCount > 0`, la **soglia di opposizione** è il minimo numero di opposizioni necessario per il rigetto. La **maggioranza assoluta** richiede strettamente più della metà dell’intero snapshot. La formula intera è `objectionThreshold = floor(N / 2) + 1`. Il 50% esatto di un elettorato pari lascia la proposta sotto soglia.

| Consumer aventi diritto | Opposizioni necessarie per il rigetto |
|---:|---:|
| 1 | 1 |
| 2 | 2 |
| 3 | 2 |
| 4 | 3 |
| 5 | 3 |
| 6 | 4 |
| 10 | 6 |
| 20 | 11 |

Il **quorum di partecipazione** imporrebbe un minimo di partecipanti per decidere. Qui è assente. Il denominatore resta `N` anche se partecipa un solo Consumer. Il **silenzio-assenso** consente l’approvazione alla finalizzazione se `objectionCount < objectionThreshold`, anche con zero partecipanti. Da `objectionCount >= objectionThreshold` consegue il rigetto alla finalizzazione. Con un Consumer la sua opposizione equivale a un veto sulla singola proposta in finestra. Con due devono opporsi entrambi. Per `N=0` vale la regola separata del §12.

## 9. Gestione delle opposizioni

La partecipazione è facoltativa. Il contratto registra esclusivamente opposizioni esplicite. Per l’operazione `submitObjection(proposalId)` verifica l’esistenza della proposta, lo stato `Pending`, il timestamp strettamente anteriore alla deadline, l’appartenenza di `msg.sender` allo snapshot e l’assenza di una precedente opposizione dello stesso mittente per la proposta.

Un’opposizione valida incrementa `objectionCount` una sola volta e genera un evento on-chain. È irrevocabile e rimane nello storico. Non sono previsti voto favorevole, duplicazione, modifica o ritiro. Gli altri aventi diritto possono ancora opporsi fino al termine esclusivo della finestra anche dopo il raggiungimento della soglia. Nessuna motivazione testuale on-chain è obbligatoria. La discussione tecnica può svolgersi nella Pull Request del consorzio. Il silenzio di un Consumer non prova né l’esame della proposta né il suo assenso esplicito.

## 10. Consumer Snapshot

All’apertura della proposta `Pending` il Governance Smart Contract copia gli indirizzi registrati per quell’API in strutture associate al `proposalId`. Il prototipo usa la copia diretta, senza Merkle Tree, checkpoint o Registry versionato.

| Dato | Evoluzione |
|---|---|
| `eligibleConsumers`, `eligibleConsumerCount` | Insieme copiato e sua cardinalità, immutabili |
| `objectionThreshold`, `deadline` | Fissati all’apertura. Per lo snapshot vuoto il rigetto è escluso da D-33. |
| `objectionCount` | Contatore separato, inizialmente zero. Cresce per ogni opposizione valida. |

Chi viene rimosso dal Registry dopo l’apertura conserva il diritto di opporsi a quella proposta. Chi viene aggiunto dopo non lo acquisisce. Le variazioni si riflettono sulle proposte future. Il Consortium Git & Notifier reagisce a ObjectionWindowOpened e individua i destinatari tramite `getProposalConsumers(proposalId)`, anche se il Registry è cambiato. L'avviso iniziale riguarda l'intero snapshot; il reminder prima della deadline riguarda soltanto i Consumer dello snapshot per i quali `hasObjected(proposalId, consumer)` risulta false. L'assenza di opposizione non implica che non abbiano esaminato la proposta. Nessun obbligo di voto è introdotto e gli errori di notifica non estendono la finestra. [Git Notifier, D-100](GIT_NOTIFIER.md)

La copia protegge dalle modifiche retroattive dell’elettorato. La correttezza dell’insieme iniziale dipende dall’amministrazione del Registry. Il costo on-chain della copia cresce con il numero di indirizzi. La scalabilità sarà valutata misurando il gas a elettorati crescenti, senza fissare in anticipo un massimo di Consumer.

## 11. Finalizzazione permissionless

Qualsiasi account, incluso uno estraneo all’API, può invocare l’operazione `finalizeProposal(proposalId)`. Il contratto verifica esistenza, stato `Pending`, `block.timestamp >= deadline` e coerenza tra stato della proposta e baseline. Usa snapshot e contatore per determinare l’esito. La politica eventualmente aggiornata dopo l’ammissione non richiede una nuova analisi.

| Esito | Effetti nella stessa transazione atomica |
|---|---|
| `Approved` | Registra lo stato terminale, autorizza la candidata, aggiorna la baseline, libera lo slot `Pending` ed emette gli eventi di finalizzazione. |
| `Rejected` | Registra lo stato terminale, conserva baseline e autorizzazioni precedenti, libera lo slot ed emette gli eventi. Il tentativo rigettato non concede una nuova autorizzazione. |

Sono escluse finalizzazioni anticipate, anche a soglia raggiunta, e duplicate. Il frontend rende disponibile l’azione di finalizzazione dalla scadenza. Su Ethereum il passaggio del tempo non esegue funzioni. Serve una transazione valida e fino alla sua esecuzione la proposta resta `Pending`. Questa è la limitazione di disponibilità rispetto a NFR-08: nessun Consumer è indispensabile per sbloccare la proposta, ma qualcuno deve inviare la transazione. Il modello non introduce un finalizzatore automatico.

## 12. Gestione delle API senza Consumer

Sono consentiti bootstrap ed evoluzione anche per API senza adesioni. Con `hasBreaking=false` si applica il normale Fast-Track. Con `hasBreaking=true` la proposta entra in `Pending` con uno snapshot vuoto e per la durata ordinaria. Nessuno può opporsi, nemmeno un Consumer registrato dopo l’apertura. Una finalizzazione valida dalla deadline approva la candidata.

La condizione concettuale di rigetto è `(N > 0) AND (objectionCount >= objectionThreshold)`. Per `N=0` il contratto segue il ramo di approvazione senza applicare la formula di maggioranza. La soglia memorizzata per lo snapshot vuoto è zero.

## 13. Autorizzazione e versionamento delle politiche

**Fonte autorevole.** Il Governance Smart Contract registra una politica globale per tutte le API. All’inizio la coppia autorizzata è `BackwardCompatibilityStrategy`, versione **1**. L’identificatore della strategia è stabile, generico ed estendibile. La versione incrementale identifica la revisione autorizzata della politica. Il contratto non codifica un elenco chiuso delle due strategie attuali. NFR-04 richiede che nuove strategie possano essere integrate a parità di smart contract e interfacce REST.

**Aggiornamento.** Solo il Consortium Administrator può applicare `setCompatibilityPolicy`. Ogni aggiornamento effettivo stabilisce la politica, incrementa la versione e genera un evento, anche per regole aggiornate della stessa strategia. La nuova versione rende distinguibili le attestazioni precedenti anche se l’identificatore è uguale. Nessuna selezione da parte del Provider o personalizzazione per API. Prima di attivare operativamente una revisione occorre predisporre nel backend il supporto per quella coppia.

**Lettura coerente della politica.** Il livello applicativo recupera l’identificatore della strategia e la versione della politica dal Governance Smart Contract attraverso il Blockchain Adapter con web3.py. Li ottiene in un’unica lettura mediante `getCompatibilityPolicy()`, così la coppia proviene dallo stesso stato anche durante un aggiornamento. La firma è descritta in [SMART_CONTRACT_INTERFACES.md](SMART_CONTRACT_INTERFACES.md).

**Corrispondenza tra politica e implementazione.** Prima di avviare l’analisi, il livello applicativo verifica che l’implementazione concreta applichi le regole della revisione autorizzata per quell’identificatore e la fornisce al CompatibilityChecker tramite dependency injection. Il backend può supportare la revisione corrente senza conservare le implementazioni di tutte le revisioni storiche. Il Checker non accede alla blockchain. Blockchain irraggiungibile, politica illeggibile, strategia sconosciuta o revisione non supportata interrompono il flusso senza fallback e senza attestazione utilizzabile. Due politiche già supportate possono essere sostituite senza riavviare il backend. La storia on-chain consente di ricostruire il cambio.

**Report e attestazione.** Il Compatibility Report deterministico conserva identificatore della strategia, versione della politica, esito e `hasBreaking` secondo D-20. Nell’attestazione il Trusted Notary vincola crittograficamente identificatore e versione agli altri dati firmati. All’ammissione il contratto verifica firma, firmatario e corrispondenza di entrambi i valori con quelli correnti. Una modifica durante l’analisi o tra firma e registrazione rende obsoleta l’attestazione precedente. La richiesta va in revert e il Provider deve ottenere una nuova analisi e una nuova attestazione.

**Proposte ammesse.** Lo storico conserva politica e versione applicate all’ammissione. Le proposte già ammesse, incluse le `Pending`, mantengono le condizioni originarie dopo un aggiornamento globale. La finalizzazione non rivaluta il report con la nuova strategia. La verifica on-chain dimostra l’allineamento della politica **dichiarata e firmata** con quella autorizzata. La corretta esecuzione dell’algoritmo resta un’assunzione di fiducia del Blockchain Oracle Pattern.

## 14. Gestione delle release autorizzate

La **Current Baseline** è l’unica coppia corrente `(version, openApiHash)` per `apiId`. Il bootstrap registra e autorizza la v1. In seguito solo un’approvazione aggiorna la baseline. Il Checker usa questa versione per il confronto successivo. Le **Authorized Releases** comprendono tutte le triple approvate `(apiId, version, openApiHash)`. Lo stesso hash associato a un’API o a una versione diversa non concede un’autorizzazione implicita.

Apertura e rigetto non concedono nuove autorizzazioni alla candidata. Anche dopo una nuova approvazione tutte le autorizzazioni precedenti restano valide. Lo stato storico appartiene al singolo tentativo identificato da `proposalId`. Una successiva proposta può autorizzare la medesima release mentre il tentativo precedente resta `Rejected`.

Prima dell’avvio il Deployment Gate verifica on-chain, con `isReleaseAuthorized(apiId, version, runtimeHash)`, la tripla della specifica generata a runtime e canonicalizzata. Un riscontro negativo o impossibile blocca l’avvio. Una tripla approvata consente anche il rollback senza una nuova governance. Il Gate consulta le autorizzazioni storiche anche quando la baseline è più recente.

Il prototipo conserva le autorizzazioni senza revoca amministrativa, scadenza automatica, deprecazione obbligatoria o limite al numero delle versioni autorizzate. Una release obsoleta o riconosciuta in seguito come vulnerabile può quindi rimanere avviabile. L’autorizzazione riguarda il contratto API e non certifica la sicurezza permanente del servizio. Il Checker confronta la candidata solo con l’ultima baseline. Per QA-05 e NFR-05 anche l’organizzazione del deployment Docker deve preservare il servizio già in esecuzione quando l’avvio della candidata fallisce.

D-116–D-119 in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md) adottano container distinti, Blue-Green Deployment manuale e Nginx Reverse Proxy. Il Provider mantiene la release precedente avviata e il suo routing durante il controllo della candidata. Il cutover richiede startup verificato, readiness, smoke test e compatibilità o migrazione esplicita dei Consumer; una breaking change approvata può essere pubblicata con routing per versione senza spostare indiscriminatamente il traffico. Il rollback operativo non modifica baseline, autorizzazioni o proposte e un nuovo startup richiede sempre la verifica on-chain.

## 15. Scenari completi di governance

| Situazione | Sequenza ed esito osservabile |
|---|---|
| Fast-Track e rollback | Registrata la v1, il Provider presenta una candidata v2 con baseline e politica correnti e flag falso. La stessa transazione approva e autorizza v2. Il Gate può ancora avviare v1, mentre il Checker userà v2. |
| Parità e modifica del Registry | Il Provider apre una proposta. Lo snapshot include quattro Consumer e la soglia è 3. Dopo l’apertura uno viene rimosso e un quinto si iscrive. Il primo può ancora opporsi e il nuovo iscritto non può. Due opposizioni alla scadenza lasciano la proposta sotto soglia. Un account esterno finalizza e la candidata viene approvata. |
| Rigetto e nuovo tentativo | In una proposta per v2 con tre aventi diritto, due si oppongono. Anche il terzo può opporsi prima della deadline. Il rigetto avviene solo alla finalizzazione. La baseline resta v1. Un nuovo tentativo per v2, con un altro `proposalId` e un’attestazione valida, può autorizzare la candidata senza riscrivere il rigetto. |
| Cambio di politica | Il backend ha letto Backward/1. Il consorzio passa a Strict/2. Un’attestazione Backward/1 ancora da presentare fallisce l’ammissione anche in Fast-Track. Una proposta già `Pending` sotto Backward/1 conserva invece le proprie condizioni fino alla finalizzazione. |
| Incertezza senza Consumer | Un’analisi completa rileva solo una `UNKNOWN`. Il flag vero apre una finestra anche con zero aventi diritto. Alla deadline un account può finalizzare con approvazione. Nel report quella modifica resta `UNKNOWN`. |

## 16. Invarianti del sistema

- Ogni API ammette al massimo una proposta `Pending`. Solo il Provider proprietario presenta una proposta per la propria API.
- Ogni proposta ammessa corrisponde a identità, versione e hash della baseline corrente e alla politica autorizzata al momento dell’ammissione. Gli errori tecnici non producono attestazioni utilizzabili.
- Una rotazione o una revoca conserva i nonce consumati, le proposte ammesse e le autorizzazioni delle release. La finalizzazione di una Pending non richiede una nuova attestazione né il ricontrollo della chiave attiva o della scadenza notarile.
- Ogni opposizione appartiene a un indirizzo dello snapshot. Vale al massimo una volta per Consumer e proposta. Vale sempre `0 <= objectionCount <= eligibleConsumerCount`.
- Snapshot, numerosità, soglia e deadline sono immutabili dall’apertura. Le opposizioni richiedono un timestamp strettamente inferiore alla deadline. La finalizzazione richiede un timestamp maggiore o uguale.
- Gli stati terminali sono irreversibili. Un aggiornamento della politica non cambia le condizioni di una proposta ammessa.
- Dopo il bootstrap solo l’approvazione della versione successiva può aggiornare la baseline. Il rigetto non concede una nuova autorizzazione e tutte le autorizzazioni già concesse restano valide.

## 17. Scenari di testing e benchmark del gas

La verifica prevista usa Hardhat sull’EVM locale per gli effetti on-chain e pytest per la selezione off-chain. Per le operazioni rifiutate si verifica anche che stato, contatori, autorizzazioni e storico non siano cambiati.

| Area | Casi da verificare e risultati attesi |
|---|---|
| Access control e Registry | Registrare e autorizzare la baseline iniziale, rifiutarne la sovrascrittura. Consentire iscrizione e rimozione amministrative. Rifiutare operazioni amministrative da altri account, API inesistente, indirizzo zero, duplicato e autoiscrizione del Provider. Verificare gli eventi. Rifiutare proposte di terzi e firme di un Notary non autorizzato. |
| Chiavi notarili | Ammettere con l’attiva e rifiutare Standby, Retired e chiavi estranee. Ruotare dopo la firma e prima dell’ammissione. Revocare senza sostituta, verificare il blocco delle nuove proposte, finalizzare una Pending preesistente e verificare una release già autorizzata. Ripristinare con una Standby e controllare firmatario storico ed eventi. |
| Ammissione | Con attestazione valida provare entrambi i percorsi. In entrambi rifiutare baseline superata per versione o hash, versione candidata errata, firma invalida, dati discordanti e riutilizzo improprio. Uno slot occupato blocca una seconda proposta della stessa API anche in Fast-Track. Due API distinte procedono in parallelo. |
| Opposizioni | Per elettorati pari e dispari provare zero opposizioni, conteggio sotto soglia, opposizioni di esattamente metà di un elettorato pari e maggioranza assoluta raggiunta. Rifiutare duplicati e mittenti estranei. Accettare ulteriori opposizioni dopo il raggiungimento della soglia se la finestra è aperta. |
| Confini temporali | Con il tempo di Hardhat verificare il blocco subito prima della deadline, quello esattamente alla deadline e uno successivo. Opposizione ammessa solo prima. Finalizzazione anticipata sempre rifiutata, anche a maggioranza già raggiunta. Una durata zero al deployment è rifiutata. |
| Snapshot | Rimuovere e aggiungere un Consumer durante la finestra. Verificare i diritti originari, elettorato, numerosità, soglia, deadline e destinatari delle notifiche. Variare la dimensione dello snapshot e misurare il gas di apertura. |
| Finalizzazione | Da un account estraneo finalizzare alla deadline. Verificare approvazione per silenzio-assenso, rigetto a maggioranza, eventi e liberazione dello slot. Rifiutare una seconda finalizzazione. Per zero Consumer provare Fast-Track e finestra intera con approvazione alla finalizzazione. |
| Politica | Avviare Backward/1, passare a Strict con aggiornamento autorizzato e verificare evento e versione incrementata. Rifiutare l’aggiornamento non autorizzato. Aggiornare le regole della stessa strategia e verificare l’incremento. Accettare l’attestazione corrente, rifiutare quella obsoleta anche dopo un cambio durante l’analisi. Finalizzare una proposta già aperta alle condizioni originarie. Verificare selezione senza riavvio e arresto senza attestazione per RPC fallita, lettura impossibile, identificatore sconosciuto o versione non supportata. |
| Lettura concorrente della politica | Durante il recupero passare da Backward/1 a Strict/2. Verificare che il backend osservi Backward/1 o Strict/2. Le coppie miste Backward/2 e Strict/1 non devono raggiungere il Checker. Verificare che il backend usi la coppia restituita da una sola chiamata. |
| Revisione delle regole | A identificatore invariato, autorizzare una revisione per cui un caso di prova ha un esito diverso. Con il solo supporto alla revisione precedente, verificare l’arresto prima dell’analisi, senza fallback né attestazione utilizzabile. Con il solo supporto alla nuova revisione, verificare sullo stesso caso l’esito previsto dalle nuove regole e la revisione riportata nel report. |
| Release | Verificare le triple autorizzate al bootstrap e all’approvazione, assenza di nuova autorizzazione in `Pending` e `Rejected`, conservazione delle precedenti e rollback. Riutilizzare lo stesso hash sotto altra API o versione priva di autorizzazione e verificare il blocco. Verificare l’atomicità di stato, baseline e autorizzazione, inclusa l’assenza di aggiornamenti parziali in caso di revert. |

**Benchmark.** Rilevare il gas per registrazione iniziale, iscrizione e rimozione di un Consumer, creazione Fast-Track, apertura `Pending`, opposizione, finalizzazione e aggiornamento della politica. Per l’apertura `Pending` associare a ogni misura il numero di indirizzi copiati. Confrontare anche gli esiti di approvazione e rigetto. I risultati serviranno a documentare il limite pratico della copia. Non sono fissate soglie quantitative di gas.

## 18. Implicazioni per gli altri componenti

| Componente | Dato o azione richiesti |
|---|---|
| Backend e Compatibility Checker | Il livello applicativo recupera baseline e politica correnti, fornisce input e strategia al Checker e conserva il report immutabile. Il Checker resta indipendente da blockchain e REST. |
| Notary Engine | All’avvio e prima di firmare verifica che la chiave configurata corrisponda all’attiva on-chain. Firma i risultati tecnici conclusivi con gli hash e la politica applicata. Non firma le transazioni delle organizzazioni né provvede alla finalizzazione. |
| Frontend | Usa il wallet per proposta e opposizione. Mostra stato, deadline, soglia e conteggio. Dopo la scadenza offre l’azione di finalizzazione anche a un account estraneo alla proposta. |
| Consortium Git & Notifier | Pubblica specifiche e PR dopo l'ammissione; sincronizza l'esito con merge o chiusura. Usa snapshot, deadline e hasObjected per gli avvisi iniziali e i reminder. Non partecipa alla governance. |
| Governance Smart Contract e Registry | Il primo gestisce gli indirizzi notarili, verifica le attestazioni rispetto alla chiave attiva, mantiene politica, proposte, snapshot, baseline e autorizzazioni. Il secondo fornisce le adesioni correnti per API. |
| Deployment Gate e deployment Docker | Embedded Gate verifica la tripla all'avvio mediante lettura diretta. Docker Compose mantiene container separati e Nginx instrada soltanto verso release pronte secondo il workflow Blue-Green. L'avvio fallito della candidata non modifica il routing precedente. [Deployment Gate](DEPLOYMENT_GATE.md) |

## 19. Limiti, assunzioni di fiducia e decisioni rinviate

Il bootstrap, le adesioni iniziali e la gestione delle chiavi notarili richiedono fiducia nell’amministrazione. La revoca d’emergenza può sospendere le nuove ammissioni fino all’attivazione di una riserva e al riallineamento del backend. La finalizzazione delle proposte ammesse e il controllo delle release autorizzate continuano. Rimangono efficaci le decisioni già registrate, anche se una chiave è riconosciuta come compromessa in seguito. La firma rende verificabili provenienza e politica dichiarata, mentre la correttezza dell’analisi dipende dal Trusted Notary e dal backend. La mancata opposizione non documenta una revisione umana. Un’API con pochi Consumer concentra il potere di opposizione, una con molti aumenta il costo dello snapshot. L’assenza di un finalizzatore obbligato lascia aperta la possibilità di attesa dopo la deadline. La permanenza delle autorizzazioni abilita il rollback anche verso release successivamente considerate insicure.

Le proiezioni SQLite di API, dipendenze correnti, proposte, release e opposizioni, nonché la correlazione con le attestazioni, sono definite in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md), D-86 e D-87. L'indice locale non determina l'esito della governance, l'eleggibilità o l'autorizzazione al rilascio.

La verifica operativa della release, il Fail-Closed, il Blue-Green Deployment, il routing Nginx e il rollback sono definiti in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md). Rimangono da eseguire le attività di implementazione, integrazione e verifica dei requisiti.

Il limite pratico dello snapshot richiede misure di gas. Gli scenari di test e i benchmark descritti sono attività della fase implementativa.
