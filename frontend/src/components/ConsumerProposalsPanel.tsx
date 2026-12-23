import { useState } from "react";
import type { Hex } from "viem";
import { useBlock, useConfig, useWriteContract } from "wagmi";
import { API_GOVERNANCE_ABI, GOVERNANCE_ADDRESS } from "../contracts/apiGovernance";
import { formatTxError, waitForReceiptWithFeedback } from "../lib/txFeedback";
import type { ProposalItem } from "../types/governance";

interface ConsumerProposalsPanelProps {
  proposals: ProposalItem[];
  onTxConfirmed?: () => Promise<void> | void;
}

function isAddress(val: string): val is Hex {
  return /^0x[0-9a-fA-F]{40}$/.test(val.trim());
}

function formatDeadline(epoch?: number): string {
  if (!epoch) return "-";
  return new Date(epoch * 1000).toLocaleString();
}

export function ConsumerProposalsPanel({ proposals, onTxConfirmed }: ConsumerProposalsPanelProps) {
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);

  const config = useConfig();
  const { data: latestBlock } = useBlock({ watch: true });
  const chainTime = latestBlock ? Number(latestBlock.timestamp) : null;
  const { writeContractAsync, isPending } = useWriteContract();
  const busy = isPending || confirming;

  async function sendProposalTx(functionName: "submitObjection" | "finalizeProposal", proposalId: string) {
    setError(null);
    setNote(null);
    try {
      if (!isAddress(GOVERNANCE_ADDRESS)) {
        throw new Error("Imposta VITE_GOVERNANCE_ADDRESS (indirizzo 0x valido) nell'ambiente.");
      }
      const parsedId = BigInt(proposalId);
      const txHash = await writeContractAsync({
        address: GOVERNANCE_ADDRESS,
        abi: API_GOVERNANCE_ABI,
        functionName,
        args: [parsedId],
        gas: 500_000n,
      });
      setConfirming(true);
      const receipt = await waitForReceiptWithFeedback(config, txHash, (hash) => {
        setNote(`${functionName}(${proposalId}) inviata (${hash}), in attesa di conferma...`);
      });
      setNote(`${functionName}(${proposalId}) confermata nel blocco #${receipt.blockNumber} (${txHash})`);
      await onTxConfirmed?.();
    } catch (err) {
      setError(formatTxError(err, "Errore transazione on-chain"));
    } finally {
      setConfirming(false);
    }
  }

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
              <th>Deadline</th>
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
                <td>{formatDeadline(p.deadlineEpoch)}</td>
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
                    disabled={busy || p.status !== "Pending" || !p.deadlineEpoch || (chainTime === null || p.deadlineEpoch <= chainTime)}
                    onClick={() => void sendProposalTx("submitObjection", p.proposalId)}
                  >
                    Opporsi
                  </button>
                  <button
                    type="button"
                    disabled={busy || p.status !== "Pending" || !p.deadlineEpoch || (chainTime === null || p.deadlineEpoch > chainTime)}
                    onClick={() => void sendProposalTx("finalizeProposal", p.proposalId)}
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
      {error && <p className="feedback error">{error}</p>}
    </section>
  );
}
