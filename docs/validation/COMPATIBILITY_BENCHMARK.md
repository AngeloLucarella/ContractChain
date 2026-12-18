# Compatibility Checker — Preliminary Performance Benchmark

## 1. Purpose

Il benchmark valuta performance, efficienza delle risorse e comportamento deterministico del Compatibility Checker, considerando D-23.

Sono state effettuate 600 analisi cronometrate.

## 2. Experimental Results

| Strategy | Operations | Mean (ms) | Median (ms) | P95 (ms) | Max (ms) | Throughput (analyses/s) | Peak Python Memory (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Backward | 10 | 18.41 | 4.55 | 94.02 | 132.55 | 220.30 | 0.527 |
| Strict | 10 | 20.39 | 14.18 | 62.14 | 114.32 | 216.96 | 0.724 |
| Backward | 25 | 48.54 | 43.70 | 119.05 | 170.10 | 89.64 | 1.381 |
| Strict | 25 | 49.60 | 36.90 | 137.30 | 186.02 | 89.54 | 1.981 |
| Backward | 50 | 108.49 | 86.03 | 258.53 | 360.66 | 44.03 | 4.777 |
| Strict | 50 | 119.74 | 112.16 | 210.80 | 287.19 | 39.78 | 5.379 |

## 3. Reliability and Determinism

Tutte le 600 analisi cronometrate sono state completate con successo senza errori di esecuzione.

Ogni analisi misurata è stata completata entro 2 s.

Tutte e sei le configurazioni hanno prodotto digest SHA-256 deterministici dell'intero Compatibility Report canonico, anche a seguito di esecuzioni ripetute.

Il numero di modifiche rilevate ha corrisposto al carico di lavoro previsto: 11, 26 e 51 modifiche, rispettivamente per specifiche contenenti 10, 25 e 50 operazioni.

## 4. Analysis

Il massimo 95° percentile della latenza (P95) osservato nelle sei configurazioni è stato pari a 258,53 ms, corrispondente a circa il 12,93% dell'obiettivo di latenza applicativo di due secondi.

La latenza individuale massima osservata è stata pari a 360,66 ms.

La latenza media presenta una crescita approssimativamente lineare, leggermente superiore alla proporzionalità, nelle tre dimensioni di workload considerate. Le misurazioni non sono sufficienti per stabilire formalmente la complessità asintotica dell'algoritmo.

Entrambe le strategie di compatibilità hanno soddisfatto l'obiettivo di prestazione preliminare nelle condizioni di test adottate.

## 5. Limitations

Il benchmark include la verifica dell'hash degli artefatti, il confronto strutturale, la risoluzione dei riferimenti, la classificazione tecnica, la valutazione delle policy, la generazione di report, la canonizzazione e l'hashing SHA-256.

Sono esclusi l'analisi dell'upload, la validazione OpenAPI, le chiamate RPC su blockchain, il trasporto REST, la notarizzazione e la persistenza.

Le misurazioni della memoria si riferiscono alle allocazioni Python tracciate, non alla memoria residente totale del processo.

I risultati si applicano al carico di lavoro del benchmark generato e allo specifico ambiente sperimentale.

La latenza end-to-end completa e le prestazioni di recupero dei report saranno valutate durante la fase I-14.14.

## 6. Conclusion

Il Compatibility Checker soddisfa l'obiettivo prestazionale preliminare nelle condizioni testate.

I risultati forniscono una prova sperimentale iniziale in termini di prestazioni, affidabilità, scalabilità e determinismo.

I risultati sperimentali sono visionabili in [compatibility_benchmark.json](results/compatibility_benchmark.json).
