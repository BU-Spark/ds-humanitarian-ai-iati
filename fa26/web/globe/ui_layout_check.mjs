// Layout guardrail for the Atlas page: the globe must never cover text, at any common screen size.
//
//   python fa26/web/server.py                                  # or any URL serving fa26/web/static
//   cd fa26/web/globe && npm install && npx playwright install chromium   (once)
//   npm run check:layout -- http://127.0.0.1:8080
//
// For every viewport in VIEWPORTS it checks, after the globe settles:
//   1. hero: each text block (headline, lead, ask box, buttons, stats) keeps MIN_GAP px from the globe disc
//   2. hotspots: each active story card keeps MIN_GAP px from the globe disc
//   3. the page never scrolls sideways
//   4. every visible button, link and library trigger in #engine, #route and #live is hit-testable, and the globe canvas is
//      never the top element anywhere in those sections (an invisible layer on top shows a grab cursor and eats clicks)
//   6. pinned sections: the route block pins at the top, is fully visible, and the page scrolls on past it;
//      Skip jumps to the next section and that section's Back returns to step 01
//   5. navigation (see web/README.md, Navigation spec): one Back closes an overlay, Esc equals Back,
//      scroll restored after an overlay, base inert under an overlay, cold deep links have a base page;
//      reported as pending until the page exposes window.__atlasNav
// The globe disc comes from the page itself (window.__atlasGlobe.layout(): solved centre and radius in px), so the
// check measures what the layout code decided, not a guess. Exit code 1 on any failure; screenshots of failures go
// to ./ui-check-out/.
import {createRequire} from 'module';
import fs from 'fs';
const {chromium} = createRequire(import.meta.url)('playwright');

const URL = process.argv[2] || 'http://127.0.0.1:8080/';
const MIN_GAP = 16;
const VIEWPORTS = [
  [390, 844], [768, 1024], [1024, 768], [1210, 756], [1280, 720], [1366, 768],
  [1440, 900], [1512, 982], [1728, 1117], [1920, 1080], [2560, 1440],
];
const HERO_BLOCKS = ['.hero h1', '.hero .lead', '.hero .askbox', '.hero .hbtns', '.hero .stats'];

function gap(c, b) {   // px between a circle and a rectangle; negative means overlap
  const dx = Math.max(b.left - c.cx, 0, c.cx - b.right), dy = Math.max(b.top - c.cy, 0, c.cy - b.bottom);
  return Math.hypot(dx, dy) - c.r;
}

const browser = await chromium.launch({args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist']});
const rows = [], navRows = []; let failed = 0;
fs.mkdirSync('ui-check-out', {recursive: true});
for (const [w, h] of VIEWPORTS) {
  const page = await browser.newPage({viewport: {width: w, height: h}});
  await page.goto(URL, {waitUntil: 'networkidle'});
  await page.waitForFunction(() => window.__atlasGlobe, null, {timeout: 15000});
  await page.waitForTimeout(1200);
  const hero = await page.evaluate(sel => {
    const c = window.__atlasGlobe.layout();
    return {c, boxes: sel.map(s => { const e = document.querySelector(s); if (!e) return null; const b = e.getBoundingClientRect(); return {s, left: b.left, right: b.right, top: b.top, bottom: b.bottom}; }).filter(Boolean),
      hscroll: document.documentElement.scrollWidth - innerWidth};
  }, HERO_BLOCKS);
  const checks = hero.boxes.map(b => ({where: 'hero ' + b.s.replace('.hero ', ''), g: gap(hero.c, b)}));
  const cards = await page.$$eval('.hs', els => els.length);
  for (let i = 0; i < cards; i++) {
    await page.evaluate(i => { const s = document.querySelectorAll('.hs')[i]; scrollTo(0, s.getBoundingClientRect().top + scrollY + s.offsetHeight / 2 - innerHeight / 2); }, i);
    await page.waitForTimeout(900);
    const r = await page.evaluate(i => { const card = document.querySelectorAll('.hs')[i].querySelector('.card'); const b = card.getBoundingClientRect();
      return {c: window.__atlasGlobe.layout(), b: {left: b.left, right: b.right, top: b.top, bottom: b.bottom}, name: card.querySelector('h3').textContent}; }, i);
    checks.push({where: 'hotspot ' + r.name, g: gap(r.c, r.b)});
  }
  checks.push({where: 'horizontal scroll', g: hero.hscroll > 0 ? -hero.hscroll : 99});
  // 4. everything that looks clickable below the globe zone is really clickable (nothing invisible on top of it)
  for (const sec of ['#engine', '#route', '#live']) {
    if (!(await page.evaluate(sel => { const e = document.querySelector(sel); return !!(e && e.getClientRects().length); }, sec))) continue;   // absent or hidden
    // scroll until the section really is at the top (the page can still be growing right after load)
    for (let k = 0; k < 4; k++) {
      await page.evaluate(sel => { const e = document.querySelector(sel); if (e) scrollTo(0, e.getBoundingClientRect().top + scrollY); }, sec);
      await page.waitForTimeout(900);
      if (await page.evaluate(sel => { const e = document.querySelector(sel); return !e || Math.abs(e.getBoundingClientRect().top) < 4; }, sec)) break;
    }
    const blocked = await page.evaluate(sel => {
      const root = document.querySelector(sel); if (!root) return [];
      return [...root.querySelectorAll('button, a[href], [data-lib], input')].filter(e => { const b = e.getBoundingClientRect();
        if (!b.width || !b.height || b.bottom < 0 || b.top > innerHeight || b.right < 0 || b.left > innerWidth) return false;
        if (getComputedStyle(e).visibility === 'hidden') return false;
        if (e.closest('[inert]')) return false;   // covered on purpose by an open overlay (navigation spec)
        const x = Math.min(Math.max(b.left + b.width / 2, 1), innerWidth - 1), y = Math.min(Math.max(b.top + b.height / 2, 1), innerHeight - 1);
        const top = document.elementFromPoint(x, y); return top && !e.contains(top) && !top.contains(e) && !(top.closest && top.closest('nav'));
      }).map(e => (e.textContent || e.getAttribute('aria-label') || e.tagName).trim().slice(0, 30))
        .concat((() => { const r = root.getBoundingClientRect(), hits = []; for (let x = .05; x < 1; x += .1) for (let y = .15; y < 1; y += .1) { const px = x * innerWidth, py = y * innerHeight; if (py < r.top || py > r.bottom) continue; const t = document.elementFromPoint(px, py); if (t && t.id === 'gl') hits.push('globe canvas on top'); } return hits.slice(0, 1); })());
    }, sec);
    checks.push({where: `clickable in ${sec}` + (blocked.length ? ` (blocked: ${blocked.slice(0, 3).join(' | ')})` : ''), g: blocked.length ? -blocked.length : 99});
  }
  const bad = checks.filter(c => c.g < MIN_GAP);
  if (bad.length) { failed += bad.length; await page.evaluate(() => scrollTo(0, 0)); await page.waitForTimeout(800); await page.screenshot({path: `ui-check-out/fail_${w}x${h}.png`}); }
  rows.push({viewport: `${w}x${h}`, mode: hero.c.mode, globe_r: Math.round(hero.c.r), min_gap: Math.round(Math.min(...checks.map(c => c.g))), worst: checks.sort((a, b) => a.g - b.g)[0].where, result: bad.length ? 'FAIL' : 'ok'});
  await page.close();
}
// ---- navigation suite (web/README.md, "Navigation spec") ----
// Runs at two sizes. Reports "pending" until the page exposes window.__atlasNav; after that every check is enforced.
const NAV_VIEWPORTS = [[1210, 756], [390, 844]];
const origin = new globalThis.URL(URL).origin;
for (const [w, h] of NAV_VIEWPORTS) {
  const page = await browser.newPage({viewport: {width: w, height: h}});
  await page.goto(URL, {waitUntil: 'networkidle'});
  const ready = await page.waitForFunction(() => window.__atlasNav, null, {timeout: 5000}).then(() => true, () => false);
  const vp = `${w}x${h}`;
  if (!ready) { navRows.push({viewport: vp, check: 'navigation suite', result: 'pending (no __atlasNav yet)'}); await page.close(); continue; }
  const st = () => page.evaluate(() => window.__atlasNav.state());
  const check = (name, ok, detail = '') => { navRows.push({viewport: vp, check: name, result: ok ? 'ok' : 'FAIL ' + detail}); if (!ok) failed++; };

  // N1: several moves inside the overlay, then one Back closes it
  await page.evaluate(() => window.__atlasNav.open('/library/templates'));
  for (let i = 0; i < 2; i++) { const l = await page.$('[data-overlay-link]'); if (l) { await l.click(); await page.waitForTimeout(300); } }
  await page.goBack(); await page.waitForTimeout(400);
  let s = await st();
  check('N1 one Back closes overlay', s.overlay === null && s.base !== null, JSON.stringify(s));

  // N2: Esc closes like Back: it pops the overlay's history entry, so we are back on the base page's own entry
  //     (otherwise the next Back would land on a stale "ghost" overlay entry)
  await page.evaluate(() => history.replaceState({...(history.state || {}), __navmark: 1}, ''));
  await page.evaluate(() => window.__atlasNav.open('/library/guards'));
  await page.keyboard.press('Escape'); await page.waitForTimeout(400);
  const afterEsc = await st();
  const onBaseEntry = await page.evaluate(() => !!(history.state && history.state.__navmark));
  check('N2 Esc equals Back (no ghost overlay)', afterEsc.overlay === null && onBaseEntry, JSON.stringify({afterEsc, onBaseEntry}));

  // N3: scroll position inside the pinned route section survives an overlay round trip
  //     (instant scroll: with the site's smooth scrolling the page would still be gliding when 'before' is read)
  await page.goto(URL, {waitUntil: 'networkidle'}); await page.waitForFunction(() => window.__atlasNav);
  const y0 = await page.evaluate(() => { const r = document.querySelector('#engine, #route'); const y = r ? r.getBoundingClientRect().top + scrollY + innerHeight * 1.5 : innerHeight * 2; scrollTo({top: y, behavior: 'instant'}); return y; });
  await page.waitForTimeout(800);
  const before = await page.evaluate(() => scrollY);
  await page.evaluate(() => window.__atlasNav.open('/library/guards')); await page.waitForTimeout(400);
  // N4 (while open): base-page controls are inert
  const leaking = await page.evaluate(() => [...document.querySelectorAll('button, a[href], input, [tabindex="0"]')]
    .filter(e => !e.closest('[role="dialog"]') && !e.closest('[inert]') && e.getBoundingClientRect().width > 0).length);
  check('N4 base inert under overlay', leaking === 0, `${leaking} focusable base controls`);
  await page.goBack(); await page.waitForTimeout(900);
  const after = await page.evaluate(() => scrollY);
  check('N3 scroll restored after overlay', Math.abs(after - before) <= 4, `before ${Math.round(before)} after ${Math.round(after)} (target ${Math.round(y0)})`);

  // N5: cold deep link has a real base, and closing stays on the site
  const cold = await browser.newPage({viewport: {width: w, height: h}});
  const resp = await cold.goto(origin + '/library/templates/transaction_total', {waitUntil: 'networkidle'});
  const coldReady = await cold.waitForFunction(() => window.__atlasNav, null, {timeout: 5000}).then(() => true, () => false);
  const c0 = coldReady ? await cold.evaluate(() => window.__atlasNav.state()) : null;
  if (coldReady) { await cold.keyboard.press('Escape'); await cold.waitForTimeout(400); }
  const c1 = coldReady ? await cold.evaluate(() => window.__atlasNav.state()) : null;
  check('N5 cold deep link has a base and stays on site', resp && resp.ok() && coldReady && c0.base === 'library-index' && c0.overlay && c1.overlay === null && cold.url().startsWith(origin),
    JSON.stringify({status: resp && resp.status(), c0, c1}));
  await cold.close(); await page.close();
}

// ---- pinned sections (constraints/ui, UI-9): a pinned block sits at the top, is fully visible, and lets the page continue ----
for (const [w, h] of [[1210, 756], [390, 844]]) {
  const page = await browser.newPage({viewport: {width: w, height: h}});
  await page.goto(URL, {waitUntil: 'networkidle'}); await page.waitForTimeout(1500);
  const has = await page.evaluate(() => !!document.querySelector('#route .routepin'));
  if (!has) { await page.close(); continue; }
  await page.mouse.move(w / 2, h / 2);
  const target = await page.evaluate(() => document.querySelector('#route .routepin').getBoundingClientRect().top + scrollY + innerHeight * 1.5);
  for (let y = 0; y < target; y += 400) { await page.mouse.wheel(0, 400); await page.waitForTimeout(25); }
  await page.waitForTimeout(900);
  const pin = await page.evaluate(() => { const r = document.querySelector('#route .routepin').getBoundingClientRect(), m = document.querySelector('#route .mapwrap').getBoundingClientRect(); return {top: Math.round(r.top), mapTop: Math.round(m.top), mapBottom: Math.round(m.bottom), vh: innerHeight}; });
  const okPin = pin.top >= -2 && pin.top <= 2 && pin.mapBottom <= pin.vh + 2 && pin.mapTop >= 0;
  navRows.push({viewport: `${w}x${h}`, check: 'P1 pinned route block at top and fully visible', result: okPin ? 'ok' : 'FAIL ' + JSON.stringify(pin)}); if (!okPin) failed++;
  for (let i = 0; i < 80; i++) { await page.mouse.wheel(0, 400); await page.waitForTimeout(20); }
  await page.waitForTimeout(700);
  const after = await page.evaluate(() => { const l = document.querySelector('#live'); return l ? Math.round(l.getBoundingClientRect().top) : null; });
  const okAfter = after !== null && after < (await page.evaluate(() => innerHeight));
  navRows.push({viewport: `${w}x${h}`, check: 'P2 scrolling continues past the pinned block', result: okAfter ? 'ok' : 'FAIL #live top ' + after}); if (!okAfter) failed++;
  // P3 / P4 (constraints/navigation NAV-6): a visible Skip jumps past the walkthrough; the next section offers a way back to its start
  if (await page.evaluate(() => !!document.getElementById('rskip'))) {
    await page.evaluate(() => scrollTo(0, window.__atlasRoute.start() + innerHeight));   // mid-walkthrough
    await page.waitForTimeout(700);
    const skipVisible = await page.evaluate(() => { const b = document.getElementById('rskip').getBoundingClientRect(); const t = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return b.width > 0 && b.top >= 0 && b.bottom <= innerHeight && !!t && !!t.closest('#rskip'); });
    await page.click('#rskip'); await page.waitForTimeout(900);
    const live = await page.evaluate(() => { const l = document.getElementById('live').getBoundingClientRect(); const nav = (document.querySelector('nav') || {offsetHeight: 0}).offsetHeight; return {top: Math.round(l.top), nav, focus: document.activeElement && document.activeElement.id}; });
    const okSkip = skipVisible && Math.abs(live.top - live.nav) <= 4;
    navRows.push({viewport: `${w}x${h}`, check: 'P3 Skip visible mid-route and lands on Live answer', result: okSkip ? 'ok' : 'FAIL ' + JSON.stringify({skipVisible, live})}); if (!okSkip) failed++;
    const backVisible = await page.evaluate(() => { const b = document.getElementById('rback'); if (!b) return false; const r = b.getBoundingClientRect(); return r.width > 0 && r.top >= 0 && r.bottom <= innerHeight; });
    if (backVisible) await page.click('#rback'); await page.waitForTimeout(1200);
    const back = await page.evaluate(() => ({pinTop: Math.round(document.querySelector('#route .routepin').getBoundingClientRect().top), step: (document.getElementById('rstepno') || {}).textContent}));
    const okBack = backVisible && Math.abs(back.pinTop) <= 2 && /^01 \//.test(back.step || '');
    navRows.push({viewport: `${w}x${h}`, check: 'P4 Back to the route returns to step 01', result: okBack ? 'ok' : 'FAIL ' + JSON.stringify({backVisible, back})}); if (!okBack) failed++;
  }
  await page.close();
}

await browser.close();
console.table(rows);
console.table(navRows);
console.log(failed ? `${failed} layout violation(s); screenshots in ui-check-out/` : `all ${VIEWPORTS.length} viewports pass (min gap ${MIN_GAP}px)`);
process.exit(failed ? 1 : 0);
