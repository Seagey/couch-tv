// The Keep watching row keeps the cards that did not change. Every return from an app used to make the whole row
// again: each picture went blank until the TV had decoded it again, and the cards' glass was drawn again (frost.js),
// which was seen as flicker. The row's own code from app.js runs here on a small stand-in page.
// Run: node tests/test_keep_watching_cards_stay.js
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

console.log('Running Keep watching cards stay tests...');
const source = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.js'), 'utf8').replace(/\r\n/g, '\n');
function part(from, to) {
  const a = source.indexOf(from), b = source.indexOf(to, a);
  assert(a >= 0 && b > a, 'app.js has ' + from.trim());
  return source.slice(a, b);
}

// ---------------- a stand-in page: elements with children, attributes and classes, and the row's HTML read into them ----------------
let made = 0;
function el(tag) {
  const attrs = {};
  const e = {
    tag, n: ++made, children: [], parentNode: null, textContent: '', style: {}, complete: tag === 'img', naturalWidth: tag === 'img' ? 352 : 0,
    setAttribute: (k, v) => { attrs[k] = String(v); }, getAttribute: (k) => (k in attrs ? attrs[k] : null), removeAttribute: (k) => { delete attrs[k]; },
    addEventListener: () => {},
    appendChild: (c) => e.insertBefore(c, null),
    insertBefore: (c, ref) => {
      if (c.parentNode) c.parentNode.removeChild(c);
      const i = ref ? e.children.indexOf(ref) : e.children.length;
      assert(i >= 0, 'the element to go before is in here');
      e.children.splice(i, 0, c); c.parentNode = e; return c;
    },
    removeChild: (c) => { const i = e.children.indexOf(c); assert(i >= 0, 'the element to take out is in here'); e.children.splice(i, 1); c.parentNode = null; return c; },
    replaceChild: (c, old) => { e.insertBefore(c, old); e.removeChild(old); return old; },
    all: () => e.children.reduce((a, c) => a.concat(c, c.all()), []),
    querySelector: (q) => {
      const m = /^(\w*)(?:\.([\w-]+))?(?:\[([\w-]+)="([^"]*)"\])?$/.exec(q);
      assert(m, 'a selector this page knows: ' + q);
      return e.all().find((c) => (!m[1] || c.tag === m[1]) && (!m[2] || c.classList.contains(m[2])) && (!m[3] || c.getAttribute(m[3]) === m[4])) || null;
    },
  };
  const list = () => (attrs.class || '').split(/\s+/).filter(Boolean);
  e.classList = {
    contains: (c) => list().includes(c),
    add: (c) => { if (!list().includes(c)) attrs.class = list().concat(c).join(' '); },
    remove: (c) => { attrs.class = list().filter((x) => x !== c).join(' '); },
    toggle: (c, on) => { if (on === undefined) on = !list().includes(c); e.classList[on ? 'add' : 'remove'](c); return on; },
  };
  Object.defineProperty(e, 'className', { get: () => attrs.class || '', set: (v) => { attrs.class = v; } });
  Object.defineProperty(e, 'src', { get: () => attrs.src || '', set: (v) => { attrs.src = v; } });
  Object.defineProperty(e, 'firstChild', { get: () => e.children[0] || null });
  Object.defineProperty(e, 'innerHTML', { set: (html) => {
    e.children.slice().forEach((c) => e.removeChild(c));
    let at = e;
    (html.match(/<[^>]+>|[^<]+/g) || []).forEach((bit) => {
      if (bit[0] !== '<') { at.textContent += bit; return; }
      if (bit[1] === '/') { at = at.parentNode; return; }
      const c = el(/^<(\w+)/.exec(bit)[1]);
      bit.replace(/([\w-]+)="([^"]*)"/g, (_, k, v) => { c.setAttribute(k, v); return ''; });
      at.appendChild(c);
      if (c.tag !== 'img') at = c;
    });
    assert.strictEqual(at, e, 'every tag is closed');
  } });
  return e;
}
const els = { shelf: el('div'), 'shelf-section': el('div'), 'shelf-title': el('div') };
const root = el('html'), probes = [];
const win = {};
const context = {
  console, window: win, setTimeout: () => 0, clearTimeout: () => {},
  Image: function () { probes.push(this); },
  document: { documentElement: Object.assign(root, { contains: () => true }), createElement: el },
  $: (id) => els[id], t: (k) => k, esc: (s) => String(s), slim: (u) => u, artFor: (u) => u,
  iconUrl: (pkg) => (pkg ? 'icon:' + pkg : null), appLogo: () => null, logoMark: () => '', subtitle: () => '', loopSub: () => '',
  guestModeOn: () => false, checkNewEpisodes: () => {}, renderPeople: () => {}, npVisible: () => false, npLiftFit: () => {}, splitRow: () => false,
  peopleCount: () => 1, whoIndex: () => 0, designHides: () => false, kept: () => null, keep: () => {},
  paintFocus: () => { context.painted++; }, painted: 0, posters: false,
  KEEP_MAX: 10, PEOPLE: [{ id: 'p1', name: 'A' }], who: 'p1', NOBODY: false, CARDS: [], SPOTIFY: {}, NIGHT: true, LOOP: false, KW_ON: true, SHELF_FOLLOW: false,
  zone: 'grid', g: 0, s: 0, shelfEls: [], gridItems: [], data: { shows: [], showsBy: { p1: [] }, videosBy: { p1: [] }, apps: [] },
};
vm.createContext(context);
vm.runInContext(part('  var ART_RETRY_MS', '  function glassSetting()'), context);
vm.runInContext(part('  var followPkg = null', '  // ---------------- custom cards'), context);
vm.runInContext(part('  var cardEls = []', '  function openCard('), context);
vm.runInContext(part('  function tileKey(html)', '  function cachePut('), context);
context.nightPosters = () => context.posters;

const show = (id, progress) => ({ id, title: 'Show ' + id, progress, backdrop: 'http://x/' + id + '.jpg', app: { package: 'com.app.' + id, name: 'App' } });
const draw = (shows) => { context.data.showsBy.p1 = shows; context.renderShelf(); const row = Array.from(context.shelfEls); if (row.length) same(row, els.shelf.children, 'the row and its list are the same cards'); return row; };
const nums = (cards) => Array.from(cards, (e) => e.n).join(' ');
const same = (a, b, m) => assert.strictEqual(nums(a), nums(b), m);
const art = (card) => card.querySelector('img[data-err="kwretry"]');

[['ncard', { NIGHT: true, LOOP: false, posters: false }], ['show', { NIGHT: true, LOOP: false, posters: true }], ['lcard', { NIGHT: true, LOOP: true, posters: false }]].forEach(([look, set]) => {
  Object.assign(context, set);
  const first = draw([show('a', 0.2), show('b', 0.4), show('c', 0.6)]);
  assert(first.every((c) => c.classList.contains(look)), look + ': the row is drawn');

  // back from an app with nothing new: not one card, picture or element is made
  const before = made;
  // (the cards' HTML is worked out again each time, so the shows are new objects as they are on a real refresh)
  same(draw([show('a', 0.2), show('b', 0.4), show('c', 0.6)]), first, look + ': the same cards');
  assert.strictEqual(made, before, look + ': nothing is made when nothing changed');

  // one show moved on: only its card is new, and it has the picture that was already in
  const bArt = art(first[1]);
  first[1].classList.add('focus');
  const moved = draw([show('a', 0.2), show('b', 0.5), show('c', 0.6)]);
  same([moved[0], moved[2]], [first[0], first[2]], look + ': the other cards stay');
  assert.notStrictEqual(moved[1], first[1], look + ': the card that changed is new');
  assert.strictEqual(art(moved[1]), bArt, look + ': with the picture it had');
  assert(moved[1].classList.contains('focus'), look + ': and the outline');

  // what was just watched goes first
  same(draw([show('c', 0.6), show('a', 0.2), show('b', 0.5)]), [moved[2], moved[0], moved[1]], look + ': a new order moves the cards');
  // one gone, one new
  const swap = draw([show('a', 0.2), show('d', 0.1), show('b', 0.5)]);
  same([swap[0], swap[2]], [moved[0], moved[1]], look + ': the cards still there stay');
  assert.strictEqual(swap[1].querySelector('b').textContent, 'Show d');

  // a picture that is not in yet is not carried over: the new card asks for its own
  art(swap[0]).complete = false;
  const late = draw([show('a', 0.3), show('d', 0.1), show('b', 0.5)]);
  assert.notStrictEqual(art(late[0]), art(swap[0]), look + ': a picture still on its way stays behind');

  // the card being removed (dismissShow shrinks it away) is never kept, even for the same show
  late[1].classList.add('collapsing');
  const back = draw([show('a', 0.3), show('d', 0.1), show('b', 0.5)]);
  assert(back[1] !== late[1] && !back[1].classList.contains('collapsing'), look + ': a card shrunk away is made again');

  // an app icon that did not come: its card is made again next time, with the picture it has
  back[2]._kw = 'again';   // what the page's error listener does
  const has = art(back[2]), icon = draw([show('a', 0.3), show('d', 0.1), show('b', 0.5)]);
  assert(icon[2] !== back[2] && art(icon[2]) === has, look + ': made again, same picture');

  // nobody has anything on the go, then something again
  draw([]);
  assert.strictEqual(els.shelf.children.filter((c) => c.classList.contains('tile')).length, 0, look + ': an empty row');
  assert.strictEqual(draw([show('a', 0.3)]).length, 1);
  draw([]);
});
assert(/if \(card\) card\._kw = "again";/.test(source), 'the error listener marks the card of an icon that did not come');

// ---------------- your own cards, after the shows ----------------
Object.assign(context, { LOOP: false, posters: false });
context.CARDS = [{ title: 'Pool', value: '27' }, { title: 'Bins', image: 'http://x/bin.png' }];
const withCards = draw([show('a', 0.2)]);
assert.strictEqual(withCards.length, 3);
same(draw([show('a', 0.2)]), withCards, 'cards that did not change stay');
same(draw([show('a', 0.2), show('b', 0.1)]).slice(2), withCards.slice(1), 'they stay last when a show comes in');
context.CARDS = [{ title: 'Pool', value: '28' }, context.CARDS[1]];
const next = draw([show('a', 0.2), show('b', 0.1)]);
assert(next[2] !== withCards[1] && next[3] === withCards[2], 'only the card that changed is made again');
next[3].querySelector('img').onerror();
assert(!next[3].querySelector('img'), 'a picture that does not come goes');
assert(draw([show('a', 0.2), show('b', 0.1)])[3].querySelector('img'), 'and is asked for again next time');
context.KW_ON = false;
same(draw([show('a', 0.2)]), els.shelf.children, 'Keep watching off: only your own cards');
assert.strictEqual(context.shelfEls.length, 2);
context.KW_ON = true; context.CARDS = [];

// ---------------- a picture given up on (#274, g03) ----------------
const shows = () => [show('a', 0.2), show('b', 0.4)];
const row = draw(shows()), lost = art(row[0]);
for (let i = 0; i < 7; i++) win.kwArtRetry(lost);
assert(lost.classList.contains('kw-banner'), 'after six more tries: the app\'s banner');
same(draw(shows()), row, 'the next return keeps the banner, it does not go blank again');
context.kwArtAgain();
assert.deepStrictEqual(probes.map((p) => p.src), ['http://x/a.jpg'], 'the picture is asked for out of sight');
same(context.shelfEls, row, 'with nothing changed on screen meanwhile');
probes.pop().onerror();
context.kwArtAgain();
assert.strictEqual(probes.length, 1, 'it did not come: asked for again the next time');
probes.pop().onload();
assert(context.shelfEls[0] !== row[0] && art(context.shelfEls[0]).src === 'http://x/a.jpg', 'it came: the card has its picture');
assert.strictEqual(context.shelfEls[1], row[1], 'and the other card was left alone');
context.kwArtAgain();
assert.strictEqual(probes.length, 0, 'nothing left to ask for');

console.log('Keep watching cards stay tests passed.');
