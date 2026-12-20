// The waveform's bars only animate where they can be seen (#402). A Couch TV Studio design with its own
// background draws over the whole home, so the home's waveform sat behind it and kept animating.
// Run: node tests/test_waveform_hidden.mjs
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
const app = fs.readFileSync(path.join(ROOT, "tv-home/web/app.js"), "utf8").replace(/\r\n/g, "\n");
const css = fs.readFileSync(path.join(ROOT, "tv-home/web/app.css"), "utf8").replace(/\r\n/g, "\n");

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };

ok(/html\.waveform-on \.amb-wave \{ display: flex; \}/.test(css), "the bars only show while waveform-on is set");
ok(/function waveformSeen\(\)/.test(app), "waveformSeen says whether the bars can be seen");
const seen = app.split("function waveformSeen()")[1].split("\n  }")[0];
ok(/CouchDesign\.on\(\)/.test(seen), "a design on the home is looked at");
ok(/u && u\.background/.test(seen), "a design with its own background hides them");

const toggle = app.split('classList.toggle("waveform-on"')[1].split("\n")[0];
ok(/waveformSeen\(\)/.test(toggle), "waveform-on asks waveformSeen");

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
