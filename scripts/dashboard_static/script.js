function S(id,c){const t=document.getElementById(id);if(!t)return;const b=t.querySelector('tbody');
const r=Array.from(b.querySelectorAll('tr'));const h=t.querySelectorAll('thead th')[c];
const a=h.dataset.d!=='a';h.dataset.d=a?'a':'d';
r.sort((x,y)=>{let av=x.cells[c].textContent.trim(),bv=y.cells[c].textContent.trim();
let an=parseFloat(av.replace(/[$,%+]/g,'')),bn=parseFloat(bv.replace(/[$,%+]/g,''));
if(!isNaN(an)&&!isNaN(bn))return a?an-bn:bn-an;return a?av.localeCompare(bv):bv.localeCompare(av);});
r.forEach(row=>b.appendChild(row))}
document.querySelectorAll('.nav a').forEach(a=>{a.addEventListener('click',e=>{e.preventDefault();
const id=a.getAttribute('href').slice(1);document.getElementById(id)?.scrollIntoView({behavior:'smooth',block:'start'});
document.querySelectorAll('.nav a').forEach(n=>n.classList.remove('active'));a.classList.add('active')})});
const secs=document.querySelectorAll('.section[id]');
const obs=new IntersectionObserver(es=>{es.forEach(e=>{if(e.isIntersecting)
document.querySelectorAll('.nav a').forEach(a=>a.classList.toggle('active',a.getAttribute('href')==='#'+e.target.id))})},{rootMargin:'-80px 0px -60% 0px'});
secs.forEach(s=>obs.observe(s));
/* AJAX auto-refresh — no page blink */
let refreshSecs=60,refreshPaused=false,refreshing=false;
const cdEl=document.getElementById('refresh-cd'),btnEl=document.getElementById('refresh-btn');
async function refreshNow(){
if(refreshing)return;refreshing=true;
try{
const r=await fetch('/');if(!r.ok)throw new Error(r.statusText);
const html=await r.text();
const parser=new DOMParser();
const doc=parser.parseFromString(html,'text/html');
const fresh=doc.getElementById('dash-content');
const current=document.getElementById('dash-content');
if(fresh&&current){current.innerHTML=fresh.innerHTML;
/* Re-execute inline scripts (innerHTML doesn't run <script> tags) */
current.querySelectorAll('script').forEach(old=>{const ns=document.createElement('script');ns.textContent=old.textContent;old.parentNode.replaceChild(ns,old)});
restoreFilters()}
/* Update header badges (regime, VIX) */
const freshHdr=doc.querySelector('.hdr .right');
const curHdr=document.querySelector('.hdr .right');
if(freshHdr&&curHdr){
const badges=curHdr.querySelectorAll('.badge:not(.refresh-cd)');
const freshBadges=freshHdr.querySelectorAll('.badge:not(.refresh-cd)');
badges.forEach((b,i)=>{if(freshBadges[i])b.outerHTML=freshBadges[i].outerHTML});
}
/* Update footer timestamp */
const freshFoot=doc.querySelector('.footer');
const curFoot=document.querySelector('.footer');
if(freshFoot&&curFoot)curFoot.innerHTML=freshFoot.innerHTML;
}catch(e){console.error('AJAX refresh failed:',e)}
finally{refreshing=false;refreshSecs=60}
}
setInterval(()=>{if(refreshPaused)return;refreshSecs--;if(cdEl)cdEl.textContent=refreshSecs+'s';
if(refreshSecs<=0)refreshNow()},1000);
function toggleRefresh(){refreshPaused=!refreshPaused;
if(btnEl)btnEl.innerHTML=refreshPaused?'&#9654;':'&#10074;&#10074;';
if(cdEl)cdEl.textContent=refreshPaused?'paused':refreshSecs+'s'}
window.toggleRefresh=toggleRefresh;window.refreshNow=refreshNow;
/* Table filter */
const _tblFilters={};
function filterTbl(id,col,val){if(!_tblFilters[id])_tblFilters[id]={};_tblFilters[id][col]=val;
const t=document.getElementById(id);if(!t)return;const rows=t.querySelectorAll('tbody tr');
rows.forEach(r=>{let show=true;for(const[c,v]of Object.entries(_tblFilters[id])){
if(!v)continue;const cell=r.cells[parseInt(c)];if(!cell)continue;
if(!cell.textContent.trim().toUpperCase().includes(v.toUpperCase())){show=false;break}}
r.style.display=show?'':'none'});
try{localStorage.setItem('df_tbl',JSON.stringify(_tblFilters))}catch(e){}}
window.filterTbl=filterTbl;
/* Signal table filter (uses data-attributes) */
const _sigFilters={};
function filterSig(id,attr,val){_sigFilters[attr]=val;
const t=document.getElementById(id);if(!t)return;const rows=t.querySelectorAll('tbody tr');
rows.forEach(r=>{let show=true;for(const[a,v]of Object.entries(_sigFilters)){
if(!v)continue;if(r.getAttribute(a)!==v){show=false;break}}
r.style.display=show?'':'none'});
try{localStorage.setItem('df_sig',JSON.stringify(_sigFilters))}catch(e){}}
window.filterSig=filterSig;
/* Restore filters from localStorage */
function restoreFilters(){
try{
const t=JSON.parse(localStorage.getItem('df_tbl')||'{}');
Object.assign(_tblFilters,t);
for(const[id,cols]of Object.entries(t)){
for(const[col,val]of Object.entries(cols)){
if(!val)continue;
filterTbl(id,parseInt(col),val);
/* Restore <select> visual state: find the filter-sel for this table+column */
const tblEl=document.getElementById(id);
if(tblEl){
const section=tblEl.closest('.section');
if(section){
const sels=section.querySelectorAll('.filter-sel');
/* Map column index to select index (each select targets a specific column) */
sels.forEach(sel=>{
const onc=sel.getAttribute('onchange')||'';
const m=onc.match(/filterTbl\([^,]+,(\d+)/);
if(m&&parseInt(m[1])===parseInt(col)){sel.value=val}
})}}
}}
}catch(e){}
try{
const s=JSON.parse(localStorage.getItem('df_sig')||'{}');
Object.assign(_sigFilters,s);
for(const[attr,val]of Object.entries(s)){
if(!val)continue;
filterSig('sig-tbl',attr,val);
/* Restore signal <select> visual state */
const section=document.getElementById('signals');
if(section){
const sels=section.querySelectorAll('.filter-sel');
sels.forEach(sel=>{
const onc=sel.getAttribute('onchange')||'';
if(onc.includes("'"+attr+"'")){sel.value=val}
})}
}
}catch(e){}
}
window.restoreFilters=restoreFilters;
document.addEventListener('DOMContentLoaded',restoreFilters);
