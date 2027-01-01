// Exercise the launcher's five-second poll and the same handler used for session events.
const assert = require("node:assert/strict");
const vm = require("node:vm");
const source = require("node:fs").readFileSync(require.resolve("../tv-home/web/app.js"), "utf8");
let raw, hidden = false;
const requests = [];
const ctx = {
  TV: { spotifyState: () => raw, musicPlaying: on => requests.push(on) },
  SPOTIFY: { enabled: true }, covered: () => hidden, spotifyWorks: () => true,
  localArt: () => null, music: null, ambientOn: () => false,
  refreshAudioOutput() {}, npSoon() {}, renderAmbientMusic() {}, musicPopFeed() {}, musicPopAuto() {},
  renderNp() {}, zone: "grid"
};
const start = source.indexOf("  function musicScreenPower(");
vm.runInNewContext(source.slice(start, source.indexOf("\n  }", source.indexOf("  function refreshSpotify(", start)) + 4), ctx);
function poll(state, expected) {
  raw = state;
  ctx.refreshSpotify();
  assert.deepEqual(requests.splice(0), [expected]);
}
const song = { available: true, app_name: "Spotify", title: "Track", state: "playing" };
const playing = JSON.stringify(song);
poll(playing, true);
poll(playing, true);
for (const state of ["paused", "stopped", "buffering"]) {
  ctx.handleSpotifyState({ ...song, state }, true);
  assert.deepEqual(requests.splice(0), [false]);
}
poll(JSON.stringify({ available: false }), false);
poll("", false);
poll("invalid", false);
hidden = true;
poll(playing, false);
hidden = false;
ctx.SPOTIFY.enabled = false;
poll(playing, false);
ctx.SPOTIFY.enabled = true;
delete ctx.TV.musicPlaying;
ctx.refreshSpotify();
assert.equal(ctx.music.state, "playing");
