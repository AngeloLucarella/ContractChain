# APPLICATION DOMAIN
Il progetto si colloca nel dominio del Enterprise B2B Integration, API Lifecycle Governance e Distributed Systems all'interno di ecosistemi consortili, quali consorzi bancari, supply chain, sanità digitale, open banking o piattaforme multi-enterprise.

In tali contesti, più organizzazioni indipendenti e giuridicamente distinte collaborano scambiandosi dati e servizi tramite API REST descritte da contratti OpenAPI. In un consorzio B2B, le organizzazioni partecipanti operano sotto amministrazioni indipendenti e non dispongono necessariamente di un'autorità centrale universalmente fidata. Per rappresentare il contesto applicativo, viene adottato uno scenario dimostrativo che coinvolge due organizzazioni con ruoli distinti. L'architettura è tuttavia progettata per supportare più organizzazioni, inclusi diversi consumer della stessa API. I due ruoli principali sono:
    - API Provider (Organizzazione A) : sviluppa, mantiene ed evolve i servizi esposti al consorzio, proponendo aggiornamenti contrattuali (es. passaggio da v1 a v2).
    - API Consumer (Organizzazione B): integra tali API nei propri sistemi critici di produzione, dipendendo direttamente dalla stabilità e retrocompatibilità delle interfacce.

Nel prototipo, l'indirizzo Ethereum costituisce l'identità operativa di ciascuna organizzazione. Il consorzio gestisce il provisioning amministrativo delle credenziali REST, associando una API Key all'indirizzo Ethereum dell'organizzazione.

Le credenziali REST consentono l'accesso alle funzionalità off-chain del backend, mentre le operazioni di governance rimangono autorizzate dalle firme crittografiche prodotte attraverso i wallet delle organizzazioni. Il backend non custodisce le loro chiavi private Ethereum.

La corretta associazione delle credenziali alle organizzazioni costituisce un'assunzione fiduciaria del prototipo.

# MAIN CHALLENGES
L'evoluzione controllata dei contratti API in un ambiente multi-organizzazione decentralizzato presenta sei sfide principali, sintetizzate di seguito insieme al relativo impatto architetturale.

1. Assenza di fiducia e governance decentralizzata.
    Descrizione:
    Ospitare il processo di approvazione sui server del Provider espone al rischio di alterazione dei log o forzatura dei consensi; affidare la governance esclusivamente a un intermediario centrale introduce una dipendenza amministrativa e un unico punto di controllo delle decisioni.
    Implicazione Architetturale:
    Adozione di una Consortium Blockchain EVM come registro condiviso e verificabile, con regole decisionali eseguite mediante smart contract.

2. Impatto delle Breaking Changes
    Descrizione:
    Modifiche unilaterali al contratto possono causare incompatibilità ed errori nei sistemi dei consumer; d'altra parte, sottoporre ogni modifica a un processo di approvazione rallenterebbe i rilasci.
    Implicazione Architetturale:
    Analisi automatizzata delle specifiche OpenAPI per applicare il Fast-Track quando la politica di compatibilità lo consente. Le modifiche incompatibili, non classificabili o soggette a revisione per la politica restrittiva passano alla finestra temporale di opposizione dei consumer autorizzati.

3. Rischio di stallo decisionale (Governance Lock-In)
    Descrizione:
    In un modello basato sul consenso multi-ente, la mancata partecipazione dei consumer al processo decisionale può ostacolare o ritardare l'evoluzione dei servizi del provider.
    Implicazione Architetturale:
    Definizione di finestre temporali certe, snapshot degli aventi diritto dal Registry all’apertura e finalizzazione permissionless dalla scadenza. La transazione approva per silenzio-assenso quando manca la maggioranza assoluta delle opposizioni.

4. Divario tra accordo formale e rilascio fisico
    Descrizione:
    La registrazione on-chain del rigetto di una proposta non impedisce, di per sé, a un amministratore del provider di avviare la nuova versione del servizio sulla propria infrastruttura.
    Implicazione Architetturale:
    Introduzione di un Deployment Gate pre-avvio che, nell'ambiente di rilascio previsto, verifica mediante SHA-256 la corrispondenza tra la rappresentazione canonica del contratto OpenAPI generato dal servizio e quella autorizzata on-chain, impedendo l'avvio della nuova versione in caso di verifica negativa. Il Gate è integrato nella stessa applicazione FastAPI da avviare. Il consorzio assume che i Provider rispettino il protocollo di deployment; le decisioni di governance restano verificabili in modo indipendente. Blue-Green Deployment con container distinti e Nginx mantiene il servizio precedente disponibile durante il tentativo di avvio di una release candidata, separando l'autorizzazione dalla gestione del traffico. [Deployment Gate](design/DEPLOYMENT_GATE.md)

5. Limiti computazionali e di storage on-chain
    Descrizione:
    Gli smart contract EVM non accedono direttamente ai documenti API conservati off-chain e la loro elaborazione on-chain risulterebbe inefficiente.
    Implicazione Architetturale:
    Architettura ibrida con analisi di compatibilità e conservazione degli artefatti off-chain. Lo smart contract riceve attestazioni tecniche firmate e registra le impronte crittografiche degli artefatti insieme ai dati essenziali per la governance.

6. Coordinamento e trasparenza tra organizzazioni
    Descrizione:
    L'evoluzione delle API richiede che i consumer interessati vengano informati tempestivamente delle modifiche proposte e possano confrontare le nuove specifiche con quelle precedenti. Una comunicazione frammentata rende difficile la valutazione dell'impatto delle modifiche.
    Implicazione Architetturale:
    Introduzione del Consortium Git & Notifier, che dopo l'ammissione on-chain pubblica le specifiche su una repository consortile condivisa, rende consultabili le differenze mediante Pull Request e sincronizza gli esiti approvati o rigettati. L'apertura della finestra genera avvisi per i Consumer dello snapshot e un reminder prima della deadline per chi non ha presentato opposizione. Le integrazioni Git e SMTP sono asincrone e non determinano le decisioni blockchain.
