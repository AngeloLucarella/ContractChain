export type RoleView = "admin" | "provider" | "consumer" | "releases";

export type ProposalStatus = "Pending" | "Approved" | "Rejected" | "Expired";

export interface ApiSummary {
  apiId: string;
  slug: string;
  providerAddress: string;
  currentBaselineVersion: number;
  compatibilityPolicy: "BACKWARD" | "STRICT";
}

export interface CompatibilityIssue {
  ruleId: string;
  severity: "BREAKING" | "NON_BREAKING" | "UNKNOWN";
  type: "added" | "removed" | "modified";
  path: string;
  message: string;
  requiresReview: boolean;
}

export interface CompatibilityReport {
  apiId: string;
  targetVersion: number;
  reportHash: string;
  hasBreaking: boolean;
  requiresReview: boolean;
  issues: CompatibilityIssue[];
}

export interface ProposalItem {
  proposalId: string;
  apiId: string;
  candidateVersion: number;
  specHash: string;
  status: ProposalStatus;
  deadlineEpoch?: number;
  prUrl?: string;
  notificationStatus?: string;
}

export interface NotaryAttestation {
  apiId: string;
  provider: string;
  baselineVersion: string;
  baselineHash: string;
  candidateVersion: string;
  openApiHash: string;
  reportHash: string;
  hasBreaking: boolean;
  strategyId: string;
  policyVersion: string;
  nonce: string;
  expiresAt: string;
}

export interface AttestationDomain {
  name: "ContractChain";
  version: "1";
  chainId: string;
  verifyingContract: string;
}

export interface SignedCompatibilityReport
  extends CompatibilityReport {
  attestation: NotaryAttestation;
  domain: AttestationDomain;
  signature: string;
}
