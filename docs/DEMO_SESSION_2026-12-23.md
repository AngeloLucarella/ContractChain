# ContractChain â€” Evidenze della demo end-to-end (23 dicembre 2026)

## Contesto e limiti

Sessione registrata su Hardhat locale, chain ID 31337, con React/MetaMask, FastAPI, SQLite, Transactional Outbox, Listener, Notifier, GitHub, Mailpit, Nginx e servizi Order/Payment. Le verifiche sotto riportate riguardano **quella sessione** e non costituiscono un benchmark prestazionale, una certificazione di sicurezza o la prova di un bootstrap automatizzato su una macchina pulita.

La baseline di `payments-api` all'inizio e alla fine del caso Rejected era la versione on-chain `2` (implementazione Payment v2a). Hash:
`0x3e997e095d11b8632f993eca76d5937166fd5734471004b1478944511a713f70`.

## Percorso di governance realmente verificato

1. **Compatibility Checker:** candidata `demo/payment/openapi/payment-v3.json`, versione `3.0.0`. Rispetto a `payment-v2a.json`, rende obbligatorio il parametro **query** `merchantId` nell'operazione `POST /payments`, producendo BC-04, `hasBreaking=true`, review richiesta e attestazione notarile.
2. **Creazione on-chain:** transazione `0xa30429d8928fd78d335aeabc6f69653b011a469031bc6d46a98e649ecbb46b86`; proposta `#4`, versione candidata `3`, stato iniziale `Pending`.
3. **Automazione:** task `PUBLISH_PROPOSAL` e `OPENING_NOTIFICATION` completati. La [Pull Request #6](https://github.com/AngeloLucarella/ContractChain-API-Specs/pull/6) e' stata aperta automaticamente; notifica di apertura `SENT` su Mailpit.
4. **Consumer:** 1 Consumer idoneo, soglia 1; `submitObjection(4)` registrata on-chain e indicizzata in SQLite (`objection_count=1`).
5. **Finalizzazione:** dopo avanzamento controllato dell'orologio Hardhat locale fino a dopo la deadline, `finalizeProposal(4)` ha prodotto `Rejected`. `SYNC_FINALIZATION=COMPLETED`, PR #6 `CLOSED` senza merge, baseline v2a mantenuta, nessuna proposta Pending.

## Deployment Gate

Verifica `isReleaseAuthorized` per l'API registrata, includendo versione e hash runtime:

| Candidato | Esito |
|---|---|
| Payment v1, versione 1 | AUTHORIZED |
| Payment v2a, versione 2 | AUTHORIZED |
| Payment v2b, versione 2 | DENIED: hash differente |
| Payment v3, versione 3 | DENIED: proposta respinta |

Payment v2a si e' avviato con `/readyz` HTTP 200, `ready=true`, hash runtime uguale alla baseline v2a. Payment v2b non ha superato la verifica all'avvio (`GateAuthorizationError`, `startup_verification: denied`, `Exited (3)`). Payment v3 e' solo una specifica candidata; **non** esiste un Payment Service v3 nella demo.

## Blue/Green e rollback

La sequenza registrata ha utilizzato esclusivamente release autorizzate:

- **Blue:** Order v1 -> Nginx -> Payment v1.
- **Green:** modifica routing Nginx -> Payment v2a, con richiesta Order v2 che include `currency`.
- **Rollback:** ripristino routing Nginx -> Payment v1, con richiesta Order v1.

Il test mostra commutazione e ripristino del percorso in un ambiente controllato; **non** implica compatibilita' automatica dei client legacy con la versione v2a.

## Riproducibilita' e protezione dei dati

Il codice e' contenuto nel repository principale `ContractChain`. Le specifiche Git pubblicate dal Notifier sono in una repository distinta, `ContractChain-API-Specs`. La guida `docs/DEMO_GUIDE.md` distingue l'avvio di un ambiente gia' configurato dal bootstrap da zero.

Lo ZIP di consegna contiene esclusivamente file versionati nel commit e non comprende: database SQLite, volume Docker, chiavi o token, file `.env` locali, stato Hardhat in memoria, registrazioni OBS o contenuti privati del wallet. Gli account Hardhat sono di sviluppo e non vanno riutilizzati su reti reali.

Per ricreare una demo su una macchina pulita occorre distribuire di nuovo i contratti, inizializzare SQLite, configurare ruoli/identita', attivare i worker e ricreare lo scenario; gli identificativi della sessione (proposta #4, PR #6, hash di transazioni) **non sono invarianti** e non vanno usati come valori attesi su una nuova chain.