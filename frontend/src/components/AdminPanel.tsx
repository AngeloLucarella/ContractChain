import { useState } from "react";

export function AdminPanel() {
  const [apiSlug, setApiSlug] = useState("payments-api");
  const [policy, setPolicy] = useState<"BACKWARD" | "STRICT">("BACKWARD");
  const [consumerAddress, setConsumerAddress] = useState("");
  const [notaryAddress, setNotaryAddress] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  return (
    <section className="panel">
      <h2>Amministrazione Governance</h2>
      <div className="grid-2">
        <label>
          <span>API Slug</span>
          <input value={apiSlug} onChange={(e) => setApiSlug(e.target.value)} />
        </label>
        <label>
          <span>Compatibility Policy</span>
          <select value={policy} onChange={(e) => setPolicy(e.target.value as "BACKWARD" | "STRICT")}>
            <option value="BACKWARD">BACKWARD</option>
            <option value="STRICT">STRICT</option>
          </select>
        </label>
        <label>
          <span>Consumer Address</span>
          <input
            value={consumerAddress}
            onChange={(e) => setConsumerAddress(e.target.value)}
            placeholder="0x..."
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
        <button
          type="button"
          onClick={() =>
            setStatusMsg(`Pronto per tx on-chain: slug=${apiSlug}, policy=${policy}`)
          }
        >
          Prepara Bootstrap / Policy
        </button>
        <button
          type="button"
          onClick={() =>
            setStatusMsg(`Pronto per registro consumer=${consumerAddress || "n/d"}`)
          }
        >
          Registra Consumer
        </button>
        <button
          type="button"
          onClick={() =>
            setStatusMsg(`Pronto per rotazione notarile=${notaryAddress || "n/d"}`)
          }
        >
          Aggiorna Notaio
        </button>
      </div>
      {statusMsg && <p className="feedback">{statusMsg}</p>}
    </section>
  );
}
