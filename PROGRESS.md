## 21 dicembre 2026 (I-11)

### Implementation — I-11: Frontend Dashboard

Completata l'implementazione lato codice, build, test e traccia della dashboard React + TypeScript + Vite (`wagmi`, `viem`, `@tanstack/react-query`) sul branch `i-11-frontend` (ultimo commit `69e0130`), con tipi di governance, client REST tipizzato con Bearer API Key, `WalletBar`, `AdminPanel`, `ProviderPanel`, `ConsumerProposalsPanel` e `ReleasesPanel`.

- **Branch & Commit:** `i-11-frontend` — `38b5e87` (tema glassmorphic e fix UTF-8), `69e0130` (`useSwitchChain` verso Hardhat, fix UTF-8 in `WalletBar.tsx`, test aggiuntivi e traccia `PROGRESS.md`).
- **Build & Lint:** `npm --prefix frontend run build` (`✓ built in 321ms`) verde; `oxlint` a 0 warning e 0 errori.
- **On-chain (`wagmi`/`viem`):** `src/config/wagmi.ts` (`hardhat`, `sepolia`, `injected()`, HTTP transports), `src/contracts/apiGovernance.ts` e chiamate `registerBaseline`, `setCompatibilityPolicy`, `rotateNotary`, `submitObjection`, `finalizeProposal` e `createProposal` (7 argomenti inclusa firma hex) tramite `useWriteContract`, più `isReleaseAuthorized` via `useReadContract` in `ReleasesPanel`.
- **Auth & Identità (I-11.4):** normalizzazione del token `Bearer` in `apiClient.ts`, helper `isWalletIdentityMatch` e verifica corrispondenza wallet/identità con switch rete (`useSwitchChain`) in `WalletBar.tsx`.
- **Provider, Proposte & Release:** derivazione dell'API attiva in `ProviderPanel.tsx` con upload `.json`/`.yaml`, analisi `analyzeSpec`, report/hash e creazione proposte; colonna `Deadline`, `prUrl` e `notificationStatus` in `ConsumerProposalsPanel.tsx`; pannello `ReleasesPanel.tsx` dedicato.
- **Tx & Feedback (I-11.16):** `src/lib/txFeedback.ts` (`waitForReceiptWithFeedback`, `formatTxError`), attesa receipt con gestione revert/`BaseError shortMessage` e refresh automatico di API/proposte dopo conferma.
- **Test (I-11.17):** `frontend/tests/txFeedback.test.mjs`, `frontend/tests/governancePanels.test.mjs` e `frontend/tests/adminAndWallet.test.mjs` (`npm --prefix frontend test -- --run` -> **8/8 pass**).
- **Follow-up (I-14):** verifica end-to-end su stack vivo (backend, RPC, event listener, notifier) e eventuale autopopolamento di `specHash` / firma EIP-712 esposta dal backend.

# PROGRESS

## I-11 — Frontend (`i-11-frontend`)
- Stato: Completato lato codice/build/test (8/8); verifica E2E con stack vivo e eventuale auto-attestazione backend rinviate a I-14
- Ultimo commit verificato: `38b5e87`
- Aggiornamenti: `useSwitchChain` e fix UTF-8 in `WalletBar.tsx`, test aggiuntivi in `frontend/tests/adminAndWallet.test.mjs`