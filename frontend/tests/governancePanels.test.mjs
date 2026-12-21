import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

test("ProviderPanel includes OpenAPI file upload and createProposal writeContract", () => {
  const src = readFileSync(resolve("src/components/ProviderPanel.tsx"), "utf8");
  assert.match(src, /accept="\.json,\.yaml,\.yml"/);
  assert.match(src, /functionName:\s*"createProposal"/);
});

test("ConsumerProposalsPanel renders deadline formatting and objection/finalize actions", () => {
  const src = readFileSync(resolve("src/components/ConsumerProposalsPanel.tsx"), "utf8");
  assert.match(src, /formatDeadline/);
  assert.match(src, /functionName,\s*args:\s*\[parsedId\]/);
});

test("ReleasesPanel reads isReleaseAuthorized via useReadContract", () => {
  const src = readFileSync(resolve("src/components/ReleasesPanel.tsx"), "utf8");
  assert.match(src, /useReadContract/);
  assert.match(src, /functionName:\s*"isReleaseAuthorized"/);
});
