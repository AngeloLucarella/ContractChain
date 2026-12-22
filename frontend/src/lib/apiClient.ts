import type { 
  ApiSummary,
  ProposalItem,
  CompatibilityIssue,
  SignedCompatibilityReport,
  NotaryAttestation,
  AttestationDomain,
} from "../types/governance";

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
    const res = await fetch(`${BASE_URL}/api/v1${path}`, {
      ...init,
      headers,
    });
    if (!res.ok) {
      const text = await res.text();
      throw new ApiClientError(res.status, text || `HTTP ${res.status}`);
    }
    return (await res.json()) as T;
  }

  
  return {
    
    listApis: async (): Promise<ApiSummary[]> => {
      const response = await request<{
        items: Array<{
          apiId: string;
          apiName: string;
          provider: string;
          latestApprovedVersion: string;
          latestApprovedHash: string;
        }>;
      }>("/apis?offset=0&limit=100");

      return response.items.map((api) => ({
        apiId: api.apiId,
        slug: api.apiName,
        providerAddress: api.provider,
        currentBaselineVersion: Number(api.latestApprovedVersion),
        currentBaselineHash: api.latestApprovedHash,
        compatibilityPolicy: "BACKWARD",
      }));
    },

    
listProposals: async (
  apiId?: string
): Promise<ProposalItem[]> => {

  const apis = apiId
    ? [{ apiId }]
    : await (async () => {
        const allApis: Array<{ apiId: string }> = [];
        let offset = 0;
        const limit = 100;

        while (true) {
          const page = await request<{
            items: Array<{ apiId: string }>;
            pagination: { total: number };
          }>(`/apis?offset=${offset}&limit=${limit}`);

          allApis.push(...page.items);
          offset += page.items.length;

          if (offset >= page.pagination.total) break;
          if (page.items.length === 0) {
            throw new Error(
              "Paginazione API incompleta."
            );
          }
        }

        return allApis;
      })();

  const proposals: ProposalItem[] = [];

  for (const api of apis) {
    let offset = 0;
    const limit = 100;

    while (true) {
      const response = await request<{
        items: Array<{
          proposalId: string;
          apiId: string;
          candidateVersion: string;
          openApiHash: string;
          state: "Pending" | "Approved" | "Rejected";
          deadline: string;
        }>;
        pagination: {
          total: number;
        };
      }>(
        `/apis/${encodeURIComponent(api.apiId)}` +
        `/proposals?offset=${offset}&limit=${limit}`
      );

      proposals.push(
        ...response.items.map((proposal) => ({
          proposalId: proposal.proposalId,
          apiId: proposal.apiId,
          candidateVersion: Number(
            proposal.candidateVersion
          ),
          specHash: proposal.openApiHash,
          status: proposal.state,
          deadlineEpoch:
            proposal.deadline === "0"
              ? undefined
              : Number(proposal.deadline),
        }))
      );

      offset += response.items.length;

      if (offset >= response.pagination.total) break;
      if (response.items.length === 0) {
        throw new Error(
          `Paginazione proposte incompleta per ${api.apiId}`
        );
      }
    }
  }

  return proposals.sort(
    (a, b) =>
      BigInt(a.proposalId) > BigInt(b.proposalId)
        ? -1
        : BigInt(a.proposalId) < BigInt(b.proposalId)
          ? 1
          : 0
  );
},
  
  analyzeSpec: async (
    apiId: string,
    specJson: string,
    candidateVersion: number
  ): Promise<
    SignedCompatibilityReport
  > => {
    // 1. Preparazione della specifica candidata
    const formData = new FormData();

    formData.append(
      "candidateVersion",
      String(candidateVersion)
    );

    formData.append(
      "file",
      new Blob([specJson], {
        type: "application/json",
      }),
      "candidate.json"
    );

  // 2. Esecuzione del Compatibility Check
  const analysisResponse = await request<{
  analysisId: string;
  attestation: NotaryAttestation;
  domain: AttestationDomain;
  signature: string;
  analysis: {
    status: "COMPATIBLE" | "REQUIRES_REVIEW";
    hasBreaking: boolean;
  };
}>(
  `/apis/${encodeURIComponent(apiId)}/analyses`,
  {
    method: "POST",
    headers: {
      "Idempotency-Key": crypto.randomUUID(),
    },
    body: formData,
  }
);

  // 3. Recupero del report dettagliato
    const detailedReport = await request<{
      identity: {
        apiId: string;
        reportVersion: string;
      };
      analysis: {
        status: "COMPATIBLE" | "REQUIRES_REVIEW";
        hasBreaking: boolean;
      };
      changes: Array<{
        ruleId: string;
        classification:
          | "BREAKING"
          | "NON_BREAKING"
          | "UNKNOWN";
        type: "added" | "removed" | "modified";
        location: string;
        description: string;
        requiresReview: boolean;
      }>;
    }>(
      `/analyses/${encodeURIComponent(
        analysisResponse.analysisId
      )}/report`
    );

  // 4. Controllo della corrispondenza tra analisi e report
    if (
      detailedReport.identity.apiId.toLowerCase() !==
      analysisResponse.attestation.apiId.toLowerCase()
    ) {
      throw new Error(
        "Il report restituito non corrisponde all'API analizzata."
      );
    }

  // 5. Conversione delle modifiche per il frontend
  const issues: CompatibilityIssue[] =
    detailedReport.changes.map((change) => ({
      ruleId: change.ruleId,
      severity: change.classification,
      type: change.type,
      path: change.location,
      message: change.description,
      requiresReview: change.requiresReview,
    }));

  // 6. Risultato restituito al ProviderPanel
  
  return {
    apiId: analysisResponse.attestation.apiId,
    targetVersion: Number(
      analysisResponse.attestation.candidateVersion
    ),
    reportHash: analysisResponse.attestation.reportHash,
    hasBreaking: analysisResponse.analysis.hasBreaking,
    requiresReview:
      analysisResponse.analysis.status ===
      "REQUIRES_REVIEW",
    issues,
    attestation: analysisResponse.attestation,
    domain: analysisResponse.domain,
    signature: analysisResponse.signature,
  };
}
  }
}
