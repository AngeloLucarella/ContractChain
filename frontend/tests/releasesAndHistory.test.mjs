import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

test("ReleasesPanel renders history table, prUrl and notificationStatus fields", () => {
  const filePath = path.resolve("src/components/ReleasesPanel.tsx");
  const source = fs.readFileSync(filePath, "utf8");

  assert.match(source, /Storico Proposte, PR & Notifiche/);
  assert.match(source, /item\.prUrl/);
  assert.match(source, /item\.notificationStatus/);
  assert.match(source, /isReleaseAuthorized/);
});

test("App passes proposals to ReleasesPanel for historical view", () => {
  const appPath = path.resolve("src/App.tsx");
  const source = fs.readFileSync(appPath, "utf8");

  assert.match(source, /<ReleasesPanel proposals=\{proposals\} \/>/);
});