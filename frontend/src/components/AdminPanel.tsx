import { useState } from "react";
import type { Hex } from "viem";
import { keccak256, stringToHex } from "viem";
import { useConfig, useWriteContract } from "wagmi";
import { API_GOVERNANCE_ABI, GOVERNANCE_ADDRESS } from "../contracts/apiGovernance";
import { formatTxError, waitForReceiptWithFeedback } from "../lib/txFeedback";

interface AdminPanelProps {
  onTxConfirmed?: () => Promise<void> | void;
}

function isBytes32(val: string): val is Hex {
  return /^0x[0-9a-fA-F]{64}$/.test(val.trim());
}

function isAddress(val: string): val is Hex {
  return /^0x[0-9a-fA-F]{40}$/.test(val.trim());
}

export function AdminPanel({ onTxConfirmed }: AdminPanelProps) {
  const [apiSlug, setApiSlug] = useState("payments-api");
  const [baselineSpecHash, setBaselineSpecHash] = useState("");
  const [policy, setPolicy] = useState<"BACKWARD" | "STRICT">("BACKWARD");
  const [consumerAddress, setConsumerAddress] = useState("");
  const [notaryAddress, setNotaryAddress] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);

  const config = useConfig();
  const { writeContractAsync, isPending } = useWriteContract();
  const busy = isPending || confirming;

  function requireContract(): Hex {
    if (!isAddress(GOVERNANCE_ADDRESS)) {
      throw new Error("Imposta VITE_GOVERNANCE_ADDRESS (indirizzo 0x valido) nell'ambiente.");
    }
    return GOVERNANCE_ADDRESS;
  }

  async function runTx(label: string, send: (address: Hex) => Promise<Hex>) {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const address = requireContract();
      const hash = await send(address);
      setConfirming(true);
      const receipt = await waitForReceiptWithFeedback(config, hash, (txHash) => {
        setStatusMsg(`${label} inviata (${txHash}), in attesa di conferma...`);
      });
      setStatusMsg(`${label} confermata nel blocco #${receipt.blockNumber} (${hash})`);
      await onTxConfirmed?.();
    } catch (err) {
      setErrorMsg(formatTxError(err, `Errore transazione ${label}`));
    } finally {
      setConfirming(false);
    }
  }

  async function handleRegisterBaseline() {
    if (!isBytes32(baselineSpecHash)) {
      setErrorMsg("Inserisci un specHash bytes32 valido (0x + 64 hex).");
      return;
    }
    const consumers = consumerAddress
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (consumers.some((c) => !isAddress(c))) {
      setErrorMsg("Uno o pi? indirizzi consumer non sono validi.");
      return;
    }
    await runTx("registerBaseline", (address) =>
      writeContractAsync({
        address,
        abi: API_GOVERNANCE_ABI,
        functionName: "registerBaseline",
        args: [
          "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266" as Hex,
          apiSlug.trim(),
          baselineSpecHash.trim() as Hex,
        ],
      }),
    );
  }

  async function handleSetPolicy() {
    const strategyId = keccak256(stringToHex(policy));
    await runTx(`setCompatibilityPolicy (${policy})`, (address) =>
      writeContractAsync({
        address,
        abi: API_GOVERNANCE_ABI,
        functionName: "setCompatibilityPolicy",
        args: [strategyId],
      }),
    );
  }

  async function handleRotateNotary() {
    if (!isAddress(notaryAddress)) {
      setErrorMsg("Inserisci un indirizzo notaio 0x valido.");
      return;
    }
    await runTx("rotateNotary", (address) =>
      writeContractAsync({
        address,
        abi: API_GOVERNANCE_ABI,
        functionName: "rotateNotary",
        args: [notaryAddress.trim() as Hex],
      }),
    );
  }

  return (
    <section className="panel">
      <h2>Amministrazione Governance</h2>
      <div className="grid-2">
        <label>
          <span>API Slug</span>
          <input value={apiSlug} onChange={(e) => setApiSlug(e.target.value)} />
        </label>
        <label>
          <span>Baseline Spec Hash (bytes32)</span>
          <input
            value={baselineSpecHash}
            onChange={(e) => setBaselineSpecHash(e.target.value)}
            placeholder="0x..."
          />
        </label>
        <label>
          <span>Compatibility Policy</span>
          <select value={policy} onChange={(e) => setPolicy(e.target.value as "BACKWARD" | "STRICT")}>
            <option value="BACKWARD">BACKWARD</option>
            <option value="STRICT">STRICT</option>
          </select>
        </label>
        <label>
          <span>Consumer Addresses (separati da virgola)</span>
          <input
            value={consumerAddress}
            onChange={(e) => setConsumerAddress(e.target.value)}
            placeholder="0x..., 0x..."
          />
        </label>
        <label>
          <span>Active Notary Address</span>
          <input
            value={notaryAddress}
            onChange={(e) => setNotaryAddress(e.target.value)}
            placeholder="0x..."
          />
        </label>
      </div>
      <div className="actions">
        <button type="button" disabled={busy} onClick={() => void handleRegisterBaseline()}>
          {isPending ? "Firma in corso..." : confirming ? "Conferma..." : "Registra Baseline"}
        </button>
        <button type="button" disabled={busy} onClick={() => void handleSetPolicy()}>
          Aggiorna Policy
        </button>
        <button type="button" disabled={busy} onClick={() => void handleRotateNotary()}>
          Ruota Notaio
        </button>
      </div>
      {statusMsg && <p className="feedback">{statusMsg}</p>}
      {errorMsg && <p className="feedback error">{errorMsg}</p>}
    </section>
  );
}
