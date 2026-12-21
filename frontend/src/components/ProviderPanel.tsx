import { type ChangeEvent, useMemo, useState } from "react";
import type { Hex } from "viem";
import { useConfig, useWriteContract } from "wagmi";
import { API_GOVERNANCE_ABI, GOVERNANCE_ADDRESS } from "../contracts/apiGovernance";
import { formatTxError, waitForReceiptWithFeedback } from "../lib/txFeedback";
import type { ApiSummary, CompatibilityReport } from "../types/governance";

interface ProviderPanelProps {
  apis: ApiSummary[];
  onAnalyze: (apiId: string, specJson: string) => Promise<CompatibilityReport>;
  onTxConfirmed?: () => Promise<void> | void;
}

type ReportWithAttestation = CompatibilityReport & {
  specHash?: string;
  attestationSignature?: string;
  signature?: string;
};

const SAMPLE_SPEC = JSON.stringify(
  {
    openapi: "3.1.0",
    info: { title: "Payments API", version: "2.0.0" },
    paths: { "/payments": { get: { responses: { "200": { description: "OK" } } } } },
  },
  null,
  2,
);

function isBytes32(val: string): val is Hex {
  return /^0x[0-9a-fA-F]{64}$/.test(val.trim());
}

function isAddress(val: string): val is Hex {
  return /^0x[0-9a-fA-F]{40}$/.test(val.trim());
}

export function ProviderPanel({ apis, onAnalyze, onTxConfirmed }: ProviderPanelProps) {
  const [selectedApiId, setSelectedApiId] = useState(apis[0]?.apiId ?? "");
  const [specJson, setSpecJson] = useState(SAMPLE_SPEC);
  const [report, setReport] = useState<CompatibilityReport | null>(null);
  const [specHash, setSpecHash] = useState("");
  const [signature, setSignature] = useState("");
  const [proposalMsg, setProposalMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [confirming, setConfirming] = useState(false);

  const config = useConfig();
  const { writeContractAsync, isPending } = useWriteContract();
  const txBusy = isPending || confirming;

  const activeApi = useMemo(
    () => apis.find((api) => api.apiId === selectedApiId) ?? apis[0],
    [apis, selectedApiId],
  );

  async function handleFileUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setSpecJson(text);
  }

  async function handleAnalyze() {
    setError(null);
    setProposalMsg(null);
    const targetId = activeApi?.apiId || selectedApiId || "payments-api";
    setLoading(true);
    try {
      const result = (await onAnalyze(targetId, specJson)) as ReportWithAttestation;
      setReport(result);
      if (typeof result.specHash === "string" && result.specHash.trim()) {
        setSpecHash(result.specHash.trim());
      }
      const incomingSig = result.attestationSignature ?? result.signature;
      if (typeof incomingSig === "string" && incomingSig.trim()) {
        setSignature(incomingSig.trim());
      }
    } catch (err) {
      setError(formatTxError(err, "Errore durante l'analisi"));
    } finally {
      setLoading(false);
    }
  }

  async function handleCreateProposal() {
    setError(null);
    setProposalMsg(null);
    try {
      if (!isAddress(GOVERNANCE_ADDRESS)) {
        throw new Error("Imposta VITE_GOVERNANCE_ADDRESS (indirizzo 0x valido) nell'ambiente.");
      }
      if (!report) {
        throw new Error("Esegui prima il Compatibility Check.");
      }
      const apiId = activeApi?.apiId || selectedApiId || report.apiId;
      if (!isBytes32(apiId) || !isBytes32(specHash) || !isBytes32(report.reportHash)) {
        throw new Error("apiId, specHash e reportHash devono essere bytes32 validi (0x + 64 hex).");
      }
      const sig = signature.trim();
      if (!/^0x[0-9a-fA-F]+$/.test(sig)) {
        throw new Error("Inserisci una firma EIP-712 valida in formato hex (0x...).");
      }
      const txHash = await writeContractAsync({
        address: GOVERNANCE_ADDRESS,
        abi: API_GOVERNANCE_ABI,
        functionName: "createProposal",
        args: [
          apiId.trim() as Hex,
          BigInt(report.targetVersion),
          specHash.trim() as Hex,
          report.reportHash.trim() as Hex,
          report.hasBreaking,
          report.requiresReview,
          sig as Hex,
        ],
      });
      setConfirming(true);
      const receipt = await waitForReceiptWithFeedback(config, txHash, (hash) => {
        setProposalMsg(`createProposal inviata (${hash}), in attesa di conferma...`);
      });
      setProposalMsg(`createProposal confermata nel blocco #${receipt.blockNumber} (${txHash})`);
      await onTxConfirmed?.();
    } catch (err) {
      setError(formatTxError(err, "Errore transazione createProposal"));
    } finally {
      setConfirming(false);
    }
  }

  return (
    <section className="panel">
      <h2>Provider - Specifica, Analisi & Proposta</h2>
      <div className="grid-2">
        <label>
          <span>API</span>
          <select
            value={activeApi?.apiId ?? selectedApiId}
            onChange={(e) => setSelectedApiId(e.target.value)}
          >
            {apis.length === 0 ? (
              <option value="payments-api">payments-api (fallback)</option>
            ) : (
              apis.map((api) => (
                <option key={api.apiId} value={api.apiId}>
                  {api.slug} (v{api.currentBaselineVersion})
                </option>
              ))
            )}
          </select>
        </label>
        <label>
          <span>Upload OpenAPI (.json / .yaml)</span>
          <input type="file" accept=".json,.yaml,.yml" onChange={(e) => void handleFileUpload(e)} />
        </label>
      </div>
      {activeApi && (
        <p className="muted">
          API attiva: <strong>{activeApi.slug}</strong> — Baseline <strong>v{activeApi.currentBaselineVersion}</strong> — ID <code>{activeApi.apiId}</code>
        </p>
      )}
      <label>
        <span>Specifica OpenAPI</span>
        <textarea rows={8} value={specJson} onChange={(e) => setSpecJson(e.target.value)} />
      </label>
      <div className="actions">
        <button type="button" disabled={loading} onClick={() => void handleAnalyze()}>
          {loading ? "Analisi in corso..." : "Esegui Compatibility Check"}
        </button>
      </div>
      {report && (
        <div className="report-box">
          <p>
            <strong>Target Version:</strong> v{report.targetVersion} |{" "}
            <strong>Report Hash:</strong> {report.reportHash}
          </p>
          <p>
            <strong>Breaking:</strong> {report.hasBreaking ? "Sì" : "No"} |{" "}
            <strong>Review richiesta:</strong> {report.requiresReview ? "Sì" : "No"}
          </p>
          <ul>
            {report.issues.map((issue, idx) => (
              <li key={`${issue.ruleId}-${idx}`}>
                [{issue.severity}] {issue.ruleId} — {issue.path}: {issue.message}
              </li>
            ))}
          </ul>
          <div className="grid-2">
            <label>
              <span>Spec Hash (bytes32)</span>
              <input
                value={specHash}
                onChange={(e) => setSpecHash(e.target.value)}
                placeholder="0x..."
              />
            </label>
            <label>
              <span>Firma Notarile EIP-712 (hex)</span>
              <input
                value={signature}
                onChange={(e) => setSignature(e.target.value)}
                placeholder="0x..."
              />
            </label>
          </div>
          <div className="actions" style={{ marginTop: 10 }}>
            <button type="button" disabled={txBusy} onClick={() => void handleCreateProposal()}>
              {isPending ? "Firma in corso..." : confirming ? "Conferma..." : "Crea Proposta On-Chain"}
            </button>
          </div>
        </div>
      )}
      {proposalMsg && <p className="feedback">{proposalMsg}</p>}
      {error && <p className="feedback error">{error}</p>}
    </section>
  );
}