# ContractChain — Guida per costruire ed eseguire la demo

**Aggiornamento:** 23 dicembre 2026 · **Ambiente:** Windows / PowerShell, Docker Desktop, Hardhat locale (chain ID `31337`), MetaMask, GitHub e Mailpit.

> Questa guida distingue il **riavvio della demo già configurata**, collaudato durante I-14, da un **bootstrap completamente nuovo**, che richiede operazioni di inizializzazione specifiche. Non cancellare i volumi o riavviare Hardhat durante una registrazione: il nodo di sviluppo mantiene lo stato blockchain in memoria.

## 1. Architettura mostrata

```text
Browser (React / MetaMask)
    |                  +--------------------------+
    +---- REST --------> FastAPI / Compatibility   |
    |                  | Checker / Notary EIP-712 |
    |                  +-------------+------------+
    |                                |
    +--- firma transazioni --------> Hardhat (APIGovernance + Registry)
                                     |
                                     v
                            Blockchain Listener
                                     |
                                SQLite / Outbox
                                     |
                               Notifier Worker
                                  /       \
                          GitHub PR       SMTP -> Mailpit

Order Service -> Nginx (Blue/Green) -> Payment v1 / v2a
                                          ^
                                   Deployment Gate
```

La blockchain è la fonte autorevole delle decisioni; SQLite conserva proiezioni, artefatti e attività Outbox. Le chiavi dei wallet rimangono nel wallet client; la chiave del notaio e il token GitHub non devono entrare nella repository.

## 2. Prerequisiti

- Repository `AngeloLucarella/ContractChain` aggiornata al branch/commit contenente gli entrypoint del Listener e del Notifier, le correzioni frontend e `compose.i14.workers.yaml`.
- Docker Desktop operativo; Git; browser con MetaMask; accesso al repository GitHub separato `AngeloLucarella/ContractChain-API-Specs`.
- Ambiente PowerShell aperto nella **root `Code`**, contenente `compose.yaml`, `backend/`, `frontend/`, `blockchain/` e `demo/`.
- Il token GitHub deve avere i permessi minimi necessari per contenuti e Pull Request sulla repository delle API; trattarlo come segreto.
- Controllare che il file `blockchain/deployments/localhost/governance.manifest.json` esista **e corrisponda ai contratti realmente presenti su Hardhat**.
- Il backend deve usare il database associato al medesimo deployment; evitare di riciclare SQLite dopo aver azzerato la chain.

## 3. Riavvio della sessione I-14 già inizializzata (per il video)

### 3.1 Impostare le variabili della sessione

```powershell
$env:CONTRACTCHAIN_DATA_VOLUME = 'code_i14_demo_fresh' # nome del volume esistente sul PC di test
$env:GITHUB_OWNER = 'AngeloLucarella'
$env:GITHUB_REPO = 'ContractChain-API-Specs'
$env:GITHUB_TOKEN = '<TOKEN_GITHUB>' # impostare localmente; NON scrivere il valore nel file della guida
```

Per verificare il nome esatto del volume, eseguire `docker volume ls`. Il volume esterno non viene creato automaticamente: deve esistere. In una nuova macchina scegliere un nome appropriato e predisporre un database coerente prima di avviare i worker.

**Il compose dei worker non sostituisce quello del backend.** Durante il collaudo era utilizzato un override locale per montare il volume demo sul backend e un override separato per la chiave notarile. Tali override erano file temporanei del PC di sviluppo; non sono automaticamente disponibili dopo una nuova clonazione.

### 3.2 Verificare che i servizi esistenti siano sani

```powershell
docker compose -f compose.yaml -f compose.i14.workers.yaml config --quiet
docker compose -f compose.yaml -f compose.i14.workers.yaml ps listener notifier
docker compose ps
```

Se sono già `Up`, **non riavviare Hardhat**. Verificare nel browser:

- Frontend: http://localhost:5173
- Swagger API: http://localhost:8000/docs
- Mailpit: http://localhost:8025
- Hardhat RPC: http://localhost:8545
- Nginx demo: http://localhost:8080 (se attivo)
- Order Service: http://localhost:8081 (se attivo)

### 3.3 Riavviare soltanto i worker se necessario

```powershell
docker compose -f compose.yaml -f compose.i14.workers.yaml --profile app up -d --no-deps listener notifier
docker compose -f compose.yaml -f compose.i14.workers.yaml logs --tail=40 listener notifier
```

`--no-deps` evita di avviare automaticamente le dipendenze; presuppone che Hardhat sia **già avviato**, che il manifest sia coerente e che il database sia inizializzato. Se Docker ricrea i container, verificare che entrambi montino esattamente il volume del backend. Non avviare anche il listener manuale in un terminale.

### 3.4 Verifica del volume condiviso

```powershell
docker volume ls
docker inspect $(docker compose -f compose.yaml -f compose.i14.workers.yaml ps -q listener) --format '{{json .Mounts}}'
docker inspect $(docker compose -f compose.yaml -f compose.i14.workers.yaml ps -q notifier) --format '{{json .Mounts}}'
```

Il backend deve vedere **gli stessi** `/app/backend/data/contractchain.db` e `/app/backend/data/artifacts`; se il backend monta `backend_data` ma i worker `i14_demo_data`, la demo **non è configurata correttamente**. Usare l'override backend locale o una configurazione Compose unificata prima di riprendere.

## 4. Bootstrap da zero (nuovo PC o nuova chain)

Il bootstrap completo **non è equivalente** al solo `docker compose up`: i contratti, gli ABI, il deployment SQLite e le organizzazioni richiedono inizializzazione.

1. Clonare il codice e installare dipendenze secondo `Installation_Guide.txt`; eseguire `docker compose build backend frontend`.
2. Avviare il nodo Hardhat e Mailpit:

   ```powershell
   docker compose up -d hardhat mailpit
   docker compose logs --tail=30 hardhat
   ```

3. Compilare e distribuire i contratti nella **chain attiva**. La procedura del progetto usa `blockchain/scripts/deploy-governance.ts` e produce `blockchain/deployments/localhost/governance.manifest.json` e le ABI:

   ```powershell
   docker compose exec -T hardhat npx hardhat build
   docker compose exec -T hardhat npx hardhat run scripts/deploy-governance.ts --network localhost
   ```

   *Verificare il funzionamento del comando in base all'ambiente Hardhat installato e ai permessi della cartella montata; l'entrypoint del nodo e l'installazione npm devono essere terminati prima del deploy.*

4. Annotare dal manifest **indirizzo Governance, Registry, admin, initialNotary e durata della finestra**. Configurare MetaMask su RPC `http://127.0.0.1:8545`, chain ID `31337`; importare soltanto gli account di test locali. **Non usare chiavi Hardhat su reti pubbliche.**
5. Inizializzare SQLite con `Database.initialize()` e creare il *deployment context attivo* coerente con il manifest mediante `DeploymentRepository`. Registrare organizzazione Provider/Consumer e le credenziali API necessarie per autenticare il frontend. **Questi passaggi non sono automatizzati dal solo Compose fornito nel repository e devono essere completati prima di `build_runtime()`.** Conservare le credenziali in ambiente locale, non nel Git.
6. Configurare `NOTARY_PRIVATE_KEY` per l'account `initialNotary` del manifest nel **solo backend**, attraverso una configurazione locale ignorata da Git. Verificare che l'indirizzo derivato coincida con quello attivo on-chain. Non includere la chiave nell'immagine Docker.
7. Configurare il volume dati condiviso fra backend, Listener e Notifier; predisporre il token GitHub per il Notifier. Avviare backend e frontend senza ricreare Hardhat. Il frontend deve essere **ricompilato** con `VITE_GOVERNANCE_ADDRESS` uguale all'indirizzo del nuovo deployment, perché i valori Vite sono incorporati nella build.
8. Solo dopo un bootstrap riuscito avviare `listener` e `notifier`, verificandone i log. Registrare la baseline on-chain con l'account Provider e collegare il Consumer tramite Registry prima di aprire una proposta con snapshot dei Consumer idonei.

> **Configurazione demo:** il valore predefinito `GATE_API_SLUG` in `compose.yaml` e' `payment-api`, mentre l'API registrata nella sessione e' `payments-api`. Impostare `GATE_API_SLUG=payments-api` prima di creare i Payment Service. Per il frontend, impostare `VITE_GOVERNANCE_ADDRESS` sull'indirizzo del deployment locale prima della build Vite; il valore deve essere incluso nei `build.args`.

## 5. Sequenza della demo verificata il 23 dicembre 2026

Questa sezione documenta la **sessione effettivamente registrata**; non descrive un bootstrap automatico su una nuova macchina. Dettagli ed evidenze: [DEMO_SESSION_2026-12-23.md](DEMO_SESSION_2026-12-23.md).

| Passo | Cosa e' stato mostrato | Risultato |
|---|---|---|
| 1 | Baseline autorizzata `payments-api`, Payment v2a | Versione on-chain `2`, hash baseline verificato |
| 2 | Analisi della candidata Payment v3 (`merchantId` query obbligatorio) | BC-04, breaking change, review richiesta e attestazione notarile |
| 3 | Firma Provider da MetaMask e proposta #4 | Stato `Pending`, un Consumer idoneo |
| 4 | Listener/Transactional Outbox/Notifier | Pull Request GitHub #6 aperta, notifica Mailpit `SENT` |
| 5 | Firma Consumer, obiezione e finalizzazione | Soglia `1/1`, `Rejected`, PR #6 chiusa senza merge, baseline v2a invariata |
| 6 | Deployment Gate | v2a `ready=true`/HTTP 200; v2b respinta in startup (`Exited (3)`) |
| 7 | Blue/Green Nginx e rollback | Order -> Payment v1, cutover a v2a, rollback a v1 |

L'avanzamento del timestamp e' stato effettuato su Hardhat **locale** per simulare il termine della finestra di opposizione. La versione Payment v3 e' una **specifica OpenAPI candidata**, non un servizio Payment v3 implementato ed eseguibile. Payment v2b non era autorizzata nella sessione e non e' stata usata come release Green. Payment v1 e Payment v2a sono entrambe autorizzate ma le loro API non sono automaticamente compatibili: per il test Green e' stata usata una richiesta Order v2 contenente `currency`.

La blockchain Hardhat di sviluppo mantiene lo stato in memoria: una nuova installazione non conservera' la proposta #4, le transazioni o le autorizzazioni della registrazione e richiede il bootstrap previsto nella sezione 4.

## 6. Requisiti prima di creare una nuova proposta

- Backend e frontend puntano al medesimo contratto Governance e chain ID 31337.
- L'API ha una baseline on-chain approvata; per il contratto la nuova versione deve essere `latestApprovedVersion + 1`.
- Il Provider è il titolare dell'API e firma dal proprio wallet MetaMask.
- La chiave notarile attiva è disponibile sul backend, e la firma EIP-712 è ancora valida.
- Esiste almeno un Consumer idoneo per mostrare un'opposizione e la notifica è associata a un contatto email attivo.
- L'API candidata è realmente breaking secondo la strategia corrente; la proposta non deve essere Fast-Track se si vuole mostrare la finestra.
- Non c'è già una proposta Pending per la stessa API.

Per analizzare una specifica si usa il pannello **Provider**. Per presentare un'obiezione, selezionare il wallet **Consumer** nel pannello Consumer & Proposte. Per la finalizzazione attendere la deadline oppure avanzare il timestamp nel nodo locale, quindi eseguire `finalizeProposal` e attendere la sincronizzazione Listener/Outbox.

## 7. Verifiche finali e diagnosi

```powershell
# Stato container
docker compose -f compose.yaml -f compose.i14.workers.yaml ps listener notifier

# Listener: log di polling e sincronizzazione
docker compose -f compose.yaml -f compose.i14.workers.yaml logs --tail=60 listener

# Worker: pubblicazioni e invio email
docker compose -f compose.yaml -f compose.i14.workers.yaml logs --tail=60 notifier

# Validità della configurazione
docker compose -f compose.yaml -f compose.i14.workers.yaml config --quiet
```

Se l'email non arriva: verificare che la proposta sia ancora Pending sulla blockchain, che il contatto Consumer sia attivo, che il listener abbia elaborato gli eventi e che il worker abbia elaborato le attività Outbox. Se una PR non cambia stato, controllare il token e gli errori GitHub; **non rieseguire ciecamente il merge**. Se una transazione è stata eseguita ma il frontend non è aggiornato, verificare prima le letture on-chain e il checkpoint del listener.

Per la verifica puntuale dell'Outbox dal container backend:

```powershell
@'
from backend.app.main import build_runtime
r = build_runtime()
with r.database.connection() as conn:
    for row in conn.execute('''
        SELECT task_type, proposal_id, status, last_error_code
        FROM outbox_tasks
        WHERE deployment_id = ?
        ORDER BY created_at
    ''', (r.deployment_id,)):
        print(dict(row))
'@ | docker compose exec -T backend python -
```

**Nota:** l'ultimo comando usa il Compose base; se il backend esiste soltanto in una composizione con override temporanei, aggiungere gli stessi `-f` impiegati per avviarlo. Non avviare una seconda istanza backend su un volume diverso.

## 8. Preparazione della registrazione

1. Verificare servizi, account MetaMask, manifest e repository consortile.
2. Preparare file OpenAPI v1/v2a/v3 in una cartella demo separata dagli artefatti versionati; evitare di mostrare chiavi/tokens.
3. Tenere aperti in schede separate: frontend, GitHub PR, Mailpit e schermata log Docker.
4. Effettuare una prova completa con **nuovo stato demo coerente**; non riutilizzare ID di proposte della precedente chain dopo un riavvio di Hardhat.
5. Registrare schermate, transazioni, hash delle specifiche, PR e risultati dei test in un elenco di evidenze.
6. Nel video distinguere chiaramente ciò che è stato verificato in diretta dai benchmark/NFR ancora da documentare.

## 9. Terminare senza distruggere le evidenze

Non eseguire `docker compose down -v`, `docker volume rm`, `docker system prune --volumes` o `git clean -fd` finché lo stato della demo non è stato salvato. Una nuova esecuzione di Hardhat azzera le transazioni locali: un backup SQLite non ripristina la chain né le PR GitHub. Conservare traccia di manifest, transazioni, database e screenshot/log, **senza salvare segreti**.

## 10. Criteri di completamento I-14

I flussi funzionali sopra descritti sono stati provati nella sessione del 23 dicembre 2026, ma la Definition of Done dell'intero task richiede anche test di regressione registrati, verifiche di sicurezza, benchmark del checker/API/gas/startup e validazione NFR-01–NFR-09 secondo `docs/DEVELOPMENT_PLAN.md`. Non dichiarare questi punti superati senza evidenze.


## Configurazione Docker consolidata — I-14

Per avviare lo stack integrato, impostare nella sessione PowerShell
le variabili richieste:

```powershell
$env:CONTRACTCHAIN_DATA_VOLUME = "code_i14_demo_fresh"

$manifest = Get-Content `
  "blockchain/deployments/localhost/governance.manifest.json" `
  -Raw | ConvertFrom-Json

$env:VITE_GOVERNANCE_ADDRESS = $manifest.contracts.apiGovernance.address
$env:GATE_API_SLUG = "payments-api"

# Token GitHub personale: non inserirlo nei file versionati.
# $env:GITHUB_TOKEN = "<TOKEN_PERSONALE>"
```

Il volume indicato deve esistere e contenere il database
corrispondente al deployment Hardhat attivo.

Verificare la configurazione:

```powershell
docker compose `
  -f compose.yaml `
  -f compose.i14.workers.yaml `
  --profile app `
  --profile demo `
  config --quiet
```

Non riavviare Hardhat senza pianificare una nuova inizializzazione:
lo stato della blockchain locale non è persistente.

Le variabili PowerShell non vengono conservate automaticamente
nelle nuove sessioni.
