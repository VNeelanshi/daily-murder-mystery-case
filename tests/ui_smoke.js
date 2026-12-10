// UI smoke test for the Daily Case player (headless, no browser needed).
// Run:  npm i --no-save jsdom && node tests/ui_smoke.js          (fetch path)
//       node tests/ui_smoke.js demo                              (file:// fallback path)
// NOTE: assertions are tied to the bundled demo case (culprit Gideon Marsh, Barnaby ruled out by
// clues 3, 6 and 10). If you replace the demo case, update those expectations or generalize them.
const { JSDOM } = require('jsdom');
const fs = require('fs');
const path = require('path');
const root = path.join(__dirname, '..', 'site') + '/';

(async () => {
  const html = fs.readFileSync(root + 'index.html', 'utf8');
  const errors = [];
  const dom = new JSDOM(html, {
    url: 'http://localhost:8000/',
    runScripts: 'outside-only',
    pretendToBeVisual: true,
  });
  const { window } = dom;
  window.addEventListener('error', (e) => errors.push('window error: ' + e.message));
  // polyfills jsdom lacks
  window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  window.HTMLDialogElement.prototype.close = function () { if (this.hasAttribute('open')) { this.removeAttribute('open'); this.dispatchEvent(new window.Event('close')); } };
  window.matchMedia = window.matchMedia || (() => ({ matches: false }));
  window.Element.prototype.scrollIntoView = function () {};
  window.TextEncoder = TextEncoder;
  // fetch: serve real files from disk through a fake http server mapping (tests the non-demo path)
  const useDemo = process.argv[2] === 'demo';
  window.fetch = async (url) => {
    if (useDemo) throw new TypeError('Failed to fetch');
    const p = path.join(root, url);
    if (!fs.existsSync(p)) return { ok: false, json: async () => { throw new Error('404'); } };
    return { ok: true, json: async () => JSON.parse(fs.readFileSync(p, 'utf8')) };
  };
  window.Date = class extends Date {
    constructor(...a) { if (a.length === 0) super('2026-12-08T15:00:00'); else super(...a); }
    static now() { return new Date('2026-12-08T15:00:00').getTime(); }
  };
  window.eval(fs.readFileSync(root + 'cases/demo.js', 'utf8'));
  window.eval(fs.readFileSync(root + 'app.js', 'utf8'));
  await new Promise((r) => setTimeout(r, 200));

  const $ = (s) => window.document.querySelector(s);
  const $$ = (s) => [...window.document.querySelectorAll(s)];
  const click = (el) => el.dispatchEvent(new window.MouseEvent('click', { bubbles: true }));
  const ok = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) process.exitCode = 1; };

  ok($('#hero h1') && $('#hero h1').textContent.includes('Candlestick'), 'hero title rendered (' + (useDemo ? 'demo fallback' : 'fetch path') + ')');
  ok($$('.tag').length === 10, '10 evidence tags');
  ok($$('#itemsGrid .cell').length === 36, '36 item-grid cells');
  ok($$('#whereGrid .cell').length === 18, '18 whereabouts cells');
  const unseal = $('[data-action="open-case"]'); // the daily ceremony comes first, when present
  if (unseal) click(unseal);
  ok($('#howDlg').hasAttribute('open'), 'how-to-play opens on first visit');
  click($('[data-action="close"][data-target="howDlg"]'));
  ok(!$('#howDlg').hasAttribute('open'), 'how-to-play closes');
  ok($('#tapeTrack').children.length > 10, 'tape rendered');

  // notes
  const cell = $('#itemsGrid .cell'); click(cell);
  ok($('#itemsGrid .cell').dataset.v === '1', 'item cell cycles to ruled out');
  click($('#itemsGrid .cell')); click($('#itemsGrid .cell'));
  ok($('#itemsGrid .cell').dataset.v === '0', 'item cell cycles back to blank');
  click($('#whereGrid .cell'));
  ok($('#roomDlg').hasAttribute('open') && $$('#rooms .pick').length === 6, 'room picker opens with 6 rooms');
  click($$('#rooms .pick')[2]);
  ok($('#whereGrid .cell .rn').textContent === 'Kitchen', 'room chosen shows in grid');
  click($('.tag')); ok($('.tag').getAttribute('aria-pressed') === 'true', 'clue can be crossed off');

  // wrong accusation: Odette (s1)
  click($('#accuseBtn'));
  ok($('#accuseDlg').hasAttribute('open') && $$('#picks .pick').length === 6, 'accuse sheet lists 6 suspects');
  ok($('#confirmBtn').disabled, 'confirm disabled until a pick');
  click($$('#picks .pick')[1]); // Barnaby s2: eliminated by c3, c6, c10
  ok(!$('#confirmBtn').disabled && $('#confirmBtn').textContent === 'Accuse Barnaby', 'confirm enabled with name');
  click($('#confirmBtn'));
  await new Promise((r) => setTimeout(r, 50));
  const banner = $('#banner .banner p');
  ok(banner && /Not Barnaby Quill\. Clues 3, 6 and 10 rule them out\./.test(banner.textContent), 'wrong-accusation banner: ' + (banner && banner.textContent));
  ok($$('.tag.flag').length === 3, '3 clue cards flagged');
  ok($('#barLeft').textContent.includes('2 accusations left'), 'accusations left counter = 2');
  click($('[data-action="dismiss-banner"]'));
  ok($$('.tag.flag').length === 0, 'banner dismiss clears flags');

  // already-tried suspect is disabled
  click($('#accuseBtn'));
  ok($$('#picks .pick')[1].disabled, 'wrongly accused suspect disabled next time');

  // correct accusation: Gideon (s6)
  click($$('#picks .pick')[5]);
  click($('#confirmBtn'));
  await new Promise((r) => setTimeout(r, 50));
  ok($('#resultDlg').hasAttribute('open'), 'result dialog open after correct accusation');
  ok($('#resultBody .stamp') && $('#resultBody .stamp').textContent === 'Case closed', 'stamp says Case closed');
  ok($('#resultBody .culprit').textContent.includes('Gideon Marsh'), 'culprit named: ' + $('#resultBody .culprit').textContent.trim());
  ok($$('#resultBody .why li').length === 5, '5 elimination lines');
  console.log('   elimination sample:', $('#resultBody .why li').textContent);
  const stats = JSON.parse(window.localStorage.getItem('dc:stats'));
  ok(stats.played === 1 && stats.won === 1 && stats.streak === 1 && stats.dist['2'] === 1, 'stats saved ' + JSON.stringify(stats));
  ok($('#accuseBtn').textContent === 'See result', 'bar button becomes See result');

  // share text
  let copied = null;
  window.navigator.clipboard = { writeText: async (t) => { copied = t; } };
  click($('[data-action="share"]'));
  await new Promise((r) => setTimeout(r, 30));
  ok(copied && /^Daily Case No\. 1 ●●○\nSolved in 2 accusations, \d+:\d\d\nhttp:\/\/localhost:8000\/$/.test(copied), 'share text: ' + JSON.stringify(copied));
  ok(!/Gideon|Candlestick|candlestick/.test(copied || ''), 'share text is spoiler-free');

  // reload keeps finished state
  const saved = JSON.parse(window.localStorage.getItem('dc:state:2026-12-08'));
  ok(saved.status === 'won' && saved.accusations.length === 2, 'state persisted as won');

  console.log(errors.length ? 'ERRORS:\n' + errors.join('\n') : 'no runtime errors');
  if (errors.length) process.exitCode = 1;
  process.exit(process.exitCode || 0);
})();
