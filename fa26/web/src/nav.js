
/* ================= navigation and threads (constraints/navigation NAV-1..5) =================
   One base page (home, a thread, or the libraries index), at most one overlay (the library), and history that
   matches what the user sees: only opening an overlay, entering a thread and leaving a thread push an entry;
   every close path is one Back. This block runs in the same module scope as the code above (assemble.py). */
history.scrollRestoration = 'manual';
const NAV = {base: 'home', overlay: null, thread: null};
const ALIAS = {guards: 'checks', guard: 'checks', retrieval: 'tools', graph: 'schema', neo4j: 'schema'};
const libKey = k => (LIB[k] ? k : ALIAS[k] && LIB[ALIAS[k]] ? ALIAS[k] : null);
const libPath = (k, sub) => '/library/' + k + (sub ? '/' + encodeURIComponent(sub) : '');
const threadEl = document.getElementById('thread'), turnsEl = document.getElementById('turns');
const dash = document.getElementById('dash'), dashHome = document.getElementById('dashhome');
lib.setAttribute('role', 'dialog'); lib.setAttribute('aria-modal', 'true'); lib.setAttribute('aria-label', 'Library');
let overlayPushed = false, savedY = 0;

function setInert(on) {
  [...document.body.children].forEach(n => {
    if (n === lib || n.tagName === 'SCRIPT') return;
    on ? n.setAttribute('inert', '') : n.removeAttribute('inert');
  });
}
function showOverlay(k, sub, src) {
  savedY = scrollY;
  if (lib.hidden) openLib(k, src || document.getElementById('close'), sub); else { renderLib(k); if (sub) renderDetail(k, sub); }
  NAV.overlay = {key: k, sub: sub || null}; setInert(true); libTabs();
}
function hideOverlay() {
  if (lib.hidden && !NAV.overlay) return;
  NAV.overlay = null; setInert(false); closeLib();
  const y = savedY, to = () => scrollTo({top: y, behavior: 'instant'});
  requestAnimationFrame(to); setTimeout(to, 300);   // again after the pinned route re-measures (NAV-5)
}
/* open: push one entry; moves inside the overlay replace it */
function openOverlay(k, sub, src) {
  k = libKey(k); if (!k) return;
  const st = {ov: {key: k, sub: sub || null}, base: NAV.base, t: NAV.thread};
  if (NAV.overlay) history.replaceState(st, '', libPath(k, sub)); else { history.pushState(st, '', libPath(k, sub)); overlayPushed = true; }
  showOverlay(k, sub, src);
}
function moveInOverlay(k, sub) {
  NAV.overlay = {key: k, sub: sub || null};
  history.replaceState({ov: NAV.overlay, base: NAV.base, t: NAV.thread}, '', libPath(k, sub));
}
/* every close path: Esc, the close button, the first crumb */
function closeOverlay() {
  if (!NAV.overlay) return;
  if (overlayPushed) { overlayPushed = false; history.back(); return; }
  history.replaceState({base: NAV.base, t: NAV.thread}, '', baseUrl()); hideOverlay();   // cold deep link: no entry to go back to
}
const baseUrl = () => NAV.base === 'thread' && NAV.thread ? '/t/' + NAV.thread : NAV.base === 'library-index' ? '/library' : '/';


/* the library's close button, Esc and crumbs call closeOverlay / moveInOverlay (patched in assemble.py) */
window.addEventListener('atlas:openlib', e => openOverlay(e.detail.key, e.detail.sub, e.detail.src));
const _renderDetail = renderDetail;
renderDetail = function (k, id) { _renderDetail(k, id); if (NAV.overlay) moveInOverlay(k, id); };
/* library switcher inside the overlay: moves, not new history entries */
function libTabs() {
  let bar = document.getElementById('libtabs');
  if (!bar) { bar = document.createElement('div'); bar.id = 'libtabs'; bar.className = 'libtabs'; $('#crumbs').after(bar); }
  bar.innerHTML = Object.keys(TITLES).map(k => `<button type="button" data-overlay-link data-k="${k}" class="${NAV.overlay && NAV.overlay.key === k ? 'on' : ''}">${esc(TITLES[k])}</button>`).join('');
  bar.querySelectorAll('button').forEach(b => b.onclick = () => { renderLib(b.dataset.k); moveInOverlay(b.dataset.k); libTabs(); });
}

/* ---------------- bases: home, thread, libraries index ---------------- */
function showBase(base, tid) {
  NAV.base = base; NAV.thread = base === 'thread' ? tid : null;
  document.body.classList.toggle('inthread', base === 'thread');
  document.body.classList.toggle('libindex', base === 'library-index');
  threadEl.hidden = base !== 'thread';
  if (base !== 'thread') { dashHome.after(dash); dash.hidden = false; renderAll(CUR_HOME || EX[exampleId]); }
}
let CUR_HOME = null;
addEventListener('popstate', e => {
  const s = e.state || {};
  if (s.ov) { if (s.base && s.base !== NAV.base) restoreBase(s); showOverlay(s.ov.key, s.ov.sub); overlayPushed = true; return; }
  if (NAV.overlay) hideOverlay();
  overlayPushed = false;
  restoreBase(s);
});
function restoreBase(s) {
  const base = s.base || (location.pathname.startsWith('/t/') ? 'thread' : location.pathname.startsWith('/library') ? 'library-index' : 'home');
  const tid = s.t || (base === 'thread' ? location.pathname.slice(3) : null);
  if (base === 'thread' && tid !== NAV.thread) return loadThread(tid);
  if (base === NAV.base) return;               // same base: the overlay close already restored the scroll position
  showBase(base, tid);
  if (base === 'home' && typeof s.y === 'number') requestAnimationFrame(() => scrollTo({top: s.y, behavior: 'instant'}));
}

/* ---------------- threads (Google-style follow-ups) ---------------- */
let TURNS = [];
const ask = async (question, thread_id) => {
  const r = await fetch(API.url('/api/ask'), {method: 'POST', headers: {'Content-Type': 'application/json'}, credentials: 'same-origin',
    body: JSON.stringify({question, thread_id: thread_id || null})});
  if (!r.ok) { let m = 'HTTP ' + r.status; try { m = (await r.json()).detail || m; } catch (e) {} throw new Error(m); }
  return r.json();
};
function enterThread(push) {
  if (push) {
    homeY = scrollY;
    history.replaceState({...(history.state || {}), y: homeY}, '', location.pathname + location.hash);
    history.pushState({base: 'thread', t: null}, '', '/t/new');
  }
  TURNS = []; turnsEl.innerHTML = ''; showBase('thread', null);
  document.getElementById('followin').focus({preventScroll: true});
}
let homeY = 0;
function leaveThread() {          /* leaving a thread pushes an entry (NAV-2): Back returns to the thread */
  history.pushState({base: 'home', y: homeY}, '', '/'); showBase('home');
  requestAnimationFrame(() => scrollTo({top: homeY, behavior: 'instant'}));
}
const fmtVal = v => /^-?\d+(\.\d+)?$/.test(String(v)) ? Number(v).toLocaleString('en-US', {minimumFractionDigits: String(v).includes('.') ? 2 : 0, maximumFractionDigits: 2}) : v;
const fmtFact = (k, f) => `<div class="tf"><span>${esc(k)}</span><b>${esc(fmtVal(f.value))}</b>${f.evidence_n == null ? '' : `<em>${f.evidence_n} source row${f.evidence_n === 1 ? '' : 's'}</em>`}</div>`;
const STATUS_TXT = {answer: 'Answered · evidence checked', clarify: 'Needs one detail', abstain: 'Outside what the data covers'};
function turnHtml(res) {
  const a = res.answer, t = res.thread || {}, facts = Object.entries(a.facts || {});
  const failed = a.status === 'answer' && (!facts.length || !!a.error);
  const kind = failed ? 'stop' : a.status === 'answer' ? 'ok' : 'warn';
  let body = `<span class="tstat ${kind}">${failed ? 'Could not answer reliably' : STATUS_TXT[a.status] || esc(a.status)}</span>`;
  if (facts.length && !failed) body += `<div class="tfacts">${facts.slice(0, 6).map(([k, f]) => fmtFact(k, f)).join('')}</div>`;
  if (a.status !== 'answer' || failed) body += `<p class="texpl">${esc(failed ? FAIL_MSG : a.explanation)}</p>`;
  if ((a.reasons || []).length) body += `<div class="reasons">${a.reasons.map(r => `<code>${esc(r)}</code>`).join('')}</div>`;
  if ((t.options || []).length) body += `<div class="opts">${t.options.map(o => `<button type="button" data-opt="${esc(o)}">${esc(o)}</button>`).join('')}</div>`;
  if (facts.length && !failed) body += `<button type="button" class="showdash">Show the evidence dashboard</button>`;
  return `<div class="qbubble">${esc(a.question)}</div>${t.rewritten ? `<div class="ua">Understood as: “${esc(t.standalone)}”</div>` : ''}<div class="abox">${body}</div><div class="dslot"></div>`;
}
function placeDash(i) {
  const res = TURNS[i]; if (!res) return;
  const slot = turnsEl.querySelectorAll('.turn')[i].querySelector('.dslot');
  const show = Object.keys(res.answer.facts || {}).length > 0 && !res.answer.error;
  turnsEl.querySelectorAll('.turn').forEach((n, j) => n.classList.toggle('active', j === i));
  if (!show) { dash.hidden = true; return; }      // never leave an earlier answer's dashboard under a question it does not answer
  slot.appendChild(dash); dash.hidden = false; renderAll(res);
}
function addTurn(res) {
  TURNS.push(res);
  const n = document.createElement('div'); n.className = 'turn'; n.innerHTML = turnHtml(res);
  turnsEl.appendChild(n);
  n.querySelectorAll('[data-opt]').forEach(b => b.onclick = () => {
    n.querySelectorAll('[data-opt]').forEach(x => { x.disabled = true; x.classList.toggle('chosen', x === b); });
    followUp(b.dataset.opt);
  });
  const sd = n.querySelector('.showdash'); if (sd) sd.onclick = () => placeDash(TURNS.indexOf(res));
  placeDash(TURNS.length - 1);
  n.scrollIntoView({behavior: RM ? 'instant' : 'smooth', block: 'start'});
}
async function followUp(q) {
  q = (q || '').trim(); if (q.length < 3) return;
  const fin = document.getElementById('followin'), ff = document.getElementById('followform');
  const pend = document.createElement('div'); pend.className = 'turn pending';
  pend.innerHTML = `<div class="qbubble">${esc(q)}</div><div class="loadpill"><i></i><i></i><i></i> Planning · querying the graph · checking evidence</div>`;
  turnsEl.appendChild(pend); pend.scrollIntoView({behavior: RM ? 'instant' : 'smooth', block: 'start'});
  ff.classList.add('busy'); fin.value = '';
  try {
    const startedIn = NAV.thread;
    const res = await ask(q, startedIn);
    pend.remove();
    if (NAV.base !== 'thread' || NAV.thread !== startedIn) return;     // user navigated away; the server keeps the turn
    const tid = res.thread && res.thread.id;
    if (tid && NAV.thread !== tid) { NAV.thread = tid; history.replaceState({base: 'thread', t: tid}, '', '/t/' + tid); }
    addTurn(res);
  } catch (err) {
    pend.querySelector('.loadpill').outerHTML = `<p class="texpl">The answer service returned an error: ${esc(err.message)}</p>`;
  } finally { ff.classList.remove('busy'); fin.focus({preventScroll: true}); }
}
async function loadThread(tid) {
  showBase('thread', tid); TURNS = []; turnsEl.innerHTML = '';
  if (!tid || tid === 'new') return;
  try {
    const r = await fetch(API.url('/api/thread/' + encodeURIComponent(tid)), {credentials: 'same-origin'});
    if (!r.ok) throw new Error(r.status === 404 ? 'This conversation is not available in this browser. Threads are kept per browser and are cleared when the service restarts.' : 'HTTP ' + r.status);
    const t = await r.json(); t.turns.forEach(addTurn);
  } catch (err) { turnsEl.innerHTML = `<div class="turn"><p class="texpl">${esc(err.message)}</p></div>`; }
}
document.getElementById('followform').addEventListener('submit', e => { e.preventDefault(); followUp(document.getElementById('followin').value); });
document.getElementById('closethread').onclick = leaveThread;
document.getElementById('newthread').onclick = () => { history.pushState({base: 'thread', t: null}, '', '/t/new'); TURNS = []; turnsEl.innerHTML = ''; NAV.thread = null; dash.hidden = true; document.getElementById('followin').focus(); };

/* the hero question box starts a thread when the answer service is live (submitAsk, patched in assemble.py);
   home keeps the example dashboard: remember which one is shown */
const _renderAll = renderAll;
renderAll = function (res) { if (NAV.base !== 'thread') CUR_HOME = res; _renderAll(res); };

/* ---------------- first load: deep links ---------------- */
{
  const p = location.pathname;
  const m = p.match(/^\/library(?:\/([^/]+)(?:\/(.+))?)?\/?$/);
  if (m) {
    showBase('library-index');
    history.replaceState({base: 'library-index'}, '', '/library');
    document.getElementById('libindex').scrollIntoView({behavior: 'instant'});
    if (m[1] && libKey(m[1])) openOverlay(m[1], m[2] ? decodeURIComponent(m[2]) : null);
  } else if (p.startsWith('/t/')) {
    history.replaceState({base: 'thread', t: p.slice(3)}, '', p); loadThread(p.slice(3));
  } else history.replaceState({base: 'home', y: 0}, '', p + location.hash);
}
document.getElementById('libindexgrid').innerHTML = Object.keys(TITLES).map(k => `<button class="mod" data-lib="${k}"><span>Library</span><b>${esc(TITLES[k])}</b></button>`).join('');
window.__atlasNav = {
  state: () => ({base: NAV.base, overlay: NAV.overlay ? libPath(NAV.overlay.key, NAV.overlay.sub) : null, thread: NAV.thread}),
  open: path => { const m = String(path).match(/^\/library\/([^/]+)(?:\/(.+))?$/); if (m) openOverlay(m[1], m[2] ? decodeURIComponent(m[2]) : null); },
};
