// Tests for the "case unsealed" ceremony and the earlier-cases list (headless jsdom).
// Run:  npm i --no-save jsdom && node tests/ui_ceremony.js
// Uses whatever is in site/cases/index.json (needs at least 3 consecutive-day cases).
const { JSDOM } = require('jsdom');
const fs = require('fs');
const path = require('path');
const root = path.join(__dirname, '..', 'site') + '/';
const html = fs.readFileSync(root + 'index.html', 'utf8');
const css = fs.readFileSync(root + 'style.css', 'utf8');
const readJson = (rel) => JSON.parse(fs.readFileSync(root + rel, 'utf8'));
const RealDate = Date;

const index = readJson('cases/index.json').cases.sort((a, b) => a.date.localeCompare(b.date));
if (index.length < 3) { console.log('FAIL need at least 3 cases in index.json'); process.exit(1); }
const ds = index.map((e) => e.date);
const dayBefore = (str) => {
  const [y, m, d] = str.split('-').map(Number);
  const x = new RealDate(y, m - 1, d - 1);
  return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`;
};

function makeDate(isoLocal) {
  const base = new RealDate(isoLocal).getTime();
  const t0 = RealDate.now();
  const nowFn = () => base + (RealDate.now() - t0); // time still advances, so the clock can be observed
  return class extends RealDate {
    constructor(...a) { if (a.length === 0) super(nowFn()); else super(...a); }
    static now() { return nowFn(); }
  };
}

async function session({ today, search = '', storage = {} }) {
  const dom = new JSDOM(html, { url: 'http://localhost:8000/' + search, runScripts: 'outside-only', pretendToBeVisual: true });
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
  for (const [k, v] of Object.entries(storage)) window.localStorage.setItem(k, JSON.stringify(v));
  window.Date = makeDate(today + 'T15:00:00');
  window.eval(fs.readFileSync(root + 'app.js', 'utf8'));
  await new Promise((r) => setTimeout(r, 250));
  const $ = (s) => window.document.querySelector(s);
  const $$ = (s) => [...window.document.querySelectorAll(s)];
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const ls = (k) => JSON.parse(window.localStorage.getItem(k) || 'null');
  const api = {
    window, $, $$, wait, ls, errors,
    click: (el) => el.dispatchEvent(new window.MouseEvent('click', { bubbles: true })),
    isOpen: (id) => !!$('#' + id) && $('#' + id).hasAttribute('open'),
    caseId: () => window.__dailyCase.S.case.id,
    // Milliseconds of play time banked after `ms` more: 0 means the clock never started.
    async playedMs(ms = 150) {
      await wait(ms);
      window.dispatchEvent(new window.Event('pagehide'));
      const st = ls('dc:state:' + window.__dailyCase.S.case.id);
      return (st && st.elapsed) || 0;
    },
  };
  return api;
}

const tests = [];
const test = (name, fn) => tests.push({ name, fn });
const eq = (a, b, m) => { if (a !== b) throw new Error(`${m}: expected ${JSON.stringify(b)}, got ${JSON.stringify(a)}`); };
const yes = (c, m) => { if (!c) throw new Error(m); };
const SEEN = { 'dc:seen': true };

// --- ceremony ---------------------------------------------------------------------------

test('new day, new case: the ceremony shows before anything else and the clock waits', async () => {
  const u = await session({ today: ds[1], storage: SEEN });
  yes(u.isOpen('openDlg'), 'openDlg should be open');
  yes(!u.isOpen('howDlg'), 'how-to-play must wait behind the ceremony');
  eq(await u.playedMs(), 0, 'clock must not run while the seal is unbroken');
  eq(u.errors.length, 0, 'runtime errors: ' + u.errors.join('|'));
});

test('ceremony copy: names the case number, never claims you were first', async () => {
  const u = await session({ today: ds[1], storage: SEEN });
  const number = String(index[1].number);
  yes(u.$('#openKicker').textContent.includes('No. ' + number), 'kicker should show No. ' + number);
  yes(u.$('#openTitle').textContent.trim().length > 0, 'title is empty');
  const text = u.$('#openDlg').textContent;
  yes(!/first (visitor|person|to|detective)|only one|among the first/i.test(text), 'must not claim to be first: ' + text);
  eq(u.$('#openDlg').getAttribute('aria-labelledby'), 'openTitle', 'dialog label');
  eq(u.$('#openSeal').getAttribute('aria-hidden'), 'true', 'decorative seal is hidden from screen readers');
});

test('opening the case file records it, starts the clock for a returning visitor', async () => {
  const u = await session({ today: ds[1], storage: SEEN });
  u.click(u.$('[data-action="open-case"]'));
  yes(!u.isOpen('openDlg'), 'ceremony closes');
  yes(!u.isOpen('howDlg'), 'returning visitor does not see how-to-play again');
  eq(u.ls('dc:opened:' + ds[1]), true, 'opened flag stored for this case');
  yes((await u.playedMs()) > 0, 'clock should be running');
});

test('very first visit: ceremony, then how-to-play, and the clock starts only after both', async () => {
  const u = await session({ today: ds[1] });
  u.click(u.$('[data-action="open-case"]'));
  yes(u.isOpen('howDlg'), 'how-to-play follows the ceremony on a first visit');
  eq(await u.playedMs(), 0, 'clock still waits for how-to-play');
  u.click(u.$('[data-action="close"][data-target="howDlg"]'));
  yes((await u.playedMs()) > 0, 'clock starts after how-to-play closes');
});

test('dismissing the dialog some other way (Escape) counts as opening the case', async () => {
  const u = await session({ today: ds[1], storage: SEEN });
  u.$('#openDlg').close();
  eq(u.ls('dc:opened:' + ds[1]), true, 'opened flag stored');
  yes((await u.playedMs()) > 0, 'clock running');
});

test('reload on the same day: no ceremony again', async () => {
  const u = await session({ today: ds[1], storage: { ...SEEN, ['dc:opened:' + ds[1]]: true } });
  yes(!u.isOpen('openDlg'), 'ceremony must not repeat');
  yes((await u.playedMs()) > 0, 'clock starts straight away');
});

test('the next day shows the ceremony again', async () => {
  const u = await session({ today: ds[2], storage: { ...SEEN, ['dc:opened:' + ds[1]]: true } });
  yes(u.isOpen('openDlg'), 'a new case gets its own ceremony');
  eq(u.caseId(), ds[2], 'today case loaded');
});

test('no ceremony for a case already in progress or finished', async () => {
  const inProgress = { used: [], items: {}, where: {}, accusations: [], status: 'playing', elapsed: 5000 };
  const a = await session({ today: ds[1], storage: { ...SEEN, ['dc:state:' + ds[1]]: inProgress } });
  yes(!a.isOpen('openDlg'), 'in-progress case');
  const won = { ...inProgress, accusations: ['s1'], status: 'won', elapsed: 9000 };
  const b = await session({ today: ds[1], storage: { ...SEEN, ['dc:state:' + ds[1]]: won } });
  yes(!b.isOpen('openDlg'), 'finished case');
});

test('no ceremony when today has no case and the latest one is shown instead', async () => {
  const u = await session({ today: '2099-01-01', storage: SEEN });
  yes(!u.isOpen('openDlg'), 'not a fresh daily case');
  yes(u.$('.notice') && /isn.t published yet/.test(u.$('.notice').textContent), 'existing notice still shows');
});

test('the seal animation is switched off for reduced-motion users', async () => {
  const block = css.match(/@media \(prefers-reduced-motion: reduce\)\s*\{[\s\S]*?\n\}/);
  yes(block, 'reduced-motion block exists');
  yes(/\.seal/.test(block[0]), 'reduced-motion block must cover the seal animation');
});

// --- earlier cases ------------------------------------------------------------------------

test('earlier cases list: one link per case, current one marked, states in words', async () => {
  const storage = {
    ...SEEN,
    ['dc:opened:' + ds[2]]: true,
    ['dc:state:' + ds[0]]: { used: [], items: {}, where: {}, accusations: ['s1', 's2'], status: 'won', elapsed: 1 },
    ['dc:state:' + ds[1]]: { used: [], items: {}, where: {}, accusations: ['s1'], status: 'playing', elapsed: 1 },
  };
  const u = await session({ today: ds[2], storage });
  u.click(u.$('#archiveBtn'));
  yes(u.isOpen('archiveDlg'), 'archive dialog opens from the header button');
  const links = u.$$('#archiveList a[data-date]');
  eq(links.length, index.length, 'one link per case');
  eq(links.map((a) => a.dataset.date).join(','), [...ds].reverse().join(','), 'newest first');
  links.forEach((a) => eq(a.getAttribute('href'), '?case=' + a.dataset.date, 'link target'));
  const row = (d) => links.find((a) => a.dataset.date === d);
  yes(/Solved/.test(row(ds[0]).textContent), 'solved case says Solved');
  yes(/In progress/.test(row(ds[1]).textContent), 'started case says In progress');
  yes(/New/.test(row(ds[2]).textContent), 'untouched case says New');
  eq(row(ds[2]).getAttribute('aria-current'), 'true', 'today is marked as current');
  yes(row(ds[0]).textContent.includes('No. ' + index[0].number), 'case number shown');
});

test('browse from the ceremony: archive opens on top, closing it returns to the ceremony', async () => {
  const u = await session({ today: ds[1], storage: SEEN });
  u.click(u.$('[data-action="browse-cases"]'));
  yes(u.isOpen('archiveDlg') && u.isOpen('openDlg'), 'archive over the ceremony');
  u.click(u.$('[data-action="close"][data-target="archiveDlg"]'));
  yes(!u.isOpen('archiveDlg') && u.isOpen('openDlg'), 'back at the ceremony');
  eq(await u.playedMs(), 0, 'clock still waiting');
});

test('?case= loads that case, with no ceremony and no "not published" notice', async () => {
  const u = await session({ today: ds[2], search: '?case=' + ds[0], storage: SEEN });
  eq(u.caseId(), ds[0], 'requested case loaded');
  yes(!u.isOpen('openDlg'), 'no ceremony for a chosen older case');
  yes(!u.$('.notice'), 'no notice');
  yes(u.$('#caseNo').textContent.includes(String(index[0].number)), 'header shows that case number');
});

test('a bad ?case= falls back to today and still shows the ceremony', async () => {
  for (const bad of ['?case=2099-01-01', '?case=garbage', '?case=', '?case=../../etc/passwd']) {
    const u = await session({ today: ds[1], search: bad, storage: SEEN });
    eq(u.caseId(), ds[1], 'fallback for ' + bad);
    yes(u.isOpen('openDlg'), 'ceremony for ' + bad);
  }
});

// --- streaks ------------------------------------------------------------------------------

async function winCurrentCase(u) {
  const idx = u.window.__dailyCase.S.case.entities.suspects.findIndex((s) => s.id === u.window.__dailyCase.S.culpritId);
  u.click(u.$('#accuseBtn'));
  u.click(u.$$('#picks .pick')[idx]);
  u.click(u.$('#confirmBtn'));
  await u.wait(80);
}

test('solving an earlier case never touches the streak', async () => {
  const stats = { played: 3, won: 3, streak: 4, best: 4, lastWon: dayBefore(ds[2]), dist: { 2: 3 } };
  const u = await session({ today: ds[2], search: '?case=' + ds[0], storage: { ...SEEN, 'dc:stats': stats } });
  await winCurrentCase(u);
  const after = u.ls('dc:stats');
  eq(after.played, 4, 'played counts it');
  eq(after.won, 4, 'won counts it');
  eq(after.dist['1'], 1, 'distribution counts it');
  eq(after.streak, 4, 'streak untouched');
  eq(after.best, 4, 'best untouched');
  eq(after.lastWon, stats.lastWon, 'lastWon untouched');
});

test("solving today's case still extends the streak", async () => {
  const stats = { played: 3, won: 3, streak: 4, best: 4, lastWon: dayBefore(ds[2]), dist: { 2: 3 } };
  const u = await session({ today: ds[2], storage: { ...SEEN, ['dc:opened:' + ds[2]]: true, 'dc:stats': stats } });
  await winCurrentCase(u);
  const after = u.ls('dc:stats');
  eq(after.streak, 5, 'streak extended');
  eq(after.lastWon, ds[2], 'lastWon updated');
});

(async () => {
  let bad = 0;
  for (const t of tests) {
    try { await t.fn(); console.log('PASS ' + t.name); }
    catch (e) { bad += 1; console.log('FAIL ' + t.name + '\n     - ' + e.message); }
  }
  console.log(`${tests.length - bad}/${tests.length} passed`);
  process.exit(bad ? 1 : 0);
})();
