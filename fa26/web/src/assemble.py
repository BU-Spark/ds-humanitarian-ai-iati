"""Build fa26/web/static/index.html and app.js from the sources in this folder.

    python fa26/web/src/assemble.py            # writes ../static/index.html and ../static/app.js
    (cd fa26/web/src && npm install && npm run bundle)   # only when route.js changes: rebuilds ../static/vendor/atlas-route.js

Sources
  src.html, parts.html, dash2.js   the page and dashboard (base_assemble.py stitches them, unchanged since 2026-11-19)
  route_section.html, route.css    the route walkthrough (replaces the old "How it works" story), thread view styles
  route.js                         route animation (GSAP), bundled to static/vendor/atlas-route.js by esbuild
  nav.js                           navigation spec and follow-up threads; appended to app.js (same module scope)
  page_extra.html, extra.css       thread view, libraries index and small additions
"""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATIC = HERE.parent / "static"
ns = {"__file__": str(HERE / "base_assemble.py")}
exec(compile((HERE / "base_assemble.py").read_text(), "base_assemble.py", "exec"), ns)
html, js = ns["INDEX_HTML"], ns["APP_JS"]


def R(s, a, b):
    assert s.count(a) == 1, f"expected exactly one match for: {a[:80]!r} (found {s.count(a)})"
    return s.replace(a, b)


# ---------------------------------------------------------------- page
i = html.index('<section class="intro gut" id="engine">')
j = html.index('<section class="live gut" id="live">')
html = html[:i] + (HERE / "route_section.html").read_text() + "\n" + html[j:]
html = R(html, '<a href="#engine" data-sec="engine">How it works</a>', '<a href="#route" data-sec="route">How it works</a>')
html = R(html, '<a class="btn ghost" href="#engine">See how it works ↓</a>', '<a class="btn ghost" href="#route">See how it works ↓</a>')
html = R(html, '<a class="btn ghost" href="#engine">Replay the walkthrough ↑</a>', '<a class="btn ghost" href="#route">Replay the walkthrough ↑</a>')
html = R(html, '#engine,#live,#engine~section,footer{position:relative;z-index:3}', '#route,#live,#libindex,footer{position:relative;z-index:3}')
html = R(html, '<div class="poster reveal" id="poster" hidden>', '<div id="dashhome" hidden></div><div id="dash">\n  <div class="poster reveal" id="poster" hidden>')
html = R(html, '  <div class="cta reveal">', '  </div>\n  <div class="cta reveal">')
html = R(html, '<section class="hotspots" id="hotspots" aria-label="Activity hotspots"></section>',
         '<section class="hotspots" id="hotspots" aria-label="Activity hotspots"></section>\n'
         '<section class="gut" id="libindex" aria-label="Libraries"><div class="max"><div class="kicker">Libraries</div>'
         '<h2>Everything the engine runs on</h2><div class="mods" id="libindexgrid"></div></div></section>')
fonts = '<link href="https://fonts.googleapis.com/css2?family=Bodoni+Moda:ital,opsz,wght@0,6..96,400..900;1,6..96,400..700&display=swap" rel="stylesheet">'
html = R(html, '</style>', (HERE / "route.css").read_text() + "\n" + (HERE / "extra.css").read_text() + "\n</style>\n" + fonts)
html = R(html, '<script type="module" src="app.js"></script>',
         (HERE / "page_extra.html").read_text() + '\n<script type="module" src="/app.js"></script>\n<script type="module" src="/vendor/atlas-route.js"></script>')
# deep links (/t/<id>, /library/...) load the same page, so every asset path must be absolute
html = html.replace('href="favicon', 'href="/favicon')

# ---------------------------------------------------------------- script
i = js.index("const MODS=")
j = js.index("showStep(0);active=0;\n") + len("showStep(0);active=0;\n")
js = js[:i] + js[j:]                                           # the old story walkthrough (replaced by route.js)
js = R(js, "if(b&&!lib.contains(b))openLib(b.dataset.lib,b,b.dataset.detail);", "if(b&&!lib.contains(b))openOverlay(b.dataset.lib,b.dataset.detail,b);")
js = R(js, "$('#close').onclick=closeLib;", "$('#close').onclick=()=>closeOverlay();")
js = R(js, "trail.length>1?renderLib(trail[0]):closeLib();", "closeOverlay();")   # NAV-3: Esc always closes, like Back
js = R(js, "c<0?closeLib():renderLib(trail[0]);", "c<0?closeOverlay():(renderLib(trail[0]),moveInOverlay(trail[0]));")
js = R(js, "  msg.textContent='Thinking…';form.classList.add('busy');", "  typing=false;enterThread(true);followUp(q);return;\n  msg.textContent='Thinking…';form.classList.add('busy');")
for a, b in (("from './vendor/", "from '/vendor/"), ("fetch('data.json')", "fetch('/data.json')"), ("fetch('globe-pts.bin')", "fetch('/globe-pts.bin')")):
    assert a in js, a
    js = js.replace(a, b)
js = js + "\n" + (HERE / "nav.js").read_text()

# the footer's fallback label (before /api/meta answers) names the pinned dataset from static/data.json
# (written by build_site.py from the manifest); the hero counters are filled from data.json by base_assemble.py
import json as _json
_d = _json.loads((STATIC / "data.json").read_text())
html = R(html, '<span id="srcLabel">Data: benchmark snapshot, 505 activities</span>',
         f'<span id="srcLabel">Data: {_d["dataset"]["name"]}, {_d["dataset"]["activities"]:,} activities</span>')

(STATIC / "index.html").write_text(html)
(STATIC / "app.js").write_text(js)
print(f"wrote {STATIC / 'index.html'} ({len(html)} bytes) and app.js ({len(js)} bytes)")
