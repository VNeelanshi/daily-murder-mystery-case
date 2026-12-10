// Plays every case listed in site/cases/index.json through the real app.js (headless jsdom) and
// checks the UI against each case's own files, so it works for any generated case.
// Run:  npm i --no-save jsdom && node tests/ui_generated.js [YYYY-MM-DD ...]
// With dates as arguments, only those cases are played. Unlike ui_smoke.js (tied to the bundled
// sample case), nothing here is hard-coded to one case.
const { JSDOM } = require('jsdom');
const fs = require('fs');
const path = require('path');
const root = path.join(__dirname, '..', 'site') + '/';
const readJson = (rel) => JSON.parse(fs.readFileSync(root + rel, 'utf8'));

function listFormat(nums) {
  // mirrors renderBanner() in app.js
  return nums.length > 1 ? nums.slice(0, -1).join(', ') + ' and ' + nums[nums.length - 1] : String(nums[0]);
}

async function playCase(entry) {
  const failures = [];
  const ok = (c, m) => { if (!c) failures.push(m); };
  const kase = readJson('cases/' + entry.file);
  const solution = readJson('cases/' + entry.date + '.solution.json');
  const suspects = kase.entities.suspects;
  const culpritIdx = suspects.findIndex((s) => s.id === solution.culprit);
  const wrongIdx = suspects.findIndex((s) => s.id !== solution.culprit);
  const wrong = suspects[wrongIdx];
  const clueNum = (id) => kase.clues.findIndex((c) => c.id === id) + 1;

  const dom = new JSDOM(fs.readFileSync(root + 'index.html', 'utf8'), {
    url: 'http://localhost:8000/',
    runScripts: 'outside-only',
    pretendToBeVisual: true,
  });
  const { window } = dom;
  const errors = [];
  window.addEventListener('error', (e) => errors.push('window error: ' + e.message));
  window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  window.HTMLDialogElement.prototype.close = function () {
    if (this.hasAttribute('open')) { this.removeAttribute('open'); this.dispatchEvent(new window.Event('close')); }
  };
  window.matchMedia = window.matchMedia || (() => ({ matches: false }));
  window.Element.prototype.scrollIntoView = function () {};
  window.TextEncoder = TextEncoder;
  window.fetch = async (url) => {
    const p = path.join(root, url);
    if (!fs.existsSync(p)) return { ok: false, json: async () => { throw new Error('404 ' + url); } };
    return { ok: true, json: async () => JSON.parse(fs.readFileSync(p, 'utf8')) };
  };
  const fixed = new Date(entry.date + 'T15:00:00').getTime();
  window.Date = class extends Date {
    constructor(...a) { if (a.length === 0) super(fixed); else super(...a); }
    static now() { return fixed; }
  };
  window.eval(fs.readFileSync(root + 'app.js', 'utf8'));
  await new Promise((r) => setTimeout(r, 200));

  const $ = (s) => window.document.querySelector(s);
  const $$ = (s) => [...window.document.querySelectorAll(s)];
  const click = (el) => el.dispatchEvent(new window.MouseEvent('click', { bubbles: true }));
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  ok($('#hero h1') && $('#hero h1').textContent.trim().length > 0, 'hero title rendered');
  ok($$('.tag').length === kase.clues.length, `${kase.clues.length} evidence tags, got ${$$('.tag').length}`);
  ok($$('#itemsGrid .cell').length === 36, '36 item-grid cells');
  ok($$('#whereGrid .cell').length === 18, '18 whereabouts cells');
  const unseal = $('[data-action="open-case"]'); // the daily ceremony comes first, when present
  if (unseal) click(unseal);
  ok($('#howDlg') && $('#howDlg').hasAttribute('open'), 'how-to-play opens on first visit');
  click($('[data-action="close"][data-target="howDlg"]'));

  // every clue card shows its own text
  const body = window.document.body.textContent;
  kase.clues.forEach((c) => ok(body.includes(c.text), `clue ${c.id} text is on the page`));

  // wrong accusation: banner must name the suspect and the solution's elimination clues
  click($('#accuseBtn'));
  ok($$('#picks .pick').length === suspects.length, 'accuse sheet lists every suspect');
  click($$('#picks .pick')[wrongIdx]);
  click($('#confirmBtn'));
  await wait(60);
  const banner = $('#banner .banner p');
  const nums = (solution.eliminations[wrong.id] || []).map(clueNum).sort((a, b) => a - b);
  const expected = nums.length
    ? `Not ${wrong.name}. ${nums.length > 1 ? 'Clues' : 'Clue'} ${listFormat(nums)} ${nums.length > 1 ? 'rule' : 'rules'} them out.`
    : `Not ${wrong.name}.`;
  ok(banner && banner.textContent === expected, `wrong-accusation banner: expected "${expected}", got "${banner && banner.textContent}"`);
  ok($$('.tag.flag').length === nums.length, `${nums.length} clue cards flagged, got ${$$('.tag.flag').length}`);
  click($('[data-action="dismiss-banner"]'));

  // correct accusation
  click($('#accuseBtn'));
  click($$('#picks .pick')[culpritIdx]);
  click($('#confirmBtn'));
  await wait(60);
  ok($('#resultDlg') && $('#resultDlg').hasAttribute('open'), 'result dialog opens after the correct accusation');
  ok($('#resultBody .stamp') && $('#resultBody .stamp').textContent === 'Case closed', 'stamp says Case closed');
  const culpritName = suspects[culpritIdx].name;
  ok($('#resultBody .culprit') && $('#resultBody .culprit').textContent.includes(culpritName), 'culprit named in the result');
  ok($$('#resultBody .why li').length === suspects.length - 1, 'one elimination line per other suspect');
  const stats = JSON.parse(window.localStorage.getItem('dc:stats') || 'null');
  ok(stats && stats.played === 1 && stats.won === 1, 'stats saved');
  const saved = JSON.parse(window.localStorage.getItem('dc:state:' + entry.date) || 'null');
  ok(saved && saved.status === 'won' && saved.accusations.length === 2, 'state persisted as won');

  // share text: spoiler-free and numbered from the case file
  let copied = null;
  window.navigator.clipboard = { writeText: async (t) => { copied = t; } };
  click($('[data-action="share"]'));
  await wait(30);
  ok(copied && copied.startsWith(`Daily Case No. ${kase.number} `), `share text starts with the case number: ${JSON.stringify(copied)}`);
  const itemName = kase.entities.items.find((i) => i.id === kase.crime.item).name;
  ok(copied && !copied.includes(culpritName) && !copied.toLowerCase().includes(itemName.toLowerCase()), 'share text is spoiler-free');

  ok(errors.length === 0, 'no runtime errors: ' + errors.join(' | '));
  window.close();
  return failures;
}

(async () => {
  const wanted = process.argv.slice(2);
  const entries = readJson('cases/index.json').cases.filter((e) => !wanted.length || wanted.includes(e.date));
  if (!entries.length) { console.log('FAIL no cases to play'); process.exit(1); }
  let bad = 0;
  for (const entry of entries) {
    const failures = await playCase(entry);
    console.log((failures.length ? 'FAIL ' : 'PASS ') + entry.date + ` (case ${entry.number}, ${entry.tier})`);
    failures.forEach((f) => console.log('     - ' + f));
    if (failures.length) bad += 1;
  }
  console.log(`${entries.length - bad}/${entries.length} cases passed`);
  process.exit(bad ? 1 : 0);
})();
