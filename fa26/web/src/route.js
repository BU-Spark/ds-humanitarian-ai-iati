import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { SplitText } from 'gsap/SplitText';
import { DrawSVGPlugin } from 'gsap/DrawSVGPlugin';
import { MotionPathPlugin } from 'gsap/MotionPathPlugin';
import { Flip } from 'gsap/Flip';

gsap.registerPlugin(ScrollTrigger, SplitText, DrawSVGPlugin, MotionPathPlugin, Flip);
const RM = matchMedia('(prefers-reduced-motion: reduce)').matches;
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const SVGNS = 'http://www.w3.org/2000/svg';
const mk = (tag, attrs, parent) => { const e = document.createElementNS(SVGNS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); parent && parent.appendChild(e); return e; };

/* ---------------- route map ---------------- */
const C = { q: '#9CCBFF', rw: '#7FE0C0', cache: '#F2B544', plan: '#9085e9', res: '#d95926', tpl: '#3987e5', agg: '#5BA8FF', ret: '#199e70',
  free: '#c98500', db: '#0ca30c', chk: '#d55181', sum: '#c9b6ff', ans: '#F2B544', exit: '#E8735A', guard: '#FFE6A8' };
// lib: library name (station opens a library) or null (step only)
const ST = [
  { id: 'q', x: 90, y: 110, t: 'Question', i: '?', c: C.q, lib: null, n: 'Plain English in. No query syntax needed.' },
  { id: 'rw', x: 260, y: 110, t: 'Rewrite', i: '↻', c: C.rw, lib: null, n: 'A follow-up is merged with earlier turns into one complete question.' },
  { id: 'cache', x: 430, y: 110, t: 'Cache', i: '⌁', c: C.cache, lib: null, n: 'Same question on the same data version returns the stored answer.' },
  { id: 'plan', x: 600, y: 110, t: 'Planner', i: 'LLM', c: C.plan, lib: 'Schemas · Examples', n: 'Returns one of six typed plans.' },
  { id: 'res', x: 790, y: 110, t: 'Resolver', i: 'ID', c: C.res, lib: 'Alias groups', n: 'Maps names to publisher and country codes.' },
  { id: 'tpl', x: 150, y: 540, t: 'Templates', i: '21', c: C.tpl, lib: 'Templates', n: '21 tested Cypher templates.' },
  { id: 'agg', x: 345, y: 540, t: 'Aggregate', i: 'Σ', c: C.agg, lib: 'Metrics & Dimensions', n: 'Measure, filters and group-by compiled to Cypher.' },
  { id: 'ret', x: 540, y: 540, t: 'Retrieve', i: '5', c: C.ret, lib: 'Retrieval', n: 'Five tools plus a full-text index.' },
  { id: 'free', x: 735, y: 540, t: 'Free Cypher ×3', i: '{ }', c: C.free, lib: 'Verified queries', n: 'Three drafts; answer only if they agree.' },
  { id: 'db', x: 445, y: 700, t: 'Neo4j graph', i: 'DB', c: C.db, lib: 'Graph schema', n: 'Read-only, typed parameters.' },
  { id: 'chk', x: 250, y: 870, t: 'Checks', i: '✓', c: C.chk, lib: 'Guards', n: 'Evidence contract, number grounding, zero handling.' },
  { id: 'sum', x: 495, y: 870, t: 'Summarize', i: '¶', c: C.sum, lib: null, n: 'Writes only from evidence rows; every number has a source.' },
  { id: 'ans', x: 740, y: 870, t: 'Answer', i: '=', c: C.ans, lib: 'Schemas', n: 'Headline, numbers, sources, follow-ups.' },
  { id: 'abstain', x: 935, y: 300, t: 'Abstain', i: '⊘', c: C.exit, lib: 'Reason codes', n: 'Outside what the data covers.', exit: 1 },
  { id: 'clarify', x: 935, y: 420, t: 'Clarify', i: '?', c: C.exit, lib: 'Clarify rules', n: 'Asks back, with options to tap.', exit: 1 },
  { id: 'cannot', x: 935, y: 960, t: 'Cannot answer', i: '!', c: C.exit, lib: null, n: 'Checks still fail after two retries: says why.', exit: 1 },
];
const GD = [
  { id: 'g1', x: 760, y: 300, t: 'G1 scope', n: 'Plan not expressible in the semantic layer: abstain.' },
  { id: 'g2', x: 760, y: 420, t: 'G2 ambiguity', n: 'Transaction type, currency or organisation unclear: clarify with options.' },
  { id: 'g3', x: 840, y: 620, t: 'G3 consensus', n: 'Three Cypher drafts disagree: clarify instead of picking one.' },
  { id: 'g4', x: 185, y: 960, t: 'G4 grounding', n: 'A number with no source row fails the check.' },
  { id: 'g5', x: 330, y: 960, t: 'G5 zero', n: 'A real zero cites the tables searched; no data means abstain.' },
];
const P = Object.fromEntries([...ST, ...GD].map(s => [s.id, s]));
const curve = (a, b, bend = 0) => { const A = P[a], B = P[b]; const mx = (A.x + B.x) / 2 + bend, my = (A.y + B.y) / 2; return `M${A.x},${A.y} Q${mx},${A.y + (B.y - A.y) * 0.15 + (my - (A.y + B.y) / 2)} ${mx},${my} T${B.x},${B.y}`; };
const line = (pts) => 'M' + pts.map(p => p.join(',')).join(' L');
const sm = (a, b) => { const A = P[a], B = P[b]; const dy = (B.y - A.y) * 0.5; return `M${A.x},${A.y} C${A.x},${A.y + dy} ${B.x},${B.y - dy} ${B.x},${B.y}`; };
const EDGES = [
  ['e_q_rw', `M90,110 L260,110`, 'q'], ['e_rw_cache', `M260,110 L430,110`, 'rw'], ['e_cache_plan', `M430,110 L600,110`, 'cache'], ['e_plan_res', `M600,110 L790,110`, 'plan'],
  ['e_plan_tpl', sm('plan', 'tpl'), 'plan'], ['e_plan_agg', sm('plan', 'agg'), 'plan'], ['e_plan_ret', sm('plan', 'ret'), 'plan'], ['e_plan_free', sm('plan', 'free'), 'plan'],
  ['e_plan_g1', `M600,110 C620,240 700,300 760,300`, 'g'], ['e_g1_abs', `M760,300 L935,300`, 'x'],
  ['e_plan_g2', `M600,110 C640,360 700,420 760,420`, 'g'], ['e_g2_cla', `M760,420 L935,420`, 'x'],
  ['e_tpl_db', sm('tpl', 'db'), 'tpl'], ['e_agg_db', sm('agg', 'db'), 'agg'], ['e_ret_db', sm('ret', 'db'), 'ret'], ['e_free_db', sm('free', 'db'), 'free'],
  ['e_free_g3', `M735,540 C760,600 800,620 840,620`, 'g'], ['e_g3_cla', `M840,620 C900,600 935,520 935,420`, 'x'],
  ['e_db_chk', sm('db', 'chk'), 'db'], ['e_chk_sum', `M250,870 L495,870`, 'chk'], ['e_sum_ans', `M495,870 L740,870`, 'sum'],
  ['e_chk_g4', `M250,870 C230,920 200,950 185,960`, 'g'], ['e_g4_can', `M185,960 C400,1000 800,1000 935,960`, 'x'],
  ['e_chk_g5', `M250,870 C280,930 310,955 330,960`, 'g'], ['e_g5_abs', `M330,960 C620,960 980,700 935,300`, 'x'],
  ['e_retry', `M250,870 C40,860 40,200 600,110`, 'r'],
  ['e_cachehit', `M430,110 C1000,60 1010,900 740,870`, 'h'],
];
const svg = $('#rmap'), gE = mk('g', { class: 'edges' }, svg), gN = mk('g', { class: 'nodes' }, svg);
const defs = mk('defs', {}, svg);
const glow = mk('filter', { id: 'rglow', x: '-50%', y: '-50%', width: '200%', height: '200%' }, defs);
mk('feGaussianBlur', { stdDeviation: '4', result: 'b' }, glow); const fm = mk('feMerge', {}, glow); mk('feMergeNode', { in: 'b' }, fm); mk('feMergeNode', { in: 'SourceGraphic' }, fm);
const E = {};
for (const [id, d, k] of EDGES) {
  const col = k === 'x' ? C.exit : k === 'g' ? C.guard : k === 'r' ? '#d55181' : k === 'h' ? C.cache : (P[k] || {}).c || '#8a96a8';
  mk('path', { d, class: 'base' + (k === 'r' || k === 'h' || k === 'x' ? ' dash' : ''), stroke: col }, gE);
  E[id] = mk('path', { d, class: 'lit', stroke: col, id }, gE);
}
mk('text', { x: 52, y: 520, class: 'retry', transform: 'rotate(-90 52 520)' }, svg).textContent = 'retry, max 2';
const tip = $('#rtip'), N = {};
function showTip(o, ev) {
  tip.innerHTML = `<b>${o.t}</b><span>${o.n}</span>${o.lib ? `<em>Open library · ${o.lib}</em>` : ''}`;
  const r = $('#route .mapwrap').getBoundingClientRect(), b = ev.currentTarget.getBoundingClientRect();
  tip.style.left = Math.min(r.width - 250, Math.max(8, b.left - r.left + b.width / 2 - 120)) + 'px'; tip.style.top = (b.bottom - r.top + 8) + 'px'; tip.classList.add('on');
}
for (const s of ST) {
  const g = mk('g', { class: 'st' + (s.lib ? ' lib' : ' step') + (s.exit ? ' exit' : ''), transform: `translate(${s.x},${s.y})`, style: `--c:${s.c}` }, gN);
  if (s.lib) { g.setAttribute('tabindex', '0'); g.setAttribute('role', 'button'); g.setAttribute('aria-label', `${s.t}: open library ${s.lib}`); }
  mk('circle', { r: 30, class: 'halo' }, g);
  mk('circle', { r: 22, class: 'core' }, g);
  if (s.lib) mk('rect', { x: 13, y: -27, width: 12, height: 9, rx: 2, class: 'badge' }, g);
  const t1 = mk('text', { class: 'ic', y: 4 }, g); t1.textContent = s.i;
  const t2 = mk('text', { class: 'lb', y: s.exit ? 44 : 46 }, g); t2.textContent = s.t;
  g.addEventListener('mouseenter', ev => showTip(s, ev)); g.addEventListener('mouseleave', () => tip.classList.remove('on'));
  g.addEventListener('focus', ev => showTip(s, ev)); g.addEventListener('blur', () => tip.classList.remove('on'));
  if (s.lib) { const open = () => openLib(s); g.addEventListener('click', open); g.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } }); }
  N[s.id] = g;
}
for (const s of GD) {
  const g = mk('g', { class: 'st guard lib', transform: `translate(${s.x},${s.y})`, tabindex: '0', role: 'button', 'aria-label': `${s.t}: open library Guards` }, gN);
  mk('rect', { x: -11, y: -11, width: 22, height: 22, rx: 3, transform: 'rotate(45)', class: 'dia' }, g);
  const t = mk('text', { class: 'gl', y: 30 }, g); t.textContent = s.t;
  const o = { ...s, lib: 'Guards' };
  g.addEventListener('mouseenter', ev => showTip(o, ev)); g.addEventListener('mouseleave', () => tip.classList.remove('on'));
  g.addEventListener('click', () => openLib(o)); g.addEventListener('keydown', e => { if (e.key === 'Enter') openLib(o); });
  N[s.id] = g;
}
const pulse = mk('circle', { r: 5, class: 'pulse', filter: 'url(#rglow)' }, svg);

/* stations open the real library overlay through the page's navigation (constraints/navigation NAV-1..3);
   stations without a library yet show a short note next to the map */
const LIBKEY = { plan: 'planner', res: 'resolver', tpl: 'templates', ret: 'tools', db: 'schema', chk: 'checks',
  g1: 'checks', g2: 'checks', g3: 'checks', g4: 'checks', g5: 'checks' };
function openLib(s) {
  const key = LIBKEY[s.id];
  if (key) { window.dispatchEvent(new CustomEvent('atlas:openlib', { detail: { key, src: N[s.id] } })); return; }
  const p = $('#rlibpanel');
  p.querySelector('h4').textContent = s.lib; p.querySelector('.from').textContent = s.t; p.querySelector('p').textContent = s.n;
  p.querySelector('.note').textContent = '';
  const state = Flip.getState(p);
  p.classList.add('open');
  if (!RM) Flip.from(state, { duration: 0.55, ease: 'expo.out', absolute: true });
}
$('#rlibpanel .x').addEventListener('click', () => $('#rlibpanel').classList.remove('open'));

/* ---------------- scroll story ---------------- */
const STEPS = [
  { k: 'Question', h: 'A question arrives', p: 'Plain English, no query syntax.', on: ['q'], e: [] },
  { k: 'Rewrite', h: 'Follow-ups become whole questions', p: 'A follow-up like “and for WFP?” is merged with the earlier turn into one complete question, so every turn still runs as a single query.', on: ['rw'], e: ['e_q_rw'] },
  { k: 'Cache', h: 'Asked before? Answered before.', p: 'The same question on the same data version returns the stored answer in about a millisecond. A data refresh clears it.', on: ['cache'], e: ['e_rw_cache', 'e_cachehit'] },
  { k: 'Planner', h: 'Six typed plans, nothing else', p: 'The model returns a template, an aggregate, a retrieval, a fallback query, a clarification or an abstention. Anything else fails validation.', on: ['plan', 'res'], e: ['e_cache_plan', 'e_plan_res'] },
  { k: 'Guards G1 · G2', h: 'Unsure? It asks.', p: 'Out of scope ends in an abstention. An unclear term, currency or organisation ends in a clarifying question with options to tap.', on: ['g1', 'g2', 'abstain', 'clarify'], e: ['e_plan_g1', 'e_g1_abs', 'e_plan_g2', 'e_g2_cla'] },
  { k: 'Four roads', h: 'Four ways to the data', p: 'Tested templates, the semantic layer, record retrieval, and a fallback query that runs three times.', on: ['tpl', 'agg', 'ret', 'free'], e: ['e_plan_tpl', 'e_plan_agg', 'e_plan_ret', 'e_plan_free'] },
  { k: 'Neo4j', h: 'One graph, read-only', p: 'Every road ends in the same knowledge graph, with typed parameters. User text never enters a query.', on: ['db'], e: ['e_tpl_db', 'e_agg_db', 'e_ret_db', 'e_free_db', 'e_free_g3', 'e_g3_cla'] },
  { k: 'Checks G3 · G4 · G5', h: 'Numbers must show their receipts', p: 'Fallback drafts must agree. Every number must cite its rows. A real zero is told apart from missing data.', on: ['chk', 'g3', 'g4', 'g5', 'cannot'], e: ['e_db_chk', 'e_chk_g4', 'e_g4_can', 'e_chk_g5', 'e_g5_abs', 'e_retry'] },
  { k: 'Summarize', h: 'Words written from evidence', p: 'A short headline and bullets, written only from the rows. A number that is not in the rows fails the check.', on: ['sum'], e: ['e_chk_sum'] },
  { k: 'Answer', h: 'An answer with receipts, or an honest question', p: 'Either a number you can trace to its rows, or a clear question back. Never a guess.', on: ['ans'], e: ['e_sum_ans'] },
];
const cards = $('#rcards');
cards.innerHTML = STEPS.map((s, i) => `<article class="rcard" data-i="${i}"><div class="num">${String(i + 1).padStart(2, '0')}</div><div class="kick">${s.k}</div><h3>${s.h}</h3><p>${s.p}</p></article>`).join('');
for (const id in E) gsap.set(E[id], { drawSVG: '0%' });
gsap.set('#rmap .st', { opacity: 0.28 });
function litUpTo(i) {
  const on = new Set(), ed = new Set();
  STEPS.slice(0, i + 1).forEach(s => { s.on.forEach(x => on.add(x)); s.e.forEach(x => ed.add(x)); });
  for (const id in N) { gsap.to(N[id], { opacity: on.has(id) ? 1 : 0.28, duration: 0.5, overwrite: 'auto' }); N[id].classList.toggle('now', STEPS[i].on.includes(id)); }
  for (const id in E) gsap.to(E[id], { drawSVG: ed.has(id) ? '100%' : '0%', duration: RM ? 0 : 0.9, ease: 'power2.inOut', overwrite: 'auto' });
  $$('#route .rcard').forEach((c, j) => c.classList.toggle('on', j === i));
  const main = STEPS[i].e[0];
  if (main && !RM) { gsap.killTweensOf(pulse); gsap.set(pulse, { opacity: 1, attr: { fill: getComputedStyle(E[main]).stroke } }); gsap.to(pulse, { motionPath: { path: E[main], align: E[main], alignOrigin: [0.5, 0.5] }, duration: 1.1, ease: 'power2.inOut', onComplete: () => gsap.to(pulse, { opacity: 0, duration: 0.3 }) }); }
  $('#rstepno').textContent = `${String(i + 1).padStart(2, '0')} / ${STEPS.length}`;
}
let cur = -1;
const rt = ScrollTrigger.create({
  trigger: '#route .routepin', start: 'top top', end: () => '+=' + innerHeight * STEPS.length * 0.5, pin: true, scrub: false, invalidateOnRefresh: true,
  onUpdate: self => { const i = Math.min(STEPS.length - 1, Math.floor(self.progress * STEPS.length)); if (i !== cur && mode === 'story') { cur = i; litUpTo(i); } },
});
litUpTo(0); cur = 0;

/* replay a real question (numbers from the live app, 2026-11-19) */
let mode = 'story';
const REPLAYS = {
  q12: { label: '“What is the net sum of Oxfam America expenditure in USD …?”', path: [['q', 'e_q_rw'], ['rw', 'e_rw_cache'], ['cache', 'e_cache_plan'], ['plan', 'e_plan_tpl', 'Planner 2.4 s · transaction_total'], ['tpl', 'e_tpl_db'], ['db', 'e_db_chk', 'Neo4j 0.49 s'], ['chk', 'e_chk_sum', '31 rows cited · sum matches'], ['sum', 'e_sum_ans'], ['ans', null, 'Total 2.9 s · USD 3,781,832.44']] },
  cmp: { label: '“Compare WFP and Oxfam GB spending in Yemen”', path: [['q', 'e_q_rw'], ['rw', 'e_rw_cache'], ['cache', 'e_cache_plan'], ['plan', 'e_plan_g2', 'Planner: “spending” is ambiguous'], ['g2', 'e_g2_cla'], ['clarify', null, 'Asks: disbursements, expenditure or commitments?']] },
};
function replay(key) {
  mode = 'replay'; const R = REPLAYS[key]; $('#rreplaylabel').textContent = R.label;
  $$('#route .rcard').forEach(c => c.classList.remove('on')); $('#rtiming').innerHTML = '';
  for (const id in N) { gsap.killTweensOf(N[id]); gsap.set(N[id], { opacity: 0.18 }); }
  for (const id in E) gsap.set(E[id], { drawSVG: '0%' });
  const tl = gsap.timeline({ defaults: { ease: 'power2.inOut' } });
  R.path.forEach(([n, e, note]) => {
    tl.to(N[n], { opacity: 1, duration: 0.25 }).call(() => { N[n].classList.add('now'); if (note) $('#rtiming').insertAdjacentHTML('beforeend', `<li>${note}</li>`); });
    if (e) tl.to(E[e], { drawSVG: '100%', duration: RM ? 0 : 0.55 }, '<0.1');
    if (n === 'g2') tl.to(N.g2, { scale: 1.6, transformOrigin: '50% 50%', duration: 0.18, yoyo: true, repeat: 3 }, '<');
  });
}
$$('[data-replay]').forEach(b => b.addEventListener('click', () => { $$('[data-replay]').forEach(x => x.classList.toggle('on', x === b)); $$('#rmap .st').forEach(n => n.classList.remove('now')); replay(b.dataset.replay); }));
$('#rbackstory').addEventListener('click', () => { mode = 'story'; $$('[data-replay]').forEach(x => x.classList.remove('on')); $('#rreplaylabel').textContent = ''; $('#rtiming').innerHTML = ''; litUpTo(Math.max(cur, 0)); });

/* section headings: CSS scroll-driven reveal is in the stylesheet; refresh triggers after fonts */
document.fonts.ready.then(() => ScrollTrigger.refresh());
{ let t = 0, h = 0; new ResizeObserver(() => { const nh = document.documentElement.scrollHeight; if (Math.abs(nh - h) < 2) return; h = nh; clearTimeout(t); t = setTimeout(() => ScrollTrigger.refresh(), 120); }).observe(document.body); }
addEventListener('load', () => ScrollTrigger.refresh());

/* ---- skip the walkthrough, and come back to its start (constraints/navigation NAV-6) ---- */
const navH = () => (document.querySelector('nav') || {offsetHeight: 0}).offsetHeight;
function jumpTo(y, el) {
  window.scrollTo({top: Math.max(0, Math.round(y)), behavior: 'instant'});   // the site sets scroll-behavior: smooth; a skip must not glide through every step
  if (el && !RM) gsap.fromTo(el, {opacity: 0, y: 16}, {opacity: 1, y: 0, duration: 0.6, ease: 'power3.out', clearProps: 'transform,opacity'});
}
$('#rskip').addEventListener('click', () => {
  const live = document.getElementById('live'); if (!live) return;
  jumpTo(live.getBoundingClientRect().top + scrollY - navH(), live.querySelector('.reveal') || live);
  const back = document.getElementById('rback'); if (back) back.focus({preventScroll: true});
});
{
  const row = document.querySelector('#live .liverow');
  if (row) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'rpill rback'; b.id = 'rback';
    b.setAttribute('aria-label', 'Back to the start of the route walkthrough');
    b.innerHTML = '<span aria-hidden="true">↺</span> Back to the route';
    row.querySelector('.kicker') ? row.querySelector('.kicker').after(b) : row.prepend(b);
    b.addEventListener('click', () => {
      mode = 'story'; $$('[data-replay]').forEach(x => x.classList.remove('on')); $('#rreplaylabel').textContent = ''; $('#rtiming').innerHTML = '';
      jumpTo(rt.start + 2, document.querySelector('#route .routepin'));
      cur = 0; litUpTo(0);
      $('#rskip').focus({preventScroll: true});
    });
  }
}
window.__atlasRoute = {start: () => rt.start, end: () => rt.end};
