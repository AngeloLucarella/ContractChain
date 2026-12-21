import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const source = readFileSync(resolve("src/lib/txFeedback.ts"), "utf8");

test("txFeedback exports formatTxError and waitForReceiptWithFeedback", () => {
  assert.match(source, /export function formatTxError/);
  assert.match(source, /export async function waitForReceiptWithFeedback/);
});

test("txFeedback explicitly handles reverted receipts and BaseError shortMessage", () => {
  assert.match(source, /receipt\.status === "reverted"/);
  assert.match(source, /err instanceof BaseError/);
  assert.match(source, /err\.shortMessage/);
});
