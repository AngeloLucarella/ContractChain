# Consortium Git & Notifier — pubblicazione e notifiche di governance

## 1. Obiettivo e perimetro

Il componente Consortium Git & Notifier rende consultabile su GitHub l'evoluzione dei contratti OpenAPI del consorzio e informa i Consumer delle finestre di opposizione. Opera **dopo l'ammissione on-chain**: una semplice analisi o attestazione non avvia la pubblicazione. GitHub è una proiezione collaborativa eventualmente consistente, non un sistema decisionale alternativo. La blockchain resta autorevole; nessuna operazione Git o SMTP modifica lo stato delle proposte o l'autorizzazione delle release.

La specifica estende D-24–D-35, D-59–D-60, D-68–D-71 e D-77–D-91. Sono mantenuti due smart contract, il backend layered FastAPI, SQLite tramite `sqlite3`, filesystem canonico, `web3.py`, `httpx`, libreria standard Python e Mailpit. Non sono introdotti broker, servizi di scheduling, nuove transazioni blockchain automatiche o nuove dipendenze.

Riferimenti interni: [Governance Rules](GOVERNANCE_RULES.md), [Smart Contract Interfaces](SMART_CONTRACT_INTERFACES.md), [REST API](REST_API.md), [Database Schema](DATABASE_SCHEMA.md), [Canonicalization](CANONICALIZATION.md), [Attestation](ATTESTATION.md).

## 2. Decisioni implementative D-92–D-106

| Decisione | Regola |
|---|---|
| D-92 – Consortium Git & Notifier Responsibilities | Moduli interni al backend per coordinamento, pubblicazione Git e invio SMTP; nessuna autorità di governance. |
| D-93 – GitHub Repository & Access Control | Repository privata separata, consultabile dai membri del consorzio; credenziale GitHub limitata alla repository. |
| D-94 – Repository Structure & Naming | Namespace per deployment/API, versioni approvate e branch deterministici per proposta; JSON leggibile verificato tramite ricanonicalizzazione. |
| D-95 – Git Publication Trigger | Pubblicazione dopo ammissione; eventi del bootstrap, ProposalCreated e ProposalFinalized. |
| D-96 – Baseline Publication | Versione 1 pubblicata direttamente su main dopo autorizzazione iniziale. |
| D-97 – Proposal Branch & Commit | Git Data API tramite httpx, commit con tutti i file coerenti e verifica della baseline. |
| D-98 – Pull Request Management | Una PR per proposta ammessa, anche Fast-Track, con riferimenti verificabili. |
| D-99 – Governance Outcome Synchronization | Merge se Approved, chiusura senza merge se Rejected; ordine per API e protezione da sovrascritture. |
| D-100 – Notification Trigger & Recipients | Apertura a tutto lo snapshot; reminder ai soli aventi diritto senza opposizione registrata, prima della deadline. |
| D-101 – Email Content & SMTP Integration | Email individuali, link alla proposta e PR se disponibile secondo il tipo di avviso; Mailpit nel prototipo. |
| D-102 – Outbox & Worker Lifecycle | Un worker logico, attività persistenti atomiche con i log, reminder schedulati, stati e dipendenze espliciti. |
| D-103 – Retry & Failure Management | Retry limitati, backoff configurabile, nessun invio dopo deadline, recupero amministrativo controllato. |
| D-104 – External Operation Idempotency | Riconciliazione Git obbligatoria; SMTP best effort, nessun retry automatico con esito ambiguo. |
| D-105 – Persistence & REST Status Mapping | Estensione delle tre tabelle D-90, contatori distinti per tipo e mapping degli stati; nessun nuovo endpoint. |
| D-106 – Security, Testing & Limitations | Segreti separati, validazione degli artefatti, test isolati e integrazione; limiti espliciti. |

## 3. D-92 – Responsabilità e organizzazione

| Modulo | Responsabilità |
|---|---|
| Blockchain Event Listener | Acquisisce log ordinati, verifica contesto, prepara dati e inoltra al dispatcher. |
| Event Handlers | Aggiornano proiezioni e registrano task nella stessa transazione del checkpoint. |
| Notification Worker | Seleziona attività dovute, coordina dipendenze, claim, esiti e recupero; gestisce anche Git. |
| Git Publisher | Valida artefatti, interroga GitHub, crea branch/commit/PR, sincronizza esiti. |
| Notification Service | Seleziona contatti, prepara email e invia tramite SMTP. |
| Repository | Query, vincoli e transazioni SQLite. |

Il Worker è un modulo interno, non un servizio autonomo; i Repository e gli adapter HTTP/SMTP appartengono all'infrastruttura, mentre le decisioni applicative di coordinamento sono nel livello applicativo. Il Listener non esegue GitHub o SMTP. Il Git Publisher e il Notification Service non accedono alla chiave privata notarile e non firmano transazioni.

```text
backend/app/
├── services/notifier/
│   ├── worker.py
│   ├── git_publisher.py
│   ├── notification_service.py
│   └── templates.py
├── infrastructure/
│   ├── blockchain/                 # Adapter e Listener D-60
│   ├── github/client.py            # httpx
│   ├── smtp/client.py              # smtplib
│   └── persistence/repositories/   # sqlite3
└── schemas/notification.py
```

```mermaid
flowchart LR
    Chain["APIGovernance + Registry"]

    subgraph Backend["FastAPI backend"]
        L["Listener / Dispatcher"]
        H["Application handlers"]
        DB[("SQLite")]
        FS["Artefatti canonici"]
        W["Notification Worker"]
        G["Git Publisher"]
        N["Notification Service"]
    end

    GH["GitHub / API-Specs"]
    SMTP["SMTP / Mailpit"]

    L -->|polling read-only| Chain
    L -->|log ordinati| H
    H -->|log + proiezioni + task + checkpoint| DB
    W -->|claim / esiti| DB
    W -->|stato / snapshot / hasObjected| Chain
    W --> G
    W --> N
    G -->|verifica SHA-256| FS
    G -->|REST API| GH
    N -->|email individuali| SMTP
```

## 4. D-93 – Repository e controllo degli accessi

Mantenere la repository di sviluppo `ContractChain` distinta da `ContractChain-API-Specs`, dedicata alla collaborazione. La seconda è privata, inizializzata amministrativamente con README e branch `main`; il suo effettivo provisioning è attività di implementazione. Il consorzio assegna accesso ai membri. Il backend usa un Fine-Grained Personal Access Token limitato alla repository, con permessi Contents read/write e Pull requests read/write necessari alle operazioni; verificare i permessi effettivi e la compatibilità delle regole della repository in fase di configurazione. Il token è associato a un account autorizzato, non alla chiave del wallet. Non usare token con accesso generalizzato a tutte le repository.

| Soggetto | Capacità |
|---|---|
| Consortium Administrator | Configurazione, accessi, credenziale operativa, recovery. |
| Git Publisher | Writer ordinario dei branch gestiti; crea/aggiorna PR e sincronizza main. |
| Provider e Consumer | Lettura, commenti e discussione/revisione, secondo le capacità consentite dalla configurazione GitHub. |

Configurare i permessi affinché le organizzazioni non possano modificare branch gestiti, incorporare PR o eliminare lo storico. Se disponibili e compatibili con il piano GitHub, usare ruleset/branch protection con writer autorizzato, divieto di force push e cancellazioni, senza obbligo di approvazione umana per il merge del Publisher. Verificare che il bootstrap diretto su main sia consentito al Publisher. Un amministratore privilegiato può comunque aggirare controlli: l'integrità della proiezione dipende dalla configurazione e dalla fiducia amministrativa, non costituisce enforcement blockchain. Non attivare auto-merge o merge queue che possano incorporare PR senza il controllo D-99.

Gli utenti con accesso alla repository condivisa possono leggere anche specifiche di altre API, incluse candidate in branch non merged. L'autorizzazione REST D-64 non limita i permessi GitHub. Questa è un'assunzione di condivisione consortile del prototipo, non una garanzia di riservatezza per singola API. Non pubblicare credenziali, indirizzi email o report completi; condividere solo specifiche, metadati tecnici e riepiloghi previsti. Commenti e review GitHub non sono opposizioni on-chain.

## 5. D-94 – Layout, naming e rappresentazione

```text
ContractChain-API-Specs/
├── README.md
└── deployments/
    └── {deploymentId}/
        └── apis/
            └── {apiId}/
                ├── openapi.json
                ├── metadata.json
                └── versions/
                    ├── 1.json
                    └── 2.json
```

Usare UUID e `apiId` bytes32 hex canonici (incluso 0x) come segmenti controllati; versioni e ID come stringhe decimali canoniche. Non usare titoli OpenAPI o nomi file forniti dall'utente per costruire path. `main` contiene solo versioni approvate, salvo ritardi di sincronizzazione. `openapi.json` rappresenta l'ultima release **sincronizzata su Git**, non necessariamente l'ultima approvata on-chain. Ogni `versions/{version}.json` è immutabile dopo la pubblicazione su main. I branch candidati possono contenere file di versioni ancora non approvate. Branch per proposta: `proposals/{deploymentId}/{proposalId}`. Non riciclare branch per tentativi differenti della stessa versione; preservare i branch anche dopo merge/chiusura nel prototipo.

Per rendere leggibili le differenze, generare JSON indentato a partire dai byte canonici verificati (`indent=2`, `sort_keys=True`, `ensure_ascii=False`, `allow_nan=False`, UTF-8, newline finale). La copia Git non è la rappresentazione canonica da sottoporre direttamente a SHA-256. Prima di pubblicarla e quando la si recupera, riparsare e ricanonicalizzare con il package D-13; il digest deve coincidere con quello attestato o autorizzato. Non cambiare i campi, incluso `info.version`. Il filesystem conserva i byte canonici originali, e il report completo resta accessibile via REST D-69. L'hash SHA Git del commit è distinto da SHA-256 degli artefatti e dal digest EIP-712.

`metadata.json` è una vista leggibile, non un'attestazione. Esempio (hash abbreviati illustrativi):

```json
{
  "deploymentId": "550e8400-e29b-41d4-a716-446655440000",
  "apiId": "0x...",
  "apiName": "orders-api",
  "provider": "0x...",
  "version": "2",
  "openApiHash": "0x...",
  "proposalId": "12",
  "baselineVersion": "1",
  "baselineHash": "0x...",
  "reportHash": "0x...",
  "strategyId": "0x...",
  "policyVersion": "1",
  "attestationDigest": "0x..."
}
```

Per bootstrap i campi specifici di proposta/analisi sono null; version=1. Non inserire stato Pending/Approved nel metadata candidato: l'approvazione è verificata dal contratto, e un commit candidato deve rimanere stabile quando viene incorporato. L'esito corrente è mostrato nelle PR/REST e verificato on-chain. Tutti i riferimenti in un commit devono corrispondere al medesimo ambiente, API, versione e tentativo.

## 6. D-95 – Trigger di pubblicazione

| Evento | Effetto locale nella transazione di checkpoint | Effetto esterno successivo |
|---|---|---|
| ApiRegistered + ReleaseAuthorized(v1) | Una task PUBLISH_BASELINE riferita a ReleaseAuthorized del bootstrap | Pubblica v1 su main |
| ProposalCreated | PUBLISH_PROPOSAL, anche Fast-Track | Branch, commit, PR |
| ObjectionWindowOpened | OPENING_NOTIFICATION + REMINDER_NOTIFICATION | Avvisi individuali |
| ObjectionSubmitted | Aggiorna proiezione; nessuna nuova task di notifica | Nessuno |
| ProposalFinalized | SYNC_FINALIZATION | Merge o chiusura |
| ReleaseAuthorized(v>1) | Aggiorna proiezione release | Nessuna task autonoma di merge (già prevista da ProposalFinalized) |

Correlare ApiRegistered/ReleaseAuthorized(v1) e ReleaseAuthorized(v>1)/ProposalFinalized nella stessa transazione secondo D-88. Fast-Track emette ProposalCreated, ReleaseAuthorized e ProposalFinalized nella stessa transazione; crea pubblicazione e sincronizzazione, non avvisi. Anche se la proposta è già terminale quando il worker opera, pubblicare il tentativo e sincronizzarne l'esito; non inviare avvisi obsoleti. Se la correlazione off-chain manca, indicizzare comunque log e proposta; task recuperabile finché gli artefatti e le associazioni siano verificabili. Non produrre specifiche artificiali o link non verificati.

Il trigger sostituisce la precedente sequenza preliminare di PATTERNS.md: nessuna PR a seguito del solo upload. La notarizzazione non dipende da GitHub. La finestra inizia on-chain all'ammissione e non attende la PR o l'email; un ritardo riduce il tempo di revisione. Il report è consultabile via ContractChain indipendentemente da GitHub, se gli artefatti e le autorizzazioni sono disponibili.

## 7. D-96 – Pubblicazione della baseline

1. Il consorzio prepara v1 tramite REST, poi registra la baseline con wallet e `registerBaseline`.
2. Il Listener valida la sequenza di log e crea PUBLISH_BASELINE nella transazione di indicizzazione.
3. Il Worker verifica ambiente e autorizzazione della tripla API/1/hash via `getAuthorizedRelease` o `isReleaseAuthorized`. Recupera la preparazione e il file canonico dal filesystem mediante hash, senza assumere che una specifica preparationId sia identificabile univocamente dalla transazione.
4. Legge il tip di main; verifica l'assenza del namespace API oppure la presenza esatta della baseline già pubblicata. Crea un solo commit con openapi.json, metadata.json e versions/1.json, preservando tutti gli altri path. Aggiorna il ref senza force push.
5. Verifica lo stato remoto e salva commit e stato BASELINE_PUBLISHED. Non apre PR per il bootstrap. Se v1 è già presente ma la versione corrente su main è successiva, verifica il file storico e recupera il commit originale verificabile, senza ripristinare openapi.json a v1.

Se baseline mancante/corrotta o repository non disponibile, lascia la task in attesa/errore, senza alterare la release v1 on-chain. Non pubblicare una proposta finché la sua baseline approvata non sia disponibile nella proiezione Git. Il bootstrap non usa proposalId o analysisId; D-105 prevede le chiavi per ambiente/API/versione.

## 8. D-97 – Branch e commit di proposta

Verificare il contesto attivo e la proposta on-chain, l'associazione D-87 con l'attestazione, il report e i due artefatti canonici, confrontando i digest registrati. Leggere la baseline storica autorizzata anche quando il contratto ha già approvato versioni successive; non sostituirla con la baseline corrente. Recuperare su Git il commit di main che contiene la versione e l'hash di baseline di quella proposta. Il commit di pubblicazione della baseline o merge della release precedente è un riferimento utile. Verificare sia metadata sia openapi.json e versions/{baselineVersion}.json a quel commit; se nessun riferimento coerente è disponibile, sospendere fino a riconciliazione. Non creare il branch dal tip corrente se contiene una versione più recente della stessa API.

Creare il branch deterministico da tale commit (oppure riusarlo dopo verifica); generare i tre file del §5. Il tree derivato dal commit di partenza preserva gli altri file e modifica soltanto i path della stessa API. Registrare base_commit_sha, commit_sha e branch_name. Usare un unico commit per tutti i file. Il report non è pubblicato integralmente su GitHub: la PR contiene riepilogo e link al report REST autorizzato. Verificare ricanonicalizzazione e diff limitato ai path attesi; evitare commit vuoti, e in caso di hash uguale alla baseline i nuovi metadati e versions/{candidateVersion}.json distinguono comunque la release.

### 8.1 Interfacce GitHub

Base URL `https://api.github.com`, `Accept: application/vnd.github+json`, `Authorization: Bearer <token>` e `X-GitHub-Api-Version` fissata a una versione supportata (configurazione iniziale proposta `2026-03-10`, da verificare in integrazione). Timeout espliciti, connessione httpx riutilizzabile, TLS verificato; gestire paginazione e rate limit. Non registrare header Authorization. Non serve un clone Git locale.

| Operazione | Metodo e percorso relativo a /repos/{owner}/{repo} |
|---|---|
| Leggere ref | GET /git/ref/{ref} (es. heads/main) |
| Creare branch | POST /git/refs (ref = refs/heads/...) |
| Leggere commit/tree/blob | GET /git/commits/{sha}, GET /git/trees/{sha}, GET /git/blobs/{sha} |
| Creare blob | POST /git/blobs |
| Creare tree con base_tree | POST /git/trees |
| Creare commit con parents | POST /git/commits |
| Aggiornare ref senza force | PATCH /git/refs/{ref} |
| Elencare/cercare PR | GET /pulls (state=all, head e base, paginazione) |
| Creare PR | POST /pulls |
| Consultare PR e file | GET /pulls/{number}, GET /pulls/{number}/files |
| Aggiornare o chiudere PR | PATCH /pulls/{number} |
| Merge PR | PUT /pulls/{number}/merge (sha = head attesa) |

Usare i riferimenti URL codificati correttamente, verificare risposta e postcondizioni. La gestione dei commit non raggiungibili creati prima di un crash è lasciata a Git, senza forza di sovrascrittura. Riferimenti ufficiali: [Git references](https://docs.github.com/en/rest/git/refs), [Git trees](https://docs.github.com/en/rest/git/trees), [Git commits](https://docs.github.com/en/rest/git/commits), [Pull requests](https://docs.github.com/en/rest/pulls/pulls), [Fine-grained token permissions](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens).

## 9. D-98 – Pull Request

Una sola PR per `(deployment_id, proposal_id)`, con head deterministica e base main; prima di crearla cercare anche PR chiuse. Titolo: `{apiName} — v{candidateVersion} · Proposal #{proposalId}`. Il body include ambiente, API/Provider, proposalId, baseline e candidata, tre hash (baseline, candidata, report), digest EIP-712, strategia e revisione, hasBreaking, contatori BC/NBC/UNKNOWN e deadline UTC se applicabile. Link a `FRONTEND_BASE_URL/proposals/{proposalId}` relativo al contesto operativo, ed eventuale riferimento esplicito al deployment; il frontend deve rifiutare mismatch di ambiente, non riutilizzare ID storici nell'ambiente nuovo. Il body dichiara che commenti/review non costituiscono opposizioni. Non pubblicare token, indirizzi email, path locali o firme private. Non fare dipendere l'approvazione da review GitHub. Per Fast-Track creare comunque una PR di tracciabilità e sincronizzarla subito; nessun avviso di apertura.

Esempio body (dati illustrativi):

```text
Orders API — candidate v2 / proposal 12
Deployment: 550e8400-e29b-41d4-a716-446655440000
Baseline: v1 — hash H1
Candidate: v2 — hash H2
Report: R1 — BackwardCompatibilityStrategy / policy 1
Breaking: 2 | Non-breaking: 3 | Unknown: 1
Deadline: <UTC timestamp from blockchain>
Review the specification diff and the complete report in ContractChain.
Only wallet-signed on-chain objections are counted; review is optional.
```

Le informazioni di stato nel body, se aggiornate dal backend, sono una vista; non cambiare il commit candidato per aggiornare lo stato. Conservare numero e URL verificati della PR. Una PR generata in ritardo per un tentativo storico può mostrare un confronto Git non coincidente con il contesto originario se main è avanzato; il riferimento immutabile alla baseline e al commit candidato è quello da usare per il confronto tecnico. Esporre nel body anche link ai due commit/file immutabili.

## 10. D-99 – Sincronizzazione dell'esito

| Percorso | Azione |
|---|---|
| Fast-Track Approved | Pubblicare PR, verificare release, merge. |
| Pending | Mantenere aperta la PR; non effettuare merge. |
| Approved dopo finestra | Merge dopo verifiche. |
| Rejected | Chiudere senza merge, preservare branch e PR. |

La task SYNC_FINALIZATION attende la pubblicazione, anche se il batch contiene già la finalizzazione. Consultare lo stato corrente con `getProposal` e, per Approved, `isReleaseAuthorized(apiId,candidateVersion,openApiHash)`. Non usare soltanto il record SQLite o un evento isolato come permesso di merge. Per Rejected non cancellare/modificare release precedenti. Se una PR è già chiusa ma non merged, e il contratto è Approved, non creare una seconda PR o riaprire automaticamente una PR modificata da terzi: classificare conflitto e richiedere recovery controllato. Una PR già merged ma non coerente con lo stato on-chain è un'anomalia, non un'approvazione.

### 10.1 Ordine e protezione di main

Serializzare tutte le scritture Git gestite da un unico worker. Per ciascuna API, incorporare le release approvate in ordine crescente, assicurando che main contenga la baseline immediatamente precedente e il digest atteso, anche se on-chain si è già evoluta oltre. Le attività di pubblicazione/merge precedenti non completate bloccano quelle dipendenti della stessa API, non quelle di API indipendenti. Non tentare merge di v3 se v2 approvata non è sincronizzata. Per una proposta rigettata in ritardo è possibile creare e chiudere la PR da un commit storico senza toccare main.

Prima del merge: verificare head/base/repository della PR, commit SHA, i tre file candidati, hash degli artefatti, diff limitato ai path previsti, baseline su main e assenza di conflitti. Usare `PUT .../merge` con `sha` dell'head verificata e merge method configurato `merge`. Il parametro sha protegge l'head, non blocca un cambiamento concorrente della base: l'ipotesi di unico writer ordinario è essenziale. Non usare force push o risoluzioni automatiche di conflitti. Rileggere PR e main dopo l'operazione; verificare la versione e hash sincronizzati e preservare il commit SHA risultante. Se il merge è già avvenuto, riconciliare il suo risultato; non ripeterlo. Se main ha già versioni superiori, verificare il file storico senza retrocedere. In caso di discordanza sospendere il flusso Git interessato e segnalare l'anomalia.

```mermaid
sequenceDiagram
    participant P as Provider
    participant G as APIGovernance
    participant L as Listener
    participant DB@{"type": "database", "alias": "SQLite"}
    participant W as Worker
    participant GH as GitHub

    P->>G: createProposal(attestation, signature)
    G->>G: ammissione / eventi
    L->>G: get_logs
    L->>DB: commit log, proiezioni, task, checkpoint
    W->>DB: claim PUBLISH_PROPOSAL
    W->>G: verifica dati e contesto
    W->>GH: branch, commit, PR
    W->>DB: registra pubblicazione

    alt Objection Window
        Note over G: opposizioni e finalizzazione on-chain indipendenti
    end

    L->>G: recupero ProposalFinalized
    L->>DB: SYNC_FINALIZATION (anche nello stesso batch Fast-Track)
    W->>G: getProposal + autorizzazione

    alt Approved
        W->>GH: verifica baseline / head#59; merge
    else Rejected
        W->>GH: close PR senza merge
    end

    W->>GH: verifica esito remoto
    W->>DB: registra esito
```

GitHub non è un gate del rilascio. L'Embedded Deployment Gate consulta esclusivamente la tripla autorizzata on-chain. Il Provider può avviare una release autorizzata anche prima del merge GitHub; lo switch Nginx richiede la readiness e i controlli operativi definiti in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md). Nessun errore Git revoca una release, prolunga la finestra o annulla una decisione. Un merge non avvia container o cambia routing.

## 11. D-100 – Notifiche iniziali e reminder

L'unico evento che crea attività di notifica è ObjectionWindowOpened. Esso genera due task distinte, atomiche con il checkpoint: OPENING_NOTIFICATION (subito) e REMINDER_NOTIFICATION (alla soglia temporale). Per ciascuna, leggere lo snapshot via `getProposalConsumers(proposalId)`, non `getConsumers(apiId)` del Registry corrente. Un Consumer rimosso dopo l'ammissione resta destinatario eleggibile; uno aggiunto successivamente non lo diventa. Con snapshot vuoto, completare senza invii. Non richiedere una API Key o un contatto esistente per essere eleggibile.

| Tipo | Destinatari | Condizione |
|---|---|---|
| OPENING_NOTIFICATION | Tutti gli indirizzi nello snapshot | Pending e timestamp blockchain < deadline; PR verificata disponibile. |
| REMINDER_NOTIFICATION | Indirizzi dello snapshot con `hasObjected(proposalId, consumer)==false` | Pending e `deadline - lead <= timestamp blockchain < deadline`; verifica di assenza opposizione ripetuta prima dell'invio. |

Non esiste un voto favorevole esplicito. Un Consumer che ha già letto e deciso di non opporsi può ricevere il reminder. L'email non chiede un voto obbligatorio e non modifica il principio del silenzio-assenso. Non selezionare i destinatari in base alla ricezione della prima email; il reminder è indipendente dal suo esito. Non escludere chi non ha risposto o chi non ha ancora aperto la PR. Il raggiungimento della soglia di rigetto non chiude anticipatamente la finestra. Se un Consumer si oppone dopo il controllo e prima dell'invio, può ricevere comunque l'avviso: la race è accettabile e non modifica i diritti on-chain.

### 11.1 Pianificazione temporale

Configurare `NOTIFICATION_REMINDER_LEAD_SECONDS` positivo e strettamente inferiore alla durata immutabile della finestra letta dal contratto. Default prototipo 30 secondi su 120; scenario operativo esemplificativo 1800 secondi su 72 ore. Calcolare `scheduled_at_chain = deadline - lead` con interi esatti quando si registra la task; la soglia viene congelata, non ricalcolata a ogni riavvio/configurazione. Una configurazione invalida deve essere rilevata prima dell'avvio del workflow, senza cambiare la durata blockchain. Non introdurre callback o timer negli smart contract.

Distinguere due orologi: `next_attempt_at` è un timestamp UTC locale per retry e polling del worker; `scheduled_at_chain` è il limite inferiore espresso in secondi Unix blockchain. Il Worker interroga periodicamente l'ultimo blocco verificato (intervallo iniziale 2 s) e seleziona la task reminder quando la soglia chain è raggiunta, non quando il solo wall clock supera una data. Prima della soglia non conta un tentativo fallito. Se il tempo chain salta direttamente oltre deadline, cancellare gli avvisi ancora non eseguiti. In un Hardhat locale senza mining il timestamp del blocco latest può rimanere fermo: nei test avanzare il tempo e minare blocchi esplicitamente; il backend non invia transazioni per far progredire il tempo. Non promettere invio esattamente a 30 minuti dalla scadenza, né tempo di consegna garantito.

Esempio demo: apertura t=1000, deadline=1120, reminder a t=1090; a t=1089 non dovuto, a t=1090 eleggibile, a t=1120 vietato. Se il worker riprende a t=1105, può inviare agli aventi diritto senza opposizione, con tempo residuo effettivo; a t=1120 non invia. Il controllo si riferisce allo stato osservato on-chain prima della chiamata SMTP, non a un lock atomico tra blockchain e SMTP.

### 11.2 Contatti e materializzazione individuale

Leggere l'unica email attiva da organization_contacts; il consorzio la gestisce amministrativamente tramite provisioning controllato, non tramite nuove REST API. Materializzare una riga per ogni destinatario selezionato dal tipo di avviso con chiave univoca `(deployment, proposal, consumer, notification_type)`; registrare WAITING_CONTACT se assente, WAITING_PUBLICATION per apertura in attesa di PR. Lo snapshot e le letture di hasObjected avvengono fuori dalla transazione SQLite. Le righe individuali e il completamento della task di materializzazione sono atomici. Una task di apertura o reminder è COMPLETED quando le righe dovute sono materializzate, anche se gli invii restano in attesa. Il Worker elabora le righe individuali separatamente. Se il Consumer si oppone prima dell'invio di un reminder già materializzato, cancellare quella riga con motivo ALREADY_OBJECTED. Non creare una riga per chi risulta già opposto durante la selezione iniziale del reminder.

Prima del primo invio recuperare il recapito attivo e registrare l'indirizzo selezionato; se manca, non inventarlo. Un recapito può essere aggiornato prima dell'invio solo con procedura tracciabile (record di contatto precedente, timestamp e log diagnostico privo di segreti); non alterare retroattivamente destinatari di tentativi SMTP già eseguiti. Dopo il primo tentativo usare il recapito selezionato, sospendere se non è più attivo piuttosto che inviare a un indirizzo revocato; il reminder ha una riga indipendente e può usare il nuovo recapito attivo. Non esporre email nelle risposte REST. Il contatto mancante non impedisce un'opposizione on-chain.

## 12. D-101 – Email e SMTP

Usare `email.message.EmailMessage` e `smtplib`, con timeout configurato e messaggi individuali (un destinatario). Mailpit è il server SMTP di test; non consegna email reali agli indirizzi esterni nel normale setup dimostrativo. L'accettazione SMTP è un esito tecnico, non una prova di consegna/lettura. In ambiente operativo richiedere SMTP autenticato e TLS verificato secondo configurazione; le credenziali restano nel backend. Non inviare header o contenuti non validati; sanificare titoli e indirizzi, usare template testuali, link costruiti da base URL configurata e ID verificati. Non includere token o specifiche intere nelle email.

| Campo | Contenuto |
|---|---|
| From / To | SMTP_FROM e singolo contatto attivo |
| Subject | Opening / Reminder, API, versione e proposalId |
| Body | Ambiente, API, baseline, candidata, deadline UTC assoluta, riepilogo compatibilità se verificato, istruzioni |
| Link | Schermata ContractChain con contesto verificabile; PR verificata |
| Message-ID | Deterministico per notification_id, utile per diagnosi, non deduplica garantita |

**Opening**: invio dopo disponibilità di una PR verificata, con link al report/ContractChain. **Reminder**: se la PR non è disponibile, includere il solo link ContractChain e indicare che la pubblicazione Git è in attesa/non disponibile; non inventare URL. In caso di archivio tecnico incompleto, non riportare dati di analisi non verificati; il reminder può riportare i soli dati di governance verificati e segnalare indisponibilità del report. In caso di mismatch d'integrità o ambiente non verificabile, non inviare riferimenti discordanti e sospendere l'operazione. Mostrare il tempo residuo calcolato dall'ultimo timestamp chain osservato, non promettere 30 minuti esatti.

Template indicativi:

```text
Subject: Objection Window opened — orders-api v2 — Proposal #12
La finestra di opposizione è aperta per la proposta #12 (deployment ...).
Baseline v1; candidata v2; deadline: <UTC>.
Consulta la PR e il report in ContractChain: <URL verificati>.
Se ritieni necessaria un'opposizione, presentala tramite wallet prima della deadline.
Se non intendi opporti, non è richiesta alcuna azione.
```

```text
Subject: Reminder — Objection Window closing soon — Proposal #12
Al momento dell'ultimo controllo on-chain non risulta una tua opposizione.
Deadline: <UTC>; tempo residuo osservato: <durata>.
Consulta la proposta in ContractChain: <URL verificato>.
Pull Request: <URL verificato oppure non ancora disponibile>.
Il silenzio-assenso resta valido; non è obbligatorio partecipare.
```

## 13. D-102 – Worker, Outbox e macchine a stati

Una sola istanza logica del Worker nel backend. Avvio dopo migrazioni e verifica del contesto, arresto controllato prima di chiudere le connessioni. Evitare che ciascun processo Uvicorn avvii un worker autonomo; nel prototipo usare un unico processo applicativo con Listener e Worker coordinati. Ciclo periodico non bloccante per le richieste REST, eseguendo I/O sincrono in thread appropriato; timeout per ogni chiamata. Le attività sono persistenti, non timer in memoria o BackgroundTasks senza persistenza. Non usare sleep del backoff che blocchi tutte le attività: registrare il prossimo tentativo. Dare priorità agli avvisi già dovuti e prossimi a deadline, senza farli attendere un retry Git in corso; le chiamate singole rimangono limitate da timeout e possono comunque ritardare gli avvisi.

### 13.1 Tipi e stati delle task

Task type: PUBLISH_BASELINE, PUBLISH_PROPOSAL, OPENING_NOTIFICATION, REMINDER_NOTIFICATION, SYNC_FINALIZATION. Le prime e ultime task Git non scadono alla deadline; le due task di avviso sì. Stato PENDING, PROCESSING, RETRY_WAIT, COMPLETED, FAILED, CANCELLED. COMPLETED per Git significa postcondizione remota verificata, per task di apertura/reminder significa materializzazione completata. FAILED indica blocco non recuperato automaticamente o limite tentativi; recovery amministrativo esplicito. CANCELLED per avvisi obsoleti, non per una pubblicazione storica ancora necessaria.

```mermaid
stateDiagram-v2
    [*] --> PENDING

    PENDING --> PROCESSING : claim / due
    RETRY_WAIT --> PROCESSING : retry due

    PROCESSING --> RETRY_WAIT : errore temporaneo o prerequisito assente
    PROCESSING --> COMPLETED : postcondizione verificata
    PROCESSING --> FAILED : errore permanente o limite
    PROCESSING --> RETRY_WAIT : recovery Git dopo crash

    PENDING --> CANCELLED : avviso obsoleto
    RETRY_WAIT --> CANCELLED : avviso obsoleto
    PROCESSING --> CANCELLED : avviso obsoleto

    FAILED --> PENDING : recovery amministrativo Git

    COMPLETED --> [*]
    CANCELLED --> [*]

```

Acquisire task/riga individuale con breve `BEGIN IMMEDIATE`, selezionare solo contesto ACTIVE e stato eseguibile, aggiornare PROCESSING e commit prima di I/O. Incrementare attempt_count al momento di avviare un effettivo tentativo esterno (per task Git, un tentativo di workflow; per notifica, un tentativo SMTP). Un prerequisito non ancora soddisfatto o una verifica temporale non dovuta non consuma il budget; usare next_attempt_at per riprogrammare. Non mantenere lock durante RPC/GitHub/SMTP. Dopo I/O, nuova transazione per registrare risultato e stato; verificare che la task sia ancora quella acquisita e il contesto coerente. Non ammettere takeover di un worker ancora attivo; recovery PROCESSING solo dopo accertato arresto del precedente. Non introdurre lease distribuiti. Se un reset o una sospensione si manifesta durante una chiamata esterna, non è possibile annullarne l'effetto già avvenuto; sospendere ulteriori invii e riconciliare Git.

### 13.2 Dipendenze e recupero

PUBLISH_BASELINE e le precedenti release Git sono prerequisiti per il branch della versione successiva. PUBLISH_PROPOSAL precede SYNC_FINALIZATION e l'invio delle opening. La materializzazione delle opening può avvenire mentre Git è in corso; il loro invio attende PR verificata. Reminder indipendente dalla PR e dall'esito della opening. I retry di una task non devono bloccare tutte le altre; se il prerequisito è FAILED, segnalare dipendenza bloccata e consentire recovery amministrativo, non consumare ciclicamente tentativi. Le notifiche non ancora inviate vengono annullate alla deadline o quando la proposta diventa terminale, incluse quelle con ultimo errore noto se ancora ritentabili. Un FAILED definitivo per SMTP conserva l'esito; una SENT non viene annullata retroattivamente.

```mermaid
sequenceDiagram
    participant G as Governance
    participant L as Listener
    participant DB@{"type": "database", "alias": "SQLite"}
    participant W as Worker
    participant S as SMTP

    G->>G: ObjectionWindowOpened
    L->>G: recupero log
    L->>DB: BEGIN#59; apertura + reminder (soglia chain)#59; checkpoint#59; COMMIT
    W->>G: snapshot / stato / tempo
    W->>DB: materializza opening
    W->>DB: claim opening con PR e contatto disponibili
    W->>S: invio iniziale
    W->>DB: esito

    Note over G,S: polling del tempo blockchain

    W->>G: stato / latest timestamp

    alt Pending, soglia raggiunta, prima della deadline
        W->>G: getProposalConsumers + hasObjected
        W->>DB: materializza reminder deduplicati

        loop Per ogni reminder pronto
            W->>G: ricontrolla stato / tempo / hasObjected

            alt ancora eleggibile, senza opposizione
                W->>DB: PROCESSING
                W->>S: invio anche senza PR
                W->>DB: esito
            else non più utile
                W->>DB: CANCELLED
            end
        end

    else Pending, soglia non ancora raggiunta
        W->>W: attendi il prossimo ciclo di polling

    else scaduta o terminale
        W->>DB: CANCELLED per avvisi non più utili
    end
```

## 14. D-103 – Retry e fallimenti

Default configurabili: primo tentativo immediato quando dovuto, base 5 s, fattore 2, massimo 300 s, massimo 5 tentativi effettivi per task Git o notifica individuale. Dopo il fallimento del tentativo k, ritardo `min(5 * 2**(k-1), 300)` secondi (k=1..4). Attese complessive di default 75 s, al netto delle chiamate e dei prerequisiti. Per Git rispettare Retry-After/rate limit reset se richiedono attesa maggiore; il cap locale non prevale sui limiti del servizio. Non trattare ogni HTTP 403 come rate limit: distinguere header/risposta da permesso mancante. Retry non equivale a rinnovo della finestra. Non consumare il budget per semplice attesa di soglia temporale, contatto, PR o dipendenza; valutare tali attese a ogni ciclo con opportuno next_attempt_at. Il budget non è una garanzia di consegna.

| Condizione | Azione |
|---|---|
| Git timeout / 5xx / risposta incerta | Riconciliare stato remoto prima di qualsiasi mutazione ripetuta; backoff. |
| Git rate limit | Attendere indicazioni del servizio, retry entro budget. |
| Git 401 / 403 non rate limit / policy repository incompatibile | FAILED, intervento amministrativo. |
| Git conflitto 409 / ref non fast-forward / contenuti discordanti | Rileggere stato; se non coerente FAILED e blocco della dipendenza; niente force. |
| RPC indisponibile / contesto incoerente | Non eseguire effetti non verificati; sospendere/riprogrammare secondo D-60, senza avanzare arbitrariamente checkpoint. |
| Artefatto mancante | Attesa di recupero verificato; non pubblicare. |
| Hash discordante / associazione falsa | FAILED e diagnostica; nessuna pubblicazione. |
| SMTP connessione fallita prima di invio o rifiuto temporaneo certo | Retry se la finestra resta aperta e budget disponibile. |
| SMTP rifiuto permanente | FAILED. |
| SMTP timeout/disconnessione con accettazione incerta | FAILED con SMTP_OUTCOME_UNKNOWN, nessun retry automatico. |
| Contatto non disponibile | WAITING_CONTACT finché utile. |
| PR non disponibile | WAITING_PUBLICATION per opening; reminder procede senza PR. |
| Deadline raggiunta / stato terminale | CANCELLED per avvisi non più utili; Git storico continua. |
| Consumer ha già opposto | CANCELLED per reminder non ancora inviato. |

Un intervento amministrativo, a backend quiescente, può riconciliare e riattivare una task Git FAILED dopo aver risolto causa e verificato ambiente/repository; registrare motivazione e azzeramento del budget mediante log operativo. Non creare un endpoint di retry manuale. Non riattivare avvisi obsoleti o esiti SMTP incerti. Per errori temporanei accertati SMTP applicare soltanto la politica di retry limitata e le verifiche di attualità previste. Un FAILED Git può lasciare main arretrato per un tempo indefinito; non influenza l'esito on-chain.

## 15. D-104 – Idempotenza degli effetti esterni

L'unicità SQL garantisce una sola attività logica, non una transazione distribuita con GitHub o SMTP. Distinguere il recupero dei due sistemi.

**GitHub.** Prima di creare branch, commit raggiungibile o PR, cercare lo stato remoto deterministico. Verificare head/base, commit, path, metadati e digest canonici. La ricerca della PR usa state=all e paginazione; se ne esistono più di una per l'identità attesa, non scegliere arbitrariamente. Se già creata e coerente, registrare il riferimento, anche dopo crash prima del commit SQL. Se il ref esiste ma non coincide, sospendere e diagnosticare. Dopo un timeout di merge o chiusura consultare la PR e main, verificare le postcondizioni, quindi registrare l'esito oppure ritentare soltanto se l'operazione non è avvenuta e rimane consentita. Non forzare ref, non cancellare PR/branch per ricominciare e non assumere che una risposta HTTP senza errore sia prova dell'integrità. I blob/tree/commit non raggiungibili possono essere duplicati in caso di crash; l'obiettivo è unicità della pubblicazione osservabile e coerenza dei ref/PR, non exactly-once di ogni chiamata HTTP.

**SMTP best effort.** Una perdita occasionale è accettabile per il prototipo. Se il server accetta il messaggio e l'esito è registrato, SENT. Se è certo che il tentativo non è stato accettato, applicare D-103. Se il worker si arresta con riga PROCESSING o il risultato è ambiguo, al riavvio classificare conservativamente FAILED con `SMTP_OUTCOME_UNKNOWN`, non reinviare automaticamente. Potrebbe essere stato consegnato oppure perso; non affermare che non è stato ricevuto. Un Message-ID stabile non costituisce deduplicazione SMTP. Il reminder è un nuovo avviso autonomo, non il retry della prima email, e può raggiungere il Consumer anche dopo una opening incerta. Nessuna garanzia exactly-once o almeno-una-volta di consegna; nessuna influenza sulla governance.

```mermaid
sequenceDiagram
    participant W as Worker
    participant DB@{"type": "database", "alias": "SQLite"}
    participant GH as GitHub

    W->>DB: PROCESSING
    W->>GH: POST pull request
    GH-->>W: PR #35;25

    Note over W,DB: arresto prima della registrazione
    Note over W,GH: riavvio controllato

    W->>GH: cerca PR per head/base, state=all
    GH-->>W: PR #35;25
    W->>W: verifica commit, metadata e hash
    W->>DB: salva riferimenti, COMPLETED

```

## 16. D-105 – Persistenza e mapping REST

Lo schema consolidato è in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md), aggiornato per D-90 e D-105; restano 21 tabelle. Nessun cambiamento a analisi/attestazione 1:1, nonce, proiezioni o canonicalizzazione.

| Tabella | Precisazione |
|---|---|
| outbox_tasks | api_id obbligatorio; proposal_id nullo solo per PUBLISH_BASELINE; trigger event_id nello stesso contesto; unicità separata bootstrap e proposta; scheduled_at_chain obbligatorio solo per reminder; next_attempt_at locale. |
| git_publications | api_id, version e openapi_hash sempre presenti; proposal_id nullo solo per bootstrap; analysis_id opzionale finché correlazione non risolta (obbligatorio prima della pubblicazione candidata); base_commit_sha, commit_sha e merge_commit_sha distinti, PR number/URL accoppiati. |
| notifications | tipo OPENING_NOTIFICATION o REMINDER_NOTIFICATION; stati chiusi; chiave per ambiente/proposta/Consumer/tipo; motivo di errore/annullamento; sent_at solo per SENT. |

La FK composta della pubblicazione verifica API/versione/hash della candidata quando proposal_id è presente; per bootstrap verificare la tripla in authorized_releases e on-chain. Le FK non possono esprimere tutte le precondizioni applicative: l'handler convalida evento, proposta e tipo; il Worker verifica correlazione analisi/attestazione/proposta, artefatti, orari e stato remoto. Non collegare una pubblicazione a una semplice analisi non ammessa. Non introdurre nuove tabelle per stati, né snapshot replicati. Usare indici per scadenze locali, tipo, scope e deduplicazione.

### 16.1 Stati delle pubblicazioni Git

| Stato | Significato / transizione |
|---|---|
| PENDING | Record iniziale o attesa prerequisiti. |
| BRANCH_CREATED | Branch candidato verificato. |
| COMMITTED | Commit candidato raggiungibile e verificato. |
| PR_OPEN | PR verificata disponibile. |
| MERGED | Merge verificato con stato Approved e contenuti coerenti. |
| CLOSED | Chiusura senza merge verificata per Rejected. |
| BASELINE_PUBLISHED | Commit v1 su main verificato. |
| FAILED | Ultimo errore Git non recuperato; preservare eventuali riferimenti già acquisiti. |

Avanzamento ordinario PENDING → BRANCH_CREATED → COMMITTED → PR_OPEN → MERGED/CLOSED; bootstrap PENDING → BASELINE_PUBLISHED. Errori possono portare a FAILED; recovery riconcilia il massimo stato effettivamente verificato. Non sovrascrivere un esito terminale verificato per ripetere una mutazione. Se emerge una discordanza successiva, segnalare FAILED/diagnostica preservando i riferimenti e richiedere intervento. Le task e i record Git sono distinti; una sincronizzazione in attesa non cancella la PR già pubblicata. Conservare last_error_code nelle task associate, non i dettagli grezzi HTTP.

### 16.2 Stati delle notifiche

| Stato | Significato |
|---|---|
| PENDING | Materializzata, da elaborare. |
| WAITING_CONTACT | Nessun contatto attivo risolto. |
| WAITING_PUBLICATION | Opening in attesa di PR. |
| PROCESSING | Tentativo SMTP acquisito. |
| RETRY_WAIT | Errore certo, riprogrammato. |
| SENT | Accettazione SMTP registrata (sent_at non nullo). |
| FAILED | Esito definitivo locale, anche ambiguo con codice SMTP_OUTCOME_UNKNOWN. |
| CANCELLED | Avviso non più utile, con codice diagnostico. |

```mermaid
stateDiagram-v2
    [*] --> PENDING

    PENDING --> WAITING_CONTACT : contatto assente
    PENDING --> WAITING_PUBLICATION : PR assente (opening)

    WAITING_CONTACT --> PENDING : contatto disponibile
    WAITING_PUBLICATION --> PENDING : PR disponibile

    PENDING --> PROCESSING : claim + verifiche
    RETRY_WAIT --> PROCESSING : retry consentito

    PROCESSING --> SENT : SMTP accettato
    PROCESSING --> RETRY_WAIT : rifiuto temporaneo certo
    PROCESSING --> FAILED : errore definitivo o incerto

    PENDING --> CANCELLED : non più utile
    WAITING_CONTACT --> CANCELLED : non più utile
    WAITING_PUBLICATION --> CANCELLED : non più utile
    RETRY_WAIT --> CANCELLED : non più utile
    PROCESSING --> CANCELLED : non più utile prima di invio

    SENT --> [*]
    FAILED --> [*]
    CANCELLED --> [*]

```

Gli stati terminali SENT/FAILED/CANCELLED non sono stati di governance. Il motivo di fallimento o annullamento è un codice stabile (`SMTP_OUTCOME_UNKNOWN`, `WINDOW_CLOSED`, `ALREADY_OBJECTED`, ecc.). Il record PROCESSING recuperato dopo crash è FAILED/SMTP_OUTCOME_UNKNOWN. Non annullare una SENT. Conservare i record secondo D-91.

### 16.3 REST: PublicationResponse

Endpoint GET `/api/v1/proposals/{proposalId}/publication` invariato. Mapping: record assente = UNAVAILABLE; PENDING/BRANCH_CREATED/COMMITTED = PENDING; PR_OPEN/MERGED/CLOSED = PUBLISHED; FAILED = FAILED. BASELINE_PUBLISHED non è uno stato raggiungibile per questo endpoint perché non esiste una proposta per bootstrap. Restituire commitSha e pullRequestUrl quando verificati, anche dopo errore successivo; altrimenti null. PUBLISHED non significa Approved. Il dettaglio dello stato di governance proviene dal getter della proposta. Nessun trigger di pubblicazione/retry attraverso GET.

### 16.4 REST: NotificationStatusResponse

Endpoint GET `/api/v1/proposals/{proposalId}/notifications` invariato. Conservare scope ALL per Provider/Admin e SELF per Consumer autorizzato secondo D-64. Calcolare i contatori solo sulle righe visibili, mai sui recapiti. `UNAVAILABLE` indica dati locali non ancora acquisiti; `NOT_APPLICABLE` nessuna finestra o nessun destinatario nello scope; `TRACKED` indica dati locali tracciati, inclusa task già indicizzata ma non ancora materializzata (contatori osservati a zero). Un Consumer senza opposizione non è automaticamente destinatario di un invio futuro garantito. Fast-Track e snapshot vuoto restituiscono NOT_APPLICABLE. Se l'autorizzazione o lo stato necessario non sono verificabili, applicare D-64/D-73, non rivelare dati.

| Stato persistente | Contatore |
|---|---|
| PENDING, WAITING_CONTACT, WAITING_PUBLICATION, PROCESSING | pending |
| RETRY_WAIT, FAILED | failed (ultimo esito fallito, anche se ritentabile) |
| SENT | sent |
| CANCELLED | cancelled |

Aggiungere `cancelled` e `byType` (oggetto con `opening` e `reminder`, entrambi NotificationCounts). NotificationCounts contiene total, sent, pending, failed, cancelled: int nullable non negativo. I cinque valori sono tutti null per UNAVAILABLE, tutti zero per NOT_APPLICABLE; per TRACKED contano righe materializzate. `total = sent + pending + failed + cancelled` per ogni gruppo e aggregato; l'aggregato è la somma dei due tipi. Il reminder non aumenta necessariamente total della numerosità dello snapshot; non vengono contati Consumer già opposti prima della selezione. Non contare gli avvisi solo programmati ma non ancora materializzati. Le somme non rappresentano destinatari unici, prova di ricezione o partecipazione. Nessuna email o dettaglio di errore sensibile restituito.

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

Il modello è un'estensione esplicita di D-71/D-72; aggiornare frontend e schemi Pydantic quando implementati. Non aggiungere endpoint o modificare le firme Solidity. Le tre tabelle e i rispettivi indici restano all'interno di SQLite; i diagrammi ER e DDL consolidati vengono aggiornati contestualmente a questa specifica.

## 17. Configurazione del prototipo

```env
GITHUB_OWNER=AngeloLucarella
GITHUB_REPO=ContractChain-API-Specs
GITHUB_TOKEN=
GITHUB_BASE_BRANCH=main
GITHUB_API_VERSION=2026-03-10
SMTP_HOST=mailpit
SMTP_PORT=1025
SMTP_FROM=governance@contractchain.test
FRONTEND_BASE_URL=http://localhost:5173
EVENT_POLL_INTERVAL_SECONDS=2
NOTIFICATION_WORKER_POLL_INTERVAL_SECONDS=2
NOTIFICATION_REMINDER_LEAD_SECONDS=30
NOTIFIER_RETRY_INITIAL_SECONDS=5
NOTIFIER_RETRY_MAX_SECONDS=300
NOTIFIER_MAX_ATTEMPTS=5
NOTIFIER_HTTP_TIMEOUT_SECONDS=10
NOTIFIER_SMTP_TIMEOUT_SECONDS=10
```

I valori sono configurazioni iniziali del prototipo, non nuovi NFR. BACKEND in Docker usa host SMTP `mailpit`; se eseguito sull'host usa `127.0.0.1` con porta esposta. In scenario operativo lead=1800 e finestra on-chain=72 ore come esempio. Verificare valori positivi, lead < durata, URL e repository autorizzati, segreti presenti solo in configurazione sicura. Il Worker non accede al Notary private key. Per il test locale HTTP localhost è un limite noto; in ambiente operativo HTTPS. L'eventuale inizializzazione delle variabili `.env.example` e dei container è rinviata all'implementazione, non viene effettuata con questo documento.

## 18. D-106 – Sicurezza, test e limitazioni

### 18.1 Sicurezza e invarianti

- Nessuna pubblicazione automatica per analisi/attestazioni non ammesse.
- Un branch e al massimo una PR logica per proposta; una pubblicazione bootstrap per API e ambiente.
- Main sincronizzato soltanto con release autorizzate, in ordine per API, sotto assunzione di writer controllato; verifica dopo ogni mutazione, nessun force push.
- Le copie Git leggibili devono riprodurre gli hash canonici; il report storico non viene ricostruito dal Checker.
- I diritti dei Consumer derivano dallo snapshot e non da contatti, API Key o review GitHub.
- Il reminder riguarda solo chi non ha un'opposizione osservata on-chain; avvisi iniziati solo quando lo stato verificato è Pending e tempo chain < deadline.
- Nessun invio SMTP automatico ripetuto a esito incerto; la perdita occasionale è ammessa.
- Tutti gli effetti esterni fuori dalle transazioni di scrittura SQLite; checkpoint atomico con task e proiezioni.
- Nessuna credenziale, private key, email dei destinatari o percorso locale esposto in PR, log o REST non autorizzato.
- Nessuna mutazione blockchain da parte di Listener/Worker/Publisher; finalizzazione permissionless tramite wallet invariata.

### 18.2 Matrice di test prevista

| Area | Scenari |
|---|---|
| Trigger | Upload senza proposta: nessuna task Git; bootstrap: una task; Fast-Track: due task Git e zero avvisi; Pending: pubblicazione e due task avvisi; finalizzazione: una task esito. |
| Integrità | Artefatti mancanti/corrotti, correlazione assente/discordante, ricanonicalizzazione copia Git, stessa candidata in due tentativi, contenuto Git alterato. |
| Bootstrap | Pubblicazione v1, retry dopo commit remoto e prima del commit locale, namespace già presente, main già a v2 senza downgrade. |
| Branch/PR | Branch deterministico, PR aperta/chiusa già esistente, paginazione, duplicati anomali, head/base inattese, timeout dopo creazione PR, nessun force push. |
| Merge/close | Pending vietato, Approved verificato, Rejected senza merge, Fast-Track, head cambiata, main cambiato, conflitto, merge già effettuato, sequenza v2/v3 con ritardo. |
| Snapshot | Rimozione/aggiunta dopo ammissione, zero Consumer, contatto assente, due API Key per wallet non duplicano destinatari. |
| Reminder | t < soglia, t = soglia, t appena prima della deadline, t = deadline, salto temporale Hardhat, riavvio prima/dopo soglia, lead invalido, cambio config non cambia task pianificate. |
| Destinatari reminder | hasObjected true/false, opposizione tra materializzazione e invio, soglia di rigetto già raggiunta, opening persa, PR assente, RPC non disponibile, consumer favorevole silenzioso. |
| SMTP | Accettazione registrata, rifiuto certo temporaneo/permanente, timeout incerto, crash PROCESSING, nessun retry incerto, Message-ID stabile, apertura e reminder indipendenti. |
| Worker | Claim atomico, arresto controllato, crash Git con riconciliazione, backoff senza bloccare altre task, prerequisiti non consumano budget, deadline, sospensione su reset. |
| DDL e REST | Chiavi bootstrap/proposta/tipo, schedule chain, FK cross-deployment, stati SQL, sent_at, aggregati e byType per scope, UNAVAILABLE/NOT_APPLICABLE, no esposizione recapiti. |
| E2E | Hardhat + FastAPI + SQLite + GitHub demo + Mailpit; v1, Pending, reminder, opposizioni, Approved/Rejected, merge/close; Gate indipendente da GitHub/SMTP. |

Usare pytest con mock httpx/GitHub, RPC e SMTP per test deterministici; test SQLite file-backed per transazioni e riavvio. Testare separatamente su repository dimostrativa e Mailpit, con chiavi di test, evitando email reali. Misurare latenza evento→task, task→PR, tempo di invio, recupero retry e impatto del Worker sulle REST API; non introdurre nuove soglie quantitative. Preservare NFR-06. Hardhat richiede mining/avanzamento del timestamp per verificare i confini. Nessun test applicativo o benchmark è eseguito in questa fase documentale; eventuali verifiche DDL sono riportate nel documento Database Schema aggiornato.

### 18.3 Assunzioni e limiti

GitHub è esterno: il demo completo non è offline. Il consorzio è fidato per provisioning, permessi repository e contatti. La proiezione main può essere arretrata o alterata da un writer privilegiato; non certifica la release. Il controllo di head SHA non garantisce un CAS atomico sulla base. Il Worker può perdere notifiche, inviarle in ritardo, ricevere un esito ambiguo o non raggiungere i destinatari; la verifica on-chain pre-invio non è atomica con SMTP. Un Consumer silenzioso può ricevere un reminder pur avendo deliberatamente scelto di non opporsi. La finestra non viene prolungata, nemmeno se GitHub o SMTP falliscono. Il backend non crea blocchi per far avanzare il tempo. L'efficacia operativa richiede un contesto verificato e servizi disponibili; non promette exactly-once, lettura, consegna o revisione umana. Nessun cambiamento alla soglia della maggioranza assoluta dello snapshot, pari a `floor(N / 2) + 1` per N > 0, dove N è il numero dei Consumer dello snapshot, alla gestione del caso zero Consumer o agli stati delle proposte.

## 19. Decisioni rinviate e consolidamento

Il protocollo di deployment è definito in [DEPLOYMENT_GATE.md](DEPLOYMENT_GATE.md) ed è indipendente dalla sincronizzazione Git e SMTP.

| Documento/fase | Dettagli |
|---|---|
| Implementazione | Configurazione effettiva GitHub e token, regole repository, moduli Python, migration runner, Pydantic, template, lifecycle, procedure amministrative, timeout/rate limit, test end-to-end e benchmark. |

Aggiornare D-90 e DDL/ER in DATABASE_SCHEMA.md, D-71/D-72 in REST_API.md, trigger e protocollo D-59/D-60 in SMART_CONTRACT_INTERFACES.md e riferimenti architetturali secondo il registro degli allineamenti. Non modificare la repository di sviluppo, implementare servizi, eseguire transazioni reali o aggiornare PROGRESS.md prima della revisione definitiva del team.


## 20. Implementation Status — I-10 Git & Notifier

### 20.1 Implemented components

The Consortium Git & Notifier component has been implemented in the backend, following decisions D-92–D-106.

The implementation includes:

- `services/notifier/git_publisher.py`: Git publication orchestration, baseline publication, proposal branch and Pull Request creation, and synchronization of approved/rejected governance outcomes.

- `services/notifier/worker.py`: Outbox processing, task claiming, dependency verification, retry management, publication reconciliation and notification processing.

- `services/notifier/notification_service.py`: Opening notifications, reminder selection and notification lifecycle management.

- `services/notifier/sources.py`: Retrieval and verification of the information required for Git publication and notification workflows.

- `infrastructure/github/client.py`: GitHub REST API integration, including refs, commits, trees, file retrieval, comparisons and Pull Requests.

- `infrastructure/smtp/client.py`: SMTP transport for individual notifications.

- SQLite persistence repositories: Durable tasks, publication records, notification records and state transitions.

The implementation uses the existing FastAPI backend, SQLite persistence, Blockchain Adapter, canonical OpenAPI package and Solidity governance contracts.

No additional message broker or independent worker service has been introduced.

### 20.2 Local verification

The following verification activities have been completed:

1. GitHub API authentication and repository access.
2. GitHub branch creation, commit creation and Pull Request creation using the real GitHub API.
3. Correction and regression testing of the GitHub compare endpoint validation.
4. SMTP acceptance verified using a local Mailpit instance.
5. Blockchain Adapter integration against locally deployed APIGovernance and ConsumerDependencyRegistry contracts.
6. Publication of a real, on-chain authorized OpenAPI v1 baseline to the separate API specifications repository.
7. Compatibility analysis and EIP-712 notarization of a candidate OpenAPI v2 containing a breaking change.
8. On-chain proposal admission and GitHub Pull Request publication.
9. Approved proposal finalization followed by a verified GitHub Pull Request merge.
10. Rejected proposal finalization followed by Pull Request closure without merging the rejected specification.
11. Persistence and worker safety tests with controlled test dependencies.
12. Regression tests for the Notifier, Blockchain Adapter and relevant SQLite persistence components.

The GitHub integration tests used the private repository `AngeloLucarella/ContractChain-API-Specs`.

The blockchain tests used Hardhat locally with chain ID 31337. The SMTP integration used Mailpit without sending emails to external recipients.

### 20.3 Verified governance invariants

The integration tests confirmed that:

- An unauthorized OpenAPI candidate cannot be published as an approved release through the tested workflow.
- GitHub publication does not independently authorize a release.
- An approved proposal can be synchronized through a verified Pull Request merge.
- A rejected proposal is synchronized through Pull Request closure, without merging the candidate.
- A rejected candidate remains absent from the main branch for the tested API.
- Previously approved baseline artifacts are preserved.
- The Worker checks the active deployment context against the blockchain manifest.
- SMTP notifications are guarded by proposal state and timing checks.
- Ambiguous GitHub write outcomes require conservative recovery rather than uncontrolled retries.

These results apply to the scenarios actually exercised; they do not constitute a complete security or performance certification.

### 20.4 Pending cross-component integration

The autonomous implementation and verification of I-10 are complete.

The full event-driven integration remains pending until I-09 (Blockchain Event Listener) is stabilized and its corrections have been validated.

The remaining integration must exercise:

Blockchain events
→ I-09 Listener and event handlers
→ SQLite projections and Transactional Outbox
→ I-10 Notifier Worker
→ GitHub and SMTP/Mailpit

The final integration must verify real event-to-task correlation, atomic checkpoint and Outbox persistence, task processing, recovery, Git publication and notification scheduling.

These scenarios have not yet been claimed as end-to-end verified.

Further system-level integration and non-functional measurements are planned for I-14.
