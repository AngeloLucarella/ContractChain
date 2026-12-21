import type { ApiSummary, CompatibilityReport, ProposalItem } from "../types/governance";

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export class ApiClientError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
  }
}

export function isWalletIdentityMatch(connectedAddress?: string, expectedAddress?: string): boolean {
  const expected = expectedAddress?.trim().toLowerCase();
  if (!expected) return true;
  if (!connectedAddress) return false;
  return connectedAddress.trim().toLowerCase() === expected;
}

export function createApiClient(apiKey?: string) {
  const normalizedKey = apiKey?.trim();

  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    const headers: Record<string, string> = {
      ...(init?.headers as Record<string, string> | undefined),
    };
    if (normalizedKey) {
      headers.Authorization = `Bearer ${normalizedKey}`;
    }
    const res = await fetch(`${BASE_URL}${path}`, { ...init, headers });
    if (!res.ok) {
      const text = await res.text();
      throw new ApiClientError(res.status, text || `HTTP ${res.status}`);
    }
    return (await res.json()) as T;
  }

  return {
    listApis: () => request<ApiSummary[]>("/apis"),
    listProposals: (apiId?: string) =>
      request<ProposalItem[]>(apiId ? `/proposals?apiId=${encodeURIComponent(apiId)}` : "/proposals"),
    analyzeSpec: (apiId: string, specJson: string) =>
      request<CompatibilityReport>(`/apis/${encodeURIComponent(apiId)}/analyses`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ specJson }),
      }),
  };
}
