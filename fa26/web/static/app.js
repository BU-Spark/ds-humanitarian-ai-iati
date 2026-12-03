import {mountGlobe} from '/vendor/atlas-globe.js';
import {NumberFlow,defineNumberFlow,ShaderMount,grainGradientFragmentShader,GrainGradientShapes,getShaderColorFromString,getShaderNoiseTexture,ShaderFitOptions,Splitting} from '/vendor/poster-libs.js';
if(!customElements.get('number-flow'))defineNumberFlow('number-flow',NumberFlow);
const D=await (await fetch('/data.json')).json();

const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const FAIL_MSG='No number is shown: the query did not pass the checks after two retries. Try naming the organisation, the money measure (expenditure, disbursements, commitments or incoming funds) and the currency.';
const RM=matchMedia('(prefers-reduced-motion: reduce)').matches;
const NS='http://www.w3.org/2000/svg';
const el=(t,a,p)=>{const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);p&&p.appendChild(e);return e;};
const wait=ms=>new Promise(r=>setTimeout(r,RM?0:ms));
const CATS={'activities':['Activities','var(--c-act)'],'organisations':['Organisations','var(--c-org)'],'money':['Money','var(--c-money)'],'composable counts (benchmark v2)':['Composable counts','var(--c-count)']};
const lib=$('#lib'),body=$('#libbody');let origin=null,trail=[];
const TITLES={planner:'Planner',resolver:'Resolver',templates:'Templates',tools:'Retrieval tools',checks:'Checks and guard',schema:'Graph schema'};
document.addEventListener('click',e=>{const b=e.target.closest('[data-lib]');if(b&&!lib.contains(b))openOverlay(b.dataset.lib,b.dataset.detail,b);});
function openLib(key,src,sub){origin=src;trail=[];lib.hidden=false;document.body.style.overflow='hidden';
  const r=src.getBoundingClientRect(),ox=r.left+r.width/2,oy=r.top+r.height/2;
  lib.style.transformOrigin=`${ox}px ${oy}px`;
  if(!RM)lib.animate([{transform:'scale(.04)',opacity:0,borderRadius:'50%'},{transform:'scale(1)',opacity:1,borderRadius:'0'}],{duration:520,easing:'cubic-bezier(.2,.8,.2,1)'});
  renderLib(key);if(sub)renderDetail(key,sub);lib.scrollTop=0;$('#close').focus();}
function closeLib(){const fin=()=>{lib.hidden=true;document.body.style.overflow='';origin&&origin.focus&&origin.focus();};
  if(RM)return fin();lib.animate([{opacity:1,transform:'scale(1)'},{opacity:0,transform:'scale(.96)'}],{duration:220,easing:'ease-in'}).onfinish=fin;}
$('#close').onclick=()=>closeOverlay();addEventListener('keydown',e=>{if(e.key==='Escape'&&!lib.hidden){closeOverlay();}});
function crumbs(){$('#crumbs').innerHTML=`<button data-c="-1">Engine</button><span>/</span>`+trail.map((t,i)=>i<trail.length-1?`<button data-c="${i}">${esc(i?t:TITLES[t])}</button><span>/</span>`:`<b>${esc(i?t:TITLES[t])}</b>`).join('');
  $('#crumbs').querySelectorAll('button').forEach(b=>b.onclick=()=>{const c=+b.dataset.c;c<0?closeOverlay():(renderLib(trail[0]),moveInOverlay(trail[0]));});}
function renderLib(key){trail=[key];crumbs();body.innerHTML='';LIB[key]();lib.scrollTop=0;}
function renderDetail(key,id){trail=[key,id];crumbs();body.innerHTML='';DET[key](id);lib.scrollTop=0;}
const head=(k,t,p)=>`<div class="libhead"><div class="kicker">${k}</div><h2>${t}</h2><p>${p}</p></div>`;
const card=(i,html,on)=>{const b=document.createElement('button');b.className='card';b.style.animationDelay=(RM?0:i*30)+'ms';b.innerHTML=html;b.onclick=on;return b;};
const ptable=(params,hot)=>{const ks=Object.keys(params);if(!ks.length)return '<p style="color:var(--t3);font-size:13px;margin:0">No parameters.</p>';
  return `<div class="tbl"><table class="pt"><thead><tr><th>name</th><th>type</th><th>rule</th></tr></thead><tbody>`+ks.map(k=>{const s=params[k];
  const rule=[s.values?`<div class="en">${s.values.map(v=>`<span>${esc(v)}</span>`).join('')}</div>`:'',s.pattern?`<code>${esc(s.pattern)}</code>`:'',s.min!=null?`${s.min} to ${s.max}`:'',s.default!=null?`default <code>${esc(JSON.stringify(s.default))}</code>`:'',s.doc?esc(s.doc):''].filter(Boolean).join(' ');
  return `<tr data-p="${k}"><td>${k}${s.required?' <span class="req">required</span>':''}</td><td>${s.type}</td><td>${rule||'<span style="color:var(--t3)">any</span>'}</td></tr>`;}).join('')+`</tbody></table></div>`;};
function hiCypher(c){let h=esc(c);
  h=h.replace(/('[^']*')/g,'<span class="s">$1</span>');
  h=h.replace(/\b(OPTIONAL MATCH|MATCH|WHERE|RETURN|WITH|ORDER BY|LIMIT|AND|OR|NOT|IS NULL|IS NOT NULL|AS|DISTINCT|UNWIND|IN|DESC|CASE|WHEN|THEN|ELSE|END|EXISTS)\b/g,'<span class="k">$1</span>');
  h=h.replace(/\b(count|sum|collect|coalesce|reduce|date|size|min|max|toString|substring|split|head|keys)\(/g,'<span class="f">$1</span>(');
  h=h.replace(/:([A-Z][A-Za-z_]+)/g,':<span class="lb">$1</span>');
  h=h.replace(/\$(\w+)/g,'<span class="p" data-p="$1">$$$1</span>');return h;}
function linkParams(scope){scope.querySelectorAll('[data-p]').forEach(n=>{const k=n.dataset.p;
  n.addEventListener('mouseenter',()=>scope.querySelectorAll(`[data-p="${k}"]`).forEach(x=>x.classList.add('hot')));
  n.addEventListener('mouseleave',()=>scope.querySelectorAll(`[data-p="${k}"]`).forEach(x=>x.classList.remove('hot')));});}

const LIB={},DET={};
LIB.templates=()=>{body.innerHTML=head('Library · fa26/src/tools/templates.py',`${D.templates.length} Cypher templates`,'Each template is a fixed, parameterised read query. The planner only chooses one and fills its arguments; validation rejects any argument outside the declared type, list or pattern.')+
  `<div class="filters" id="flt"></div><div class="grid" id="g"></div>`;
  const cats=['all',...new Set(D.templates.map(t=>t.cat))];
  const draw=c=>{const g=$('#g');g.innerHTML='';D.templates.filter(t=>c==='all'||t.cat===c).forEach((t,i)=>{const [cn,cc]=CATS[t.cat];
    g.appendChild(card(i,`<span class="cat"><i style="background:${cc}"></i>${cn}</span><div class="nm">${t.name}</div><div class="ds">${esc(t.description)}</div><div class="ft"><span class="pill">${Object.keys(t.params).length} param${Object.keys(t.params).length===1?'':'s'}</span>${t.bench.length?`<span class="pill">${t.bench.length} benchmark q</span>`:''}${D.results[t.bench.find(b=>D.results[b.id])?.id]?'<span class="pill" style="border-color:var(--ok);color:var(--ok)">trial run</span>':''}</div>`,()=>renderDetail('templates',t.name)));});
    document.querySelectorAll('#flt button').forEach(b=>b.classList.toggle('on',b.dataset.c===c));};
  $('#flt').innerHTML=cats.map(c=>`<button data-c="${c}">${c==='all'?'All':CATS[c][0]} · ${c==='all'?D.templates.length:D.templates.filter(t=>t.cat===c).length}</button>`).join('');
  $('#flt').querySelectorAll('button').forEach(b=>b.onclick=()=>draw(b.dataset.c));draw('all');};

DET.templates=name=>{const t=D.templates.find(x=>x.name===name);const [cn,cc]=CATS[t.cat];
  const ex=t.bench.length?t.bench:[];
  body.innerHTML=`<div class="det"><div class="dhead"><div><span class="cat"><i style="background:${cc}"></i>${cn} · template</span><h2>${t.name}</h2><p>${esc(t.description)}</p><div class="note">${esc(t.coverage)}</div></div>
    <div class="cov">${ex.length?`<button class="covbtn" id="covb">Benchmark coverage · ${ex.length}</button><div class="covpop" id="covp" hidden><small>regression (v1) and development only</small>${ex.map(b=>`<div><code>${b.id}</code>${esc(b.q)}</div>`).join('')}</div>`:`<span class="covbtn" style="cursor:default">No benchmark question routed here</span>`}</div></div>
  <div class="two"><div class="box"><h4><span>Cypher</span><span>hover a $param</span></h4><pre class="code" id="cy">${hiCypher(t.cypher)}</pre></div>
    <div class="box"><h4><span>Parameters and validation</span><span>validate_args()</span></h4>${ptable(t.params)}</div></div>
  <div class="box run"><h4><span>Trial run</span><span>${ex.length?'example inputs come from the benchmark':'pick values to bind'}</span></h4>
    <div class="runbar" id="exs"><button class="go" id="go">Run ▸</button>${ex.map((b,i)=>`<button class="ex ${i===0?'on':''}" data-i="${i}" title="${esc(b.q)}"><code>${b.id}</code>${esc(b.q)}</button>`).join('')}</div>
    <div class="lane" id="lane"></div><div class="why" id="why"></div></div></div>`;
  linkParams(body);
  if(ex.length){$('#covb').onclick=e=>{e.stopPropagation();$('#covp').hidden=!$('#covp').hidden;};}
  let sel=ex.findIndex(b=>D.results[b.id]);if(sel<0)sel=0;
  $('#exs').querySelectorAll('.ex').forEach(b=>{b.classList.toggle('on',+b.dataset.i===sel);b.onclick=()=>{sel=+b.dataset.i;$('#exs').querySelectorAll('.ex').forEach(x=>x.classList.toggle('on',x===b));trial(t,ex[sel]);};});
  $('#go').onclick=()=>trial(t,ex[sel]);
  trial(t,ex[sel]);};

function fill(t,args){const out={},miss=[];Object.entries(t.params).forEach(([k,s])=>{let v=args&&k in args?args[k]:s.default;if(v==null||v===''){if(s.required)miss.push(k);v=null;}out[k]=v;});return {out,miss};}
function labelsIn(c){const nodes=[...c.matchAll(/\(\w*:(\w+)/g)].map(m=>m[1]),rels=[...c.matchAll(/\[\w*:(\w+)/g)].map(m=>m[1]);return {nodes:[...new Set(nodes)],rels:[...new Set(rels)]};}
let runId=0;
async function trial(t,b){const id=++runId;const lane=$('#lane'),why=$('#why');
  const args=b?b.args:{};const {out,miss}=fill(t,args);const res=b&&D.results[b.id];
  const P=[['1','Question'],['2','Plan'],['3','Validate'],['4','Graph path'],['5','Result']];
  lane.innerHTML=P.map(([n,h])=>`<div class="ph"><div class="h"><i>${n}</i>${h}</div><div class="b"></div></div>`).join('');
  const ph=[...lane.children];why.textContent='';
  const cy=$('#cy');cy.innerHTML=hiCypher(t.cypher);linkParams(cy.parentElement);
  const step=async(i,html,ms=650)=>{if(id!==runId)throw 0;ph.forEach((p,j)=>{p.classList.toggle('on',j===i);if(j<i)p.classList.add('done');});ph[i].querySelector('.b').innerHTML=html;await wait(ms);};
  try{
    await step(0,b?`<span class="mut">${b.id} · ${b.split}</span><br>${esc(b.q)}`:'<span class="mut">no benchmark question; defaults only</span>');
    await step(1,`tool: <span class="ok">${t.name}</span><br>args: ${esc(JSON.stringify(args))}`);
    await step(2,miss.length?`<span style="color:var(--bad)">missing required: ${miss.join(', ')}</span>`:Object.entries(out).filter(([k,v])=>v!=null).map(([k,v])=>`${k} = <span class="ok">${esc(JSON.stringify(v))}</span>`).join('<br>')+`<br><span class="mut">${Object.values(out).filter(v=>v==null).length} optional left null</span>`);
    cy.querySelectorAll('.p').forEach(sp=>{const k=sp.dataset.p,v=out[k];if(v!=null){sp.className='v';sp.textContent=JSON.stringify(v);}});
    const L=labelsIn(t.cypher);
    await step(3,miniPath(L),900);
    await step(4,res?res.rows.map(r=>`<div class="res">${esc(r.key)}: ${esc(typeof r.value==='number'?r.value.toLocaleString():r.value)}</div>`).join('')+`<span class="mut">${res.rows.reduce((s,r)=>s+r.evidence,0).toLocaleString()} evidence ids</span>`
      :(liveOK&&b?`<button class="go" id="runlive">Run on the graph ▸</button>`:`<span class="mut">Connect to the graph to run this query.</span>`),10);
    const rl=document.getElementById('runlive');if(rl)rl.onclick=async()=>{rl.disabled=true;rl.textContent='Running…';
      try{const r=await API.ask({question:b.q});const fs=Object.entries(r.answer.facts||{});
        ph[4].querySelector('.b').innerHTML=fs.length?fs.map(([k,f])=>`<div class="res">${esc(k)}: ${esc(f.value)}</div>`).join('')+`<span class="mut">${fs.reduce((s,[k,f])=>s+(Number(f.evidence_n)||0),0)} evidence ids${r.answer.timings&&r.answer.timings.total_ms!=null?' · '+r.answer.timings.total_ms+' ms':''}</span>`:`<span class="mut">${r.answer.status==='answer'?esc(FAIL_MSG):esc(r.answer.status)+': '+esc(r.answer.explanation)}</span>`;}
      catch(e){ph[4].querySelector('.b').innerHTML=`<span class="mut">${esc(e.message)}</span>`;}};
    ph[4].classList.add('done');
    why.innerHTML=b?`Example input is benchmark question <code>${b.id}</code> (${b.split}). ${res?`Result on the benchmark snapshot: ${esc(res.note)}.`:''}`:'';
  }catch(e){}}
function miniPath(L){const n=L.nodes.slice(0,3);if(!n.length)return '<span class="mut">no MATCH pattern</span>';
  const w=240,step=n.length>1?(w-80)/(n.length-1):0;let s=`<svg viewBox="0 0 ${w} 96">`;
  n.forEach((l,i)=>{const x=40+i*step;if(i)s+=`<line x1="${x-step+14}" y1="36" x2="${x-14}" y2="36" stroke="#5BA8FF" stroke-width="1.6" stroke-dasharray="3 4"><animate attributeName="stroke-dashoffset" from="0" to="-14" dur=".8s" repeatCount="indefinite"/></line>`;
    s+=`<circle cx="${x}" cy="36" r="13" fill="#13305A" stroke="#5BA8FF"><animate attributeName="r" values="11;14;11" dur="1.6s" begin="${i*.3}s" repeatCount="indefinite"/></circle><text x="${x}" y="68" text-anchor="middle">${l}</text>`;});
  return s+`</svg><span class="mut">${L.rels.map(r=>':'+r).join(' ')}</span>`;}
const PLAN_CARDS=[
 ['plan','Plan format','One JSON object per call: status, reasons, explanation, tool, args and an optional cypher string.',
  `{"status": "answer" | "abstain" | "clarify",\n "reasons": [],          // abstain/clarify only\n "explanation": "one sentence",\n "tool": "<tool name>" | "free_cypher" | null,\n "args": {...},          // exactly as declared\n "cypher": ""}           // only for free_cypher`],
 ['rules','Routing rules','How the system prompt tells the model to choose.',
  `Prefer a tool whenever one matches the question exactly; use free_cypher only when no tool fits.\nFor "how many activities ..." use count_activities (set only the filters the question states).\nSingle-value answers are keyed exactly: count, total, date; per-currency amounts use currency codes.\nAbstain when the snapshot cannot support the answer (outcomes, forecasts, balances, identities).\nClarify when the organisation or country is ambiguous or a money question does not fix measure, currency and period.`],
 ['catalog','Tool catalogue',`${D.templates.length} templates, ${D.tools.length} retrieval tools and free_cypher are listed to the model with their parameters.`,null],
 ['reasons','Reason codes',`${D.reasons.v1.length} v1 codes and ${D.reasons.v2.length} v2 codes. A v2 clarify or abstain carries exactly one.`,null],
 ['retry','Retry loop','A failed check returns its message to the planner. At most 2 retries, so 1 to 3 LLM calls per question.',null]];
LIB.planner=()=>{body.innerHTML=head('Library · fa26/src/ask.py','Planner','The only step that calls an LLM. It turns a question into a plan; everything after it is deterministic code.')+`<div class="grid" id="g" style="margin-top:22px"></div>`;
  PLAN_CARDS.forEach((c,i)=>$('#g').appendChild(card(i,`<span class="cat"><i style="background:var(--glow)"></i>planner</span><div class="nm">${c[1]}</div><div class="ds">${esc(c[2])}</div>`,()=>renderDetail('planner',c[0]))));};
DET.planner=id=>{const c=PLAN_CARDS.find(x=>x[0]===id);let inner='';
  if(c[3])inner=`<div class="box" style="margin-top:20px"><h4><span>From build_system()</span></h4><pre class="code">${esc(c[3])}</pre></div>`;
  if(id==='catalog')inner=`<div class="two"><div class="box"><h4><span>Templates</span><span>${D.templates.length}</span></h4><div class="codes">${D.templates.map(t=>`<span>${t.name}</span>`).join('')}</div></div><div class="box"><h4><span>Retrieval tools + free Cypher</span><span>${D.tools.length+1}</span></h4><div class="codes">${D.tools.map(t=>`<span>${t.name}</span>`).join('')}<span>free_cypher</span></div></div></div>`;
  if(id==='reasons')inner=`<div class="two"><div class="box"><h4><span>v1 (Q01 to Q20)</span></h4><div class="codes">${D.reasons.v1.map(r=>`<span>${r}</span>`).join('')}</div></div><div class="box"><h4><span>v2 (V2Q*)</span></h4><div class="codes">${D.reasons.v2.map(r=>`<span>${r}</span>`).join('')}</div></div></div>`;
  if(id==='retry')inner=`<div class="box" style="margin-top:20px"><h4><span>plan → execute → check</span><span>max_retries = 2</span></h4><svg viewBox="0 0 700 170" style="width:100%">
    ${[['plan',110],['execute',350],['check',590]].map(([n,x])=>`<circle cx="${x}" cy="70" r="34" fill="#13305A" stroke="#5BA8FF" stroke-width="2"/><text x="${x}" y="75" text-anchor="middle" style="font:600 13px var(--mono);fill:#EEF2F8">${n}</text>`).join('')}
    <path id="rp" d="M144,70 L316,70 M384,70 L556,70" stroke="#5BA8FF" stroke-width="2" stroke-dasharray="4 6" fill="none"><animate attributeName="stroke-dashoffset" from="0" to="-20" dur="1s" repeatCount="indefinite"/></path>
    <path d="M590,104 C590,160 110,160 110,104" stroke="#F2B544" stroke-width="2" stroke-dasharray="4 6" fill="none"><animate attributeName="stroke-dashoffset" from="0" to="20" dur="1s" repeatCount="indefinite"/></path>
    <text x="350" y="150" text-anchor="middle" style="font:12px var(--mono);fill:#F2B544">error message back to the planner (retry 1, retry 2)</text></svg></div>`;
  body.innerHTML=`<div class="det"><div class="dhead"><div><span class="cat"><i style="background:var(--glow)"></i>planner</span><h2>${c[1]}</h2><p>${esc(c[2])}</p></div></div>${inner}</div>`;};
const RUNGS=[['exact-ref','Identifier typed as-is'],['country-alias','Country name or ISO-2'],['exact-name','Exact organisation name'],['alias','Curated alias group'],['name-search','Scored name match']];
LIB.resolver=()=>{body.innerHTML=head('Library · fa26/src/tools/resolver.py','Resolver','Five rules, tried in order. The first that matches decides; candidates come back with a score so the caller can ask instead of merging silently.')+
  `<div class="ladder" id="lad">${RUNGS.map(([k,d],i)=>`<div class="rung" data-k="${k}"><b>${i+1}. ${k}</b>${d}</div>`).join('')}</div>
  <div class="box"><h4><span>Try it</span><span>outputs computed from the snapshot organisations</span></h4><div class="demo" id="demo">${Object.keys(D.demos).map(q=>`<button>${esc(q)}</button>`).join('')}</div><div class="out" id="out"></div></div>
  <h3 style="margin:30px 0 4px;font-size:18px">Alias groups · ${D.groups.length}</h3><div class="grid" id="g" style="margin-top:12px"></div>`;
  D.groups.forEach((g,i)=>$('#g').appendChild(card(i,`<span class="cat"><i style="background:var(--c-org)"></i>alias group</span><div class="nm">${g.group}</div><div class="ds">${g.aliases.map(esc).join(' · ')}</div><div class="ft"><span class="pill">${g.members.length} ref${g.members.length===1?'':'s'} in snapshot</span><span class="pill">${g.patterns.length} patterns</span></div>`,()=>renderDetail('resolver',g.group))));
  const btns=[...$('#demo').children];btns.forEach(b=>b.onclick=()=>demo(b.textContent,b,btns));demo('Oxfam',btns[0],btns);};
async function demo(q,b,btns){btns.forEach(x=>x.classList.toggle('on',x===b));const d=D.demos[q];
  const via=d.kind==='country'?'country-alias':(d.via||'').startsWith('alias')?'alias':d.via;const rungs=[...$('#lad').children];rungs.forEach(r=>r.className='rung');
  for(const r of rungs){if(r.dataset.k===via){r.classList.add('hit');break;}r.classList.add('pass');await wait(220);}
  if(!$('#out'))return;$('#out').innerHTML=`<div style="font:13px var(--mono);color:var(--t2);margin-bottom:8px">${esc(d.note)}</div><div class="chips">${d.cands.map((c,i)=>`<span class="chip hl" style="animation-delay:${i*50}ms">${esc(c.ref)} <span style="color:var(--t3)">${esc(c.name)}</span></span>`).join('')}${d.n>d.cands.length?`<span class="chip" style="animation-delay:300ms">+${d.n-d.cands.length} more</span>`:''}</div>`;}
DET.resolver=g=>{const G=D.groups.find(x=>x.group===g);
  body.innerHTML=`<div class="det"><div class="dhead"><div><span class="cat"><i style="background:var(--c-org)"></i>alias group</span><h2>${G.group}</h2><p>Typed names that map here: ${G.aliases.map(a=>`<code>${esc(a)}</code>`).join(', ')}</p></div></div>
  <div class="two"><div class="box"><h4><span>Members in the snapshot</span><span>${G.members.length}</span></h4><div class="tbl"><table class="pt"><tbody>${G.members.map(m=>`<tr><td>${esc(m.ref)}</td><td>${esc(m.name)}</td></tr>`).join('')}</tbody></table></div></div>
  <div class="box"><h4><span>Match patterns</span><span>against "ref | name"</span></h4><pre class="code">${G.patterns.map(esc).join('\n')}</pre></div></div></div>`;};
LIB.tools=()=>{body.innerHTML=head('Library · fa26/retrieval/tools.py via src/tools/adapter.py','Retrieval tools','Five Python tools from the team retrieval layer, exposed to the planner through an adapter that converts their output to key, value and evidence.')+`<div class="grid" id="g" style="margin-top:22px"></div>`;
  D.tools.forEach((t,i)=>$('#g').appendChild(card(i,`<span class="cat"><i style="background:var(--c-money)"></i>${t.money?'money tool':'tool'}</span><div class="nm">${t.name}</div><div class="ds">${esc(t.description)}</div><div class="ft"><span class="pill">${Object.keys(t.params).length} params</span><span class="pill">fn ${t.fn}</span></div>`,()=>renderDetail('tools',t.name))));};
DET.tools=n=>{const t=D.tools.find(x=>x.name===n);
  body.innerHTML=`<div class="det"><div class="dhead"><div><span class="cat"><i style="background:var(--c-money)"></i>retrieval tool · ${t.fn}()</span><h2>${t.name}</h2><p>${esc(t.description)}</p>${t.money?`<div class="note">Defaults differ from the templates on purpose: these tools default to measure <code>amount</code>${t.params.exclude_self?' and exclude the publisher itself':''}; the templates default to <code>net</code> to match the benchmark contracts.</div>`:''}</div></div>
  <div class="box" style="margin-top:20px"><h4><span>Parameters</span><span>validate_retrieval_args()</span></h4>${ptable(t.params)}</div></div>`;};
const CHECKS=[['guard','Free-Cypher guard','A conservative read-only prefilter for queries the model writes itself. Not an authorisation boundary; live runs also use a read-only database user.','src/text2cypher_eval.py'],
 ['evidence','Evidence ids','Every cited id must be a real row of a pinned snapshot table, written <table>.csv:row:<n>, or manifest:<table>.csv for a zero result.','src/tools/contract.py'],
 ['scalar','Scalar keys','A single-value answer is keyed count, total or date, decided from the question wording.','src/tools/contract.py'],
 ['reasons','Reason codes','Clarify and abstain must use the fixed vocabulary; a v2 question gets exactly one code.','src/tools/contract.py']];
LIB.checks=()=>{body.innerHTML=head('Library · contract and guard','Checks and guard','Nothing reaches the page until these pass. A failure message goes back to the planner for another try.')+`<div class="grid" id="g" style="margin-top:22px"></div>`;
  CHECKS.forEach((c,i)=>$('#g').appendChild(card(i,`<span class="cat"><i style="background:var(--ok)"></i>${c[3]}</span><div class="nm">${c[1]}</div><div class="ds">${esc(c[2])}</div><div class="ft"><span class="pill">live tester</span></div>`,()=>renderDetail('checks',c[0]))));};
function guardJS(q){const R=[];const add=(ok,t)=>R.push([ok,t]);
  add(!!q&&q.length<=20000,'present and at most 20,000 characters');
  add(![';','//','/*','*/','`'].some(x=>q.includes(x)),'no ; // /* */ or backticks');
  add(!/\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|CALL|LOAD|FOREACH|INSERT|ALTER|GRANT|DENY|REVOKE|USE)\b/i.test(q),'no write, admin or procedure clause');
  add(/^(MATCH|OPTIONAL\s+MATCH|WITH|UNWIND|RETURN)\b/i.test(q),'starts with MATCH, OPTIONAL MATCH, WITH, UNWIND or RETURN');
  add(/\bRETURN\b/i.test(q),'contains RETURN');return R;}
const ROW=/^([A-Za-z0-9_]+\.csv):row:(\d+)$/;
function evJS(e){const m=e.match(ROW);if(m)return [[D.manifest.includes(m[1]),`table ${m[1]} is in the pinned manifest`],[+m[2]>=1,'row number is 1 or more']];
  if(e.startsWith('manifest:'))return [[D.manifest.includes(e.slice(9)),'manifest table exists']];return [[false,'matches <table>.csv:row:<n> or manifest:<table>.csv']];}
function scalarJS(q){q=(q||'').trim().toLowerCase();if(q.startsWith('how many')||q.startsWith('what is the number of')||q.startsWith('count '))return 'count';
  if(q.startsWith('how much')||/\b(total|sum|amount)\b/.test(q))return 'total';if(q.startsWith('when')||/\b(earliest|latest)\b.*\bdate\b|\bdate\b/.test(q))return 'date';return null;}
DET.checks=id=>{const c=CHECKS.find(x=>x[0]===id);let ui='';
  const S={guard:["MATCH (a:Activity) RETURN count(a) AS value","MATCH (a:Activity) DETACH DELETE a","MATCH (n) RETURN n; MATCH (m) RETURN m","CALL db.labels()"],
    evidence:["nodes_activities.csv:row:12","nodes_transactions.csv:row:0","GB-CHC-202918-AFHA25","manifest:nodes_budgets.csv"],
    scalar:[D.templates.find(t=>t.name==='transaction_total').bench[0].q,"How many activities are recorded in this snapshot?","When was the latest update?","Which publishers work in Yemen?"]};
  if(id==='reasons')ui=`<div class="two"><div class="box"><h4><span>v1 codes</span></h4><div class="codes">${D.reasons.v1.map(r=>`<span>${r}</span>`).join('')}</div></div><div class="box"><h4><span>v2 codes</span><span>one per answer</span></h4><div class="codes">${D.reasons.v2.map(r=>`<span>${r}</span>`).join('')}</div><p style="font-size:12.5px;color:var(--t2);margin:12px 0 0">When several scope codes apply, country beats organisation beats funding.</p></div></div>`;
  else ui=`<div class="box tester" style="margin-top:20px"><h4><span>Live tester</span><span>same rules as contract.py and the guard</span></h4><input id="tin" spellcheck="false" value="${esc(S[id][0])}"><div class="samples">${S[id].map(s=>`<button title="${esc(s)}">${esc(s)}</button>`).join('')}</div><div id="tout"></div></div>`;
  body.innerHTML=`<div class="det"><div class="dhead"><div><span class="cat"><i style="background:var(--ok)"></i>${c[3]}</span><h2>${c[1]}</h2><p>${esc(c[2])}</p></div></div>${ui}</div>`;
  if(id==='reasons')return;const inp=$('#tin');
  const run=()=>{const v=inp.value;let html='';
    if(id==='scalar'){const k=scalarJS(v);html=`<div class="verdict ${k?'ok':'no'}">${k?`single value is keyed "${k}"`:'no scalar key: multi-fact answer keeps its own keys'}</div>`;}
    else{const R=id==='guard'?guardJS(v):evJS(v.trim());const ok=R.every(r=>r[0]);html=`<div class="verdict ${ok?'ok':'no'}">${ok?'✓ passes':'✕ rejected'}</div><div class="rules">${R.map(([o,t])=>`<div class="${o?'ok':'no'}"><i>${o?'✓':'✕'}</i>${esc(t)}</div>`).join('')}</div>`;}
    $('#tout').innerHTML=html;};
  inp.oninput=run;body.querySelectorAll('.samples button').forEach(b=>b.onclick=()=>{inp.value=b.title;run();});run();};
const SN={Organisation:[150,250,'#d95926','ref, name, publisher, source_id'],Activity:[450,250,'#3987e5','iati_identifier, publisher, title, status, humanitarian, default_currency, match_basis, start/end dates, last_updated, hotspot_countries, source_id'],
  Transaction:[320,450,'#199e70','tx_id, type 1..4, type_name, date, value (signed), value_cents (exact), currency, source_id'],Budget:[600,450,'#c98500','type, status, value, currency, period_start, period_end, source_id'],
  Country:[720,120,'#6250d6','code, name'],Sector:[780,270,'#e87ba4','sector_key'],Location:[590,80,'#1baf7a','location_id, name'],SDG:[760,400,'#8a96a8','sdg_key'],
  Emergency:[300,80,'#555','(no rows in this snapshot)'],Region:[440,60,'#555','(no rows in this snapshot)'],PolicyMarker:[150,90,'#555','(no rows in this snapshot)']};
const SE=[['Organisation','REPORTS','Activity',-26],['Organisation','PARTICIPATES_IN','Activity',26],['Activity','HAS_TRANSACTION','Transaction',0],['Organisation','PROVIDES','Transaction',-55],['Transaction','RECEIVED_BY','Organisation',-55],
  ['Activity','HAS_BUDGET','Budget',0],['Activity','TARGETS','Country',0],['Activity','CLASSIFIED_AS','Sector',0],['Activity','LOCATED_AT','Location',0],['Activity','CONTRIBUTES_TO','SDG',0],
  ['Activity','RESPONDS_TO','Emergency',0],['Activity','TARGETS_REGION','Region',0],['Activity','MARKED_WITH','PolicyMarker',0]];
LIB.schema=()=>{const N=D.schema.nodes,R=D.schema.rels;
  body.innerHTML=head('Library · fa26/retrieval/schema_prototype.py','Graph schema',`${Object.values(N).reduce((a,b)=>a+b,0).toLocaleString()} nodes from the pinned snapshot. Relationship CSV rows total ${Object.values(R).reduce((a,b)=>a+b,0).toLocaleString()}; the loaded graph has ${D.expected_counts.relationships.toLocaleString()} because duplicate participation rows merge.`)+
  `<div class="schemawrap"><div class="box"><svg id="schema" viewBox="0 0 900 520"></svg></div><div class="box"><h4><span id="pn">Click a node</span><span id="pc"></span></h4><div class="props" id="pp">Each circle is sized by its CSV row count. Faded labels exist in the schema but have no rows in this snapshot.</div></div></div>`;
  const svg=$('#schema');const E=el('g',{},svg),G=el('g',{},svg);const items=[];
  SE.forEach(([a,r,b,off],i)=>{const [x1,y1]=SN[a],[x2,y2]=SN[b];const mx=(x1+x2)/2-(y2-y1)*off/200,my=(y1+y2)/2+(x2-x1)*off/200;
    const g=el('g',{class:'se'+(R[r]?'':' empty')},E);const p=el('path',{d:`M${x1},${y1}Q${mx},${my} ${x2},${y2}`},g);
    if(!RM){const L=p.getTotalLength();p.style.strokeDasharray=L;p.style.strokeDashoffset=L;p.style.transition=`stroke-dashoffset .9s ease ${i*.06}s`;requestAnimationFrame(()=>requestAnimationFrame(()=>p.style.strokeDashoffset=0));setTimeout(()=>p.style.strokeDasharray='',1800);}
    const t=el('text',{x:(x1+x2)/2*.5+mx*.5,y:(y1+y2)/2*.5+my*.5-4,'text-anchor':'middle'},g);t.textContent=`${r} · ${R[r].toLocaleString()}`;items.push({g,a,b});});
  Object.entries(SN).forEach(([k,[x,y,c,props]],i)=>{const n=N[k]||0,r=n?12+Math.sqrt(n)/4.2:10;
    const g=el('g',{class:'sn'+(n?'':' empty')},G);el('circle',{cx:x,cy:y,r:r+8,fill:c,'fill-opacity':.12},g);
    const cc=el('circle',{cx:x,cy:y,r,fill:c,'fill-opacity':1,stroke:'#07090F','stroke-width':2},g);
    if(!RM)cc.animate([{r:0},{r}],{duration:600,delay:300+i*50,easing:'cubic-bezier(.2,.8,.2,1)',fill:'backwards'});
    const t=el('text',{x,y:y+r+18,'text-anchor':'middle',style:'fill:#EEF2F8;font-weight:500'},g);t.textContent=k;
    const t2=el('text',{x,y:y+r+32,'text-anchor':'middle',style:'font:10.5px var(--mono);fill:#6B7789'},g);t2.textContent=n.toLocaleString();
    g.onclick=()=>{G.querySelectorAll('.sn').forEach(s=>s.classList.toggle('on',s===g));items.forEach(it=>it.g.classList.toggle('on',it.a===k||it.b===k));
      $('#pn').textContent=k;$('#pc').textContent=n.toLocaleString()+' CSV rows';
      const rels=SE.filter(e=>e[0]===k||e[2]===k).map(e=>`(${e[0]})-[:${e[1]}]->(${e[2]}) <span style="color:var(--t3)">${R[e[1]].toLocaleString()}</span>`);
      $('#pp').innerHTML=`<b>properties</b><br>${esc(props)}<br><br><b>relationships</b><br>${rels.join('<br>')}${D.schema.deviations[SE.find(e=>(e[0]===k||e[2]===k)&&D.schema.deviations[e[1]])?.[1]]?`<br><br><span style="color:var(--amber)">${esc(D.schema.deviations.PARTICIPATES_IN)}</span>`:''}`;};});};
DET.schema=()=>LIB.schema();

{const nodes=Object.values(D.schema.nodes).reduce((a,b)=>a+b,0),rels=D.expected_counts.relationships;
 document.getElementById('stA').dataset.count=D.dataset.activities;document.getElementById('stN').dataset.count=nodes;document.getElementById('stR').dataset.count=rels;
 document.getElementById('browseBtn').textContent=`Browse ${D.templates.length} templates`;}
const RMv=RM;
const SV='http://www.w3.org/2000/svg';
const mk=(t,a,p)=>{const e=document.createElementNS(SV,t);for(const k in a)e.setAttribute(k,a[k]);p&&p.appendChild(e);return e;};
const fmt=v=>Number(v).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const fmtN=v=>Number(v).toLocaleString('en-US');
const fK=v=>{v=Number(v);return Math.abs(v)>=1e6?(v/1e6).toFixed(2)+'M':Math.abs(v)>=1e3?Math.round(v/1e3)+'K':String(Math.round(v*100)/100);};
const X=esc;
const PAL=['#3987e5','#d95926','#199e70','#c98500','#d55181','#0ca30c','#8A96A8'];

const API={
  base:(typeof window.IATI_API_BASE==='string'?window.IATI_API_BASE:(location.protocol.startsWith('http')?'':null)),
  live:false,
  url(p){return (this.base||'').replace(/\/$/,'')+p;},
  async ask({question,model='default',route='auto'}){
    const r=await fetch(this.url('/api/ask'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question,model,route})});
    if(!r.ok){let m='HTTP '+r.status;try{const d=(await r.json()).detail;if(typeof d==='string')m=d;}catch(e){}throw Object.assign(new Error(m),{status:r.status});}return r.json();},
  async meta(){const r=await fetch(this.url('/api/meta'));if(!r.ok)throw new Error('HTTP '+r.status);return r.json();}
};
window.IATI_API=API;

const tip=document.getElementById('tip');
const mv=e=>{tip.style.left=Math.min(e.clientX+14,innerWidth-tip.offsetWidth-10)+'px';tip.style.top=(e.clientY+14)+'px';};
function hover(n,html,on,off){n.addEventListener('mouseenter',e=>{tip.innerHTML=html;tip.hidden=false;mv(e);on&&on();});n.addEventListener('mousemove',mv);n.addEventListener('mouseleave',()=>{tip.hidden=true;off&&off();});}
const cmp=document.getElementById('modeCompare'),pop=document.getElementById('lockpop');
cmp.addEventListener('click',e=>{e.stopPropagation();pop.hidden=!pop.hidden;});
document.addEventListener('click',()=>{pop.hidden=true;});
function countUp(n){const money=n.dataset.money?+n.dataset.money:null,end=money??+n.dataset.count;
  if(RMv){n.textContent=money!=null?fmt(end):fmtN(end);return;}const t0=performance.now();
  const f=now=>{const p=Math.min((now-t0)/1200,1),v=end*(1-Math.pow(1-p,3));n.textContent=money!=null?fmt(v):fmtN(Math.round(v));if(p<1)requestAnimationFrame(f);};requestAnimationFrame(f);}
document.querySelectorAll('.stats [data-count]').forEach(countUp);
(async function(){const cv=document.getElementById('gl'),hsec=document.getElementById('hotspots'),lab=document.getElementById('glabels');if(!D.globe||!cv)return;
  const G0=D.globe,PUBC={'Oxfam GB':'#FF7A45','Oxfam America':'#5BA8FF','WFP':'#3DDC97'};
  const top=Object.entries(G0.activities).sort((a,b)=>b[1]-a[1]).slice(0,3);
  hsec.innerHTML=top.map(([c,n],i)=>{const ls=G0.links.filter(l=>l.country===c).sort((a,b)=>b.activities-a.activities),mx=ls.length?ls[0].activities:1;
    return `<div class="hs" data-c="${X(c)}"><div class="card"><div class="k">Hotspot ${i+1} of ${top.length}</div><h3>${X(c)}</h3>
      <p><span class="num">${fmtN(n)} activities</span> in this snapshot. ${ls.length>1?`Reported by ${ls.length} publishers.`:ls.length?`Reported by ${X(ls[0].publisher)}.`:''}</p>
      <div class="bars">${ls.map(l=>`<div><span>${X(l.publisher)}</span><i style="width:${Math.max(6,100*l.activities/mx)}%;background:${PUBC[l.publisher]||'#9CCBFF'};color:${PUBC[l.publisher]||'#9CCBFF'}"></i><b>${fmtN(l.activities)}</b></div>`).join('')}</div></div></div>`;}).join('');
  let G;
  try{const pts=new Int16Array(await (await fetch('/globe-pts.bin')).arrayBuffer());G=mountGlobe({canvas:cv,data:G0,pts,labelsEl:lab,avoid:document.querySelector('.hero .max>div:first-child'),topInset:(document.querySelector('nav')||{}).offsetHeight||64});window.__atlasGlobe=G;}catch(e){hsec.hidden=true;return;}
  const steps=[...hsec.querySelectorAll('.hs')];let cur,act;
  const settled=card=>()=>{const b=card.getBoundingClientRect();if(innerWidth<=920){const bot=innerHeight*.92;return {left:b.left,right:b.right,top:bot-card.offsetHeight,bottom:bot};}const mid=innerHeight/2;return {left:b.left,right:b.right,top:mid-card.offsetHeight/2,bottom:mid+card.offsetHeight/2};};
  function onScroll(){const on=hsec.getBoundingClientRect().bottom>innerHeight*.25;
    if(on!==act){act=on;cv.classList.toggle('on',on);lab.classList.toggle('off',!on);G.setActive(on);}
    const mid=innerHeight*.5;let hit=null;for(const s of steps){const r=s.getBoundingClientRect();if(r.top<mid&&r.bottom>mid)hit=s;}
    steps.forEach(s=>s.classList.toggle('on',s===hit));const c=hit?hit.dataset.c:null;if(c!==cur){cur=c;G.setFocus(c,hit?settled(hit.querySelector('.card')):null);}}
  addEventListener('scroll',onScroll,{passive:true});onScroll();})();
const R={};
let CUR=null,colMap={};
function colorFor(keys){colMap={};keys.filter(k=>k!=='Other'&&k!=='Other countries').forEach((k,i)=>colMap[k]=PAL[Math.min(i,PAL.length-1)]);colMap['Other']=colMap['Other countries']='#8A96A8';}
const C=k=>colMap[k]||'#8A96A8';
const isMoney=()=>CUR.views.measure==='money';
const unit=()=>isMoney()?(CUR.views.currency||''):'activities';
const valTxt=v=>isMoney()?fmt(v):fmtN(v);
function clear(el){while(el.firstChild)el.removeChild(el.firstChild);}
function empty(svg,msg){clear(svg);const t=mk('text',{x:'50%',y:'50%','text-anchor':'middle',style:'fill:#6B7789;font-size:13px'},svg);t.textContent=msg;}

R.answer=()=>{const a=CUR.answer,v=CUR.views,box=document.getElementById('ansbody');
  const failed=a.status==='answer'&&(a.error||!(v.facts||[]).length);
  const st=a.unavailable?[({database:'database not reachable',internal:'something went wrong'})[a.unavailable]||'service not reachable','warn']:failed?['could not answer reliably','stop']:{answer:['answered · checks passed','ok'],clarify:['needs clarification','warn'],abstain:['cannot answer from this data','stop']}[a.status]||[a.status,'ok'];
  let html=`<span class="dstatus ${st[1]}">${st[0]}</span>`;
  const facts=v.facts||[];
  if(a.status!=='answer'){html+=`<p class="expl">${X(a.explanation||'')}</p>${(a.reasons||[]).length?`<details class="ddetail"><summary>Details</summary><div class="reasons">${a.reasons.map(r=>`<code>${X(r)}</code>`).join('')}</div></details>`:''}`;}
  else if(failed){html+=`<p class="expl">${X(a.unavailable?(a.explanation||''):FAIL_MSG)}</p>`;}
  else if(facts.length===1){const f=facts[0];const n=Number(f.value);
    html+=`<div class="mega">${isMoney()?`<small>${X(v.currency||'')}</small>`:''}<span data-${isMoney()?'money':'count'}="${isNaN(n)?0:n}">${isNaN(n)?X(f.value):'0'}</span></div>`;
}
  else{html+=`<div class="factlist">${facts.slice(0,8).map(f=>`<div><span>${X(f.key)}</span><b>${X(isNaN(Number(f.value))?f.value:valTxt(f.value))}</b></div>`).join('')}</div>`;}
  const yr=(v.breakdowns||{}).year||[];
  html+=`<div class="mini"><div><span>Top country</span><b>${X(((v.breakdowns||{}).country||[])[0]?.key||'none')}</b></div><div><span>Tool</span><b>${X(a.tool||'none')}</b></div><div><span>LLM calls</span><b>${a.model_calls??'none'}</b></div></div>`;
  box.innerHTML=html+`<svg id="d-spark" viewBox="0 0 400 74" style="margin-top:14px" aria-label="By year"></svg>`;
  box.querySelectorAll('[data-money],[data-count]').forEach(countUp);
  const s=document.getElementById('d-spark');if(yr.length<2)return s.remove();
  const ys=yr.map(y=>y.value),max=Math.max(...ys)*1.15||1,x=i=>20+i*(360/(yr.length-1)),y=val=>64-val/max*54;
  const d=yr.map((p,i)=>`${i?'L':'M'}${x(i)},${y(p.value)}`).join('');const df=mk('defs',{},s);const lg=mk('linearGradient',{id:'sgd',x1:0,x2:0,y1:0,y2:1},df);
  mk('stop',{offset:0,'stop-color':'#3987e5','stop-opacity':.45},lg);mk('stop',{offset:1,'stop-color':'#3987e5','stop-opacity':0},lg);
  mk('path',{d:d+`L${x(yr.length-1)},68L${x(0)},68Z`,fill:'url(#sgd)'},s);const p=mk('path',{d,fill:'none',stroke:'#5BA8FF','stroke-width':2},s);
  const L=p.getTotalLength();p.style.strokeDasharray=L;p.style.strokeDashoffset=RMv?0:L;p.getBoundingClientRect();p.style.transition='stroke-dashoffset 1.4s ease';p.style.strokeDashoffset=0;
  yr.forEach((pt,i)=>{mk('circle',{cx:x(i),cy:y(pt.value),r:3.5,fill:'#07090F',stroke:'#5BA8FF','stroke-width':2},s);
    if(yr.length<=8){const t=mk('text',{x:x(i),y:y(pt.value)-8,'text-anchor':'middle',class:'val'},s);t.textContent=pt.key;}
    hover(mk('circle',{cx:x(i),cy:y(pt.value),r:14,fill:'transparent'},s),`${X(pt.key)}<br><b>${valTxt(pt.value)} ${X(unit())}</b>`);});};

R.flow=()=>{const svg=document.getElementById('d-sankey');clear(svg);const f=CUR.views.flow;if(!f||!f.links.length)return empty(svg,'No activity rows in this answer');
  const H=320,top=26,nw=10,MINH=16,X0=24,X1=330,X2=560;
  const layer=k=>k[0]==='p'?0:k[0]==='g'?1:2;const nodes={};
  f.links.forEach(l=>{[l.source,l.target].forEach(k=>nodes[k]=nodes[k]||{k,l:layer(k),in:0,out:0});nodes[l.source].out+=l.value;nodes[l.target].in+=l.value;});
  const total=Object.values(nodes).filter(n=>n.l===0).reduce((s,n)=>s+n.out,0)||1;
  const cols=[0,1,2].map(i=>Object.values(nodes).filter(n=>n.l===i).sort((a,b)=>Math.max(b.in,b.out)-Math.max(a.in,a.out)));
  const k=(H-top-8-12*(Math.max(...cols.map(c=>c.length))-1))/total;
  cols.forEach((c,i)=>{const hs=c.map(n=>{n.v=Math.max(n.in,n.out);n.h=n.v*k;n.dh=Math.max(n.h,MINH);return n.dh;});const used=hs.reduce((a,b)=>a+b,0);
    const gap=c.length>1?(H-top-8-used)/(c.length-1):0;let y=c.length>1?top:top+(H-top-8-used)/2;c.forEach(n=>{n.y=y;n.oy=y+(n.dh-n.h)/2;n.iy=n.oy;y+=n.dh+gap;n.x=[X0,X1,X2][i];});});
  colorFor(cols[2].map(n=>n.k.slice(2)));
  const rib=(x0,y0,h0,x1,y1)=>{const m=(x0+x1)/2;return `M${x0},${y0}C${m},${y0} ${m},${y1} ${x1},${y1}L${x1},${y1+h0}C${m},${y1+h0} ${m},${y0+h0} ${x0},${y0+h0}Z`;};
  const items=[];const order=f.links.slice().sort((a,b)=>cols[layer(a.target)].indexOf(nodes[a.target])-cols[layer(b.target)].indexOf(nodes[b.target]));
  order.forEach(l=>{const s=nodes[l.source],t=nodes[l.target],h=l.value*k;const c=t.l===2?C(t.k.slice(2)):'#5BA8FF';
    const r=mk('path',{d:rib(s.x+nw,s.oy,h,t.x,t.iy),fill:c,'fill-opacity':t.l===2?.55:.2,class:'rib'},svg);
    const fl=mk('path',{d:`M${s.x+nw},${s.oy+h/2}C${(s.x+t.x)/2},${s.oy+h/2} ${(s.x+t.x)/2},${t.iy+h/2} ${t.x},${t.iy+h/2}`,fill:'none',stroke:t.l===2?'#fff':'#C9DFFF','stroke-opacity':.6,'stroke-width':1.4,class:'flow'},svg);
    items.push({els:[r,fl],keys:[s.k,t.k]});hover(r,`${X(s.k.slice(2))} → ${X(t.k.slice(2))}<br><b>${valTxt(l.value)} ${X(unit())}</b>`,()=>foc(t.k),unf);s.oy+=h;t.iy+=h;});
  function foc(key){svg.classList.add('dim');items.forEach(i=>i.els.forEach(e=>e.classList.toggle('on',i.keys.includes(key))));}
  function unf(){svg.classList.remove('dim');items.forEach(i=>i.els.forEach(e=>e.classList.remove('on')));}
  cols.forEach((c,i)=>c.forEach(n=>{const y0=n.y+(n.dh-n.h)/2;mk('rect',{x:n.x,y:y0,width:nw,height:Math.max(n.h,3),rx:3,fill:i===0?'#5BA8FF':i===2?C(n.k.slice(2)):'#8A96A8'},svg);
    const name=n.k.slice(2),short=name.length>34?name.slice(0,33)+'…':name;
    const left=i===1,anchor=left?'end':'start',tx=i===0?n.x:left?n.x-8:n.x+nw+8,ty=i===0?n.y-8:n.y+n.dh/2-1;
    const t=mk('text',{x:tx,y:ty,'text-anchor':i===0?'start':anchor,class:'lbl',style:'paint-order:stroke;stroke:#10151F;stroke-width:4px;font-size:11.5px'},svg);t.textContent=short;
    if(i>0){const vv=mk('text',{x:tx,y:ty+13,'text-anchor':anchor,class:'val',style:'paint-order:stroke;stroke:#10151F;stroke-width:4px'},svg);vv.textContent=fK(n.v);}
    hover(t,`${X(name)}<br><b>${valTxt(n.v)} ${X(unit())}</b>`);}));
  svg.querySelectorAll('.rib').forEach((r,i)=>{r.style.opacity=0;r.style.transition='opacity .6s';setTimeout(()=>r.style.opacity='',RMv?0:60*i);});};

R.donut=()=>{const svg=document.getElementById('d-donut');clear(svg);const b=(CUR.views.breakdowns||{}).country||[];const lg=document.getElementById('d-legend');
  if(!b.length){lg.innerHTML='';return empty(svg,'No country breakdown');}
  colorFor(b.map(x=>x.key));const total=b.reduce((s,x)=>s+x.value,0)||1;const cx=130,cy=110,r=78,sw=22,Cc=2*Math.PI*r;let off=0;
  mk('circle',{cx,cy,r,fill:'none',stroke:'#1A2230','stroke-width':sw},svg);
  b.forEach((c,i)=>{const fr=c.value/total,len=Math.max(fr*Cc-3,1);const a=mk('circle',{cx,cy,r,fill:'none',stroke:C(c.key),'stroke-width':sw,'stroke-dasharray':`0 ${Cc}`,'stroke-dashoffset':-off,transform:`rotate(-90 ${cx} ${cy})`,style:'transition:stroke-dasharray 1.1s cubic-bezier(.2,.8,.2,1)'},svg);
    setTimeout(()=>a.setAttribute('stroke-dasharray',`${len} ${Cc}`),RMv?0:120+i*140);hover(a,`${X(c.key)}<br><b>${valTxt(c.value)} ${X(unit())}</b> · ${(fr*100).toFixed(1)}%`);off+=fr*Cc;});
  const t=mk('text',{x:cx,y:cy-2,'text-anchor':'middle',style:'font:600 22px var(--mono);fill:#EEF2F8'},svg);t.textContent=(isMoney()?'':'')+fK(total);
  const t2=mk('text',{x:cx,y:cy+17,'text-anchor':'middle','font-size':11,fill:'#6B7789'},svg);t2.textContent=unit();
  lg.innerHTML=b.map(c=>`<span><i style="background:${C(c.key)}"></i>${X(c.key)} ${(c.value/total*100).toFixed(0)}%</span>`).join('');};

R.cols=()=>{const svg=document.getElementById('d-cols');clear(svg);const yr=(CUR.views.breakdowns||{}).year||[];if(!yr.length)return empty(svg,'No dated rows');
  const x0=44,base=190,H=160,mx=Math.max(...yr.map(y=>Math.abs(y.value)))||1,W=300-x0-6,bw=Math.max(Math.min(36,W/yr.length-8),4);
  for(let i=0;i<=4;i++){const v=mx*i/4,y=base-v/mx*H;mk('line',{x1:x0,x2:300,y1:y,y2:y,stroke:'#1A2230'},svg);const t=mk('text',{x:x0-6,y:y+4,'text-anchor':'end','font-size':10,fill:'#6B7789'},svg);t.textContent=i?fK(v):'0';}
  yr.forEach((p,i)=>{const cx=x0+W/yr.length*(i+.5),h=Math.abs(p.value)/mx*H;
    const r=mk('rect',{x:cx-bw/2,y:base-h,width:bw,height:Math.max(h,1),rx:3,fill:p.value<0?'#FF7B72':'#3987e5',style:`transform-origin:${cx}px ${base}px;transform:scaleY(${RMv?1:0});transition:transform .9s cubic-bezier(.2,.8,.2,1) ${(i*.06).toFixed(2)}s`},svg);
    requestAnimationFrame(()=>requestAnimationFrame(()=>r.style.transform='scaleY(1)'));
    if(yr.length<=8){const v=mk('text',{x:cx,y:base-h-6,'text-anchor':'middle',class:'val',style:'fill:#EEF2F8'},svg);v.textContent=fK(p.value);}
    if(yr.length<=10||i%Math.ceil(yr.length/8)===0){const t=mk('text',{x:cx,y:base+16,'text-anchor':'middle','font-size':10.5},svg);t.textContent=p.key;}
    hover(mk('rect',{x:cx-W/yr.length/2,y:0,width:W/yr.length,height:250,fill:'transparent'},svg),`${X(p.key)}<br><b>${valTxt(p.value)} ${X(unit())}</b>`);});
  mk('line',{x1:x0,x2:300,y1:base,y2:base,stroke:'#3A4659'},svg);};

let termId=0;
R.term=()=>{const t=document.getElementById('d-term'),a=CUR.answer,tm=a.timings||{},id=++termId;
  const L=[['c','// plan'],['','\nstatus = '],['s',JSON.stringify(a.status)],['','\ntool = '],['s',JSON.stringify(a.tool||null)],['','\nargs = '],['s',JSON.stringify(a.args||{})]];
  if(a.cypher)L.push(['c','\n// query'],['k','\n'+a.cypher.split('\n').slice(0,6).join('\n')]);
  L.push(['c','\n// checks']);
  if(a.status==='answer'&&!a.error)L.push(['ok',`\n✓ evidence ids  ✓ ${(CUR.views.facts||[]).length===1?'key "'+X(CUR.views.facts[0].key)+'"':'keys'}`]);else if(a.error)L.push(['s','\n✕ checks did not pass after retries; no answer shown']);else L.push(['ok','\n✓ reason codes: '+(a.reasons||[]).join(', ')]);
  if(tm.total_ms!=null)L.push(['c','\n// timing'],['',`\nplan ${tm.plan_ms??0} ms · query ${tm.query_ms??0} ms · checks ${tm.format_ms??0} ms · total ${tm.total_ms} ms`]);
  if(RMv){t.innerHTML=L.map(([c,s])=>`<span class="${c}">${X(s)}</span>`).join('');return;}let li=0,ci=0,html='';
  (function tick(){if(id!==termId)return;if(li>=L.length){t.innerHTML=html+'<span class="CUR"></span>';return;}const [c,s]=L[li];ci+=3;
    t.innerHTML=html+`<span class="${c}">${X(s.slice(0,ci))}</span><span class="CUR"></span>`;if(ci>=s.length){html+=`<span class="${c}">${X(s)}</span>`;li++;ci=0;}setTimeout(tick,14);})();};

R.graph=()=>{const svg=document.getElementById('d-graph');clear(svg);const g=CUR.views.graph;const h=document.getElementById('graphTitle');
  if(!g||!g.activities.length){h.textContent='Evidence subgraph';return empty(svg,'No activity rows in this answer');}
  h.textContent=`Evidence subgraph · ${g.activities.length+g.hidden} activities${g.hidden?' (top '+g.activities.length+' shown)':''}`;
  const A=g.activities;const pubs=[...new Set(A.map(a=>a.publisher))];const cs=[...new Set(A.map(a=>a.country))];colorFor(((CUR.views.breakdowns||{}).country||[]).map(c=>c.key));
  {const XP=['#9085e9','#4fc3d9','#F2B544','#e07a9a','#7cc96b','#d9a05b'];let j=0;cs.forEach(c=>{if(!colMap[c]||colMap[c]==='#8A96A8')colMap[c]=XP[j++%XP.length];});}
  const PC=['#5BA8FF','#F2B544','#7FE0C0'];
  const py=i=>pubs.length===1?200:60+i*(280/(pubs.length-1)),ay=i=>A.length===1?200:24+i*(352/(A.length-1)),cy=i=>cs.length===1?200:40+i*(320/(cs.length-1));
  const E=mk('g',{},svg),N=mk('g',{},svg);const items=[];
  A.forEach((o,i)=>{const p={x:70,y:py(pubs.indexOf(o.publisher))},q={x:330,y:ay(i)},c={x:580,y:cy(cs.indexOf(o.country))};
    const e1=mk('path',{d:`M${p.x},${p.y}C200,${p.y} 200,${q.y} ${q.x},${q.y}`,fill:'none',stroke:C(o.country),'stroke-width':1.6,'stroke-opacity':.7},E);
    const e2=mk('path',{d:`M${q.x},${q.y}C460,${q.y} 460,${c.y} ${c.x},${c.y}`,fill:'none',stroke:C(o.country),'stroke-width':1.6,'stroke-opacity':.55,class:'flow'},E);
    const L=e1.getTotalLength();e1.style.strokeDasharray=L;e1.style.strokeDashoffset=RMv?0:L;e1.getBoundingClientRect();e1.style.transition=`stroke-dashoffset 1s ease ${i*.06}s`;e1.style.strokeDashoffset=0;
    items.push({els:[e1,e2],k:o.country});
    const gq=mk('g',{},N);mk('rect',{x:q.x-7,y:q.y-7,width:14,height:14,rx:3,fill:C(o.country),'fill-opacity':.35,stroke:C(o.country),'stroke-width':2},gq);
    const t=mk('text',{x:q.x+14,y:q.y+4,'font-size':10.5},gq);t.textContent=o.programme.length>34?o.programme.slice(0,33)+'…':o.programme;
    hover(gq,`Activity<br>${X(o.id)}<br>${X(o.title)}${o.weight&&isMoney()?`<br><b>${valTxt(o.weight)} ${X(unit())}</b>`:''}`,()=>foc(o.country),unf);});
  pubs.forEach((p,i)=>{const y=py(i),hg=mk('g',{},N);mk('circle',{cx:70,cy:y,r:34,fill:PC[i%3],'fill-opacity':.14},hg);mk('circle',{cx:70,cy:y,r:26,fill:'#13305A',stroke:PC[i%3],'stroke-width':2},hg);
    const t=mk('text',{x:70,y:y+4,'text-anchor':'middle',style:'font:600 10px var(--mono);fill:#CFE3FF'},hg);t.textContent='ORG';
    const l=mk('text',{x:70,y:y+44,'text-anchor':'middle',class:'lbl'},hg);l.textContent=p;});
  cs.forEach((c,i)=>{const y=cy(i),r=10,g2=mk('g',{},N);mk('circle',{cx:580,cy:y,r:r+6,fill:C(c),'fill-opacity':.15},g2);mk('circle',{cx:580,cy:y,r,fill:C(c)},g2);
    const t=mk('text',{x:580+r+10,y:y+4,class:'lbl'},g2);t.textContent=c;hover(g2,`Country<br>${X(c)}`,()=>foc(c),unf);});
  function foc(k){items.forEach(i=>i.els.forEach(e=>e.style.opacity=i.k===k?1:.08));}
  function unf(){items.forEach(i=>i.els.forEach(e=>e.style.opacity=''));}};

R.rows=()=>{const v=CUR.views,tb=document.getElementById('d-rows');document.getElementById('rowsTitle').textContent=`Source rows · ${fmtN(v.rows_total||0)} evidence ids`;
  colorFor(((v.breakdowns||{}).country||[]).map(c=>c.key));
  const rows=(v.rows||[]).slice().sort((a,b)=>(a.kind==='transaction'?0:1)-(b.kind==='transaction'?0:1)||String(a.date).localeCompare(String(b.date)));
  tb.innerHTML=rows.map((r,i)=>`<tr style="transition-delay:${Math.min(i*30,600)}ms" title="${X(r.label||'')}"><td class="id">${X(r.id.replace('nodes_transactions.csv:','tx.csv:').replace('nodes_activities.csv:','act.csv:'))}</td><td>${r.country?`<span class="sw" style="background:${C(r.country)}"></span>${X(r.country)}`:''}</td><td>${X(r.date||'')}</td><td class="n">${r.value!=null?X(fmt(r.value)):''}</td></tr>`).join('')+
    (v.rows_total>rows.length?`<tr><td colspan="4" class="id">${fmtN(v.rows_total-rows.length)} more rows not shown</td></tr>`:'');
  const box=tb.closest('.reveal');if(box)box.classList.add('in');};

function tileOf(id){return document.getElementById(id).closest('.tile');}
function show(id,on){tileOf(id).classList.toggle('off',!on);}

R.factsBar=()=>{const svg=document.getElementById('d-sankey');clear(svg);const fs=(CUR.views.facts||[]).map(f=>({key:f.key,value:Number(f.value)})).filter(f=>!isNaN(f.value)).slice(0,10);
  if(!fs.length)return empty(svg,'No numeric facts');const mx=Math.max(...fs.map(f=>Math.abs(f.value)))||1,x0=200,W=720-x0-120,bh=Math.min(26,(300-20)/fs.length-8);
  fs.forEach((f,i)=>{const y=20+i*(bh+8),w=Math.abs(f.value)/mx*W;const t=mk('text',{x:x0-10,y:y+bh/2+4,'text-anchor':'end',class:'lbl'},svg);t.textContent=f.key.length>28?f.key.slice(0,27)+'…':f.key;
    const r=mk('rect',{x:x0,y,width:Math.max(w,2),height:bh,rx:4,fill:'#3987e5',style:`transform-origin:${x0}px 0;transform:scaleX(${RMv?1:0});transition:transform .9s cubic-bezier(.2,.8,.2,1) ${i*.05}s`},svg);
    requestAnimationFrame(()=>requestAnimationFrame(()=>r.style.transform='scaleX(1)'));
    const v=mk('text',{x:x0+w+8,y:y+bh/2+4,class:'val'},svg);v.textContent=fK(f.value);hover(r,`${X(f.key)}<br><b>${X(String(f.value))}</b>`);});};

let shader=null;
const PALS={money:{back:'#0A1530',colors:['#3987e5','#F2B544','#13305A','#5BA8FF']},count:{back:'#08201A',colors:['#199e70','#5BA8FF','#0F2E25','#7FE0C0']},
  date:{back:'#1E140A',colors:['#c98500','#d55181','#2A1A10','#F2B544']},zero:{back:'#101319',colors:['#3A4659','#8A96A8','#1A2230','#5BA8FF']},
  stop:{back:'#1A0F10',colors:['#FF7B72','#F2B544','#2A1416','#d55181']}};
function posterKind(a,v){if(a.status!=='answer'||a.error)return 'stop';const f=(v.facts||[])[0];if(!f)return 'stop';
  if(/^\d{4}-\d{2}-\d{2}/.test(f.value))return 'date';if(Number(f.value)===0)return 'zero';
  return (v.measure==='money'||f.key==='total'||/^[A-Z]{3}$/.test(f.key))?'money':'count';}
function shaderUniforms(p){return {u_colorBack:getShaderColorFromString(p.back),u_colors:p.colors.map(getShaderColorFromString),u_colorsCount:p.colors.length,
  u_softness:.75,u_intensity:.4,u_noise:.32,u_shape:GrainGradientShapes.corners,u_noiseTexture:getShaderNoiseTexture(),
  u_fit:ShaderFitOptions.none,u_scale:1,u_rotation:0,u_originX:.5,u_originY:.5,u_offsetX:0,u_offsetY:0,u_worldWidth:0,u_worldHeight:0};}
function nf(value,fmt){const el=document.createElement('number-flow');el.format=fmt;el.update(0);requestAnimationFrame(()=>requestAnimationFrame(()=>el.update(value)));return el;}
const MONTHS=['January','February','March','April','May','June','July','August','September','October','November','December'];
R.poster=()=>{const a=CUR.answer,v=CUR.views,k=posterKind(a,v),p=PALS[k],bg=document.getElementById('posterBg');
  try{if(!shader)shader=new ShaderMount(bg,grainGradientFragmentShader,shaderUniforms(p),undefined,RMv?0:.5);else shader.setUniforms(shaderUniforms(p));}
  catch(e){bg.style.background=`radial-gradient(circle at 20% 20%,${p.colors[0]},transparent 60%),radial-gradient(circle at 80% 70%,${p.colors[1]},transparent 55%),${p.back}`;}
  const chip={money:'answered · amount',count:'answered · count',date:'answered · date',zero:'answered · no matching rows',stop:a.status==='clarify'?'needs clarification':a.status==='abstain'?'cannot answer from this data':'could not answer'}[k];
  document.getElementById('pChip').textContent=chip;
  document.getElementById('pId').textContent='';
  const q=document.getElementById('pQ');q.textContent=a.question;if(!RMv){try{Splitting({target:q,by:'chars'});}catch(e){}}
  const num=document.getElementById('pNum'),unitEl=document.getElementById('pUnit');num.innerHTML='';
  const f=(v.facts||[])[0],tpl=D.templates.find(t=>t.name===a.tool),n=v.rows_total||0;
  const tables=Object.keys(v.evidence_by_table||{}).length?Object.entries(v.evidence_by_table).map(([t,c])=>`${t} (${fmtN(c)})`).join(', '):(v.manifest_scope||[]).join(', ');
  const cited=n?`${fmtN(n)} cited rows${tables?' from '+tables:''}.`:(v.manifest_scope||[]).length?`Computed over the full table${v.manifest_scope.length>1?'s':''}: ${v.manifest_scope.join(', ')}.`:'';
  let an='';
  if(k==='money'){num.appendChild(nf(Number(f.value),{minimumFractionDigits:2,maximumFractionDigits:2}));unitEl.textContent=(v.currency||(/^[A-Z]{3}$/.test(f.key)?f.key:''))+' · '+f.key;
    an=cited;}
  else if(k==='count'){num.appendChild(nf(Number(f.value),{maximumFractionDigits:0}));unitEl.textContent=f.key;an=cited;}
  else if(k==='date'){const [y,m,d]=f.value.slice(0,10).split('-').map(Number);const mo=document.createElement('span');mo.className='pmonth';mo.textContent=MONTHS[m-1];
    num.append(mo,nf(d,{maximumFractionDigits:0}),document.createTextNode(' '),nf(y,{useGrouping:false}));unitEl.textContent=f.key;an=cited;}
  else if(k==='zero'){num.appendChild(nf(0,{maximumFractionDigits:0}));unitEl.textContent=f.key+' · no matching rows';
    an=`No rows in the data match this question.${tables?' Searched '+tables+'.':''}`;}
  else{num.textContent=a.status==='clarify'?'?':a.status==='abstain'?'∅':'!';unitEl.textContent='';
    an=a.status==='answer'&&!a.unavailable?FAIL_MSG:(a.explanation||'');}
  if(tpl&&k!=='stop')an+=' '+tpl.coverage;
  document.getElementById('pAn').textContent=an.trim();
  const tk=[];
  if(a.tool)tk.push(`<button ${tpl?`data-lib="templates" data-detail="${X(a.tool)}"`:'data-lib="planner"'}><small>tool</small>${X(a.tool)}</button>`);
  tk.push(`<button data-lib="checks" data-detail="evidence"><small>evidence</small>${n?fmtN(n)+' rows':(v.manifest_scope||[]).length?'manifest scope':'none'}</button>`);
  if(a.reasons&&a.reasons.length)tk.push(`<button data-lib="checks" data-detail="reasons"><small>reason</small>${X(a.reasons.join(', '))}</button>`);
  if(a.timings&&a.timings.total_ms!=null)tk.push(`<button data-lib="planner" data-detail="retry"><small>time</small>${fmtN(Math.round(a.timings.total_ms))} ms · ${a.model_calls} LLM call${a.model_calls===1?'':'s'}</button>`);
  tk.push(`<button data-lib="schema"><small>data</small>${X(D.dataset.name)}</button>`);
  document.getElementById('pTicket').innerHTML=tk.join('');
  document.getElementById('poster').classList.add('in');};

function renderAll(res){CUR=res;const a=res.answer,v=res.views;
  const isT=D.templates.some(t=>t.name===a.tool);['howAns','howYear'].forEach(id=>{const b=document.getElementById(id);if(isT){b.dataset.lib='templates';b.dataset.detail=a.tool;}else{b.dataset.lib='planner';delete b.dataset.detail;}});
  document.getElementById('liveq').textContent=`"${a.question}"`;
  document.querySelectorAll('#exrow button').forEach(b=>b.classList.toggle('on',b.dataset.ex===a.id));
  const poster=v.layout==='poster';document.getElementById('poster').hidden=!poster;document.getElementById('bento').hidden=poster;
  if(poster){try{R.poster();}catch(e){console.error('poster',e);}return;}
  const bd=v.breakdowns||{};
  show('d-sankey',!!v.flow||(v.facts||[]).length>1);show('d-donut',!!(bd.country||[]).length);show('d-cols',!!(bd.year||[]).length);
  show('d-graph',!!(v.graph&&v.graph.activities.length));show('d-rows',!!(v.rows||[]).length);
  const fl=tileOf('d-sankey').querySelector('h4');fl.textContent=v.flow?'Publisher → programme → country':'Answer by key';
  ['answer','donut','cols','term','graph','rows'].forEach(k=>{try{R[k]();}catch(e){console.error(k,e);}});
  try{v.flow?R.flow():R.factsBar();}catch(e){console.error('flow',e);}}
const ob=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting)e.target.classList.add('in');}),{threshold:.12});
document.querySelectorAll('.reveal').forEach(n=>ob.observe(n));
const form=document.getElementById('askform'),inp=document.getElementById('askin'),msg=document.getElementById('askmsg');
const EX=D.examples||{};const exampleId=EX.Q12?'Q12':Object.keys(EX)[0];
let liveOK=false,metaDone=null;
async function submitAsk(q){if(!q)return;
  if(!liveOK&&metaDone){msg.textContent='Connecting…';await metaDone;msg.textContent='';}   /* wait for the service check (W12) */
  if(!liveOK){msg.textContent='Live questions are available when the answer service is connected. Showing a benchmark example.';
    const hit=Object.values(EX).find(e=>e.answer.question.toLowerCase()===q.toLowerCase());renderAll(hit||EX[exampleId]);document.getElementById('live').scrollIntoView();return;}
  typing=false;enterThread(true);followUp(q);return;
  msg.textContent='Thinking…';form.classList.add('busy');
  try{const res=await API.ask({question:q});res.answer.question=q;renderAll(res);msg.textContent='';document.getElementById('live').scrollIntoView();}
  catch(e){msg.textContent=(e&&e.status>=400&&e.status<500&&e.message)?e.message:'The answer service is not reachable right now. Please try again in a minute.';}
  finally{form.classList.remove('busy');}}
form.addEventListener('submit',e=>{e.preventDefault();typing=false;submitAsk(inp.value.trim());});
let typing=!RMv;
inp.addEventListener('focus',()=>{if(typing){typing=false;inp.value='';}});
(function(){const qs=Object.values(EX).map(e=>e.answer.question);if(!qs.length)return;let i=0,j=0,del=false;inp.value=RMv?qs[0]:'';
  (function step(){if(!typing)return;const q=qs[i];if(!del){j++;inp.value=q.slice(0,j);if(j===q.length){del=true;return setTimeout(step,2200);}}
    else{j-=3;inp.value=q.slice(0,Math.max(j,0));if(j<=0){del=false;j=0;i=(i+1)%qs.length;}}setTimeout(step,del?14:36);})();})();

metaDone=API.meta().then(m=>{liveOK=true;const l=document.getElementById('srcLabel');if(l&&m.dataset)l.textContent=`Data: ${m.dataset.label}${m.dataset.activities?', '+fmtN(m.dataset.activities)+' activities':''}`;}).catch(()=>{liveOK=false;});
document.getElementById('exrow').innerHTML=Object.entries(EX).map(([id,e])=>`<button data-ex="${X(id)}">${X(e.answer.question.length>46?e.answer.question.slice(0,45)+'…':e.answer.question)}</button>`).join('');
document.querySelectorAll('#exrow button').forEach(b=>b.onclick=()=>renderAll(EX[b.dataset.ex]));
renderAll(EX[exampleId]);
const links=[...document.querySelectorAll('#navlinks a')],bar=document.getElementById('navbar');
function moveBar(a){if(!a){bar.style.opacity=0;return;}const p=a.parentElement.getBoundingClientRect(),r=a.getBoundingClientRect();bar.style.opacity=1;bar.style.left=(r.left-p.left+10)+'px';bar.style.width=(r.width-20)+'px';}
const secs=links.map(a=>document.getElementById(a.dataset.sec));
function onScroll(){const y=scrollY+innerHeight*.35;let c=links[0];secs.forEach((s,i)=>{if(s&&s.offsetTop<=y)c=links[i];});
  links.forEach(a=>a.classList.toggle('on',a===c));moveBar(c);
  const h=document.documentElement.scrollHeight-innerHeight;document.getElementById('prog').style.width=(h>0?scrollY/h*100:0)+'%';}
addEventListener('scroll',onScroll,{passive:true});addEventListener('resize',onScroll);onScroll();
const lb=document.getElementById('libbtn'),lm=document.getElementById('libmenu');
const LM=[['planner','Planner','prompt'],['resolver','Resolver',D.groups.length+' groups'],['templates','Templates',String(D.templates.length)],['tools','Retrieval tools',String(D.tools.length)],['checks','Checks and guard','4'],['schema','Graph schema',Object.values(D.schema.nodes).filter(v=>v).length+' labels']];
lm.innerHTML=LM.map(([k,t,s])=>`<button data-lib="${k}">${t}<span>${s}</span></button>`).join('');
lb.onclick=e=>{e.stopPropagation();lm.hidden=!lm.hidden;lb.setAttribute('aria-expanded',!lm.hidden);};
document.addEventListener('click',e=>{if(!lm.hidden&&!lm.contains(e.target)&&e.target!==lb){lm.hidden=true;lb.setAttribute('aria-expanded','false');}});
lm.addEventListener('click',()=>{lm.hidden=true;});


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
