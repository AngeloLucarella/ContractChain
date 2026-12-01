# QUALITY ATTRIBUTES AND NON-FUNCTIONAL REQUIREMENTS
Questa sezione presenta i principali quality attributes e non-functional requirements che guidano la progettazione dell'architettura di ContractChain. Tutti gli elementi sono stati individuati considerando le caratteristiche del contesto applicativo.

## QUALITY ATTRIBUTES
1. Integrità e Autenticità (Security: Integrity, Authenticity)
    Motivazione:
    Le decisioni di governance e gli artefatti analizzati devono essere verificabili e non alterabili
    Supporto Architetturale:
    Hash degli artefatti, firma dell’attestazione, transazioni firmate dai wallet, controllo dell’hash al rilascio
    Conflitti:
    Prestazioni: firme e verifiche richiedono calcolo. Disponibilità: il controllo all’avvio dipende dalla raggiungibilità della blockchain

2. Auditabilità e Tracciabilità (Security: Accountability, Non-repudiation)
    Motivazione:
    In un contesto interorganizzativo deve essere possibile ricostruire chi ha deciso cosa e quando
    Supporto Architetturale:
    Stati della proposta e voti registrati on-chain, storico dei rigetti archiviato off-chain, report di compatibilità pubblicati
    Conflitti:
    Riservatezza: voti e hash sono visibili ai membri del consorzio. Costi: ogni registrazione on-chain ha un costo di esecuzione

3. Sicurezza e controllo delle chiavi (Security: Authenticity, Authorization)
    Motivazione:
    Nessuna organizzazione deve poter agire per conto di un’altra
    Supporto Architetturale:
    Chiavi private custodite esclusivamente nei wallet delle organizzazioni, backend con la sola chiave di notarizzazione, controllo degli accessi sul registro delle dipendenze
    Conflitti:
    Usabilità: la gestione delle chiavi e la firma con wallet ricadono sulle organizzazioni

4. Modificabilità (Maintainability: Modifiability, Modularity)
    Motivazione:
    Le regole di compatibilità sono ancora in definizione
    Supporto Architetturale:
    Architettura Layered, componente di analisi con politiche sostituibili, governance separata dall’analisi
    Conflitti:
    Prestazioni: livelli e indirezione facilitano le modifiche ma aggiungono complessità. La logica on-chain, una volta distribuita, è meno modificabile

5. Disponibilità e continuità del servizio (Reliability: Availability)
    Motivazione:
    Il rigetto di una versione API non deve compromettere la continuità operativa
    Supporto Architetturale:
    In caso di rigetto la versione precedente resta in esecuzione; nel caso di mancata espressione del voto di un consumer subentra silenzio-assenso come anti-lock-in
    Conflitti:
    Sicurezza: il Deployment Gate impedisce l’avvio di versioni non autorizzate garantendo la continuità del servizio

6. Prestazioni ed efficienza delle risorse (Performance efficiency: Time behaviour, Resource utilisation)
    Motivazione:
    L’analisi dei contratti è probabilmente onerosa e l’esecuzione on-chain ha un costo; ciò verrà verificato attraverso uno o più benchmark 
    Supporto Architetturale:
    Analisi e documenti off-chain, on-chain solo dati essenziali alla governance e alla verifica
    Conflitti:
    Auditabilità: meno dati on-chain riducono costi e latenza, ma la verifica dei documenti completi dipende dall’archivio off-chain

7. Usabilità (Interaction capability) 
    Motivazione:
    I revisori devono capire che cosa approvano o contestano
    Supporto Architetturale:
    Differenze tra versioni, notifiche mirate ai consumer registrati, interfaccia di voto
    Conflitti:
    Sicurezza: ogni voto richiede autenticazione e firma con wallet, un passaggio in più per i revisori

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
    Il sistema deve rilevare qualsiasi alterazione dei contratti API e dei compatibility report rispetto agli hash registrati. Deve inoltre verificare l'autenticità delle attestazioni prodotte dal Notary Engine.
    Metodo di Verifica:
    Modificare un file dopo la registrazione e verificare che il controllo SHA-256 rilevi la mancata corrispondenza. Verificare inoltre che il Deployment Gate interrompa l’avvio se l’hash del contratto in esecuzione non corrisponde a quello autorizzato.

2. Auditabilità e Tracciabilità
    Requisito Verificabile:
    Ogni decisione di governance deve essere riconducibile alla relativa proposta all'indirizzo del proposer, all'esito e a una registrazione temporale. Per le proposte soggette a votazione devono essere identificabili anche gli indirizzi dei votanti e le rispettive decisioni.
    Metodo di Verifica:
    Ricostruire la sequenza di proposta, votazione e decisione finale consultando gli eventi e lo stato dello smart contract.

3. Sicurezza e controllo delle chiavi
    Requisito Verificabile:
    Le operazioni di voto devono essere autorizzate mediante firme prodotte dai wallet delle organizzazioni, senza che il backend custodisca le relative chiavi private; il backend conserva soltanto la chiave di notarizzazione, che non consente di votare.
    Metodo di Verifica:
    Esprimere un voto con un account non autorizzato, e con la chiave di notarizzazione, e verificare il rifiuto della transazione. Verificare inoltre che il backend non memorizzi le chiavi degli utenti.

4. Modificabilità
    Requisito Verificabile:
    Deve essere possibile introdurre una nuova strategia di Compatibility Checking senza modificare il Governance Smart Contract o gli endpoint REST esistenti.
    Metodo di Verifica:
    Implementare una seconda strategia e verificare che utilizzi la stessa interfaccia e che i test precedenti continuino a funzionare.

5. Disponibilità e continuità del servizio
    Requisito Verificabile:
    Il rigetto di una nuova versione API non deve interrompere una versione precedente già autorizzata e in esecuzione.
    Metodo di Verifica:
    Simulare il rigetto della v2 e verificare che la v1 risponda al 100% delle richieste inviate durante e dopo l’avvio interrotto della v2.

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
    Ogni proposta soggetta a votazione deve poter raggiungere uno stato definitivo alla scadenza della finestra temporale, indipendentemente dalla partecipazione dei consumer.
    Metodo di Verifica:
    Creare una proposta contenente breaking changes, simulare l'assenza di voti, avanzare il tempo nell'ambiente Hardhat e verificare che la proposta possa essere finalizzata secondo le regole di silenzio-assenso.

9. Integrità e Sicurezza
    Requisito Verificabile:
    Qualora il Deployment Gate non riesca a verificare l'autorizzazione on-chain, l'avvio della nuova versione del microservizio deve essere impedito.
    Metodo di Verifica:
    Rendere temporaneamente irraggiungibile il nodo EVM e verificare che la nuova versione non venga avviata e che quella precedente, se già in esecuzione, non venga interrotta dal Gate.
