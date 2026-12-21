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
  path: string;
  message: string;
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
