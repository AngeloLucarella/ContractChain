import { useState } from "react";
import type { ApiSummary, CompatibilityReport } from "../types/governance";

interface ProviderPanelProps {
  apis: ApiSummary[];
  onAnalyze: (apiId: string, specJson: string) => Promise<CompatibilityReport>;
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

export function ProviderPanel({ apis, onAnalyze }: ProviderPanelProps) {
  const [selectedApiId, setSelectedApiId] = useState(apis[0]?.apiId ?? "");
  const [specJson, setSpecJson] = useState(SAMPLE_SPEC);
  const [report, setReport] = useState<CompatibilityReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleAnalyze() {
    setError(null);
    const targetId = selectedApiId || apis[0]?.apiId || "payments-api";
    setLoading(true);
    try {
      const result = await onAnalyze(targetId, specJson);
      setReport(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore durante l'analisi");
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="panel">
      <h2>Provider ? Specifica & Analisi</h2>
      <label>
        <span>API</span>
        <select
          value={selectedApiId || apis[0]?.apiId || ""}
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
        <span>Specifica OpenAPI (JSON)</span>
        <textarea rows={8} value={specJson} onChange={(e) => setSpecJson(e.target.value)} />
      </label>
      <div className="actions">
        <button type="button" disabled={loading} onClick={handleAnalyze}>
          {loading ? "Analisi in corso..." : "Esegui Compatibility Check"}
        </button>
      </div>
      {error && <p className="feedback error">{error}</p>}
      {report && (
        <div className="report-box">
          <p>
            <strong>Report Hash:</strong> {report.reportHash}
          </p>
          <p>
            <strong>Breaking:</strong> {report.hasBreaking ? "S?" : "No"} |{" "}
            <strong>Review richiesta:</strong> {report.requiresReview ? "S?" : "No"}
          </p>
          <ul>
            {report.issues.map((issue, idx) => (
              <li key={`${issue.ruleId}-${idx}`}>
                [{issue.severity}] {issue.ruleId} ? {issue.path}: {issue.message}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
