import { useState } from "react";
import type { Hex } from "viem";
import { keccak256, stringToHex } from "viem";
import { useWriteContract } from "wagmi";
import { API_GOVERNANCE_ABI, GOVERNANCE_ADDRESS } from "../contracts/apiGovernance";

function isBytes32(val: string): val is Hex {
  return /^0x[0-9a-fA-F]{64}$/.test(val.trim());
}

function isAddress(val: string): val is Hex {
  return /^0x[0-9a-fA-F]{40}$/.test(val.trim());
}

export function AdminPanel() {
  const [apiSlug, setApiSlug] = useState("payments-api");
  const [baselineSpecHash, setBaselineSpecHash] = useState("");
  const [policy, setPolicy] = useState<"BACKWARD" | "STRICT">("BACKWARD");
  const [consumerAddress, setConsumerAddress] = useState("");
  const [notaryAddress, setNotaryAddress] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { writeContractAsync, isPending } = useWriteContract();

  function requireContract(): Hex {
    if (!isAddress(GOVERNANCE_ADDRESS)) {
      throw new Error("Imposta VITE_GOVERNANCE_ADDRESS (indirizzo 0x valido) nell'ambiente.");
    }
    return GOVERNANCE_ADDRESS;
  }

  async function handleRegisterBaseline() {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const address = requireContract();
      if (!isBytes32(baselineSpecHash)) {
        throw new Error("Inserisci un specHash bytes32 valido (0x + 64 hex).");
      }
      const consumers = consumerAddress
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      if (consumers.some((c) => !isAddress(c))) {
        throw new Error("Uno o pi? indirizzi consumer non sono validi.");
      }
      const txHash = await writeContractAsync({
        address,
        abi: API_GOVERNANCE_ABI,
        functionName: "registerBaseline",
        args: [apiSlug.trim(), baselineSpecHash.trim() as Hex, consumers as Hex[]],
      });
      setStatusMsg(`registerBaseline inviata: ${txHash}`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Errore transazione registerBaseline");
    }
  }

  async function handleSetPolicy() {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const address = requireContract();
      const strategyId = keccak256(stringToHex(policy));
      const txHash = await writeContractAsync({
        address,
        abi: API_GOVERNANCE_ABI,
        functionName: "setCompatibilityPolicy",
        args: [strategyId],
      });
      setStatusMsg(`setCompatibilityPolicy (${policy}) inviata: ${txHash}`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Errore transazione policy");
    }
  }

  async function handleRotateNotary() {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const address = requireContract();
      if (!isAddress(notaryAddress)) {
        throw new Error("Inserisci un indirizzo notaio 0x valido.");
      }
      const txHash = await writeContractAsync({
        address,
        abi: API_GOVERNANCE_ABI,
        functionName: "rotateNotary",
        args: [notaryAddress.trim() as Hex],
      });
      setStatusMsg(`rotateNotary inviata: ${txHash}`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Errore transazione rotateNotary");
    }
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
        <button type="button" disabled={isPending} onClick={handleRegisterBaseline}>
          {isPending ? "Firma in corso..." : "Registra Baseline"}
        </button>
        <button type="button" disabled={isPending} onClick={handleSetPolicy}>
          Aggiorna Policy
        </button>
        <button type="button" disabled={isPending} onClick={handleRotateNotary}>
          Ruota Notaio
        </button>
      </div>
      {statusMsg && <p className="feedback">{statusMsg}</p>}
      {errorMsg && <p className="feedback error">{errorMsg}</p>}
    </section>
  );
}
