
/* ================= navigation and threads (constraints/navigation NAV-1..5) =================
   One base page (home, a thread, or the libraries index), at most one overlay (the library), and history that
   matches what the user sees: only opening an overlay, entering a thread and leaving a thread push an entry;
   every close path is one Back. This block runs in the same module scope as the code above (assemble.py). */
history.scrollRestoration = 'manual';
const NAV = {base: 'home', overlay: null, thread: null};
let DASH = null, dashPushed = false, threadY = 0;      // the full-dashboard view of one answer (see openDashboard)
let TITLE0 = '';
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
let LAST_THREAD = null;
function showBase(base, tid) {
  if (base === 'thread') LAST_THREAD = tid;
  if (base !== 'home' && DASH) leaveDashboard();
  NAV.base = base; NAV.thread = base === 'thread' ? tid : null;
  document.body.classList.toggle('inthread', base === 'thread');
  document.body.classList.toggle('libindex', base === 'library-index');
  threadEl.hidden = base !== 'thread';
  if (base !== 'thread') { dashHome.after(dash); dash.hidden = false; renderAll(CUR_HOME || EX[exampleId]); }
}
let CUR_HOME = null;
addEventListener('popstate', e => {
  if (!e.state && location.hash) return;          // an in-page anchor (top nav, logo) moved the view: same base, same layer
  const s = e.state || {};
  if (s.ov) { if (s.base && s.base !== NAV.base) restoreBase(s); showOverlay(s.ov.key, s.ov.sub); overlayPushed = true; return; }
  if (NAV.overlay) hideOverlay();
  overlayPushed = false;
  if (s.dash) {                                   // forward into a dashboard entry
    if (NAV.thread !== s.dash.t) {
      if (LAST_THREAD === s.dash.t && TURNS.length) { NAV.thread = s.dash.t; openDashboard(s.dash.id, false); }
      else loadThread(s.dash.t).then(ok => { if (ok && NAV.thread === s.dash.t) openDashboard(s.dash.id, false); });
    }
    else openDashboard(s.dash.id, false);
    dashPushed = true; return;
  }
  if (DASH && s.base === 'thread') { dashPushed = false; const t = DASH.t; leaveDashboard(); returnToThread(t); return; }
  if (DASH) leaveDashboard();
  restoreBase(s);
});
function restoreBase(s) {
  const base = s.base || (location.pathname.startsWith('/t/') ? 'thread' : location.pathname.startsWith('/library') ? 'library-index' : 'home');
  const tid = s.t || (base === 'thread' ? location.pathname.slice(3).split('/')[0] : null);
  if (base === 'thread' && tid !== NAV.thread) return loadThread(tid);
  if (base === NAV.base) return;               // same base: the overlay close already restored the scroll position
  showBase(base, tid);
  if (base === 'home' && typeof s.y === 'number') requestAnimationFrame(() => scrollTo({top: s.y, behavior: 'instant'}));
}

/* ---------------- threads (Google-style follow-ups) ---------------- */
let TURNS = [];
const ask = async (question, thread_id, extra) => {
  const r = await fetch(API.url('/api/ask'), {method: 'POST', headers: {'Content-Type': 'application/json'}, credentials: 'same-origin',
    body: JSON.stringify({question, thread_id: thread_id || null, ...(extra || {})})});
  if (!r.ok) {
    let m = r.status >= 500 ? (r.status === 503 ? '' : INTERNAL_MSG) : 'That question could not be sent. Please shorten or rephrase it.';
    try { const d = (await r.json()).detail; if (typeof d === 'string') m = d; } catch (e) {}
    throw Object.assign(new Error(m || SERVICE_MSG), {status: r.status});
  }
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
const fmtVal = v => /^-?\d+(\.\d+)?$/.test(String(v ?? '')) ? Number(v).toLocaleString('en-US', {minimumFractionDigits: String(v).includes('.') ? 2 : 0, maximumFractionDigits: 2}) : (v ?? '');
const LIST_TOOLS = ['kb_search', 'rt_activities'];        // one fact per activity: key = identifier, value = title or publisher
const isList = a => LIST_TOOLS.includes(a.tool);
const fmtFact = (k, f, raw, labels) => {
  f = f || {}; const n = Number.isFinite(f.evidence_n) ? f.evidence_n : null;
  const lab = labels && typeof labels[k] === 'string' ? labels[k] : k;     // readable names for refs and slugs (W5)
  const num = /^-?\d+(\.\d+)?$/.test(String(f.value ?? ''));          // words (a country name) are not set as a big number
  return `<div class="tf"><span title="${esc(k)}">${esc(lab)}</span><b${num ? '' : ' class="tt"'}>${esc(raw ? (f.value ?? '') : fmtVal(f.value))}</b>${n ? `<em>${n} source row${n === 1 ? '' : 's'}</em>` : ''}</div>`;
};
/* a failed request: our own 4xx messages are plain words; anything else (5xx, network) gets one fixed sentence */
const SERVICE_MSG = 'The answer service is not reachable right now. Please try again in a minute.';
const INTERNAL_MSG = 'Something went wrong on our side while answering. Please try again.';
/* our own messages (4xx, and 5xx with a plain detail) are shown as written; a network failure gets the fixed sentence */
const serviceMsg = err => (err && err.status && err.message) ? err.message : SERVICE_MSG;
const STATUS_TXT = {answer: 'Answered · evidence checked', clarify: 'Needs one detail', abstain: 'Outside what the data covers'};
/* turn kinds: failed (no facts with an error), no match (an answer with no facts, no error and an explanation),
   topic_scope clarify (no data field for the topic), regular answer / clarify / abstain */
function turnKind(a) {
  const n = Object.keys(a.facts || {}).length;
  if (a.unavailable) return 'unavailable';             // a service outage: plain words, never a check failure
  if (a.chat) return 'chat';                          // greeting, thanks, help or off-topic: a plain reply with example buttons
  if (a.status === 'answer' && !n && !a.error && a.explanation) return 'nomatch';
  if (a.status === 'answer' && (!n || a.error)) return 'failed';
  if (a.status === 'abstain' && (a.reasons || []).includes('checks_failed')) return 'failed';   // QF-19: retries exhausted
  if (a.status === 'clarify' && (a.reasons || []).includes('topic_scope')) return 'topic';
  return a.status;
}
const showsDash = a => turnKind(a) === 'answer' && !isList(a);
function turnHtml(res) {
  const a = res.answer, t = res.thread || {}, facts = Object.entries(a.facts || {}), k = turnKind(a);
  const unchecked = k === 'answer' && a.evidence_count === 0;     // no source row cited: never "evidence checked" (W2)
  const label = {failed: 'Could not answer reliably', nomatch: a.tool === 'kb_search' ? 'No matching activities found' : 'Nothing matched in the data',
                 topic: 'No data field for this topic',
                 answer: unchecked ? 'Answered · no source rows cited' : undefined,
                 unavailable: {database: 'Database not reachable', internal: 'Something went wrong'}[a.unavailable] || 'Service not reachable'}[k]
    || STATUS_TXT[a.status] || esc(a.status);
  const cls = k === 'failed' ? 'stop' : k === 'answer' ? 'ok' : 'warn';
  const opts = (t.options || []).filter(o => typeof o === 'string' && o.trim());
  const host = typeof a.host_text === 'string' && a.host_text.trim() ? a.host_text.trim() : '';   // the host's words (src/host.py)
  const expl = host || (k === 'failed' ? (a.status === 'abstain' && a.explanation ? a.explanation : FAIL_MSG) : (a.explanation || ''));
  let body = k === 'chat' ? '' : `<span class="tstat ${cls}">${label}</span>`;
  if (k === 'answer') {
    if (host) body += `<p class="thost">${esc(host)}</p>`;                       // the host introduces the figures below
    else if (typeof a.sentence === 'string' && a.sentence.trim()) body += `<p class="tsent">${esc(a.sentence)}</p>`;
    const shown = facts.slice(0, isList(a) ? 10 : a.tool === 'dataset_scope' ? 20 : 6);   // the dataset's own lists are short: all of it
    body += `<div class="tfacts${isList(a) ? ' tlist' : ''}">${shown.map(([key, f]) => fmtFact(key, f, isList(a), a.labels)).join('')}</div>`;
    const total = Math.max(Number.isFinite(a.list_total) ? a.list_total : 0, facts.length);
    if (a.list_truncated) body += `<p class="tmore">Showing the first ${shown.length}; more may match. Ask to narrow down.</p>`;
    else if (total > shown.length) body += `<p class="tmore">Showing ${shown.length} of ${total.toLocaleString('en-US')}; ask to narrow down.</p>`;
  }
  if (k !== 'answer' && expl) body += `<p class="texpl">${esc(expl)}</p>`;
  if (opts.length) body += `<div class="opts">${opts.map(o => `<button type="button" data-opt="${esc(o)}">${esc(o)}</button>`).join('')}</div>`;
  /* reason codes and the engine's own wording are for people checking the system, not part of the conversation */
  const detail = typeof a.detail === 'string' && a.detail.trim() && !expl.trim().startsWith(a.detail.trim()) ? a.detail.trim() : '';   // only when it adds something
  if ((a.reasons || []).length || detail) body += `<details class="tdetail"><summary>Details</summary>${
    detail ? `<p>${esc(detail)}</p>` : ''}${(a.reasons || []).length ? `<div class="reasons">${a.reasons.map(r => `<code>${esc(r)}</code>`).join('')}</div>` : ''}</details>`;
  if (showsDash(a)) body += `<button type="button" class="showdash">Show the evidence dashboard</button>`;
  if (k === 'answer' && !unchecked && t.confirm && showsDash(a)) body += `<div class="confirm"><span>Is this what you were looking for?</span>${
    ['Yes, open the dashboard', 'Not quite'].map(o => `<button type="button" data-opt="${esc(o)}" data-for="${esc(a.id)}">${esc(o)}</button>`).join('')}</div>`;
  if ((t.fills || []).length) body += `<div class="fills">${t.fills.map(f => `<button type="button" data-fill="${esc(f.fill)}">${esc(f.label)}</button>`).join('')}</div>`;
  const sugs = (t.suggestions || []).filter(o => typeof o === 'string' && o.trim());
  if (k === 'answer' && sugs.length) body += `<div class="sugs"><span>Try next</span>${sugs.map(o => `<button type="button" data-opt="${esc(o)}">${esc(o)}</button>`).join('')}</div>`;
  /* at most one "Understood as" line: the plan in plain words; for a follow-up without one, the rewritten question */
  const ua = a.status === 'answer' && typeof a.understood_as === 'string' && a.understood_as.trim()
    ? `<div class="ua uaplan">Understood as: ${esc(a.understood_as)}</div>`
    : t.rewritten && t.standalone ? `<div class="ua">Understood as: “${esc(t.standalone)}”</div>` : '';
  return `<div class="qbubble">${esc(a.question)}</div>${ua}<div class="abox">${body}</div><div class="dslot"></div>`;
}
function placeDash(i) {
  const res = TURNS[i]; if (!res) return;
  const slot = turnsEl.querySelectorAll('.turn')[i].querySelector('.dslot');
  const show = showsDash(res.answer);
  turnsEl.querySelectorAll('.turn').forEach((n, j) => n.classList.toggle('active', j === i));
  if (!show) { dash.hidden = true; return; }      // never leave an earlier answer's dashboard under a question it does not answer
  slot.appendChild(dash); dash.hidden = false; renderAll(res);
}
function addTurn(res) {
  TURNS.push(res);
  const n = document.createElement('div'); n.className = 'turn'; n.innerHTML = turnHtml(res);
  turnsEl.appendChild(n);
  n.querySelectorAll('[data-opt]').forEach(b => b.onclick = () => {
    b.parentElement.querySelectorAll('[data-opt]').forEach(x => { x.disabled = true; x.classList.toggle('chosen', x === b); });
    followUp(b.dataset.opt, b.dataset.for ? {confirm_for: b.dataset.for} : null);   // a confirm button names its answer
  });
  const sd = n.querySelector('.showdash'); if (sd) sd.onclick = () => placeDash(TURNS.indexOf(res));
  n.querySelectorAll('[data-fill]').forEach(b => b.onclick = () => {        // fills the box; the user finishes the sentence
    const fin = document.getElementById('followin'); fin.value = b.dataset.fill; fin.focus(); fin.setSelectionRange(fin.value.length, fin.value.length);
  });
  placeDash(TURNS.length - 1);
  n.scrollIntoView({behavior: RM ? 'instant' : 'smooth', block: 'start'});
}
async function followUp(q, extra) {
  q = (q || '').trim(); if (!q) return;
  const fin = document.getElementById('followin'), ff = document.getElementById('followform');
  const pend = document.createElement('div'); pend.className = 'turn pending';
  pend.innerHTML = `<div class="qbubble">${esc(q)}</div><div class="loadpill"><i></i><i></i><i></i> Planning · querying the graph · checking evidence</div>`;
  turnsEl.appendChild(pend); pend.scrollIntoView({behavior: RM ? 'instant' : 'smooth', block: 'start'});
  ff.classList.add('busy'); fin.value = '';
  try {
    const startedIn = NAV.thread;
    const res = await ask(q, startedIn, extra);
    pend.remove();
    if (NAV.base !== 'thread' || NAV.thread !== startedIn) return;     // user navigated away; the server keeps the turn
    const tid = res.thread && res.thread.id;
    if (res.thread && res.thread.reset && TURNS.length) {     // the server no longer had this conversation (W3)
      const note = document.createElement('div'); note.className = 'turn expired';
      note.innerHTML = `<p class="texpl">Earlier turns in this conversation expired, so this question was answered on its own. If it refers to an earlier question, please ask it in full.</p>`;
      turnsEl.appendChild(note);
    }
    if (tid && NAV.thread !== tid) { NAV.thread = tid; history.replaceState({base: 'thread', t: tid}, '', '/t/' + tid); }
    addTurn(res);
    const act = res.thread && res.thread.action;
    if (act && act.open_dashboard) openDashboard(act.open_dashboard, true);   // live replies only, never on a replay
  } catch (err) {
    pend.querySelector('.loadpill').outerHTML = `<p class="texpl">${esc(serviceMsg(err))}</p>`;
  } finally { ff.classList.remove('busy'); fin.focus({preventScroll: true}); }
}
async function loadThread(tid) {
  showBase('thread', tid); TURNS = []; turnsEl.innerHTML = '';
  if (!tid || tid === 'new') return;
  try {
    const r = await fetch(API.url('/api/thread/' + encodeURIComponent(tid)), {credentials: 'same-origin'});
    if (!r.ok) throw new Error(r.status === 404 ? 'This conversation is not available in this browser. Threads are kept per browser and are cleared when the service restarts.' : 'HTTP ' + r.status);
    const t = await r.json();
    if (NAV.base !== 'thread' || NAV.thread !== tid) return false;      // the user left while it loaded (NAV in-flight rule)
    t.turns.forEach(addTurn); return true;
  } catch (err) { turnsEl.innerHTML = `<div class="turn"><p class="texpl">${esc(err.message)}</p></div>`; }
}
document.getElementById('followform').addEventListener('submit', e => { e.preventDefault(); followUp(document.getElementById('followin').value); });
document.getElementById('closethread').onclick = leaveThread;
document.getElementById('newthread').onclick = () => { history.pushState({base: 'thread', t: null}, '', '/t/new'); TURNS = []; turnsEl.innerHTML = ''; NAV.thread = null; dash.hidden = true; document.getElementById('followin').focus(); };

/* the hero question box starts a thread when the answer service is live (submitAsk, patched in assemble.py);
   home keeps the example dashboard: remember which one is shown */
const _renderAll = renderAll;
renderAll = function (res) { if (NAV.base !== 'thread') CUR_HOME = res; _renderAll(res); };

/* ---------------- full dashboard of one answer: /t/<thread>/d/<answer id> ----------------
   Opened from "Yes, open the dashboard". It shows THIS turn's real result (never the home example), names the question,
   and is one history entry: Back (or Esc, or the banner button) returns to the conversation where it was (NAV-1, NAV-2). */
const fromEl = document.createElement('div');
fromEl.id = 'fromthread'; fromEl.className = 'fromthread'; fromEl.hidden = true;
fromEl.setAttribute('role', 'region'); fromEl.setAttribute('aria-label', 'Dashboard of an answer from your conversation');
fromEl.innerHTML = '<span>From your conversation</span><b id="fromq" aria-live="polite"></b><button type="button" id="backthread">Back to the conversation</button>';
dashHome.before(fromEl);
const dashPath = (tid, id) => '/t/' + tid + '/d/' + encodeURIComponent(id);
function openDashboard(id, push) {
  const res = TURNS.find(r => r.answer && r.answer.id === id && !r.answer.chat);
  if (!res || !NAV.thread) return false;
  const tid = NAV.thread;
  const scroller = turnsEl.parentElement;           // the conversation scrolls inside <main>, not the window
  threadY = scroller ? scroller.scrollTop : 0;
  if (push) { history.pushState({base: 'home', dash: {t: tid, id}}, '', dashPath(tid, id)); dashPushed = true; }
  DASH = {t: tid, id};
  showBase('home');
  _renderAll(res);                                   // this answer, not the home example (CUR_HOME is left alone)
  const q = (res.thread && res.thread.standalone) || res.answer.question || '';
  document.getElementById('fromq').textContent = '\u201c' + q + '\u201d';
  document.getElementById('liveq').textContent = '"' + q + '"';
  fromEl.hidden = false; document.body.classList.add('fromdash');
  if (!TITLE0) TITLE0 = document.title;
  document.title = 'Dashboard: ' + q + ' \u00b7 IATI Atlas';
  requestAnimationFrame(() => document.getElementById('backthread').focus({preventScroll: true}));
  requestAnimationFrame(() => document.getElementById('live').scrollIntoView({behavior: 'instant', block: 'start'}));
  return true;
}
function closeDashboard() {                          // Back to the conversation: one Back when we pushed, else replace
  if (!DASH) return;
  if (dashPushed) { dashPushed = false; history.back(); return; }
  const t = DASH.t; history.replaceState({base: 'thread', t}, '', '/t/' + t); leaveDashboard(); returnToThread(t);
}
function leaveDashboard() {
  const was = DASH; DASH = null; fromEl.hidden = true; document.body.classList.remove('fromdash');
  if (TITLE0) document.title = TITLE0;
  if (was) requestAnimationFrame(() => {             // focus returns to the Yes button of that answer, else the input
    const btn = [...document.querySelectorAll('#turns [data-for]')].find(b => b.dataset.for === was.id && /^Yes/.test(b.textContent));
    (btn && !btn.disabled ? btn : document.getElementById('followin')).focus({preventScroll: true});
  });
}
function returnToThread(tid) {
  if (TURNS.length && LAST_THREAD === tid) {         // the conversation is still in the page: no reload, same place
    showBase('thread', tid); const sc = turnsEl.parentElement, to = () => { if (sc) sc.scrollTop = threadY; };
    requestAnimationFrame(to); setTimeout(to, 250);   // again once the dashboards and fonts have re-laid out
  } else loadThread(tid);
}
document.getElementById('backthread').onclick = closeDashboard;
addEventListener('keydown', e => { if (e.key === 'Escape' && DASH && !NAV.overlay) { e.preventDefault(); closeDashboard(); } });

/* ---------------- first load: deep links ---------------- */
{
  const p = location.pathname;
  const m = p.match(/^\/library(?:\/([^/]+)(?:\/(.+))?)?\/?$/);
  if (m) {
    showBase('library-index');
    history.replaceState({base: 'library-index'}, '', '/library');
    document.getElementById('libindex').scrollIntoView({behavior: 'instant'});
    if (m[1] && libKey(m[1])) openOverlay(m[1], m[2] ? decodeURIComponent(m[2]) : null);
  } else if (/^\/t\/[^/]+\/d\/[^/]+$/.test(p)) {
    const [, tid, id] = p.match(/^\/t\/([^/]+)\/d\/([^/]+)$/);
    history.replaceState({base: 'thread', t: tid}, '', '/t/' + tid);
    loadThread(tid).then(ok => {
      if (!ok || NAV.base !== 'thread' || NAV.thread !== tid) return;      // left, or the thread is not available
      if (!openDashboard(decodeURIComponent(id), true)) {
        const n = document.createElement('div'); n.className = 'turn';
        n.innerHTML = '<p class="texpl">That dashboard is no longer in this conversation (older answers are dropped after a while). Ask the question again to see it.</p>';
        turnsEl.appendChild(n);
      }
    });
  } else if (p.startsWith('/t/')) {
    history.replaceState({base: 'thread', t: p.slice(3)}, '', p); loadThread(p.slice(3));
  } else history.replaceState({base: 'home', y: 0}, '', p + location.hash);
}
document.getElementById('libindexgrid').innerHTML = Object.keys(TITLES).map(k => `<button class="mod" data-lib="${k}"><span>Library</span><b>${esc(TITLES[k])}</b></button>`).join('');
window.__atlasNav = {
  state: () => ({base: NAV.base, overlay: NAV.overlay ? libPath(NAV.overlay.key, NAV.overlay.sub) : null, thread: NAV.thread, dash: DASH}),
  open: path => { const m = String(path).match(/^\/library\/([^/]+)(?:\/(.+))?$/); if (m) openOverlay(m[1], m[2] ? decodeURIComponent(m[2]) : null); },
};
