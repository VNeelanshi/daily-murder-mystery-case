/* Daily Case: player UI. Vanilla JS, no build step, no network beyond static JSON.
   Data contract: see SPEC.md section 6. The page never decides whether a case is fair;
   it only plays a case the generator and solver already verified. */
(() => {
  'use strict';

  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const MAX_ACCUSATIONS = 3;

  /* ---------- safe storage (works when localStorage is blocked) ---------- */
  const mem = {};
  const store = {
    get(k) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : (mem[k] ?? null); } catch (e) { return mem[k] ?? null; } },
    set(k, v) { mem[k] = v; try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* keep in memory only */ } },
  };

  /* ---------- SHA-256 (sync, works on http/file as well as https) ---------- */
  function sha256hex(msg) {
    const bytes = new TextEncoder().encode(msg);
    const K = new Uint32Array([
      0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
      0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
      0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
      0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    ]);
    const H = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
    const l = bytes.length;
    const total = ((l + 9 + 63) >> 6) << 6;
    const buf = new Uint8Array(total);
    buf.set(bytes);
    buf[l] = 0x80;
    const dv = new DataView(buf.buffer);
    dv.setUint32(total - 8, Math.floor((l * 8) / 0x100000000));
    dv.setUint32(total - 4, (l * 8) >>> 0);
    const w = new Uint32Array(64);
    const rotr = (x, n) => (x >>> n) | (x << (32 - n));
    for (let off = 0; off < total; off += 64) {
      for (let i = 0; i < 16; i++) w[i] = dv.getUint32(off + i * 4);
      for (let i = 16; i < 64; i++) {
        const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
        const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
      }
      let [a, b, c, d, e, f, g, h] = H;
      for (let i = 0; i < 64; i++) {
        const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        const ch = (e & f) ^ (~e & g);
        const t1 = (h + S1 + ch + K[i] + w[i]) >>> 0;
        const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        const maj = (a & b) ^ (a & c) ^ (b & c);
        const t2 = (S0 + maj) >>> 0;
        h = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
      }
      H[0] += a; H[1] += b; H[2] += c; H[3] += d; H[4] += e; H[5] += f; H[6] += g; H[7] += h;
    }
    return Array.from(H, (x) => x.toString(16).padStart(8, '0')).join('');
  }

  /* ---------- state ---------- */
  const S = { case: null, solution: null, st: null, stats: null, demo: false, banner: null, flag: [], pick: null, pickKey: null, culpritId: null };
  let tickAt = 0;

  const byId = (arr, id) => arr.find((x) => x.id === id);
  const sus = (id) => byId(S.case.entities.suspects, id);
  const room = (id) => byId(S.case.entities.rooms, id);
  const item = (id) => byId(S.case.entities.items, id);
  const time = (id) => byId(S.case.entities.times, id);
  const lower = (s) => s.charAt(0).toLowerCase() + s.slice(1);
  const badge = (s) => `<span class="badge" style="--h:${s.hue}" aria-hidden="true">${esc(s.initials)}</span>`;

  function localDate(d = new Date()) {
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  }
  function prevDay(str) {
    const [y, m, d] = str.split('-').map(Number);
    return localDate(new Date(y, m - 1, d - 1));
  }
  function fmt(ms) {
    const s = Math.max(0, Math.floor(ms / 1000));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  }
  const tierPips = { easy: 1, medium: 2, hard: 3 };
  const pipsStr = (tier) => '\u25CF'.repeat(tierPips[tier] || 2) + '\u25CB'.repeat(3 - (tierPips[tier] || 2));

  function save() { if (S.case) store.set('dc:state:' + S.case.id, S.st); }

  /* ---------- loading ---------- */
  async function loadCase() {
    const today = localDate();
    // ?case=YYYY-MM-DD picks an earlier case; it only counts if it matches an index entry exactly.
    const wanted = new URLSearchParams(location.search).get('case');
    try {
      const idx = await (await fetch('cases/index.json', { cache: 'no-cache' })).json();
      const list = [...idx.cases].sort((a, b) => a.date.localeCompare(b.date));
      S.index = list;
      let entry = wanted ? list.find((c) => c.date === wanted) : null;
      const chosen = !!entry;
      if (!entry) entry = list.find((c) => c.date === today);
      let exact = true;
      if (!entry) { exact = false; entry = [...list].reverse().find((c) => c.date <= today) || list[0]; }
      const c = await (await fetch('cases/' + entry.file, { cache: 'no-cache' })).json();
      return { c, exact, demo: false, chosen };
    } catch (e) {
      if (window.DEMO_CASE) return { c: window.DEMO_CASE.case, exact: false, demo: true };
      throw e;
    }
  }

  async function getSolution() {
    if (S.solution) return S.solution;
    const demo = window.DEMO_CASE && window.DEMO_CASE.case.id === S.case.id ? window.DEMO_CASE.solution : null;
    if (S.demo && demo) return (S.solution = demo);
    try {
      const r = await fetch(`cases/${S.case.id}.solution.json`);
      S.solution = await r.json();
    } catch (e) {
      S.solution = demo;
    }
    return S.solution;
  }

  function findCulprit() {
    const c = S.case;
    const hit = c.entities.suspects.find((s) => sha256hex(c.answer_salt + s.id) === c.answer_hash);
    S.culpritId = hit ? hit.id : null;
  }

  /* ---------- rendering ---------- */
  function renderTape() {
    const c = S.case, cr = c.crime;
    const bits = ['Crime scene', 'The ' + room(cr.room).name, time(cr.time).label, 'The ' + item(cr.item).name, 'Do not cross'];
    const block = bits.map((b) => `<span>${esc(b)}</span>`).join('').repeat(3);
    $('#tapeTrack').innerHTML = block + block;
  }

  function renderHero() {
    const c = S.case, cr = c.crime, tier = c.difficulty.tier;
    const r = room(cr.room), it = item(cr.item);
    const k = tierPips[tier] || 2;
    const pips = [1, 2, 3].map((n) => `<i class="${n <= k ? 'on' : ''}"></i>`).join('');
    let notice = '';
    if (S.demo) notice = '<p class="notice">Demo case. Open this page from a web server (or GitHub Pages) to load the daily case.</p>';
    else if (S.notToday) notice = '<p class="notice">Today’s case isn’t published yet. You’re playing the latest one.</p>';
    $('#hero').innerHTML = `
      <h1>${esc(c.story.title)}</h1>
      <div class="meta"><span class="pips" aria-hidden="true">${pips}</span><span>${esc(tier.charAt(0).toUpperCase() + tier.slice(1))} difficulty</span></div>
      <p class="intro">${esc(c.story.intro)}</p>
      ${notice}
      <div class="crime">
        <p>${esc(cr.victim)} was found in <b>${r.icon} the ${esc(r.name)}</b> at <b>${esc(time(cr.time).label)}</b>. The weapon was <b>${it.icon} the ${esc(lower(it.name))}</b>.</p>
        <p class="ask">Find out who carried it.</p>
      </div>
      <details class="rules"><summary>The rules</summary><ol>${c.rules.map((x) => `<li>${esc(x)}</li>`).join('')}</ol></details>`;
    $('#caseNo').textContent = 'No. ' + c.number;
  }

  function clueNum(id) { return S.case.clues.findIndex((c) => c.id === id) + 1; }

  function renderTags() {
    const used = new Set(S.st.used);
    const flag = new Set(S.flag);
    $('#tags').innerHTML = S.case.clues.map((c, i) => {
      const s = c.speaker && c.speaker.startsWith('s') ? sus(c.speaker) : null;
      const who = s ? `${badge(s)}<span>${esc(s.name)}</span>` : `<span aria-hidden="true">\uD83D\uDCDD</span><span>${esc(c.speaker_name || 'Mrs. Hale')}</span>`;
      return `<button class="tag${flag.has(c.id) ? ' flag' : ''}" data-action="toggle-clue" data-id="${esc(c.id)}" aria-pressed="${used.has(c.id)}">
        <span class="marker" aria-hidden="true">${i + 1}</span>
        <span><span class="sr">Clue ${i + 1}. </span><span class="who">${who}</span><span class="say">\u201C${esc(c.text)}\u201D</span></span>
        <span class="used" aria-hidden="true">\u2713</span>
      </button>`;
    }).join('');
  }

  function renderBanner() {
    const el = $('#banner');
    if (!S.banner) { el.innerHTML = ''; return; }
    const b = S.banner;
    const nums = b.ids.map(clueNum).sort((a, c) => a - c);
    const list = nums.length > 1 ? nums.slice(0, -1).join(', ') + ' and ' + nums[nums.length - 1] : String(nums[0]);
    const msg = nums.length
      ? `Not ${esc(b.name)}. ${nums.length > 1 ? 'Clues' : 'Clue'} ${list} ${nums.length > 1 ? 'rule' : 'rules'} them out.`
      : `Not ${esc(b.name)}.`;
    el.innerHTML = `<div class="banner" role="alert"><p>${msg}</p><button class="btn quiet small" data-action="dismiss-banner">Got it</button></div>`;
  }

  function renderNotes() {
    const c = S.case, E = c.entities;
    const mark = ['', '\u2717', '\u2713'];
    const label = ['unknown', 'ruled out', 'confirmed'];
    const head = E.items.map((it) => `<th scope="col" class="${it.id === c.crime.item ? 'crime-col' : ''}" title="${esc(it.name)}"><span aria-hidden="true">${it.icon}</span><span class="sr">${esc(it.name)}</span></th>`).join('');
    const rows = E.suspects.map((s) => {
      const cells = E.items.map((it) => {
        const v = S.st.items[s.id + '|' + it.id] || 0;
        return `<td><button class="cell" data-action="cycle-item" data-key="${s.id}|${it.id}" data-v="${v}" aria-label="${esc(s.name)}, ${esc(it.name)}: ${label[v]}">${mark[v]}</button></td>`;
      }).join('');
      return `<tr><th scope="row"><span>${badge(s)}${esc(s.short)}</span></th>${cells}</tr>`;
    }).join('');
    $('#itemsGrid').innerHTML = `<table class="grid"><caption class="sr">Who carried what</caption><thead><tr><td></td>${head}</tr></thead><tbody>${rows}</tbody></table>`;
    $('#itemsLegend').innerHTML = E.items.map((it) => `<span>${it.icon} ${esc(it.name)}</span>`).join('');

    const wh = E.times.map((t) => `<th scope="col">${esc(t.label)}</th>`).join('');
    const wrows = E.suspects.map((s) => {
      const cells = E.times.map((t) => {
        const rid = S.st.where[s.id + '|' + t.id];
        const r = rid ? room(rid) : null;
        const inner = r ? `<span class="ic" aria-hidden="true">${r.icon}</span><span class="rn">${esc(r.name)}</span>` : '<span aria-hidden="true">+</span>';
        return `<td><button class="cell where" data-action="pick-room" data-key="${s.id}|${t.id}" aria-label="${esc(s.name)} at ${esc(t.label)}: ${r ? esc(r.name) : 'unknown'}">${inner}</button></td>`;
      }).join('');
      return `<tr><th scope="row"><span>${badge(s)}${esc(s.short)}</span></th>${cells}</tr>`;
    }).join('');
    $('#whereGrid').innerHTML = `<table class="grid where-table"><caption class="sr">Where was everyone</caption><thead><tr><td></td>${wh}</tr></thead><tbody>${wrows}</tbody></table>`;
  }

  function renderBar() {
    const st = S.st, left = MAX_ACCUSATIONS - st.accusations.length;
    const btn = $('#accuseBtn');
    if (st.status === 'playing') {
      const lens = Array.from({ length: MAX_ACCUSATIONS }, (_, i) => `<i class="${i < left ? '' : 'gone'}"></i>`).join('');
      $('#barLeft').innerHTML = `<span class="lens" aria-hidden="true">${lens}</span><span>${left} ${left === 1 ? 'accusation' : 'accusations'} left</span>`;
      btn.textContent = 'Accuse someone';
      btn.dataset.action = 'open-accuse';
      btn.className = 'btn danger';
    } else {
      $('#barLeft').innerHTML = `<span>${st.status === 'won' ? 'Case closed' : 'The trail went cold'}</span>`;
      btn.textContent = 'See result';
      btn.dataset.action = 'open-result';
      btn.className = 'btn primary';
    }
  }

  function renderHeaderStats() { $('#streak').textContent = S.stats.streak; updateTimer(); }

  function renderAll() {
    renderTape(); renderHero(); renderTags(); renderBanner(); renderNotes(); renderBar(); renderHeaderStats();
  }

  /* ---------- timer ---------- */
  function elapsed() { return S.st.elapsed + (tickAt ? Date.now() - tickAt : 0); }
  function startClock() { if (S.st.status === 'playing' && !tickAt) tickAt = Date.now(); }
  function pauseClock() { if (tickAt) { S.st.elapsed += Date.now() - tickAt; tickAt = 0; save(); } }
  function updateTimer() {
    if (!S.st) return;
    $('#timer').textContent = fmt(S.st.status === 'playing' ? elapsed() : S.st.elapsed);
    const nx = $('#nextCase');
    if (nx) nx.textContent = nextCaseText();
  }
  function nextCaseText() {
    const now = new Date();
    const mid = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
    const m = Math.max(0, Math.floor((mid - now) / 60000));
    return `Next case in ${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m`;
  }

  /* ---------- dialogs ---------- */
  function openDlg(id) { const d = $('#' + id); if (!d.open) d.showModal(); }
  function closeDlg(id) { const d = $('#' + id); if (d.open) d.close(); }

  /* ---------- daily ceremony and earlier cases ---------- */
  // Shown once per case per browser, for a fresh current-day case only. It never claims the
  // player was first: nothing here can know that.
  function ceremonyDue() {
    return !S.demo && !S.chosen && !S.notToday && S.st.status === 'playing'
      && !S.st.accusations.length && !S.st.elapsed && !store.get('dc:opened:' + S.case.id);
  }
  function afterCeremony() { if (!store.get('dc:seen')) openDlg('howDlg'); else startClock(); }
  function openCeremony() {
    $('#openKicker').textContent = `Case No. ${S.case.number}`;
    openDlg('openDlg');
  }

  function archiveState(date) {
    const st = store.get('dc:state:' + date);
    if (!st) return 'New';
    if (st.status === 'won') return 'Solved';
    if (st.status === 'lost') return 'Not solved';
    return (st.accusations && st.accusations.length) || st.elapsed ? 'In progress' : 'New';
  }
  function renderArchive() {
    const list = [...(S.index || [])].sort((a, b) => b.date.localeCompare(a.date));
    $('#archiveList').innerHTML = list.length
      ? list.map((e) => `<li><a href="?case=${esc(e.date)}" data-date="${esc(e.date)}"${e.date === S.case.id ? ' aria-current="true"' : ''}>`
        + `<span class="a-no">No. ${esc(String(e.number))}</span>`
        + `<span class="a-meta">${esc(e.date)} · <span role="img" aria-label="Difficulty ${esc(e.tier)}">${pipsStr(e.tier)}</span></span>`
        + `<span class="a-state">${archiveState(e.date)}</span></a></li>`).join('')
      : '<li class="notice">Earlier cases show up when this page is served over http(s).</li>';
  }
  function openArchive() { renderArchive(); openDlg('archiveDlg'); }

  function renderPicks() {
    const tried = new Set(S.st.accusations);
    $('#picks').innerHTML = S.case.entities.suspects.map((s) =>
      `<button class="pick" data-action="pick-suspect" data-id="${s.id}" aria-pressed="${S.pick === s.id}" ${tried.has(s.id) ? 'disabled' : ''}>${badge(s)}<span>${esc(s.name)}</span></button>`).join('');
    const btn = $('#confirmBtn');
    btn.disabled = !S.pick;
    btn.textContent = S.pick ? `Accuse ${sus(S.pick).short}` : 'Choose a suspect';
  }

  function openAccuse() {
    if (S.st.status !== 'playing') return openResult();
    S.pick = null; renderPicks(); openDlg('accuseDlg');
  }

  async function confirmAccuse() {
    if (!S.pick || S.st.status !== 'playing') return;
    const id = S.pick;
    S.st.accusations.push(id);
    const right = id === S.culpritId;
    closeDlg('accuseDlg');
    if (right) return finish('won');
    if (S.st.accusations.length >= MAX_ACCUSATIONS) return finish('lost');
    const sol = await getSolution();
    const ids = sol && sol.eliminations ? sol.eliminations[id] || [] : [];
    S.banner = { name: sus(id).name, ids };
    S.flag = ids;
    save(); renderTags(); renderBanner(); renderBar();
    setTab('evidence');
    const b = $('#banner'); if (b) b.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center' });
  }

  function applyStats(won) {
    const s = S.stats;
    s.played += 1;
    // An earlier case picked from the list counts as played/won, but must not move the daily streak.
    const older = S.chosen && S.case.id !== localDate();
    if (won) {
      s.won += 1;
      if (!older) {
        s.streak = s.lastWon === prevDay(S.case.id) ? s.streak + 1 : 1;
        s.best = Math.max(s.best, s.streak);
        s.lastWon = S.case.id;
      }
      s.dist[S.st.accusations.length] = (s.dist[S.st.accusations.length] || 0) + 1;
    } else if (!older) {
      s.streak = 0;
    }
    store.set('dc:stats', s);
  }

  function finish(status) {
    pauseClock();
    S.st.status = status;
    if (!S.st.statsApplied) { applyStats(status === 'won'); S.st.statsApplied = true; }
    S.banner = null; S.flag = [];
    save(); renderTags(); renderBanner(); renderBar(); renderHeaderStats();
    openResult();
  }

  function shareText() {
    const c = S.case, n = S.st.accusations.length;
    const url = location.protocol.startsWith('http') ? location.origin + location.pathname : '';
    const head = `Daily Case No. ${c.number} ${pipsStr(c.difficulty.tier)}`;
    const body = S.st.status === 'won'
      ? `Solved in ${n} ${n === 1 ? 'accusation' : 'accusations'}, ${fmt(S.st.elapsed)}`
      : `Didn’t crack it, ${n} of ${MAX_ACCUSATIONS} accusations used`;
    return [head, body, url].filter(Boolean).join('\n');
  }

  async function openResult() {
    const sol = await getSolution();
    const won = S.st.status === 'won';
    const cul = sus(S.culpritId);
    const elim = sol && sol.eliminations ? sol.eliminations : {};
    const why = S.case.entities.suspects.filter((s) => s.id !== S.culpritId).map((s) => {
      const nums = (elim[s.id] || []).map(clueNum).sort((a, b) => a - b);
      return `<li>${esc(s.name)}: ${nums.length ? 'clue' + (nums.length > 1 ? 's ' : ' ') + nums.join(', ') : 'ruled out'}</li>`;
    }).join('');
    const n = S.st.accusations.length;
    $('#resultBody').innerHTML = `
      <span class="stamp ${won ? '' : 'cold'}" id="resultStamp">${won ? 'Case closed' : 'Trail went cold'}</span>
      <div class="culprit">${badge(cul)}<span>${esc(cul.name)} carried the ${esc(lower(item(S.case.crime.item).name))}.</span></div>
      ${sol && sol.reveal ? `<p>${esc(sol.reveal)}</p>` : ''}
      <div class="stats3">
        <div class="stat"><b>${fmt(S.st.elapsed)}</b><span>Time</span></div>
        <div class="stat"><b>${n}/${MAX_ACCUSATIONS}</b><span>Accusations</span></div>
        <div class="stat"><b>${S.stats.streak}</b><span>Win streak</span></div>
      </div>
      <details class="why"><summary>How everyone else was ruled out</summary><ul>${why}</ul></details>
      <div class="row-end">
        <button class="btn quiet" data-action="close" data-target="resultDlg">Back to the case</button>
        <button class="btn primary" data-action="share">Share result</button>
      </div>
      <p class="next" id="nextCase">${nextCaseText()}</p>`;
    openDlg('resultDlg');
  }

  async function share() {
    const text = shareText();
    try {
      if (navigator.share) { await navigator.share({ text }); return; }
    } catch (e) { if (e && e.name === 'AbortError') return; }
    try { await navigator.clipboard.writeText(text); toast('Copied. Paste it anywhere.'); }
    catch (e) {
      const ta = document.createElement('textarea'); ta.value = text; ta.setAttribute('readonly', '');
      ta.style.position = 'fixed'; ta.style.opacity = '0'; document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); toast('Copied. Paste it anywhere.'); } catch (err) { toast('Couldn’t copy. Select and copy manually.'); }
      ta.remove();
    }
  }

  let toastTimer;
  function toast(msg) {
    const t = $('#toast'); t.textContent = msg; t.classList.add('show');
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 2200);
  }

  function setTab(tab) {
    $('#main').dataset.tab = tab;
    $('#tabEvidence').setAttribute('aria-selected', String(tab === 'evidence'));
    $('#tabNotes').setAttribute('aria-selected', String(tab === 'notes'));
  }

  /* ---------- events ---------- */
  document.addEventListener('click', (e) => {
    const dlg = e.target instanceof HTMLDialogElement ? e.target : null;
    if (dlg) { dlg.close(); return; }
    const el = e.target.closest('[data-action]');
    if (!el || !S.case) return;
    const a = el.dataset.action;
    if (a === 'tab') setTab(el.dataset.tab);
    else if (a === 'toggle-clue') {
      const id = el.dataset.id, i = S.st.used.indexOf(id);
      if (i >= 0) S.st.used.splice(i, 1); else S.st.used.push(id);
      save(); renderTags();
      const again = $(`#tags [data-id="${id}"]`); if (again) again.focus({ preventScroll: true });
    } else if (a === 'cycle-item') {
      const k = el.dataset.key; S.st.items[k] = ((S.st.items[k] || 0) + 1) % 3; save(); renderNotes();
      const again = $(`[data-action="cycle-item"][data-key="${k}"]`); if (again) again.focus({ preventScroll: true });
    } else if (a === 'pick-room') {
      S.pickKey = el.dataset.key;
      $('#rooms').innerHTML = S.case.entities.rooms.map((r) => `<button class="pick" data-action="set-room" data-id="${r.id}"><span class="ic" aria-hidden="true">${r.icon}</span><span>${esc(r.name)}</span></button>`).join('');
      openDlg('roomDlg');
    } else if (a === 'set-room') {
      S.st.where[S.pickKey] = el.dataset.id; save(); closeDlg('roomDlg'); renderNotes();
    } else if (a === 'clear-room') {
      delete S.st.where[S.pickKey]; save(); closeDlg('roomDlg'); renderNotes();
    } else if (a === 'dismiss-banner') { S.banner = null; S.flag = []; renderBanner(); renderTags(); }
    else if (a === 'open-accuse') openAccuse();
    else if (a === 'pick-suspect') { S.pick = el.dataset.id; renderPicks(); }
    else if (a === 'confirm-accuse') confirmAccuse();
    else if (a === 'open-result') openResult();
    else if (a === 'share') share();
    else if (a === 'open-case') closeDlg('openDlg');
    else if (a === 'browse-cases') openArchive();
    else if (a === 'close') {
      closeDlg(el.dataset.target);
      if (el.dataset.target === 'howDlg') { store.set('dc:seen', true); startClock(); }
    }
  });
  $('#helpBtn').addEventListener('click', () => openDlg('howDlg'));
  $('#howDlg').addEventListener('close', () => { store.set('dc:seen', true); startClock(); });
  // 'close' also fires for Escape, so every way of dismissing the seal counts as opening the case.
  $('#openDlg').addEventListener('close', () => {
    if (!S.case) return;
    store.set('dc:opened:' + S.case.id, true);
    afterCeremony();
  });

  document.addEventListener('visibilitychange', () => { if (!S.st) return; if (document.hidden) pauseClock(); else startClock(); });
  window.addEventListener('pagehide', pauseClock);
  setInterval(updateTimer, 1000);

  /* ---------- boot ---------- */
  async function init() {
    S.stats = store.get('dc:stats') || { played: 0, won: 0, streak: 0, best: 0, lastWon: null, dist: {} };
    let loaded;
    try { loaded = await loadCase(); }
    catch (e) {
      $('#hero').innerHTML = '<h1>The case file is missing</h1><p class="intro">Couldn’t load today’s case. Check your connection and reload the page.</p>';
      return;
    }
    S.case = loaded.c; S.demo = loaded.demo; S.notToday = !loaded.exact && !loaded.demo;
    S.chosen = !!loaded.chosen;
    S.st = store.get('dc:state:' + S.case.id) || { used: [], items: {}, where: {}, accusations: [], status: 'playing', elapsed: 0 };
    findCulprit();
    renderAll();
    $('#accuseBtn').dataset.action = S.st.status === 'playing' ? 'open-accuse' : 'open-result';
    if (ceremonyDue()) openCeremony(); else afterCeremony();
    window.__dailyCase = { S, sha256hex }; // handy for tests and debugging
  }
  init();
})();
