import { useState } from "react";
import type { Hex } from "viem";
import { useReadContract } from "wagmi";
import { API_GOVERNANCE_ABI, GOVERNANCE_ADDRESS } from "../contracts/apiGovernance";
import type { ProposalItem } from "../types/governance";

interface ReleasesPanelProps {
  proposals?: ProposalItem[];
}

function isBytes32(val: string): val is Hex {
  return /^0x[0-9a-fA-F]{64}$/.test(val.trim());
}

function isAddress(val: string): val is Hex {
  return /^0x[0-9a-fA-F]{40}$/.test(val.trim());
}

export function ReleasesPanel({ proposals = [] }: ReleasesPanelProps) {
  const [apiId, setApiId] = useState("");
  const [version, setVersion] = useState("1");
  const [specHash, setSpecHash] = useState("");
  const [submitted, setSubmitted] = useState(false);

  const contractReady = isAddress(GOVERNANCE_ADDRESS);
  const argsReady = submitted && contractReady && isBytes32(apiId) && isBytes32(specHash);

  const { data, isLoading, isError, error, refetch } = useReadContract({
    address: GOVERNANCE_ADDRESS,
    abi: API_GOVERNANCE_ABI,
    functionName: "isReleaseAuthorized",
    args: argsReady
      ? [apiId.trim() as Hex, BigInt(version || "0"), specHash.trim() as Hex]
      : undefined,
    query: { enabled: argsReady },
  });

  function handleCheck() {
    setSubmitted(true);
    if (argsReady) {
      void refetch();
    }
  }

  return (
    <section className="panel">
      <h2>Storico & Release Autorizzate</h2>
      <div className="grid-2">
        <label>
          <span>API ID (bytes32)</span>
          <input value={apiId} onChange={(e) => setApiId(e.target.value)} placeholder="0x..." />
        </label>
        <label>
          <span>Versione</span>
          <input
            type="number"
            min="1"
            value={version}
            onChange={(e) => setVersion(e.target.value)}
          />
        </label>
        <label>
          <span>Spec Hash (bytes32)</span>
          <input value={specHash} onChange={(e) => setSpecHash(e.target.value)} placeholder="0x..." />
        </label>
      </div>
      <div className="actions">
        <button type="button" disabled={isLoading} onClick={handleCheck}>
          {isLoading ? "Verifica in corso..." : "Verifica Autorizzazione Release"}
        </button>
      </div>
      {!contractReady && (
        <p className="feedback error">Imposta VITE_GOVERNANCE_ADDRESS per interrogare il contratto.</p>
      )}
      {submitted && contractReady && (!isBytes32(apiId) || !isBytes32(specHash)) && (
        <p className="feedback error">Inserisci apiId e specHash in formato bytes32 (0x + 64 hex).</p>
      )}
      {isError && (
        <p className="feedback error">
          {error instanceof Error ? error.message : "Errore lettura on-chain"}
        </p>
      )}
      {data !== undefined && (
        <p className="feedback">
          Release v{version}: <strong>{data ? "AUTORIZZATA" : "NON AUTORIZZATA"}</strong>
        </p>
      )}

      <h3>Storico Proposte, PR & Notifiche</h3>
      {proposals.length === 0 ? (
        <p className="muted">Nessuna release o proposta registrata nello storico.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>API</th>
              <th>Versione</th>
              <th>Stato</th>
              <th>PR GitHub</th>
              <th>Notifiche</th>
            </tr>
          </thead>
          <tbody>
            {proposals.map((item) => (
              <tr key={item.proposalId}>
                <td>{item.proposalId}</td>
                <td>{item.apiId}</td>
                <td>v{item.candidateVersion}</td>
                <td>{item.status}</td>
                <td>{item.prUrl ?? "n/d"}</td>
                <td>{item.notificationStatus ?? "n/d"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}