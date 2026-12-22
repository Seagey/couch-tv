// The shared screenshot page: retrieval is not capture, sharing is not deletion, and QR access is image-only.
// COUCHTV_PLAYWRIGHT=<folder with node_modules/playwright and jsqr> node tests/test_capture_browser.mjs
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"));
const { chromium } = require("playwright");
const jsQR = require("jsqr");
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV7sAAAAASUVORK5CYII=", "base64");
const KEY = "capture-test-owner-key";
let image = null, sequence = 0, posts = [], requests = [], deadline = null, hostFailure = null, shareBase = null;
const metadata = (base, owner) => image && ({
  ...image, ...(owner ? { share_url: `${shareBase || base}/capture#capture=${image.id}&share=${image.nonce}&tv=lounge` } : {}),
  nonce: undefined,
});
const server = http.createServer(async (req, res) => {
  const u = new URL(req.url, "http://127.0.0.1");
  const base = `http://${req.headers.host}`;
  const json = (status, data) => { res.writeHead(status, { "content-type": "application/json", "cache-control": "no-store" }); res.end(JSON.stringify(data)); };
  if (u.pathname === "/capture" || u.pathname.startsWith("/tv/")) {
    const name = u.pathname === "/capture" ? "capture.html" : u.pathname.slice(4);
    if (!/^(capture\.(html|js|css)|buttons\.css|qr\.js|i18n\.js)$/.test(name)) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { "content-type": name.endsWith(".js") ? "text/javascript" : name.endsWith(".css") ? "text/css" : "text/html" });
    res.end(fs.readFileSync(path.join(ROOT, "tv-home", "web", name))); return;
  }
  if (!u.pathname.startsWith("/api/captures")) { json(404, { ok: false }); return; }
  requests.push([req.method, u.pathname, req.headers.authorization]);
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  const body = chunks.length ? JSON.parse(Buffer.concat(chunks).toString()) : {};
  const owner = req.headers.authorization === `Bearer ${KEY}`;
  const valid = image && u.pathname.startsWith(`/api/captures/${image.id}`) && req.headers.authorization === `Capture ${image.nonce}`;
  if (!owner && !valid) { json(401, { ok: false, error: "Not authorized" }); return; }
  if (image && image.expires_at <= Date.now()) image = null;
  if (req.method === "GET" && u.pathname === "/api/captures") {
    json(200, { ok: true, capabilities: { supported: true, ready: true }, capture: metadata(base, true), armed: deadline, last_error: hostFailure }); return;
  }
  if (req.method === "POST") posts.push([u.pathname, body]);
  if (req.method === "POST" && u.pathname === "/api/captures" && owner) {
    if (image && body.replace !== image.id) { json(409, { ok: false, error: "Confirm replacement" }); return; }
    if (body.action === "capture") {
      const now = Date.now();
      image = { id: `picture${++sequence}`, nonce: "scoped-image-token-" + sequence, created_at: now, expires_at: now + 900000, width: 1, height: 1, mime: "image/png" };
    } else if (body.action === "arm") deadline = { expires_at: Date.now() + 120000, due_at: body.countdown ? Date.now() + 10000 : null };
    else if (body.action === "cancel") deadline = null;
    json(200, { ok: true, capabilities: { supported: true, ready: true }, capture: metadata(base, true), armed: deadline }); return;
  }
  if (!image || !u.pathname.startsWith(`/api/captures/${image.id}`)) { json(404, { ok: false, error: "Screenshot expired or deleted" }); return; }
  if (req.method === "POST" && u.pathname.endsWith("/finish")) { image = null; json(200, { ok: true }); return; }
  if (u.pathname.endsWith("/image")) { res.writeHead(200, { "content-type": "image/png", "cache-control": "no-store" }); res.end(PNG); return; }
  json(200, { ok: true, capture: metadata(base, owner) });
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const BASE = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch();
let checks = 0;
const check = (condition, label) => { assert.ok(condition, label); checks++; };
const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
await context.addInitScript((key) => {
  localStorage.setItem("couchtv.key", key);
  Object.defineProperty(navigator, "canShare", { value: () => true, configurable: true });
  Object.defineProperty(navigator, "share", { value: () => Promise.reject(new DOMException("Canceled", "AbortError")), configurable: true });
}, KEY);
const page = await context.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
async function decodeQR(target) {
  const pixels = await target.locator("#qr svg").evaluate(async (svg) => {
    const img = new Image();
    img.src = "data:image/svg+xml;base64," + btoa(new XMLSerializer().serializeToString(svg));
    await img.decode();
    const canvas = document.createElement("canvas"); canvas.width = canvas.height = 600;
    const ctx = canvas.getContext("2d"); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, 600, 600);
    ctx.drawImage(img, 20, 20, 560, 560);
    return Array.from(ctx.getImageData(0, 0, 600, 600).data);
  });
  return jsQR(Uint8ClampedArray.from(pixels), 600, 600);
}
try {
  await page.goto(`${BASE}/capture?tv=lounge`);
  await page.locator("#take:enabled").waitFor();
  check(posts.length === 0, "loading preview must not capture");
  await page.click("#take");
  await page.locator("#result:not([hidden])").waitFor();
  await page.waitForFunction(() => document.getElementById("image").naturalWidth === 1);
  check(await page.isChecked("#delete"), "delete starts checked");
  check(await page.locator("#done").textContent() === "Done", "the checked delete option keeps a short Done label");
  const centered = async (target) => target.locator("#done").evaluate((button) => {
    const r = button.getBoundingClientRect(); return Math.abs(r.left + r.width / 2 - innerWidth / 2) <= 1;
  });
  check(await centered(page), "Done is centered on desktop");
  await page.evaluate(() => {
    document.documentElement.style.setProperty("--solid", "#204060");
    document.documentElement.style.setProperty("--on-solid", "#ffeeaa");
  });
  const themed = await page.locator("#done").evaluate((button) => {
    const s = getComputedStyle(button); return [s.backgroundColor, s.color];
  });
  check(themed[0] === "rgb(32, 64, 96)" && themed[1] === "rgb(255, 238, 170)", "Done honors inherited project/theme color variables");
  const decoded = await decodeQR(page);
  check(!!decoded, "QR is decodable");
  const link = decoded.data;
  check(link.includes("#capture=") && !link.includes(KEY), "QR grants image access, not owner key");
  for (const base of [`http://localhost:${server.address().port}`, "http://example.local:5400"]) {
    shareBase = base;
    await page.reload();
    await page.waitForFunction(() => document.getElementById("qr").children.length > 0 || !document.getElementById("error").hidden);
    check(await page.locator("#handoff").isVisible() && await page.locator("#error").isHidden(), "the authenticated host's configured sharing alias is accepted: " + base);
    check((await decodeQR(page)).data.startsWith(base + "/capture#"), "the QR preserves the configured sharing address: " + base);
  }
  for (const base of ["http://user:pass@example.local:5400", "file://", "http://example.local:5400/wrong"]) {
    shareBase = base;
    await page.reload();
    await page.locator("#error:not([hidden])").waitFor();
    check(await page.locator("#handoff").isHidden(), "unsafe credentials, protocol or path never produce a QR: " + base);
  }
  shareBase = null;
  await page.reload();
  await page.locator("#handoff:not([hidden])").waitFor();
  await page.click("#share");
  check(image !== null && posts.length === 1, "canceling share never deletes the image");
  const downloadWait = page.waitForEvent("download");
  await page.click("#download");
  const download = await downloadWait;
  const downloaded = fs.readFileSync(await download.path());
  check(downloaded.equals(PNG), "download is the captured PNG");
  check(image !== null && posts.length === 1, "downloading never deletes automatically");
  const receiverContext = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const receiver = await receiverContext.newPage();
  await receiver.goto(link);
  await receiver.locator("#result:not([hidden])").waitFor();
  check(await centered(receiver), "Done is centered on a phone");
  check(await receiver.evaluate(() => location.hash === ""), "capability is removed from visible URL");
  check(await receiver.locator("#owner").isHidden(), "image-only receiver gets no capture controls");
  check(requests.some(([method, route, auth]) => method === "GET" && route.endsWith("/image") && auth.startsWith("Capture ")), "fresh phone uses the scoped image capability");
  const requestsBeforeRestore = requests.length, postsBeforeRestore = posts.length;
  await receiver.evaluate(() => dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true })));
  check(await receiver.locator("#result").isHidden(), "leaving the cached receiver releases its visible image");
  await receiver.evaluate(() => dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })));
  await receiver.waitForFunction(() => !document.getElementById("result").hidden && document.getElementById("image").naturalWidth === 1, null, { timeout: 3000 });
  check(await receiver.locator("#owner").isHidden() && await receiver.evaluate(() => location.hash === ""), "a restored receiver keeps scoped access without exposing credentials or owner controls");
  check(posts.length === postsBeforeRestore && requests.slice(requestsBeforeRestore).some(([method, route, auth]) => method === "GET" && route.endsWith("/image") && auth.startsWith("Capture ")), "back-forward restoration retrieves the same image without capturing or deleting");
  await receiver.click("#done");
  await receiver.locator("#result").waitFor({ state: "hidden" });
  check(image === null, "explicit Done deletes that image");
  await receiverContext.close();
  await page.reload();
  await page.locator("#take:enabled").waitFor();
  await page.click("#take");
  await page.locator("#result:not([hidden])").waitFor();
  const original = image.id, before = posts.length;
  page.once("dialog", (dialog) => dialog.dismiss());
  await page.click("#take");
  check(image.id === original && posts.length === before, "canceled replacement retains old image");
  page.once("dialog", (dialog) => dialog.accept());
  await page.click("#take");
  await page.waitForFunction((previous) => document.getElementById("download").download !== `couch-tv-${previous}.png`, original);
  check(image.id !== original && posts.at(-1)[1].replace === original, "replacement confirms the exact old ID");
  await page.uncheck("#delete");
  check(await page.locator("#done").textContent() === "Done", "the unchecked delete option also keeps the Done label");
  await page.click("#done");
  check(image !== null && !posts.at(-1)[0].endsWith("/finish"), "unchecked Done keeps only the temporary host copy");
  const tvContext = await browser.newContext({ viewport: { width: 1920, height: 1080 }, locale: "he-IL" });
  await tvContext.addInitScript((key) => {
    localStorage.setItem("couchtv.key", key);
    window.captureCalls = [];
    window.CaptureNative = {
      key: () => key,
      captureNow: (replaceId) => window.captureCalls.push(["captureNow", replaceId]),
      armed: (until) => window.captureCalls.push(["armed", until]),
      leave: () => window.captureCalls.push(["leave"]),
      learnShortcut: () => {},
    };
  }, KEY);
  const tvPage = await tvContext.newPage();
  await tvPage.goto(`${BASE}/capture?tv=lounge&tvui=1`);
  await tvPage.locator("#result:not([hidden])").waitFor();
  check(await centered(tvPage), "Done is centered on the RTL TV layout");
  check(await tvPage.locator("#exports").isHidden(), "TV preview never offers a download into TV storage");
  const beforeNativeTake = posts.length, nativeReplacement = image.id;
  tvPage.once("dialog", (dialog) => dialog.dismiss());
  await tvPage.click("#take");
  check(await tvPage.evaluate(() => window.captureCalls.length === 0) && posts.length === beforeNativeTake, "canceling native Capture now does not dismiss or capture");
  tvPage.once("dialog", (dialog) => dialog.accept());
  await tvPage.click("#take");
  const nativeTake = await tvPage.evaluate(() => window.captureCalls);
  check(nativeTake.length === 1 && nativeTake[0][0] === "captureNow" && nativeTake[0][1] === nativeReplacement && posts.length === beforeNativeTake, "native Capture now forwards only the exact confirmed replacement ID, not an HTTP capture");
  await tvPage.evaluate(() => { window.captureCalls.length = 0; });
  await tvPage.locator("#delete").focus();
  await tvPage.keyboard.press("Enter");
  check(!(await tvPage.isChecked("#delete")), "the remote's OK key toggles the delete checkbox");
  await tvPage.locator("#take").focus();
  await tvPage.keyboard.press("ArrowLeft");
  check(await tvPage.evaluate(() => document.activeElement.id === "arm"), "TV left/right navigation follows RTL layout");
  tvPage.once("dialog", (dialog) => dialog.accept());
  await tvPage.click("#arm");
  await tvPage.waitForFunction(() => window.captureCalls.length >= 2);
  const nativeCalls = await tvPage.evaluate(() => window.captureCalls);
  check(nativeCalls.length === 2 && nativeCalls[0][0] === "armed" && nativeCalls[1][0] === "leave", "native arming is handed off before the viewer closes");
  check(nativeCalls[0][1] === deadline.expires_at, "native arming receives the host's exact expiry");
  await tvPage.screenshot({ path: path.join(ROOT, ".local", "capture-tv-rtl.png"), fullPage: true });
  await tvContext.close();
  hostFailure = "The background screenshot failed.";
  await page.reload();
  await page.locator("#error:not([hidden])").waitFor();
  check(await page.locator("#error").textContent() === hostFailure, "background host failures are surfaced instead of leaving the page waiting");
  hostFailure = null;
  await page.reload();
  await page.locator("#result:not([hidden])").waitFor();
  await page.screenshot({ path: path.join(ROOT, ".local", "capture-desktop.png"), fullPage: true });
  check(errors.length === 0, "no page errors: " + errors.join("; "));
  console.log(`Capture browser tests passed (${checks} checks).`);
} finally {
  await browser.close();
  await new Promise((resolve) => server.close(resolve));
}
