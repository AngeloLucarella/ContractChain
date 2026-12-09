# ARCHITECTURAL STYLES AND APPROACHES
ContractChain è progettata per supportare la gestione dell'evoluzione dei contratti API in un contesto distribuito e interorganizzativo che coinvolge organizzazioni amministrativamente indipendenti. Il sistema deve consentire l'analisi automatica della compatibilità tra versioni API, la gestione condivisa delle decisioni di governance e la verifica delle autorizzazioni prima del rilascio di nuove versioni dei servizi.

Per soddisfare tali requisiti, la soluzione combina differenti stili e approcci architetturali, selezionati in funzione delle responsabilità dei componenti e degli attributi di qualità richiesti. In particolare, vengono adottati un'architettura Client–Server per l'interazione applicativa, un'architettura Layered per la separazione delle responsabilità, un'architettura blockchain consortile come modello di governance distribuita e un approccio ibrido on-chain/off-chain per la gestione dei dati e delle operazioni. Completa il sistema un controllo di autorizzazione al rilascio (Deployment Gate), che subordina l'avvio di una nuova versione del servizio alla verifica dell'autorizzazione registrata on-chain.

Questa combinazione permette di mantenere separati l'elaborazione tecnica dei contratti API e il processo decisionale, limitando la complessità dei singoli componenti e favorendo la modificabilità e l'estensibilità del sistema.

## CLIENT-SERVER ARCHITECTURE
L'architettura Client–Server viene adottata per gestire le interazioni tra le organizzazioni partecipanti e i servizi applicativi di ContractChain.

Il livello client, realizzato mediante React, TypeScript e Vite, fornisce le interfacce attraverso cui le organizzazioni possono caricare nuove versioni dei contratti OpenAPI, consultare i report di compatibilità, visualizzare le proposte di governance e parteciparvi.

Il backend FastAPI espone interfacce REST per la gestione dei contratti, l'esecuzione delle analisi di compatibilità e il recupero delle informazioni archiviate.

Oltre alle interazioni di un'architettura Client–Server tradizionale, le operazioni di governance che richiedono una firma crittografica vengono eseguite direttamente dalle organizzazioni attraverso wallet Web3. Questo consente alle organizzazioni di mantenere il controllo delle proprie chiavi private attraverso i rispettivi wallet, evitando di affidare al backend la possibilità di firmare transazioni per conto delle organizzazioni stesse. Il backend dispone soltanto della chiave con cui il Notary Engine firma le attestazioni tecniche: tale chiave non consente di votare né di firmare transazioni per conto delle organizzazioni, ma l'esito attestato influisce sull'approvazione accelerata (si veda la Sezione "Hybrid On-chain/Off-chain approach").

L'approccio è stato scelto per mantenere un'interfaccia applicativa semplice e centralizzare le funzionalità tecniche, preservando l'autonomia delle organizzazioni nella partecipazione alle decisioni di governance.

## LAYERED ARCHITECTURE
Il backend di ContractChain adotta un'organizzazione a livelli per separare le responsabilità applicative e ridurre le dipendenze tra componenti.

Il livello di presentazione comprende gli endpoint REST che espongono le funzionalità del backend al client. Il livello applicativo contiene la gestione dei contratti, l'analisi di compatibilità e la produzione delle attestazioni tecniche. Il livello infrastrutturale gestisce la persistenza dei documenti e dei report (SQLite e filesystem) e le integrazioni con i sistemi esterni, tra cui il repository Git condiviso e il servizio di notifica.

Il Blockchain Adapter e il Listener appartengono al livello infrastrutturale del backend. Il Listener acquisisce i log dei due contratti in sola lettura tramite web3.py e li ordina per blocco, transazione e log. Il Dispatcher li inoltra agli handler applicativi. Gli handler registrano in SQLite aggiornamenti, attività e checkpoint atomicamente. Il Notification Worker interno recupera le attività per il Consortium Git & Notifier ed esegue le chiamate esterne separatamente. [Protocollo degli eventi](design/SMART_CONTRACT_INTERFACES.md)

Questa separazione permette di sviluppare, verificare e modificare i singoli moduli con un impatto limitato sulle altre componenti dell'applicazione. Le modalità di analisi della compatibilità possono evolvere senza richiedere modifiche alle interfacce utente o alla logica di governance on-chain, purché rimangano invariate le interfacce tra i componenti e la struttura dell'attestazione tecnica.

L'adozione di un'architettura a livelli favorisce quindi modificabilità e testabilità, risultando appropriata anche per uno sviluppo incrementale del progetto.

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

Questa separazione è stata scelta per evitare di trasferire sulla blockchain attività computazionalmente e funzionalmente più adatte al backend, mantenendo on-chain le decisioni e i dati necessari alla loro verifica.

L'approccio introduce un confine di fiducia tra analisi off-chain e governance on-chain. Lo smart contract può verificare la firma dell'attestazione, e quindi la sua provenienza, ma non la correttezza dell'analisi tecnica. Poiché l'approvazione accelerata dipende da tale esito, la correttezza dell'analisi è un'assunzione di fiducia dell'intero sistema. La pubblicazione del report e delle differenze tra versioni consente ai consumer di verificare l'analisi, ma non di impedire un'approvazione automatica errata. Analogamente, l'efficacia del controllo all'avvio dipende dall'infrastruttura dell'organizzazione che lo applica. In assenza della possibilità di verificare l'autorizzazione on-chain, l'avvio della nuova versione viene impedito, privilegiando l'integrità del processo di rilascio rispetto alla disponibilità del nuovo servizio.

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
