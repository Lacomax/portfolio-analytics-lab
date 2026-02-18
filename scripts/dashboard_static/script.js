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
if(fresh&&current){
/* Destroy old Lightweight Charts instances before replacing DOM */
if(window._lcCharts){for(var k in window._lcCharts){try{window._lcCharts[k].remove()}catch(e){}}window._lcCharts={}}
/* Destroy old Chart.js instance */
var _oldCanvas=current.querySelector('#ch-equity');if(_oldCanvas){var _oldCj=Chart.getChart(_oldCanvas);if(_oldCj)_oldCj.destroy()}
current.innerHTML=fresh.innerHTML;
/* Re-execute inline scripts (innerHTML doesn't run <script> tags) */
current.querySelectorAll('script').forEach(old=>{const ns=document.createElement('script');ns.textContent=old.textContent;old.parentNode.replaceChild(ns,old)});
initTableFeatures()}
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

/* ── Multi-value filter dropdown on column headers ────────────────────── */
const _multiFilters={};  /* {tableId: {colIdx: Set of checked values}} */

function showFilterDropdown(tableId,colIdx,thEl,evt){
evt.stopPropagation();
/* Remove any existing dropdown */
document.querySelectorAll('.filter-dropdown').forEach(function(d){d.remove()});

var table=document.getElementById(tableId);
if(!table)return;
var rows=Array.from(table.querySelectorAll('tbody tr'));
var values=[];
var seen={};
rows.forEach(function(r){
    if(!r.cells[colIdx])return;
    var txt=r.cells[colIdx].textContent.trim();
    if(txt&&!seen[txt]){seen[txt]=true;values.push(txt)}
});
values.sort();
if(values.length===0)return;

/* Which values are currently checked? Default: all */
var curChecked=null;
if(_multiFilters[tableId]&&_multiFilters[tableId][colIdx]){
    curChecked=_multiFilters[tableId][colIdx];
}

var dd=document.createElement('div');
dd.className='filter-dropdown';
dd.dataset.tableId=tableId;
dd.dataset.colIdx=colIdx;

/* Select All / Clear buttons */
var btnRow=document.createElement('div');
btnRow.className='fd-btns';
var selAll=document.createElement('button');
selAll.textContent='All';
selAll.className='fd-btn';
var clrAll=document.createElement('button');
clrAll.textContent='None';
clrAll.className='fd-btn';
btnRow.appendChild(selAll);
btnRow.appendChild(clrAll);
dd.appendChild(btnRow);

/* Checkboxes for each value */
values.forEach(function(val){
    var label=document.createElement('label');
    label.className='fd-label';
    var cb=document.createElement('input');
    cb.type='checkbox';
    /* If no multi-filter set yet, all are checked; otherwise use stored set */
    cb.checked=curChecked?curChecked.has(val):true;
    cb.value=val;
    cb.addEventListener('change',function(){applyMultiFilters(tableId)});
    label.appendChild(cb);
    label.appendChild(document.createTextNode(' '+val));
    dd.appendChild(label);
});

selAll.addEventListener('click',function(){
    dd.querySelectorAll('input[type=checkbox]').forEach(function(cb){cb.checked=true});
    applyMultiFilters(tableId);
});
clrAll.addEventListener('click',function(){
    dd.querySelectorAll('input[type=checkbox]').forEach(function(cb){cb.checked=false});
    applyMultiFilters(tableId);
});

/* Position relative to the filter icon */
var rect=thEl.getBoundingClientRect();
dd.style.left=Math.max(0,rect.left)+'px';
dd.style.top=(rect.bottom+2)+'px';
document.body.appendChild(dd);

/* Close on click outside (delayed to avoid immediate close) */
setTimeout(function(){
    document.addEventListener('click',function closeDropdown(e){
        if(!dd.contains(e.target)){
            dd.remove();
            document.removeEventListener('click',closeDropdown);
        }
    });
},0);
}
window.showFilterDropdown=showFilterDropdown;

function applyMultiFilters(tableId){
var table=document.getElementById(tableId);
if(!table)return;

/* Collect checked values from all open dropdowns for this table */
document.querySelectorAll('.filter-dropdown').forEach(function(dd){
    if(dd.dataset.tableId!==tableId)return;
    var ci=parseInt(dd.dataset.colIdx);
    var checked=new Set();
    dd.querySelectorAll('input[type=checkbox]:checked').forEach(function(cb){checked.add(cb.value)});
    var allCbs=dd.querySelectorAll('input[type=checkbox]');
    if(!_multiFilters[tableId])_multiFilters[tableId]={};
    /* If all are checked, remove the filter (show all) */
    if(checked.size===allCbs.length){
        delete _multiFilters[tableId][ci];
    }else{
        _multiFilters[tableId][ci]=checked;
    }
    /* Update th filter-active indicator */
    var th=table.querySelectorAll('thead th')[ci];
    if(th){
        var icon=th.querySelector('.th-filter');
        if(icon){
            if(checked.size<allCbs.length){icon.classList.add('active')}
            else{icon.classList.remove('active')}
        }
    }
});

/* Apply all multi-filters + existing single-select filters */
var rows=table.querySelectorAll('tbody tr');
rows.forEach(function(r){
    var show=true;
    /* Multi-value filters */
    if(_multiFilters[tableId]){
        for(var ci in _multiFilters[tableId]){
            var allowed=_multiFilters[tableId][ci];
            var cell=r.cells[parseInt(ci)];
            if(!cell){show=false;break}
            var txt=cell.textContent.trim();
            if(!allowed.has(txt)){show=false;break}
        }
    }
    /* Existing single-select filters (from <select> dropdowns) */
    if(show&&_tblFilters[tableId]){
        for(var c in _tblFilters[tableId]){
            var v=_tblFilters[tableId][c];
            if(!v)continue;
            var cell2=r.cells[parseInt(c)];
            if(!cell2)continue;
            if(!cell2.textContent.trim().toUpperCase().includes(v.toUpperCase())){show=false;break}
        }
    }
    r.style.display=show?'':'none';
});

/* Persist multi-filters */
var persist={};
for(var tid in _multiFilters){
    persist[tid]={};
    for(var ci2 in _multiFilters[tid]){
        persist[tid][ci2]=Array.from(_multiFilters[tid][ci2]);
    }
}
try{localStorage.setItem('df_multi',JSON.stringify(persist))}catch(e){}

/* Recalculate sum row */
updateSumRow(table);
}

/* ── Column sum totals (tfoot) ────────────────────────────────────────── */

function addSumRow(table){
if(!table||!table.querySelector('tbody'))return;
var rows=table.querySelectorAll('tbody tr');
var headerRow=table.querySelector('thead tr');
if(!headerRow)return;
var colCount=headerRow.cells.length;
if(colCount===0)return;

/* Detect which columns are numeric (check all visible rows) */
var numericCols=new Set();
rows.forEach(function(row){
    for(var i=0;i<colCount;i++){
        if(!row.cells[i])continue;
        var txt=row.cells[i].textContent.trim().replace(/[$,%+\u2014]/g,'');
        if(txt&&!isNaN(parseFloat(txt))&&isFinite(txt))numericCols.add(i);
    }
});

/* Create or update tfoot */
var tfoot=table.querySelector('tfoot');
if(!tfoot){tfoot=table.createTFoot()}
tfoot.innerHTML='';

var tr=tfoot.insertRow();
tr.className='sum-row';

for(var i=0;i<colCount;i++){
    var td=tr.insertCell();
    if(numericCols.has(i)){
        var sum=0;
        var count=0;
        rows.forEach(function(row){
            if(row.style.display==='none')return;
            if(!row.cells[i])return;
            var txt=row.cells[i].textContent.trim().replace(/[$,%+]/g,'');
            var val=parseFloat(txt);
            if(!isNaN(val)){sum+=val;count++}
        });
        if(count>0){
            td.textContent=sum.toFixed(2);
            td.className=sum>0?'positive':sum<0?'negative':'muted';
        }
    }else if(i===0){
        td.textContent='TOTAL';
        td.style.fontWeight='700';
        td.style.color='var(--t2)';
    }
}
}

function updateSumRow(table){
addSumRow(table);
}
window.addSumRow=addSumRow;
window.updateSumRow=updateSumRow;

/* ── Restore multi-filters from localStorage ──────────────────────────── */
function restoreMultiFilters(){
try{
    var stored=JSON.parse(localStorage.getItem('df_multi')||'{}');
    for(var tableId in stored){
        if(!_multiFilters[tableId])_multiFilters[tableId]={};
        for(var ci in stored[tableId]){
            _multiFilters[tableId][ci]=new Set(stored[tableId][ci]);
        }
        /* Apply the filters */
        var table=document.getElementById(tableId);
        if(!table)continue;
        var rows=table.querySelectorAll('tbody tr');
        rows.forEach(function(r){
            var show=true;
            for(var ci2 in _multiFilters[tableId]){
                var allowed=_multiFilters[tableId][ci2];
                var cell=r.cells[parseInt(ci2)];
                if(!cell){show=false;break}
                if(!allowed.has(cell.textContent.trim())){show=false;break}
            }
            if(show&&_tblFilters[tableId]){
                for(var c in _tblFilters[tableId]){
                    var v=_tblFilters[tableId][c];
                    if(!v)continue;
                    var cell2=r.cells[parseInt(c)];
                    if(!cell2)continue;
                    if(!cell2.textContent.trim().toUpperCase().includes(v.toUpperCase())){show=false;break}
                }
            }
            r.style.display=show?'':'none';
        });
        /* Update filter-active indicators */
        var ths=table.querySelectorAll('thead th');
        for(var ci3 in _multiFilters[tableId]){
            var th=ths[parseInt(ci3)];
            if(th){
                var icon=th.querySelector('.th-filter');
                if(icon)icon.classList.add('active');
            }
        }
    }
}catch(e){}
}

/* ── Init: add sum rows + restore multi-filters on load ───────────────── */
function initTableFeatures(){
restoreFilters();
restoreMultiFilters();
/* Add sum rows to all data tables */
['pos-tbl','trd-tbl','sig-tbl'].forEach(function(id){
    var t=document.getElementById(id);
    if(t)addSumRow(t);
});
}

/* Override existing filterTbl to also update sum rows */
var _origFilterTbl=filterTbl;
filterTbl=function(id,col,val){
_origFilterTbl(id,col,val);
var t=document.getElementById(id);
if(t)updateSumRow(t);
};
window.filterTbl=filterTbl;

/* Override filterSig to also update sum rows */
var _origFilterSig=filterSig;
filterSig=function(id,attr,val){
_origFilterSig(id,attr,val);
var t=document.getElementById(id);
if(t)updateSumRow(t);
};
window.filterSig=filterSig;

document.addEventListener('DOMContentLoaded',initTableFeatures);
