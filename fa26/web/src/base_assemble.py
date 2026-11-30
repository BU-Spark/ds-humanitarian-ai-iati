from pathlib import Path
HERE=Path(__file__).resolve().parent
import re,json
src=open(HERE/'src.html').read(); parts=open(HERE/'parts.html').read()
def part(n):
    m=re.search(r'<!--'+n+r'-->\n(.*?)(?=\n<!--[A-Z]+-->|\Z)',parts,re.S); return m.group(1)
css,nav,hero,live=part('CSS'),part('NAV'),part('HERO'),part('LIVE')
def R(s,a,b,count=1):
    assert s.count(a)>=1,(a[:70]); return s.replace(a,b) if count==0 else s.replace(a,b,count)
# --- markup edits
hero=R(hero,'''    <div class="askbox">
      <svg viewBox="0 0 24 24" fill="none" stroke="#6B7789" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
      <span class="htyped" id="htyped"></span>
      <a class="btn" href="#live">Ask</a>
    </div>''','''    <form class="askbox" id="askform" autocomplete="off">
      <svg viewBox="0 0 24 24" fill="none" stroke="#6B7789" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
      <input class="htyped" id="askin" name="q" maxlength="500" aria-label="Ask a question about IATI aid data">
      <button class="btn" type="submit">Ask</button>
    </form>
    <p class="askmsg" id="askmsg" aria-live="polite"></p>''')
hero=R(hero,'<button class="btn ghost" data-lib="templates">Browse 21 templates</button>','<button class="btn ghost" data-lib="templates" id="browseBtn">Browse templates</button>')
hero=R(hero,'''      <div><span>Activities</span><b data-count="505">0</b></div>
      <div><span>Graph nodes</span><b data-count="27279">0</b></div>
      <div><span>Relationships</span><b data-count="58911">0</b></div>''','''      <div><span>Activities</span><b id="stA">0</b></div>
      <div><span>Graph nodes</span><b id="stN">0</b></div>
      <div><span>Relationships</span><b id="stR">0</b></div>''')
live=R(live,'''      <div class="th"><h4>Answer</h4><button class="how" data-lib="templates" data-detail="transaction_total">how was this computed?</button></div>
      <span class="dstatus">answered · checks passed</span>
      <div class="mega"><small>USD</small><span data-money="3781832.44">0.00</span></div>
      <div class="mini" id="mini"></div>
      <svg id="d-spark" viewBox="0 0 400 74" style="margin-top:14px" aria-label="Expenditure by year"></svg>''','''      <div class="th"><h4>Answer</h4><button class="how" id="howAns" data-lib="planner">how was this computed?</button></div>
      <div id="ansbody"></div>''')
live=R(live,'<h4>Oxfam America → programme → country</h4>','<h4>Publisher → programme → country</h4>')
live=R(live,'<button class="how" data-lib="resolver" data-detail="OXFAM_US">who is Oxfam America?</button>','<button class="how" data-lib="resolver">resolver</button>')
live=R(live,'<h4>By transaction year</h4><button class="how" data-lib="templates" data-detail="transaction_total">template</button>','<h4>By year</h4><button class="how" id="howYear" data-lib="templates">template</button>')
live=R(live,'<h4>Evidence subgraph · 11 activities</h4>','<h4 id="graphTitle">Evidence subgraph</h4>')
live=R(live,'<h4>Source rows · 31 evidence ids</h4>','<h4 id="rowsTitle">Source rows</h4>')
live=R(live,'<th class="n">USD</th>','<th class="n">Value</th>')
css+='''
.askbox .htyped{border:0;background:transparent;outline:none;color:var(--t1);font:15px var(--sans)}
.askbox .htyped::after{display:none}
#askform.busy{opacity:.7;pointer-events:none}
.askmsg{min-height:20px;margin:8px 0 0;font-size:13px;color:var(--t3)}
.dstatus.warn{background:rgba(242,181,68,.14);color:var(--amber)}
.dstatus.stop{background:rgba(255,123,114,.14);color:var(--bad)}
.expl{color:var(--t2);margin:14px 0 8px;font-size:14px}
.reasons{display:flex;gap:6px;flex-wrap:wrap}.reasons code{font:12px var(--mono);background:var(--bg2);border:1px solid var(--line2);border-radius:6px;padding:2px 8px}
.factlist{display:grid;gap:6px;margin:14px 0 6px}.factlist div{display:flex;justify-content:space-between;gap:10px;border-bottom:1px solid var(--line);padding:5px 0;font-size:13px}
.factlist span{color:var(--t2);font-family:var(--mono);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.factlist b{font:600 14px var(--mono)}
'''
# --- page skeleton from src.html (before scripts)
i=src.index('<script>const D=/*DATA*/;</script>'); head=src[:i]; tail_html=src[src.index('</script>',i+40)+9:]
body_script=src[src.index('<script>',i+30)+8:src.index('</script>',i+40)]
head=head.replace('<title>IATI Atlas Engine</title>','<title>IATI Atlas</title>').replace('family=Fira+Sans','family=Instrument+Serif:ital@0;1&family=Fira+Sans').replace('</style>',css+'\n</style>')
head=re.sub(r'<nav class="gut">.*?</nav>',lambda m:nav,head,count=1,flags=re.S)
head=R(head,'<header class="intro gut"><div class="max">',hero+'\n<section class="intro gut" id="engine"><div class="max">')
head=R(head,'<h1>Follow one question <em>through the engine</em>.</h1>','<h2 class="h2big">Follow one question <em>through the engine</em>.</h2>')
head=R(head,'''  <div class="mods" id="mods"></div>
</div></header>''','''  <div class="mods" id="mods"></div>
</div></section>''')
head=R(head,'''  <div class="steps" id="steps"></div>
</div></section>''','''  <div class="steps" id="steps"></div>
</div></section>
'''+live)
head=R(head,'<div id="lib" hidden>','<div id="tip" hidden></div>\n<div id="lib" hidden>')
html=head+'<script type="module" src="app.js"></script>\n</body>\n</html>\n'
# tail_html holds </body></html>
# --- JS: engine script with edits
js=body_script
js=R(js,"document.addEventListener('click',e=>{const b=e.target.closest('[data-lib]');if(b&&!lib.contains(b))openLib(b.dataset.lib,b);});",
 "document.addEventListener('click',e=>{const b=e.target.closest('[data-lib]');if(b&&!lib.contains(b))openLib(b.dataset.lib,b,b.dataset.detail);});")
js=R(js,"renderLib(key);if(sub==='guard')renderDetail('checks','guard');","renderLib(key);if(sub)renderDetail(key,sub);")
js=R(js,"${s.lib?`<button class=\"open\"","${s.k==='answer'?`<a class=\"open\" href=\"#live\" style=\"text-decoration:none;color:inherit\">See the full answer dashboard <svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\"><path d=\"M12 5v14M6 13l6 6 6-6\"/></svg></a>`:''}${s.lib?`<button class=\"open\"")
js=R(js,"Open any library above to see how each step is built.","The dashboard below breaks it down by programme, country and year.")
# live run of trial when service connected
js=R(js,""":`<span class="mut">Connect to the graph to run this query.</span>`,10);""",""":(liveOK&&b?`<button class="go" id="runlive">Run on the graph ▸</button>`:`<span class="mut">Connect to the graph to run this query.</span>`),10);
    const rl=document.getElementById('runlive');if(rl)rl.onclick=async()=>{rl.disabled=true;rl.textContent='Running…';
      try{const r=await API.ask({question:b.q});const fs=Object.entries(r.answer.facts||{});
        ph[4].querySelector('.b').innerHTML=fs.length?fs.map(([k,f])=>`<div class="res">${esc(k)}: ${esc(f.value)}</div>`).join('')+`<span class="mut">${fs.reduce((s,[k,f])=>s+(Number(f.evidence_n)||0),0)} evidence ids${r.answer.timings&&r.answer.timings.total_ms!=null?' · '+r.answer.timings.total_ms+' ms':''}</span>`:`<span class="mut">${r.answer.status==='answer'?esc(FAIL_MSG):esc(r.answer.status)+': '+esc(r.answer.explanation)}</span>`;}
      catch(e){ph[4].querySelector('.b').innerHTML=`<span class="mut">${esc(e.message)}</span>`;}};""")
# stats & eyebrow from data
pre="""import {mountGlobe} from './vendor/atlas-globe.js';
import {NumberFlow,defineNumberFlow,ShaderMount,grainGradientFragmentShader,GrainGradientShapes,getShaderColorFromString,getShaderNoiseTexture,ShaderFitOptions,Splitting} from './vendor/poster-libs.js';
if(!customElements.get('number-flow'))defineNumberFlow('number-flow',NumberFlow);
const D=await (await fetch('data.json')).json();
"""
post="""
{const nodes=Object.values(D.schema.nodes).reduce((a,b)=>a+b,0),rels=D.expected_counts.relationships;
 document.getElementById('stA').dataset.count=D.dataset.activities;document.getElementById('stN').dataset.count=nodes;document.getElementById('stR').dataset.count=rels;
 document.getElementById('browseBtn').textContent=`Browse ${D.templates.length} templates`;}
"""
dash=open(HERE/'dash2.js').read()
dash=dash.replace("function renderAll(res){CUR=res;const a=res.answer;","function renderAll(res){CUR=res;const a=res.answer;\n  const isT=D.templates.some(t=>t.name===a.tool);['howAns','howYear'].forEach(id=>{const b=document.getElementById(id);if(isT){b.dataset.lib='templates';b.dataset.detail=a.tool;}else{b.dataset.lib='planner';delete b.dataset.detail;}});")
full=pre+js+post+dash
# strip section comments
full=re.sub(r'^\s*/\*[^*\n]*\*/\s*$\n','',full,flags=re.M)
full=re.sub(r'/\* -{3,}[^*]*?-{3,} \*/\n?','',full)
html=re.sub(r'(<style>)(.*?)(</style>)',lambda m:m.group(1)+re.sub(r'/\*.*?\*/','',m.group(2),flags=re.S)+m.group(3),html,flags=re.S)
html=re.sub(r'<!--.*?-->','',html,flags=re.S)
INDEX_HTML=html
APP_JS=full

