import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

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
const temporary = fs.mkdtempSync(path.join(os.tmpdir(), "couchtv-guard-"));
try {
  const out = path.join(temporary, "new", "on-tv");
  const source = fs.readFileSync(script, "utf8");
  const begin = source.indexOf("const SERIAL =");
  const end = source.indexOf("function record(");
  assert.ok(begin >= 0 && end > begin);
  vm.runInNewContext(source.slice(begin, end).replaceAll("import.meta.url", JSON.stringify(new URL("../on-tv/scripts/emulator-test.mjs", import.meta.url).href)), {
    process: { env: { SERIAL: "emulator-5554", BASE: "http://127.0.0.1:15400", COUCHTV_TEST_OUTPUT: out } },
    path, URL, console, fileURLToPath, mkdirSync: fs.mkdirSync,
    execFileSync(binary, args) {
      assert.equal(args.join(" "), "-s emulator-5554 shell getprop ro.kernel.qemu");
      return "1";
    }
  });
  assert.ok(fs.statSync(out).isDirectory(), "a fresh custom output directory exists before the journey starts");
} finally {
  fs.rmSync(temporary, { recursive: true, force: true });
}
console.log("5 emulator target guards and custom output creation passed without ADB or a network connection.");
