import { type ChangeEvent, useMemo, useState } from "react";
import type { Hex } from "viem";
import { useAccount, useConfig, useWriteContract } from "wagmi";
import { API_GOVERNANCE_ABI, GOVERNANCE_ADDRESS } from "../contracts/apiGovernance";
import { formatTxError, waitForReceiptWithFeedback } from "../lib/txFeedback";
import type { ApiSummary, SignedCompatibilityReport } from "../types/governance";

interface ProviderPanelProps {
  apis: ApiSummary[];
  onAnalyze: (
    apiId: string,
    specJson: string,
    candidateVersion: number
  ) => Promise<SignedCompatibilityReport>;
  onTxConfirmed?: () => Promise<void> | void;
}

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
  const [report, setReport] = useState<SignedCompatibilityReport | null>(null);
  const [proposalMsg, setProposalMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [confirming, setConfirming] = useState(false);

  const { address, chainId, isConnected } = useAccount();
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
    setReport(null);
    setProposalMsg(null);
  }

  
async function handleAnalyze() {
  setError(null);
  setProposalMsg(null);

  setReport(null);

  const targetId = activeApi?.apiId;

  if (!targetId || !isBytes32(targetId)) {
    setError("Seleziona un'API registrata valida.");
    return;
  }

  const candidateVersion = activeApi.currentBaselineVersion + 1;

  setLoading(true);

  try {
    const result = await onAnalyze(
      targetId,
      specJson,
      candidateVersion
    );
    setReport(result);

  } catch (err) {
    setError(
      formatTxError(
        err,
        "Errore durante l'analisi di compatibilità"
      )
    );
  } finally {
    setLoading(false);
  }
}


  
async function handleCreateProposal() {
  setError(null);
  setProposalMsg(null);

  try {
    // 1. Verifica del contratto
    if (!isAddress(GOVERNANCE_ADDRESS)) {
      throw new Error(
        "Indirizzo Governance non configurato."
      );
    }

    // 2. Verifica del report firmato
    if (!report) {
      throw new Error(
        "Esegui prima il Compatibility Check."
      );
    }

    // 3. Verifica del wallet Provider
    if (!isConnected || !address) {
      throw new Error(
        "Collega il wallet Provider a MetaMask."
      );
    }

    if (!activeApi) {
      throw new Error(
        "Seleziona un'API registrata."
      );
    }

    const { attestation, domain, signature } = report;

    if (
      address.toLowerCase() !==
      attestation.provider.toLowerCase()
    ) {
      throw new Error(
        "Il wallet collegato non corrisponde " +
        "al Provider indicato nell'attestazione."
      );
    }

    if (
      activeApi.providerAddress.toLowerCase() !==
      attestation.provider.toLowerCase()
    ) {
      throw new Error(
        "Il Provider dell'API non corrisponde " +
        "a quello dell'attestazione."
      );
    }

    // 4. Verifica identità API e baseline
    if (
      activeApi.apiId.toLowerCase() !==
      attestation.apiId.toLowerCase()
    ) {
      throw new Error(
        "L'attestazione appartiene a un'altra API."
      );
    }

    if (
      BigInt(attestation.baselineVersion) !==
      BigInt(activeApi.currentBaselineVersion)
    ) {
      throw new Error(
        "La baseline è cambiata. Ripeti l'analisi."
      );
    }

    if (
      BigInt(attestation.candidateVersion) !==
      BigInt(attestation.baselineVersion) + 1n
    ) {
      throw new Error(
        "Versione candidata non valida."
      );
    }

    // 5. Verifica dominio EIP-712
    if (
      domain.name !== "ContractChain" ||
      domain.version !== "1" ||
      domain.verifyingContract.toLowerCase() !==
        GOVERNANCE_ADDRESS.toLowerCase()
    ) {
      throw new Error(
        "Dominio EIP-712 non coerente " +
        "con il contratto Governance."
      );
    }

    if (
      chainId === undefined ||
      BigInt(chainId) !== BigInt(domain.chainId)
    ) {
      throw new Error(
        "MetaMask è collegato a una rete diversa " +
        "da quella dell'attestazione."
      );
    }

    // 6. Verifica scadenza attestazione
    const expiresAt = BigInt(attestation.expiresAt);
    const now = BigInt(Math.floor(Date.now() / 1000));

    if (expiresAt <= now + 30n) {
      throw new Error(
        "Attestazione scaduta o prossima alla " +
        "scadenza. Ripeti il Compatibility Check."
      );
    }

    // 7. Validazione dei campi crittografici
    const hashes = [
      attestation.apiId,
      attestation.baselineHash,
      attestation.openApiHash,
      attestation.reportHash,
      attestation.strategyId,
      attestation.nonce,
    ];

    if (!hashes.every(isBytes32)) {
      throw new Error(
        "Attestazione contenente hash non validi."
      );
    }

    if (
      !isAddress(attestation.provider) ||
      !/^0x[0-9a-fA-F]{130}$/.test(signature)
    ) {
      throw new Error(
        "Provider o firma notarile non validi."
      );
    }

    // 8. Conversione della risposta REST
    // nella struct Solidity Attestation
    const solidityAttestation = {
      apiId: attestation.apiId as Hex,
      provider: attestation.provider as Hex,
      baselineVersion:
        BigInt(attestation.baselineVersion),
      baselineHash: attestation.baselineHash as Hex,
      candidateVersion:
        BigInt(attestation.candidateVersion),
      openApiHash: attestation.openApiHash as Hex,
      reportHash: attestation.reportHash as Hex,
      hasBreaking: attestation.hasBreaking,
      strategyId: attestation.strategyId as Hex,
      policyVersion:
        BigInt(attestation.policyVersion),
      nonce: attestation.nonce as Hex,
      expiresAt,
    };

    // 9. Invio della transazione tramite MetaMask
    const txHash = await writeContractAsync({
      address: GOVERNANCE_ADDRESS,
      abi: API_GOVERNANCE_ABI,
      functionName: "createProposal",
      args: [
        solidityAttestation,
        signature as Hex,
      ],
    });

    // 10. Attesa della conferma on-chain
    setConfirming(true);

    const receipt = await waitForReceiptWithFeedback(
      config,
      txHash,
      (hash) => {
        setProposalMsg(
          `createProposal inviata (${hash}), ` +
          "in attesa di conferma..."
        );
      }
    );

    setProposalMsg(
      `createProposal confermata nel blocco ` +
      `#${receipt.blockNumber} (${txHash})`
    );

    // 11. Ricaricamento dei dati
    setReport(null);
    await onTxConfirmed?.();

  } catch (err) {
    setError(
      formatTxError(
        err,
        "Errore transazione createProposal"
      )
    );
  } finally {
    setConfirming(false);
  }
 }


  return (
    <section className="panel">
      <h2>Provider ? Specifica, Analisi & Proposta</h2>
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
          API attiva: <strong>{activeApi.slug}</strong> ? Baseline <strong>v{activeApi.currentBaselineVersion}</strong> ? ID <code>{activeApi.apiId}</code>
        </p>
      )}
      <label>
        <span>Specifica OpenAPI</span>
        <textarea rows={8} value={specJson} onChange={(e) => {setSpecJson(e.target.value); setReport(null); setProposalMsg(null);}} />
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
            <strong>Breaking:</strong> {report.hasBreaking ? "S?" : "No"} |{" "}
            <strong>Review richiesta:</strong> {report.requiresReview ? "S?" : "No"}
          </p>          
          <div className="compatibility-changes">
            <h3>Dettaglio modifiche rilevate</h3>

            <p>
              <strong>Modifiche totali:</strong>{" "}
              {report.issues.length}
            </p>

            {report.issues.length === 0 ? (
              <p>Nessuna modifica rilevata.</p>
            ) : (
              <ul>
                {report.issues.map((issue, index) => (
                  <li key={`${issue.ruleId}-${index}`}>
                    <p>
                      <strong>
                        [{issue.severity}]
                      </strong>{" "}
                      <code>{issue.ruleId}</code>
                    </p>

                    <p>
                      <strong>Operazione:</strong>{" "}
                      {issue.type}
                    </p>

                    <p>
                      <strong>Posizione:</strong>{" "}
                      <code>{issue.path}</code>
                    </p>

                    <p>{issue.message}</p>

                    <p>
                      <strong>Revisione richiesta:</strong>{" "}
                      {issue.requiresReview ? "Sì" : "No"}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </div>
          
          <div className="grid-2">
            <div>
              <p>
                <strong>OpenAPI Hash</strong>
              </p>
              <code style={{ overflowWrap: "anywhere" }}>
                {report.attestation.openApiHash}
              </code>
            </div>

            <div>
              <p>
                <strong>Notary Signature</strong>
              </p>
              <code style={{ overflowWrap: "anywhere" }}>
                {report.signature}
              </code>
            </div>
          </div>

          <p>
            <strong>Provider:</strong>{" "}
            <code>{report.attestation.provider}</code>
          </p>

          <p>
            <strong>Scadenza attestazione:</strong>{" "}
            {new Date(
              Number(report.attestation.expiresAt) * 1000
            ).toLocaleString("it-IT")}
          </p>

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
