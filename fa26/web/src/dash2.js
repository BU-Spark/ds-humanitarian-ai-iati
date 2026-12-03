/* answer dashboard: every chart is drawn from views computed by fa26/web/views.py */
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

/* ---------- compare switch (locked) ---------- */
const cmp=document.getElementById('modeCompare'),pop=document.getElementById('lockpop');
cmp.addEventListener('click',e=>{e.stopPropagation();pop.hidden=!pop.hidden;});
document.addEventListener('click',()=>{pop.hidden=true;});

/* ---------- counters ---------- */
function countUp(n){const money=n.dataset.money?+n.dataset.money:null,end=money??+n.dataset.count;
  if(RMv){n.textContent=money!=null?fmt(end):fmtN(end);return;}const t0=performance.now();
  const f=now=>{const p=Math.min((now-t0)/1200,1),v=end*(1-Math.pow(1-p,3));n.textContent=money!=null?fmt(v):fmtN(Math.round(v));if(p<1)requestAnimationFrame(f);};requestAnimationFrame(f);}
document.querySelectorAll('.stats [data-count]').forEach(countUp);

/* ---------- globe: activities per publisher and hotspot country ---------- */
(async function(){const cv=document.getElementById('gl'),hsec=document.getElementById('hotspots'),lab=document.getElementById('glabels');if(!D.globe||!cv)return;
  const G0=D.globe,PUBC={'Oxfam GB':'#FF7A45','Oxfam America':'#5BA8FF','WFP':'#3DDC97'};
  const top=Object.entries(G0.activities).sort((a,b)=>b[1]-a[1]).slice(0,3);
  hsec.innerHTML=top.map(([c,n],i)=>{const ls=G0.links.filter(l=>l.country===c).sort((a,b)=>b.activities-a.activities),mx=ls.length?ls[0].activities:1;
    return `<div class="hs" data-c="${X(c)}"><div class="card"><div class="k">Hotspot ${i+1} of ${top.length}</div><h3>${X(c)}</h3>
      <p><span class="num">${fmtN(n)} activities</span> in this snapshot. ${ls.length>1?`Reported by ${ls.length} publishers.`:ls.length?`Reported by ${X(ls[0].publisher)}.`:''}</p>
      <div class="bars">${ls.map(l=>`<div><span>${X(l.publisher)}</span><i style="width:${Math.max(6,100*l.activities/mx)}%;background:${PUBC[l.publisher]||'#9CCBFF'};color:${PUBC[l.publisher]||'#9CCBFF'}"></i><b>${fmtN(l.activities)}</b></div>`).join('')}</div></div></div>`;}).join('');
  let G;
  try{const pts=new Int16Array(await (await fetch('globe-pts.bin')).arrayBuffer());G=mountGlobe({canvas:cv,data:G0,pts,labelsEl:lab,avoid:document.querySelector('.hero .max>div:first-child'),topInset:(document.querySelector('nav')||{}).offsetHeight||64});window.__atlasGlobe=G;}catch(e){hsec.hidden=true;return;}
  const steps=[...hsec.querySelectorAll('.hs')];let cur,act;
  /* where a story card sits once its step is centred: stacked layouts pin it to the bottom (see .hs CSS), wide layouts keep its column */
  const settled=card=>()=>{const b=card.getBoundingClientRect();if(innerWidth<=920){const bot=innerHeight*.92;return {left:b.left,right:b.right,top:bot-card.offsetHeight,bottom:bot};}const mid=innerHeight/2;return {left:b.left,right:b.right,top:mid-card.offsetHeight/2,bottom:mid+card.offsetHeight/2};};
  function onScroll(){const on=hsec.getBoundingClientRect().bottom>innerHeight*.25;
    if(on!==act){act=on;cv.classList.toggle('on',on);lab.classList.toggle('off',!on);G.setActive(on);}
    const mid=innerHeight*.5;let hit=null;for(const s of steps){const r=s.getBoundingClientRect();if(r.top<mid&&r.bottom>mid)hit=s;}
    steps.forEach(s=>s.classList.toggle('on',s===hit));const c=hit?hit.dataset.c:null;if(c!==cur){cur=c;G.setFocus(c,hit?settled(hit.querySelector('.card')):null);}}
  addEventListener('scroll',onScroll,{passive:true});onScroll();})();

/* ---------- renderers ---------- */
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

/* ---------- reveal ---------- */
const ob=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting)e.target.classList.add('in');}),{threshold:.12});
document.querySelectorAll('.reveal').forEach(n=>ob.observe(n));

/* ---------- ask ---------- */
const form=document.getElementById('askform'),inp=document.getElementById('askin'),msg=document.getElementById('askmsg');
const EX=D.examples||{};const exampleId=EX.Q12?'Q12':Object.keys(EX)[0];
let liveOK=false,metaDone=null;
async function submitAsk(q){if(!q)return;
  if(!liveOK&&metaDone){msg.textContent='Connecting…';await metaDone;msg.textContent='';}   /* wait for the service check (W12) */
  if(!liveOK){msg.textContent='Live questions are available when the answer service is connected. Showing a benchmark example.';
    const hit=Object.values(EX).find(e=>e.answer.question.toLowerCase()===q.toLowerCase());renderAll(hit||EX[exampleId]);document.getElementById('live').scrollIntoView();return;}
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

/* ---------- nav: active section, sliding bar, progress, library menu ---------- */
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
