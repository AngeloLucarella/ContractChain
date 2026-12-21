import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "..");

test("AdminPanel includes registerBaseline, setCompatibilityPolicy and rotateNotary actions", () => {
  const src = fs.readFileSync(path.join(root, "src/components/AdminPanel.tsx"), "utf8");
  assert.match(src, /registerBaseline/);
  assert.match(src, /setCompatibilityPolicy/);
  assert.match(src, /rotateNotary/);
});

test("WalletBar handles network switching via useSwitchChain and identity match", () => {
  const src = fs.readFileSync(path.join(root, "src/components/WalletBar.tsx"), "utf8");
  assert.match(src, /useSwitchChain/);
  assert.match(src, /switchChain\(/);
  assert.match(src, /isWalletIdentityMatch/);
});

test("wagmi config defines hardhat, sepolia and injected connector", () => {
  const src = fs.readFileSync(path.join(root, "src/config/wagmi.ts"), "utf8");
  assert.match(src, /createConfig/);
  assert.match(src, /hardhat/);
  assert.match(src, /sepolia/);
  assert.match(src, /injected\(\)/);
});