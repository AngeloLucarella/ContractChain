# QUALITY ATTRIBUTES AND NON-FUNCTIONAL REQUIREMENTS
Questa sezione presenta i principali quality attributes e non-functional requirements che guidano la progettazione dell'architettura di ContractChain. Tutti gli elementi sono stati individuati considerando le caratteristiche del contesto applicativo.

## QUALITY ATTRIBUTES
1. Integrità e Autenticità (Security: Integrity, Authenticity)
    Motivazione:
    Le decisioni di governance devono essere verificabili attraverso il registro blockchain. L'integrità e l'autenticità degli artefatti analizzati devono poter essere verificate mediante le impronte crittografiche e le attestazioni associate.
    Supporto Architetturale:
    Hash degli artefatti, firma dell’attestazione, transazioni firmate dai wallet, controllo dell’hash al rilascio
    Conflitti:
    Prestazioni: firme e verifiche richiedono calcolo. Disponibilità: il controllo all’avvio dipende dalla raggiungibilità della blockchain

2. Auditabilità e Tracciabilità (Security: Accountability, Non-repudiation)
    Motivazione:
    In un contesto interorganizzativo deve essere possibile ricostruire chi ha deciso cosa e quando
    Supporto Architetturale:
    Stati delle proposte e opposizioni registrati on-chain, storico dei tentativi conservato off-chain, report di compatibilità consultabili mediante accesso autorizzato e riferimenti alle Pull Request del consorzio.
    Conflitti:
    Riservatezza: opposizioni e hash sono visibili ai membri del consorzio. Costi: ogni registrazione on-chain ha un costo di esecuzione

3. Sicurezza e controllo delle chiavi (Security: Authenticity, Authorization)
    Motivazione:
    Nessuna organizzazione deve poter agire per conto di un’altra
    Supporto Architetturale:
    Chiavi private Ethereum delle organizzazioni custodite esclusivamente nei rispettivi wallet, backend con la sola chiave privata Ethereum notarile operativa, controllo degli accessi sul registro delle dipendenze e autenticazione REST mediante API Key associate agli indirizzi Ethereum delle organizzazioni.
    Conflitti:
    Usabilità: la gestione delle chiavi e la firma con wallet ricadono sulle organizzazioni

4. Modificabilità (Maintainability: Modifiability, Modularity)
    Motivazione:
    Le regole e le politiche di compatibilità possono evolvere nel tempo. Deve essere possibile estendere il Compatibility Checker senza modificare le interfacce REST e la logica di governance on-chain.
    Supporto Architetturale:
    Architettura Layered, componente di analisi con politiche sostituibili, governance separata dall’analisi
    Conflitti:
    Prestazioni: livelli e indirezione facilitano le modifiche ma aggiungono complessità. La logica on-chain, una volta distribuita, è meno modificabile

5. Disponibilità e continuità del servizio (Reliability: Availability)
    Motivazione:
    Il rigetto di una versione API non deve compromettere la continuità operativa
    Supporto Architetturale:
    In caso di rigetto, Blue-Green Deployment con container distinti e Nginx conserva la release precedente in esecuzione e il suo routing. L'Embedded Deployment Gate blocca l'avvio non autorizzato della candidata; il silenzio-assenso permette la finalizzazione dalla scadenza anche senza partecipazione dei Consumer.
    Conflitti:
    Efficienza delle risorse: la coesistenza di più release aumenta il consumo di risorse. Complessità operativa: la continuità del servizio richiede una corretta configurazione del reverse proxy e il coordinamento delle operazioni di rilascio. Il controllo Fail-Closed privilegia l'integrità rispetto alla disponibilità delle nuove release.

6. Prestazioni ed efficienza delle risorse (Performance efficiency: Time behaviour, Resource utilisation)
    Motivazione:
    L’analisi dei contratti è probabilmente onerosa e l’esecuzione on-chain ha un costo; ciò verrà verificato attraverso uno o più benchmark 
    Supporto Architetturale:
    Analisi e documenti off-chain, on-chain solo dati essenziali alla governance e alla verifica
    Conflitti:
    Auditabilità: meno dati on-chain riducono costi e latenza, ma la verifica dei documenti completi dipende dall’archivio off-chain

7. Usabilità (Interaction capability) 
    Motivazione:
    I revisori devono comprendere le modifiche proposte e le loro implicazioni, così da poter decidere consapevolmente se presentare un'opposizione.
    Supporto Architetturale:
    Differenze tra versioni, notifiche ai Consumer dello snapshot, interfaccia di opposizione
    Conflitti:
    Sicurezza: ogni opposizione richiede autenticazione e firma con wallet, un passaggio in più per i revisori

8. Testabilità (Maintainability: Testability)
    Motivazione:
    Il prototipo viene sviluppato e validato in un ambiente EVM locale
    Supporto Architetturale:
    Hardhat per gli smart contract, regole di compatibilità isolate nel checker
    Conflitti:
    Costi: la progettazione e manutenzione dei test richiedono uno sforzo aggiuntivo. L’ambiente locale non riproduce le garanzie di una rete consortile reale

## NON-FUNCTIONAL REQUIREMENTS
1. Integrità e Autenticità
    Requisito Verificabile:
    Il sistema deve rilevare le alterazioni della rappresentazione canonica dei contratti API e dei compatibility report rispetto alle impronte SHA-256 registrate. Deve inoltre verificare l'autenticità delle attestazioni prodotte dal Notary Engine.
    Metodo di Verifica:
    Modificare il contenuto informativo di una specifica OpenAPI e alterare i byte di un Compatibility Report conservato, verificando il rilevamento della mancata corrispondenza con gli hash registrati. Verificare che un'attestazione valida sia accettata e che la modifica di un campo firmato o l'utilizzo di una firma non autorizzata comporti il rifiuto dell'ammissione. Verificare inoltre che il Deployment Gate interrompa l'avvio quando l'hash della specifica runtime non corrisponde a quello autorizzato.

2. Auditabilità e Tracciabilità
    Requisito Verificabile:
    Ogni decisione relativa a una proposta di governance deve essere riconducibile alla proposta stessa, all'indirizzo del Provider che l'ha presentata, all'esito e alla relativa registrazione temporale.
    Metodo di Verifica:
    Ricostruire la sequenza di proposta, eventuali opposizioni e decisione finale consultando gli eventi e lo stato dello smart contract.

3. Sicurezza e controllo delle chiavi
    Requisito Verificabile:
    Le opposizioni devono essere autorizzate mediante firme prodotte dai wallet delle organizzazioni, senza che il backend custodisca le relative chiavi private. L'unica chiave privata Ethereum di firma custodita dal backend è la chiave notarile operativa, che non conferisce diritto di opposizione. Le API Key utilizzate per l'autenticazione REST sono credenziali applicative distinte, conservate sotto forma di hash, e non consentono di firmare transazioni blockchain.
    Metodo di Verifica:
    Presentare un'opposizione mediante un account non autorizzato e mediante l'account notarile dedicato, non appartenente allo snapshot dei Consumer, verificando il rifiuto delle transazioni. Verificare inoltre che il backend non custodisca le chiavi private Ethereum delle organizzazioni.

4. Modificabilità
    Requisito Verificabile:
    Deve essere possibile introdurre una nuova strategia di Compatibility Checking senza modificare il Governance Smart Contract o gli endpoint REST esistenti.
    Metodo di Verifica:
    Introdurre una strategia aggiuntiva rispetto alle strategie BackwardCompatibilityStrategy e StrictCompatibilityStrategy, verificando che implementi la stessa interfaccia, possa essere selezionata mediante il meccanismo di politica autorizzata e non richieda modifiche al Governance Smart Contract o agli endpoint REST esistenti. Verificare che i test precedenti continuino a funzionare.

5. Disponibilità e continuità del servizio
    Requisito Verificabile:
    Il rigetto di una nuova versione API non deve interrompere una versione precedente già autorizzata e in esecuzione.
    Metodo di Verifica:
    Simulare il rigetto della v2 mantenendo la v1 in esecuzione e Nginx instradato verso la v1. Inviare richieste ripetute alla stessa route del proxy prima, durante e dopo il tentativo fallito di avvio della v2. Verificare che il Gate blocchi la candidata, che il routing resti invariato e che il 100% delle richieste inviate durante e dopo l'avvio interrotto riceva la risposta applicativa attesa dalla v1.

6. Prestazioni ed efficienza delle risorse
    Requisito Verificabile:
    Il 95\% delle analisi di compatibilità su specifiche fino a 50 operazioni deve completarsi entro 2 s con 5 richieste concorrenti; la consultazione di un report entro 1 s. 
    Metodo di Verifica:
    Eseguire benchmark su un insieme di specifiche API di dimensioni note, misurando tempi e utilizzo delle risorse, e rilevare il gas consumato dalle transazioni sull’ambiente di test.

7. Testabilità
    Requisito Verificabile:
    La logica del Compatibility Checker e quella degli smart contract devono essere verificabili attraverso test automatizzati indipendenti.
    Metodo di Verifica:
    Eseguire pytest e Hardhat Tests separatamente, verificando casi positivi, negativi e condizioni limite.

8. Prevenzione Consumer lock-in
    Requisito Verificabile:
    Ogni proposta soggetta a finestra di opposizione deve poter raggiungere uno stato definitivo mediante una transazione di qualsiasi account a partire dalla scadenza, indipendentemente dalla partecipazione dei Consumer.
    Metodo di Verifica:
    Creare una proposta contenente breaking changes, simulare l’assenza di opposizioni e avanzare il tempo in Hardhat fino alla deadline. Verificare che la proposta rimanga Pending e che un account estraneo possa finalizzarla con esito Approved per silenzio-assenso.

9. Integrità e Sicurezza
    Requisito Verificabile:
    Qualora il Deployment Gate non riesca a verificare l'autorizzazione on-chain, l'avvio della nuova versione del microservizio deve essere impedito.
    Metodo di Verifica:
    Rendere temporaneamente impossibile la verifica RPC per un nuovo startup, senza arrestare la release già in esecuzione. Verificare la terminazione con exit code non nullo della candidata e l'assenza di readiness; verificare inoltre che Nginx mantenga il routing della release precedente e che questa continui a rispondere. Il ripristino della connettività consente un nuovo tentativo esplicito, non un bypass del Gate.

