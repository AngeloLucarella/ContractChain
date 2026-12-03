# Stato di avanzamento di ContractChain

## 3 dicembre 2026

Il prototipo dispone della configurazione iniziale di frontend, backend, blockchain e SMTP di test. Nel codice esaminato il percorso dall’upload di una specifica all’autorizzazione del rilascio è ancora da implementare. La configurazione esaminata corrisponde alla revisione `a3ed85b` di `main`.

La raccolta delle informazioni sull’ambiente di sviluppo è completata.

### Interface Design

Il team ha completato la revisione e approvato **API Identity & Versioning**. [Documento approvato](design/API_IDENTITY.md)

| Decisione | Regola approvata |
|---|---|
| D-01 – Organization Identity | Un indirizzo Ethereum stabile identifica l’organizzazione (`address` in Solidity). I ruoli Provider e Consumer dipendono dalla singola API. |
| D-02 – API Identity | L’identificatore stabile `apiId`, di tipo `bytes32`, è calcolato con `keccak256(abi.encode(providerAddress, apiName))` sul nome normalizzato. SHA-256 verifica l’integrità degli artefatti. |
| D-03 – API Versioning | La numerazione parte da 1. La candidata è l’ultima versione approvata più uno. Ogni tentativo ha un `proposalId` distinto e resta nello storico anche in caso di rigetto, che lascia invariata la versione approvata. |
| D-04 – Initial Baseline Registration | L’amministratore autorizzato supervisiona il bootstrap manuale. Dopo validazione, canonicalizzazione e SHA-256 della specifica, la funzione provvisoriamente denominata `registerBaseline` registra la versione 1 una sola volta per API, con tracciabilità on-chain. |
| D-05 – Baseline Selection | Il Compatibility Checker usa l’ultima versione approvata on-chain. Il Governance Smart Contract verifica che versione e hash della baseline analizzata siano ancora correnti. Una nuova approvazione aggiorna la baseline indipendentemente dal deployment. |
| D-06 – Concurrent Proposals | È ammessa al massimo una proposta `Pending` per API. API diverse possono procedere in parallelo. Dopo l’approvazione o il rigetto si può presentare un nuovo tentativo. Una baseline superata comporta il rifiuto anche in fast-track. |

**Questioni rinviate ai successivi documenti di progettazione**

- Regola esatta di normalizzazione di `apiName`, compreso il trattamento di maiuscole, spazi e Unicode.
- Regole per ottenere i byte canonici della specifica OpenAPI e codifica dell’attestazione firmata che collega analisi, baseline e candidata.
- Generazione e tipo di `proposalId`, firme ABI ed eventi, endpoint REST e schema SQLite.
- Politica di revoca delle autorizzazioni al rilascio delle versioni precedenti.

**Prossima attività — OpenAPI Canonicalization.** Definire come ottenere dalla specifica OpenAPI i byte canonici su cui calcolare SHA-256. [Documento di progettazione](design/CANONICALIZATION.md)

### Versioni osservate

Le versioni rilevate dallo sviluppatore su Windows sono il riferimento per configurare i PC del team. La colonna Codex Cloud riporta i risultati della precedente verifica.

| Strumento | Ambiente locale Windows | Codex Cloud |
|---|---|---|
| Node.js | 26.10.0 | 24.22.3 |
| npm | 12.2.3 | 11.19.1 |
| Python | 3.13.7 | 3.12.14 |
| Docker | 29.9.3 (build 5457199) | Versione non rilevata |
| Docker Compose | 5.7.1 | Versione non rilevata |
| Mailpit | 1.34.0 (compilato con Go 1.27.4 per `linux/amd64`, eseguito in container) | Nessun container o immagine Mailpit rilevato |

Docker Hub pubblica il tag `axllent/mailpit:v1.34.0` configurato in `compose.yaml`. Il manifest comprende la piattaforma `linux/amd64`. [Tag su Docker Hub](https://hub.docker.com/v2/repositories/axllent/mailpit/tags/v1.34.0)

### Configurazione e implementazione

| Area | Configurazione presente | Stato dell’implementazione |
|---|---|---|
| Frontend | React, TypeScript, Vite, wagmi, viem e TanStack React Query nei file npm. | È presente la pagina di esempio. Restano da realizzare collegamento al wallet, upload, consultazione dei report, proposta e voto. |
| Backend | Dipendenze Python dichiarate e directory per API, schemi, servizi, infrastruttura, artefatti e test. | Le directory contengono segnaposto. Mancano entry point FastAPI, persistenza, API Contract Manager, Compatibility Checker, Notary Engine e integrazione Git e notifiche. |
| Blockchain | Hardhat 3, Solidity, OpenZeppelin, toolbox viem e Ignition configurati. | Contratto, deploy e test riguardano il solo esempio Counter. Consumer Dependency Registry e Governance Smart Contract sono da implementare. |
| Infrastruttura e rilascio | Compose definisce Mailpit per le prove SMTP locali. | Mancano i servizi dimostrativi, il Deployment Gate e l’integrazione end-to-end. |

La guida riporta risultati di test per il template blockchain. La verifica di consolidamento è stata documentale, senza esecuzione di build, test applicativi o benchmark.

### Documentazione

La revisione include le tre correzioni manuali. Il requisito di `pywin32` si applica a Windows, lo stack usa il campo `hasBreaking` e la tabella architetturale associa la sicurezza a QA-03. La directory `docs/adr/` contiene il segnaposto per i futuri registri delle decisioni.
