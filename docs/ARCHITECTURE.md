# ARCHITECTURAL STYLES AND APPROACHES
ContractChain è progettata per supportare la gestione dell'evoluzione dei contratti API in un contesto distribuito e interorganizzativo che coinvolge organizzazioni amministrativamente indipendenti. Il sistema deve consentire l'analisi automatica della compatibilità tra versioni API, la gestione condivisa delle decisioni di governance e la verifica delle autorizzazioni prima del rilascio di nuove versioni dei servizi.

Per soddisfare tali requisiti, la soluzione combina differenti stili e approcci architetturali, selezionati in funzione delle responsabilità dei componenti e degli attributi di qualità richiesti. In particolare, vengono adottati un'architettura Client–Server per l'interazione applicativa, un'architettura Layered per la separazione delle responsabilità, un'architettura blockchain consortile come modello di governance distribuita e un approccio ibrido on-chain/off-chain per la gestione dei dati e delle operazioni. Completa il sistema un controllo di autorizzazione al rilascio (Deployment Gate), che subordina l'avvio di una nuova versione del servizio alla verifica dell'autorizzazione registrata on-chain.

Questa combinazione permette di mantenere separati l'elaborazione tecnica dei contratti API e il processo decisionale, limitando la complessità dei singoli componenti e favorendo la modificabilità e l'estensibilità del sistema.

## CLIENT-SERVER ARCHITECTURE
L'architettura Client–Server viene adottata per gestire le interazioni tra le organizzazioni partecipanti e i servizi applicativi di ContractChain.

Il livello client, realizzato mediante React, TypeScript e Vite, fornisce le interfacce attraverso cui le organizzazioni possono caricare nuove versioni dei contratti OpenAPI, consultare i report di compatibilità, visualizzare le proposte di governance e parteciparvi.

Il backend FastAPI espone interfacce REST versionate per la gestione dei contratti, l'esecuzione delle analisi di compatibilità, la generazione delle attestazioni tecniche e il recupero delle informazioni archiviate.

L'accesso alle REST API avviene mediante API Key associate agli indirizzi Ethereum delle organizzazioni attraverso una procedura amministrativa di provisioning. Il backend autentica il richiedente mediante tale credenziale e verifica le autorizzazioni applicative sulla base dei ruoli e delle dipendenze registrati on-chain. L'autenticazione REST rimane distinta dalla firma delle transazioni blockchain effettuata attraverso i wallet Web3.

Oltre alle interazioni di un'architettura Client–Server tradizionale, le operazioni di governance che richiedono una firma crittografica vengono eseguite direttamente dalle organizzazioni attraverso wallet Web3. Questo consente alle organizzazioni di mantenere il controllo delle proprie chiavi private attraverso i rispettivi wallet, evitando di affidare al backend la possibilità di firmare transazioni per conto delle organizzazioni stesse. L'unica chiave privata Ethereum di firma custodita dal backend è quella notarile operativa, con cui il Notary Engine firma le attestazioni tecniche: tale chiave non consente di votare né di firmare transazioni per conto delle organizzazioni, ma l'esito attestato influisce sull'approvazione accelerata (si veda la Sezione "Hybrid On-chain/Off-chain approach").

L'approccio è stato scelto per mantenere un'interfaccia applicativa semplice e centralizzare le funzionalità tecniche, preservando l'autonomia delle organizzazioni nella partecipazione alle decisioni di governance.

## LAYERED ARCHITECTURE
Il livello di presentazione comprende gli endpoint REST versionati e i modelli Pydantic utilizzati per validare le richieste e rappresentare le risposte.

Il livello applicativo coordina l'autenticazione, l'autorizzazione per risorsa, l'idempotenza delle richieste di creazione, la gestione dei contratti, l'analisi di compatibilità e la produzione delle attestazioni tecniche.

Il livello infrastrutturale gestisce la persistenza dei documenti, dei report, delle attestazioni, dei metadati delle credenziali e delle informazioni necessarie all'idempotenza mediante SQLite e filesystem. Gestisce inoltre le integrazioni con la blockchain, il repository Git condiviso e il servizio di notifica.

La persistenza è implementata tramite Repository interni al livello infrastrutturale, usando il modulo standard Python sqlite3 senza ORM. SQLite conserva metadati, credenziali sotto forma di hash, analisi, attestazioni, proiezioni, checkpoint e attività persistenti; il filesystem conserva i soli artefatti canonici immutabili indirizzati per hash. Le unità di lavoro transazionali sono coordinate dal livello applicativo e non includono chiamate RPC, GitHub o SMTP. Lo schema fisico e le procedure di recupero sono definiti in [DATABASE_SCHEMA.md](design/DATABASE_SCHEMA.md).

Il Consortium Git & Notifier è un modulo interno al backend, coordinato dal Notification Worker. Le attività di pubblicazione e sincronizzazione Git, di avviso iniziale e di reminder sono registrate nell'Outbox con gli eventi blockchain. Il Git Publisher opera su una repository consortile privata separata dalla repository di sviluppo; il Notification Service usa SMTP/Mailpit e lo snapshot on-chain. Le PR sono create dopo l'ammissione e sincronizzate con l'esito della governance. Il reminder è pianificato in funzione della deadline blockchain per i Consumer senza opposizione registrata. La blockchain rimane fonte autorevole; nessun invio o merge condiziona la decisione o il Deployment Gate. [Git Notifier](design/GIT_NOTIFIER.md)

Le interfacce REST e i relativi workflow sono definiti in [REST_API.md](design/REST_API.md).

## CONSORTIUM BLOCKCHAIN ARCHITECTURE
Il sistema adotta un modello di blockchain consortile per rappresentare la governance condivisa tra organizzazioni indipendenti che collaborano attraverso contratti API.

A differenza di una soluzione basata esclusivamente su un database centralizzato, l'architettura di destinazione prevede un registro distribuito nel quale le decisioni possono essere verificate dai partecipanti e la validazione della storia delle approvazioni non dipende dal controllo esclusivo di una singola organizzazione.

La scelta di una blockchain consortile, rispetto a una blockchain pubblica, è motivata dalla natura del contesto applicativo, nel quale i partecipanti sono organizzazioni identificabili e soggette a regole condivise. Non è pertanto necessario consentire una partecipazione indiscriminata alla rete, ma garantire la verificabilità delle decisioni tra gli enti autorizzati.

Un registro delle dipendenze, separato e protetto da controllo degli accessi, associa gli indirizzi dei Consumer a ogni API. All’apertura di una finestra il Governance Smart Contract copia gli aventi diritto nello snapshot della proposta.

La logica di governance è implementata mediante smart contract Solidity, responsabili della gestione delle proposte, della verifica delle autorizzazioni, della registrazione delle opposizioni e dell'applicazione delle regole di approvazione.

L'utilizzo di smart contract permette di esprimere le regole decisionali attraverso logiche condivise e verificabili. L'effettiva indipendenza della governance dipende tuttavia anche dalla distribuzione del controllo sui nodi validatori, sulle chiavi crittografiche e sui privilegi amministrativi, in particolare dall'amministrazione del registro delle dipendenze, che determina la composizione dell'elettorato.

Per la prototipazione viene utilizzato Hardhat, che consente di sviluppare e testare il comportamento degli smart contract in un ambiente EVM locale. Tale ambiente permette di validare il workflow applicativo, ma non riproduce autonomamente le garanzie di una rete consortile amministrata da organizzazioni indipendenti.

## HYBRID ON-CHAIN/OFF-CHAIN APPROACH
ContractChain adotta un approccio ibrido per distribuire le responsabilità tra il sistema applicativo off-chain e la componente di governance on-chain.

Le specifiche API e i report di compatibilità vengono elaborati e conservati off-chain, evitando di memorizzare sulla blockchain documenti completi e informazioni non necessarie all'esecuzione degli smart contract.

Il Compatibility Checker analizza le versioni dei contratti, mentre il Notary Engine produce un'attestazione firmata contenente le informazioni essenziali dell'analisi, tra cui gli hash degli artefatti e l'indicatore hasBreaking, che esprime la necessità di revisione secondo la politica applicata. Comprende breaking changes, modifiche non classificabili e modifiche strutturali retrocompatibili sottoposte a revisione dalla strategia Strict.

All’ammissione il Governance Smart Contract verifica anche la corrispondenza tra politica attestata e politica globale autorizzata on-chain, per identificatore e versione. Applica quindi il Fast-Track oppure apre la finestra di opposizione. Dalla deadline qualsiasi account può finalizzare con una transazione. Il contratto rigetta se si è opposta la maggioranza assoluta dello snapshot non vuoto, altrimenti approva. All’avvio il Deployment Gate verifica in sola lettura l’autorizzazione della release per API, versione e hash canonico runtime. Le autorizzazioni precedenti restano valide.

L'Embedded Deployment Gate è una libreria Python integrata nel lifespan di ciascuna release FastAPI del Provider. Verifica contesto blockchain e tripla autorizzata a partire dalla specifica runtime mediante il package condiviso, senza dipendere dal backend, SQLite, GitHub o SMTP. Non introduce un nuovo microservizio.

Il deployment dimostrativo adotta Docker Compose e Blue-Green Deployment manuale. Payment v1 e v2 sono container distinti; Nginx è il reverse proxy del Provider e mantiene il routing della release precedente se la candidata fallisce. Lo switch avviene solo dopo startup autorizzato, readiness e verifiche operative; se la release approvata è breaking, il routing per versione permette la migrazione esplicita dei Consumer. Il rollback operativo non altera lo stato on-chain. [Deployment Gate](design/DEPLOYMENT_GATE.md)

Questa separazione è stata scelta per evitare di trasferire sulla blockchain attività computazionalmente e funzionalmente più adatte al backend, mantenendo on-chain le decisioni e i dati necessari alla loro verifica.

L'approccio introduce un confine di fiducia tra analisi off-chain e governance on-chain. Lo smart contract può verificare la firma dell'attestazione, e quindi la sua provenienza, ma non la correttezza dell'analisi tecnica. Poiché l'approvazione accelerata dipende da tale esito, la correttezza dell'analisi è un'assunzione di fiducia dell'intero sistema. L'autenticazione off-chain introduce un'ulteriore assunzione fiduciaria relativa al provisioning amministrativo delle credenziali REST. Il consorzio è responsabile della corretta associazione tra API Key e indirizzi Ethereum delle organizzazioni. Il possesso della credenziale REST non costituisce una prova crittografica del possesso del relativo wallet e non attribuisce la capacità di firmare transazioni blockchain per conto dell'organizzazione. La consultazione autorizzata del Compatibility Report e la pubblicazione delle specifiche e del riepilogo delle differenze nella Pull Request consentono ai Consumer di esaminare le evidenze dell'analisi. Tuttavia, non costituiscono una verifica indipendente della correttezza dell'analisi notarile né impediscono un'eventuale approvazione accelerata errata. Analogamente, l'efficacia del controllo all'avvio dipende dall'infrastruttura dell'organizzazione che lo applica. In assenza della possibilità di verificare l'autorizzazione on-chain, l'avvio della nuova versione viene impedito, privilegiando l'integrità del processo di rilascio rispetto alla disponibilità del nuovo servizio. Il consorzio è cooperativo nel rispetto del protocollo applicativo di deployment pur mantenendo organizzazioni indipendenti e possibili disaccordi sulla governance. Il Gate controlla il contratto OpenAPI, non il comportamento interno del codice eseguibile; Nginx gestisce la disponibilità e l'instradamento, non l'autorizzazione. Il contrasto a manomissioni intenzionali dell'infrastruttura del Provider non è nel perimetro del prototipo.

La repository Git è una proiezione collaborativa eventualmente consistente, accessibile ai membri autorizzati del consorzio; i permessi GitHub non coincidono con i controlli REST per singola risorsa. Il consorzio è fidato per configurazione dei permessi e dei recapiti. Ritardi GitHub e perdite occasionali delle email SMTP sono ammessi nel prototipo e non estendono la finestra di opposizione o revocano release.

Le scelte descritte e i relativi trade-off sono sintetizzati nella Tabella "Recap Table".

La soluzione rappresenta quindi un compromesso tra prestazioni, modificabilità, auditabilità e complessità implementativa.

## RECAP TABLE
1. Client-Server
    Motivation:
    Interfaccia applicativa semplice e partecipazione alle operazioni di governance con chiave privata
    Quality Attributes:
    Sicurezza (QA-03) e Usabilità (QA-07), Interaction capability
    Trade-Off:
    Gestione delle chiavi a carico delle organizzazioni; backend componente fidata per le attestazioni tecniche

2. Layered
    Motivation:
    Permette di modificare le regole di compatibilità senza intervenire su governance e interfacce
    Quality Attributes:
    Modificabilità (QA-04) e Testabilità (QA-08)
    Trade-Off:
    Livelli e indirezione facilitano le modifiche ma aggiungono complessità

3. Consortium Blockchain
    Motivation:
    Verificabilità delle decisioni dei partecipanti senza controllo esclusivo di una singola organizzazione
    Quality Attributes:
    Integrità e Autenticità (QA-01), Auditabilità e Tracciabilità (QA-02), Sicurezza (QA-03)
    Trade-Off:
    Maggiore complessità; l'indipendenza dipende da validatori, chiavi e amministrazione del registro

4. Hybrid On-chain/Off-chain
    Motivation:
    Analisi e documenti off-chain; decisioni e hash on-chain
    Quality Attributes:
    Integrità (QA-01), Auditabilità (QA-02), Prestazioni ed efficienza delle risorse (QA-06)
    Trade-Off:
    Confine di fiducia sul componente che produce l'analisi; maggiore complessità implementativa

**Supporto al rilascio:** Embedded Startup Guard e Blue-Green Deployment con Nginx supportano QA-01 e QA-05, separando la verifica di integrità dallo switch del traffico. Il trade-off è la coesistenza di più container, il costo delle risorse e la necessità di un routing correttamente configurato. Non rappresentano un nuovo stile architetturale del backend.
