// Send straight to the TV (3 Dec 2026): Setup's "look in the inbox now" reaches the page as tv.checkInboxNow, and the look
// is allowed for the "setup" reason. Wiring checks on the source (no TV, no browser).
const fs = require("fs");
const path = require("path");
const app = fs.readFileSync(path.join(__dirname, "../tv-home/web/app.js"), "utf8");
const kt = fs.readFileSync(path.join(__dirname, "../tv-home/android/app/src/main/java/app/couchtv/launcher/FromComputer.kt"), "utf8");
const main = fs.readFileSync(path.join(__dirname, "../tv-home/android/app/src/main/java/app/couchtv/launcher/MainActivity.kt"), "utf8");
let bad = 0;
function ok(c, m) { if (!c) { bad++; console.log("FAIL: " + m); } }
ok(/why === "setup"/.test(app), "inboxAsk goes for the setup reason");
ok(/checkInboxNow: function \(\) \{[^}]*inboxAsk\("setup"\)/.test(app), "tv.checkInboxNow asks with setup");
ok(/check_inbox/.test(kt) && /couchtv-check asked/.test(kt) && /couchtv-check queued/.test(kt), "SetupLink answers asked or queued");
ok(/checkPending/.test(main) && /fun checkInboxPending\(\)/.test(main), "a cold start keeps the ask for the page");
ok(/TV\.checkInboxPending\(\)/.test(app), "the page takes a kept ask when it is ready");
ok(/!i\.hasExtra\("account_link"\)/.test(kt), "check_inbox never rides with a link");
ok(/fun checkInbox\(\)/.test(main) && /tv\.checkInboxNow/.test(main), "MainActivity hands it to the page");
// polling stays off: the only timers are the existing ones
ok(!/setInterval\([^)]*inboxAsk/.test(app), "no polling timer for the inbox");
if (bad) { console.log(bad + " failed"); process.exit(1); }
console.log("check inbox now tests: all passed");
