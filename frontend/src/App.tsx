import { useCallback, useEffect, useMemo, useState } from "react";
import type { ApiSummary, ProposalItem, RoleView } from "./types/governance";
import { createApiClient } from "./lib/apiClient";
import { WalletBar } from "./components/WalletBar";
import { AdminPanel } from "./components/AdminPanel";
import { ProviderPanel } from "./components/ProviderPanel";
import { ConsumerProposalsPanel } from "./components/ConsumerProposalsPanel";
import { ReleasesPanel } from "./components/ReleasesPanel";

export default function App() {
  const [role, setRole] = useState<RoleView>("provider");
  const [apiKey, setApiKey] = useState("");
  const [apis, setApis] = useState<ApiSummary[]>([]);
  const [proposals, setProposals] = useState<ProposalItem[]>([]);
  const [syncError, setSyncError] = useState<string | null>(null);

  const client = useMemo(() => createApiClient(apiKey || undefined), [apiKey]);

  const refreshData = useCallback(async () => {
    try {
      const [apiList, proposalList] = await Promise.all([
        client.listApis(),
        client.listProposals(),
      ]);
      setApis(apiList);
      setProposals(proposalList);
      setSyncError(null);
    } catch (err) {
      setSyncError(err instanceof Error ? err.message : "Backend non raggiungibile");
    }
  }, [client]);

  useEffect(() => {
    let active = true;
    async function loadInitial() {
      try {
        const [apiList, proposalList] = await Promise.all([
          client.listApis(),
          client.listProposals(),
        ]);
        if (!active) return;
        setApis(apiList);
        setProposals(proposalList);
        setSyncError(null);
      } catch (err) {
        if (!active) return;
        setSyncError(err instanceof Error ? err.message : "Backend non raggiungibile");
      }
    }
    void loadInitial();
    return () => {
      active = false;
    };
  }, [client]);

  return (
    <div className="app-shell">
      <WalletBar apiKey={apiKey} onApiKeyChange={setApiKey} />

      <nav className="role-tabs" aria-label="Ruoli di governance">
        <button type="button" className={role === "admin" ? "active" : ""} onClick={() => setRole("admin")}>
          Administrator
        </button>
        <button type="button" className={role === "provider" ? "active" : ""} onClick={() => setRole("provider")}>
          Provider
        </button>
        <button type="button" className={role === "consumer" ? "active" : ""} onClick={() => setRole("consumer")}>
          Consumer & Proposte
        </button>
        <button type="button" className={role === "releases" ? "active" : ""} onClick={() => setRole("releases")}>
          Release & Storico
        </button>
      </nav>

      {syncError && (
        <div className="banner warn">
          Modalit? offline/anteprima: {syncError}
        </div>
      )}

      <main className="content">
        {role === "admin" && <AdminPanel onTxConfirmed={refreshData} />}
        {role === "provider" && (
          
        <ProviderPanel
          apis={apis}
          onAnalyze={(apiId, specJson, candidateVersion) =>
            client.analyzeSpec(
              apiId,
              specJson,
              candidateVersion
            )
          }
          onTxConfirmed={refreshData}
        />

        )}
        {role === "consumer" && <ConsumerProposalsPanel proposals={proposals} onTxConfirmed={refreshData} />}
        {role === "releases" && ( <ReleasesPanel proposals={proposals}/> )}
      </main>
    </div>
  );
}
