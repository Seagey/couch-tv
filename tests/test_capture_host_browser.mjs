// Real bridge handlers + controlled TV adapter + real browser. No real TV, pairing or network discovery.
import { createRequire } from "node:module";
import { spawn } from "node:child_process";
import readline from "node:readline";
import path from "node:path";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"));
const { chromium } = require("playwright");
const jsQR = require("jsqr");
const python = process.env.COUCHTV_PYTHON || path.join(ROOT, ".venv", process.platform === "win32" ? "Scripts" : "bin", process.platform === "win32" ? "python.exe" : "python");
const child = spawn(python, [path.join(ROOT, "tests", "capture_standin.py")], {
  cwd: ROOT, env: { ...process.env, PYTHONUTF8: "1", COUCHTV_REAL_TV: "0" }, stdio: ["ignore", "pipe", "pipe"],
});
let diagnostics = "", browser;
child.stderr.on("data", (chunk) => { diagnostics += chunk; });
let checks = 0;
const check = (condition, label) => { assert.ok(condition, label); checks++; };
try {
  const port = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Capture fixture did not become ready: " + diagnostics)), 30000);
    const lines = readline.createInterface({ input: child.stdout });
    lines.on("line", (line) => { if (/^PORT \d+$/.test(line)) { clearTimeout(timer); resolve(Number(line.split(" ")[1])); } });
    child.once("exit", (code) => { clearTimeout(timer); reject(new Error(`Capture fixture exited ${code}: ${diagnostics}`)); });
  });
  const BASE = `http://127.0.0.1:${port}`;
  const KEY = "capture-test-owner-key";
  async function api(route, method = "GET", body, auth = `Bearer ${KEY}`) {
    const response = await fetch(BASE + route, {
      method, headers: { authorization: auth, ...(body === undefined ? {} : { "content-type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: response.status, data: await response.json() };
  }
  check((await api("/api/captures?tv=lounge")).status === 200, "real host is ready");
  browser = await chromium.launch();
  const owner = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
  await owner.addInitScript((key) => localStorage.setItem("couchtv.key", key), KEY);
  const page = await owner.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(`${BASE}/capture?tv=bedroom`);
  await page.locator("#take:enabled").waitFor();
  let state = await api("/__capture_test/state");
  check(state.data.calls.bedroom === 0 && state.data.calls.lounge === 0, "opening real page never captures");
  await page.click("#take");
  await page.waitForFunction(() => document.getElementById("image").naturalWidth === 960);
  const pixels = await page.locator("#image").evaluate((image) => {
    const canvas = document.createElement("canvas"); canvas.width = canvas.height = 1;
    const ctx = canvas.getContext("2d"); ctx.drawImage(image, 0, 0); return [...ctx.getImageData(0, 0, 1, 1).data];
  });
  check(pixels[0] === 48 && pixels[1] === 80 && pixels[2] === 144, "image bytes come from selected bedroom TV");
  state = await api("/__capture_test/state");
  check(state.data.calls.bedroom === 1 && state.data.calls.lounge === 0, "selected TV captured once; default TV left alone");
  const pending = (await api("/api/captures?tv=bedroom")).data.capture;
  for (const display of [
    { locale: "en-AU", width: 1920, height: 1080, file: "capture-real-tv.png", singleLine: true },
    { locale: "he-IL", width: 1920, height: 1080, file: "capture-real-tv-rtl.png", singleLine: true },
    { locale: "de-DE", width: 1920, height: 1080, file: "capture-real-tv-de.png" },
    { locale: "en-AU", width: 1280, height: 720, file: "capture-real-tv-720.png" },
  ]) {
    const tvContext = await browser.newContext({ viewport: { width: display.width, height: display.height }, locale: display.locale });
    await tvContext.addInitScript((key) => localStorage.setItem("couchtv.key", key), KEY);
    const tvPage = await tvContext.newPage();
    tvPage.on("pageerror", (e) => errors.push(e.message));
    await tvPage.goto(`${BASE}/capture?tv=bedroom&tvui=1`);
    await tvPage.waitForFunction(() => document.getElementById("image").naturalWidth === 960);
    const layout = await tvPage.evaluate(() => {
      const rect = (node) => {
        if (!node) return null;
        const r = node.getBoundingClientRect();
        return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
      };
      const image = document.getElementById("image"), box = rect(image);
      const scale = Math.min(box.width / image.naturalWidth, box.height / image.naturalHeight);
      return {
        image: box, drawnWidth: image.naturalWidth * scale, drawnHeight: image.naturalHeight * scale,
        fit: getComputedStyle(image).objectFit, preview: rect(document.querySelector(".preview")),
        qr: rect(document.getElementById("qr")), done: rect(document.getElementById("done")),
        summary: rect(document.querySelector(".delete-summary")), label: rect(document.querySelector(".delete-choice span")),
        explanation: rect(document.querySelector('[data-word="capture_delete_help"]')),
        width: innerWidth, height: innerHeight, scrollWidth: document.documentElement.scrollWidth,
        scrollHeight: document.documentElement.scrollHeight,
      };
    });
    const label = `${display.locale} ${display.width}x${display.height}`;
    console.log(`${label}: rendered screenshot ${Math.round(layout.drawnWidth)}x${Math.round(layout.drawnHeight)}`);
    check(layout.fit === "contain" && layout.drawnHeight >= (display.height === 1080 ? 600 : 240), label + ": the uncropped screenshot uses the available TV height: " + JSON.stringify(layout));
    check(layout.image.left >= 16 && layout.image.right <= layout.width - 16, label + ": the screenshot keeps safe screen margins");
    check(layout.qr.top >= layout.preview.bottom && layout.qr.bottom <= layout.height, label + ": the QR sits below, not beside or over, the enlarged screenshot");
    check(layout.summary && layout.summary.top < layout.qr.bottom && layout.summary.bottom > layout.qr.top, label + ": deletion details share the compact footer with the QR");
    check(Math.abs(layout.done.left + layout.done.width / 2 - layout.width / 2) <= 1 && layout.done.bottom <= layout.height, label + ": Done stays centered and on screen");
    check(layout.scrollWidth <= layout.width && layout.scrollHeight <= layout.height, label + ": controls and privacy text fit without scrolling or clipping");
    if (display.singleLine) {
      check(layout.label.height <= 28 && layout.explanation.height <= 28 && Math.abs(layout.label.top - layout.explanation.top) <= 4, label + ": deletion choice and explanation fit on one readable line");
    }
    if (display.locale === "en-AU" && display.height === 1080) {
      check(await tvPage.locator("h1").textContent() === "TV screenshot" && await tvPage.locator("#done").textContent() === "Done", "the primary TV preview is in English");
      const pixels = await tvPage.locator("#qr svg").evaluate(async (svg) => {
        const size = svg.getBoundingClientRect(), image = new Image();
        image.src = "data:image/svg+xml;base64," + btoa(new XMLSerializer().serializeToString(svg));
        await image.decode();
        const canvas = document.createElement("canvas");
        canvas.width = Math.round(size.width) + 16; canvas.height = Math.round(size.height) + 16;
        const ctx = canvas.getContext("2d"); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(image, 8, 8, size.width, size.height);
        return { data: Array.from(ctx.getImageData(0, 0, canvas.width, canvas.height).data), width: canvas.width, height: canvas.height };
      });
      check(!!jsQR(Uint8ClampedArray.from(pixels.data), pixels.width, pixels.height), "the compact footer QR decodes at its displayed size");
    }
    await tvPage.screenshot({ path: path.join(ROOT, ".local", display.file) });
    await tvContext.close();
  }
  const link = new URL(pending.share_url);
  const token = new URLSearchParams(link.hash.slice(1)).get("share");
  const scoped = `Capture ${token}`;
  check((await api("/api/captures?tv=bedroom", "GET", undefined, scoped)).status === 401, "image link cannot enumerate owner state");
  check((await api("/api/captures?tv=bedroom", "POST", { action: "capture" }, scoped)).status === 401, "image link cannot take another picture");
  const receiverContext = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const receiver = await receiverContext.newPage();
  await receiver.goto(pending.share_url);
  await receiver.waitForFunction(() => document.getElementById("image").naturalWidth === 960);
  check(await receiver.locator("#owner").isHidden(), "unpaired receiver gets only the existing picture");
  await receiver.screenshot({ path: path.join(ROOT, ".local", "capture-real-phone.png"), fullPage: true });
  const downloadWait = page.waitForEvent("download");
  await page.click("#download");
  const download = await downloadWait;
  check(download.suggestedFilename().endsWith(".png"), "real host image can be downloaded");
  check((await api(`/api/captures/${pending.id}?tv=bedroom`)).status === 200, "download did not delete host image");
  await receiver.click("#done");
  await receiver.locator("#result").waitFor({ state: "hidden" });
  check((await api(`/api/captures/${pending.id}?tv=bedroom`)).status === 404, "explicit Done deletes through real handlers");
  check((await api(`/api/captures/${pending.id}?tv=bedroom`, "GET", undefined, scoped)).status === 404, "old image-only link is revoked");
  const retained = (await api("/api/captures?tv=bedroom", "POST", { action: "capture" })).data.capture;
  await api("/__capture_test/failure", "POST", { tv: "bedroom", enabled: true });
  await api("/api/captures?tv=bedroom", "POST", { action: "arm", countdown: 10, replace: retained.id, preview_on_tv: false });
  await api("/__capture_test/advance", "POST", { seconds: 10 });
  await api("/__capture_test/failure", "POST", { tv: "bedroom", enabled: false });
  const recovery = await owner.newPage();
  recovery.on("pageerror", (e) => errors.push(e.message));
  await recovery.goto(`${BASE}/capture?tv=bedroom`);
  await recovery.locator("#error:not([hidden])").waitFor();
  check(await recovery.locator("#owner").isVisible() && await recovery.locator("#take").isEnabled(), "reopening after a failed countdown exposes retry controls");
  await recovery.waitForFunction(() => document.getElementById("image").naturalWidth === 960);
  const failed = (await api("/api/captures?tv=bedroom")).data;
  check(failed.capture.id === retained.id && failed.capture.expires_at === retained.expires_at && failed.capture.share_url === retained.share_url, "a failed replacement keeps the exact previous picture, link and original expiry discoverable");
  check(await recovery.locator("#error").textContent() === "The screenshot failed.", "the visible background error uses its translated error key");
  const callsBeforeRetry = (await api("/__capture_test/state")).data.calls.bedroom;
  recovery.once("dialog", dialog => dialog.accept());
  await recovery.click("#take");
  await recovery.waitForFunction(previous => document.getElementById("download").download !== `couch-tv-${previous}.png` && document.getElementById("error").hidden, retained.id);
  const retried = (await api("/api/captures?tv=bedroom")).data.capture;
  check(retried.id !== retained.id && (await api("/__capture_test/state")).data.calls.bedroom === callsBeforeRetry + 1, "the recovered viewer can confirm and capture a replacement exactly once");
  await api(`/api/captures/${retried.id}/finish?tv=bedroom`, "POST", {});
  await recovery.close();
  await api("/api/captures?tv=lounge", "POST", { action: "arm", countdown: 10 });
  await api("/__capture_test/advance", "POST", { seconds: 9 });
  check((await api("/__capture_test/state")).data.calls.lounge === 0, "countdown does not fire early");
  await api("/__capture_test/advance", "POST", { seconds: 1 });
  check((await api("/__capture_test/state")).data.calls.lounge === 1, "host countdown fires without the home page");
  const timed = (await api("/api/captures?tv=lounge")).data.capture;
  await api(`/api/captures/${timed.id}/finish?tv=lounge`, "POST", {});
  await api("/api/captures?tv=lounge", "POST", { action: "arm", countdown: 10 });
  await api("/api/captures?tv=lounge", "POST", { action: "cancel" });
  await api("/__capture_test/advance", "POST", { seconds: 20 });
  check((await api("/__capture_test/state")).data.calls.lounge === 1, "canceled timer never captures later");
  await api("/api/captures?tv=lounge", "POST", { action: "arm", countdown: 0 });
  await api("/__capture_test/advance", "POST", { seconds: 120 });
  check((await api("/api/captures?tv=lounge")).data.armed === null, "armed state expires after two minutes");
  const fresh = (await api("/api/captures?tv=lounge", "POST", { action: "capture" })).data.capture;
  await api("/__capture_test/advance", "POST", { seconds: 900 });
  check((await api(`/api/captures/${fresh.id}?tv=lounge`)).status === 404, "15-minute expiry removes real host picture");
  check(errors.length === 0, "real page has no browser errors: " + errors.join("; "));
  await receiverContext.close();
  console.log(`Real capture host browser tests passed (${checks} checks).`);
} finally {
  if (browser) await browser.close();
  child.kill();
}
