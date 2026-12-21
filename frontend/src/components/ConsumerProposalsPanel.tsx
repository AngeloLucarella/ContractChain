import { useState } from "react";
import type { ProposalItem } from "../types/governance";

interface ConsumerProposalsPanelProps {
  proposals: ProposalItem[];
}

export function ConsumerProposalsPanel({ proposals }: ConsumerProposalsPanelProps) {
  const [note, setNote] = useState<string | null>(null);

  return (
    <section className="panel">
      <h2>Proposte, Opposizioni & Finalizzazione</h2>
      {proposals.length === 0 ? (
        <p className="muted">Nessuna proposta caricata dal backend al momento.</p>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>Proposta</th>
              <th>Versione</th>
              <th>Stato</th>
              <th>PR</th>
              <th>Notifiche</th>
              <th>Azioni</th>
            </tr>
          </thead>
          <tbody>
            {proposals.map((p) => (
              <tr key={p.proposalId}>
                <td>{p.proposalId}</td>
                <td>v{p.candidateVersion}</td>
                <td>{p.status}</td>
                <td>
                  {p.prUrl ? (
                    <a href={p.prUrl} target="_blank" rel="noreferrer">
                      Apri PR
                    </a>
                  ) : (
                    "-"
                  )}
                </td>
                <td>{p.notificationStatus ?? "-"}</td>
                <td className="row-actions">
                  <button
                    type="button"
                    onClick={() => setNote(`Opposizione preparata per ${p.proposalId}`)}
                  >
                    Opporsi
                  </button>
                  <button
                    type="button"
                    onClick={() => setNote(`Finalizzazione preparata per ${p.proposalId}`)}
                  >
                    Finalizza
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {note && <p className="feedback">{note}</p>}
    </section>
  );
}
