import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("../on-tv/scripts/emulator-test.mjs", import.meta.url));
for (const [serial, base] of [
  ["192.0.2.10:5555", "http://127.0.0.1:15400"],
  ["emulator-not-a-serial", "http://127.0.0.1:15400"],
  ["emulator-5554", "http://192.0.2.10:5400"],
  ["emulator-5554", "http://localhost.example:15400"],
  ["emulator-5554", "http://secret@127.0.0.1:15400"]
]) {
  const result = spawnSync(process.execPath, [script], {
    env: { ...process.env, SERIAL: serial, BASE: base, ADB: "must-not-be-called" }, encoding: "utf8", timeout: 5000
  });
  assert.equal(result.status, 2, result.stderr);
  assert.match(result.stderr, /Refusing:/);
  assert.doesNotMatch(result.stderr, /ENOENT/);
}
console.log("5 emulator target guards passed without ADB or a network connection.");
