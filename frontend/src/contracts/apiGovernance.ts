import type { Address } from "viem";

export const GOVERNANCE_ADDRESS = (import.meta.env.VITE_GOVERNANCE_ADDRESS || "") as Address;

export const API_GOVERNANCE_ABI = [
  {
    type: "function",
    name: "computeApiId",
    stateMutability: "pure",
    inputs: [
      { name: "provider", type: "address" },
      { name: "apiName", type: "string" },
    ],
    outputs: [{ name: "", type: "bytes32" }],
  },
  {
    type: "function",
    name: "registerBaseline",
    stateMutability: "nonpayable",
    inputs: [
      { name: "provider", type: "address" },
      { name: "apiName", type: "string" },
      { name: "baselineHash", type: "bytes32" },
    ],
    outputs: [{ name: "apiId", type: "bytes32" }],
  },
  {
    type: "function",
    name: "createProposal",
    stateMutability: "nonpayable",
    inputs: [
      {
        name: "attestation",
        type: "tuple",
        components: [
          { name: "apiId", type: "bytes32" },
          { name: "provider", type: "address" },
          { name: "baselineVersion", type: "uint256" },
          { name: "baselineHash", type: "bytes32" },
          { name: "candidateVersion", type: "uint256" },
          { name: "openApiHash", type: "bytes32" },
          { name: "reportHash", type: "bytes32" },
          { name: "hasBreaking", type: "bool" },
          { name: "strategyId", type: "bytes32" },
          { name: "policyVersion", type: "uint256" },
          { name: "nonce", type: "bytes32" },
          { name: "expiresAt", type: "uint256" },
        ],
      },
      { name: "signature", type: "bytes" },
    ],
    outputs: [
      { name: "proposalId", type: "uint256" },
    ],
  },
  {
    type: "function",
    name: "submitObjection",
    stateMutability: "nonpayable",
    inputs: [{ name: "proposalId", type: "uint256" }],
    outputs: [],
  },
  {
    type: "function",
    name: "finalizeProposal",
    stateMutability: "nonpayable",
    inputs: [{ name: "proposalId", type: "uint256" }],
    outputs: [],
  },
  {
    type: "function",
    name: "setCompatibilityPolicy",
    stateMutability: "nonpayable",
    inputs: [{ name: "newStrategyId", type: "bytes32" }],
    outputs: [],
  },
  {
    type: "function",
    name: "rotateNotary",
    stateMutability: "nonpayable",
    inputs: [{ name: "newKey", type: "address" }],
    outputs: [],
  },
  {
    type: "function",
    name: "revokeActiveNotary",
    stateMutability: "nonpayable",
    inputs: [],
    outputs: [],
  },
  {
    type: "function",
    name: "isReleaseAuthorized",
    stateMutability: "view",
    inputs: [
      { name: "apiId", type: "bytes32" },
      { name: "version", type: "uint256" },
      { name: "specHash", type: "bytes32" },
    ],
    outputs: [{ name: "", type: "bool" }],
  },
] as const;
