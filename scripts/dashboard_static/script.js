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
current.querySelectorAll('script:not([type="application/json"])').forEach(old=>{const ns=document.createElement('script');ns.textContent=old.textContent;old.parentNode.replaceChild(ns,old)});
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

/* ── Candlestick charts from JSON data tags ────────────────────────────── */
function _dimC(h,a){h=h.replace('#','');if(h.length===3)h=h[0]+h[0]+h[1]+h[1]+h[2]+h[2];
return 'rgba('+parseInt(h.slice(0,2),16)+','+parseInt(h.slice(2,4),16)+','+parseInt(h.slice(4,6),16)+','+a+')'}

function _addPriceLines(bg,m){
var lines=[];
if(m.entry>0)lines.push(bg.createPriceLine({price:m.entry,color:'rgba(88,166,255,0.70)',lineWidth:2,lineStyle:0,axisLabelVisible:true,title:'Entry',axisLabelColor:'#58a6ff',axisLabelTextColor:'#ffffff'}));
if(m.stop>0)lines.push(bg.createPriceLine({price:m.stop,color:'rgba(248,81,73,0.70)',lineWidth:2,lineStyle:2,axisLabelVisible:true,title:'Stop',axisLabelColor:'#f85149',axisLabelTextColor:'#ffffff'}));
if(m.target>0)lines.push(bg.createPriceLine({price:m.target,color:'rgba(63,185,80,0.70)',lineWidth:2,lineStyle:2,axisLabelVisible:true,title:'TP',axisLabelColor:'#3fb950',axisLabelTextColor:'#ffffff'}));
if(m.trailing>0&&m.trailing!==m.stop)lines.push(bg.createPriceLine({price:m.trailing,color:'rgba(210,153,34,0.60)',lineWidth:1,lineStyle:1,axisLabelVisible:true,title:'Trail',axisLabelColor:'#d29922',axisLabelTextColor:'#ffffff'}));
return lines}

function _buildArrows(allMarkers,pfState){
var ea=[];allMarkers.forEach(function(m){
if(m.entry_ts>0&&(!pfState||!pfState[m.pf]||pfState[m.pf].visible))ea.push({
time:m.entry_ts,position:m.direction==='long'?'belowBar':'aboveBar',
color:m.color,shape:m.direction==='long'?'arrowUp':'arrowDown',text:m.pf})});
ea.sort(function(a,b){return a.time-b.time});return ea}

function initCandleCharts(){
if(typeof LightweightCharts==='undefined')return;
if(!window._lcCharts)window._lcCharts={};
for(var k in window._lcCharts){try{window._lcCharts[k].remove()}catch(e){}}
window._lcCharts={};
if(!window._lcPfState)window._lcPfState={};
window._lcPfState={};

document.querySelectorAll('.candle-chart').forEach(function(c){
var chartId=c.id;
var dataEl=document.getElementById('data_'+chartId);
if(!dataEl)return;
var data;try{data=JSON.parse(dataEl.textContent)}catch(e){return}
var _cd=data.cd,allMarkers=data.mk;
var tt=document.getElementById('tt_'+chartId);
c.innerHTML='';
try{
var chart=LightweightCharts.createChart(c,{
autoSize:true,height:300,
layout:{background:{color:'#161b22'},textColor:'#8b949e'},
grid:{vertLines:{color:'#21262d'},horzLines:{color:'#21262d'}},
crosshair:{mode:0},
timeScale:{timeVisible:true,secondsVisible:false,rightOffset:2},
rightPriceScale:{autoScale:true,scaleMargins:{top:0.05,bottom:0.05}}});

/* bg: invisible line series for price lines (Y-axis auto-fits to candles only) */
var bg=chart.addLineSeries({color:'transparent',lineWidth:0,crosshairMarkerVisible:false,lastValueVisible:false,priceLineVisible:false});
if(_cd.length>1)bg.setData([{time:_cd[0].time,value:_cd[0].close},{time:_cd[_cd.length-1].time,value:_cd[_cd.length-1].close}]);

var cs=chart.addCandlestickSeries({upColor:'#3fb950',downColor:'#f85149',borderUpColor:'#3fb950',borderDownColor:'#f85149',wickUpColor:'#3fb950',wickDownColor:'#f85149'});
cs.setData(_cd);

var pfState={};
allMarkers.forEach(function(m){pfState[m.pf]={visible:true,lines:_addPriceLines(bg,m),data:m}});

/* Entry arrow markers */
var ea=_buildArrows(allMarkers,pfState);
if(ea.length>0)cs.setMarkers(ea);

/* Store state for togglePf */
window._lcPfState[chartId]={pfState:pfState,bg:bg,cs:cs,allMarkers:allMarkers,c:c};

/* Restore hidden pills from localStorage */
try{var all=JSON.parse(localStorage.getItem('df_chart_pf')||'{}');
var hidden=all[chartId]||[];
hidden.forEach(function(pf){var s=pfState[pf];if(s&&s.visible){
s.lines.forEach(function(l){bg.removePriceLine(l)});s.lines=[];s.visible=false;
var btn=c.closest('.candle-card').querySelector('.pf-btn[data-pf="'+pf+'"]');
if(btn)btn.classList.add('off')}});
var ea2=_buildArrows(allMarkers,pfState);cs.setMarkers(ea2)}catch(e){}

/* Crosshair tooltip */
chart.subscribeCrosshairMove(function(param){
if(!param.point){if(tt)tt.style.display='none';return}
var sd=param.seriesData.get(cs);if(!sd){if(tt)tt.style.display='none';return}
var cp=sd.close||sd.value||0;var thr=cp*0.004;var found=null,ltype='';
for(var i=0;i<allMarkers.length;i++){var m=allMarkers[i];
if(pfState[m.pf]&&!pfState[m.pf].visible)continue;
if(m.entry>0&&Math.abs(cp-m.entry)<thr){found=m;ltype='Entry';break}
if(m.stop>0&&Math.abs(cp-m.stop)<thr){found=m;ltype='Stop Loss';break}
if(m.target>0&&Math.abs(cp-m.target)<thr){found=m;ltype='Target';break}
if(m.trailing>0&&Math.abs(cp-m.trailing)<thr){found=m;ltype='Trail';break}}
if(found&&tt){var pv=ltype==='Entry'?found.entry:ltype==='Stop Loss'?found.stop:ltype==='Target'?found.target:found.trailing;
var dp=found.entry<1?4:2;var dist=found.entry>0?((pv-found.entry)/found.entry*100).toFixed(2):'?';
var atrD=found.atr>0?Math.abs((pv-found.entry)/found.atr).toFixed(1)+'x':'-';
tt.innerHTML='<div class="tt-pf" style="color:'+found.color+'">'+found.pf+' '+found.direction.toUpperCase()+'</div>'+
'<div class="tt-row"><span>'+ltype+'</span><span class="tt-val">$'+found.entry_usd.toFixed(dp)+'</span></div>'+
'<div class="tt-row"><span>From Entry</span><span class="tt-val">'+dist+'%</span></div>'+
'<div class="tt-row"><span>ATR dist</span><span class="tt-val">'+atrD+'</span></div>';
tt.style.display='block';tt.style.left=Math.min(param.point.x+12,c.offsetWidth-160)+'px';tt.style.top=(param.point.y+12)+'px'}
else if(tt){tt.style.display='none'}});

chart.timeScale().fitContent();
window._lcCharts[chartId]=chart;
}catch(ex){c.innerHTML='<p style="color:var(--red);font-size:.75rem;padding:10px">Chart error: '+ex.message+'</p>';console.error('Chart error:',chartId,ex)}})}

function togglePf(chartId,btn,pf){
var state=window._lcPfState&&window._lcPfState[chartId];if(!state)return;
var pfState=state.pfState,bg=state.bg,cs=state.cs,allMarkers=state.allMarkers;
var s=pfState[pf];if(!s)return;
if(s.visible){s.lines.forEach(function(l){bg.removePriceLine(l)});s.lines=[];s.visible=false;btn.classList.add('off')}
else{s.lines=_addPriceLines(bg,s.data);s.visible=true;btn.classList.remove('off')}
/* Persist pill state */
var hidden=[];for(var k in pfState){if(!pfState[k].visible)hidden.push(k)}
try{var all=JSON.parse(localStorage.getItem('df_chart_pf')||'{}');all[chartId]=hidden;localStorage.setItem('df_chart_pf',JSON.stringify(all))}catch(e){}
/* Rebuild entry arrows */
var ea=_buildArrows(allMarkers,pfState);cs.setMarkers(ea)}
window.togglePf=togglePf;

/* ── Heatmap with portfolio filter ─────────────────────────────────────── */
function renderHeatmap(pfFilter){
var dataEl=document.getElementById('hm-data');
var container=document.getElementById('hm-container');
if(!dataEl||!container)return;
var pfDaily;try{pfDaily=JSON.parse(dataEl.textContent)}catch(e){return}

/* Aggregate daily P&L for selected portfolio(s) */
var daily={};
for(var pf in pfDaily){
if(pfFilter!=='ALL'&&pf!==pfFilter)continue;
for(var d in pfDaily[pf]){daily[d]=(daily[d]||0)+pfDaily[pf][d]}}
if(Object.keys(daily).length===0){container.innerHTML='<p style="text-align:center;color:#6e7681;padding:40px">No trades for this portfolio</p>';return}

var today=new Date();var start=new Date(today);start.setDate(start.getDate()-90);
/* Align to Monday */
var dow=start.getDay();var adj=dow===0?6:dow-1;start.setDate(start.getDate()-adj);
var maxAbs=0;for(var k in daily){var a=Math.abs(daily[k]);if(a>maxAbs)maxAbs=a}
if(maxAbs===0)maxAbs=1;

function cellColor(pnl){
if(pnl===0)return'var(--bg2)';
var intensity=Math.min(Math.abs(pnl)/maxAbs,1);var alpha=(0.15+0.85*intensity).toFixed(2);
return pnl>0?'rgba(63,185,80,'+alpha+')':'rgba(248,81,73,'+alpha+')'}

function pad(n){return n<10?'0'+n:''+n}
function fmtDate(d){return d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate())}
function fmtMoney(v){var s=v>=0?'+':'-';return s+'$'+Math.abs(v).toFixed(0)}

var cols='',monthLabels={},colIdx=0;
var cur=new Date(start);
while(cur<=today){
var cells='';
for(var i=0;i<7;i++){
var d2=new Date(cur);d2.setDate(d2.getDate()+i);
var ds=fmtDate(d2);var pnl=daily[ds]||0;
var bg=cellColor(pnl);var title=pnl!==0?ds+': '+fmtMoney(pnl):ds;
cells+='<div class="hm-cell" style="background:'+bg+'" title="'+title+'"></div>'}
cols+='<div class="hm-col">'+cells+'</div>';
if(cur.getDate()<=7){var mn=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];monthLabels[colIdx]=mn[cur.getMonth()]}
colIdx++;cur.setDate(cur.getDate()+7)}

var dayL='<div class="hm-labels"><span>Mon</span><span></span><span>Wed</span><span></span><span>Fri</span><span></span><span></span></div>';
var monthH='<div class="hm-months">';
for(var j=0;j<colIdx;j++){monthH+=monthLabels[j]?'<span>'+monthLabels[j]+'</span>':'<span></span>'}
monthH+='</div>';

var posDays=0,negDays=0,best=0,worst=0,bestD='',worstD='',total=0;
for(var dk in daily){var v=daily[dk];total++;if(v>0)posDays++;if(v<0)negDays++;if(v>best){best=v;bestD=dk}if(v<worst){worst=v;worstD=dk}}

container.innerHTML=monthH+'<div class="hm-wrap">'+dayL+cols+'</div>'+
'<div class="hm-legend"><span>Less</span>'+
'<div class="hm-cell" style="background:rgba(248,81,73,.8)"></div>'+
'<div class="hm-cell" style="background:rgba(248,81,73,.4)"></div>'+
'<div class="hm-cell" style="background:var(--bg2)"></div>'+
'<div class="hm-cell" style="background:rgba(63,185,80,.4)"></div>'+
'<div class="hm-cell" style="background:rgba(63,185,80,.8)"></div>'+
'<span>More</span></div>'+
'<div class="hm-stats"><span class="cnt">'+total+' days</span> '+
'<span class="positive">'+posDays+' green</span> '+
'<span class="negative">'+negDays+' red</span> '+
'<span class="positive">Best: '+fmtMoney(best)+' ('+bestD+')</span> '+
'<span class="negative">Worst: '+fmtMoney(worst)+' ('+worstD+')</span></div>'}

function filterHeatmap(pf,btn){
var row=btn.parentElement;row.querySelectorAll('.filter-btn').forEach(function(b){b.classList.remove('active')});
btn.classList.add('active');renderHeatmap(pf);
try{localStorage.setItem('df_hm_pf',pf)}catch(e){}}
window.filterHeatmap=filterHeatmap;

/* ── Signal table multi-value filter (uses data-attributes) ───────────── */
var _sigMultiFilters={};  /* {attr: Set of checked values} */

function showSigFilterDropdown(tableId,attr,thEl,evt){
evt.stopPropagation();
document.querySelectorAll('.filter-dropdown').forEach(function(d){d.remove()});
var table=document.getElementById(tableId);if(!table)return;
var rows=Array.from(table.querySelectorAll('tbody tr'));
var values=[],seen={};
rows.forEach(function(r){var v=r.getAttribute(attr);if(v&&!seen[v]){seen[v]=true;values.push(v)}});
values.sort();if(values.length===0)return;

var curChecked=_sigMultiFilters[attr]||null;
var dd=document.createElement('div');dd.className='filter-dropdown';dd.dataset.attr=attr;dd.dataset.tableId=tableId;

var btnRow=document.createElement('div');btnRow.className='fd-btns';
var selAll=document.createElement('button');selAll.textContent='All';selAll.className='fd-btn';
var clrAll=document.createElement('button');clrAll.textContent='None';clrAll.className='fd-btn';
btnRow.appendChild(selAll);btnRow.appendChild(clrAll);dd.appendChild(btnRow);

values.forEach(function(val){
var label=document.createElement('label');label.className='fd-label';
var cb=document.createElement('input');cb.type='checkbox';
cb.checked=curChecked?curChecked.has(val):true;cb.value=val;
cb.addEventListener('change',function(){applySigMultiFilters(tableId)});
label.appendChild(cb);label.appendChild(document.createTextNode(' '+val));dd.appendChild(label)});

selAll.addEventListener('click',function(){dd.querySelectorAll('input[type=checkbox]').forEach(function(cb){cb.checked=true});applySigMultiFilters(tableId)});
clrAll.addEventListener('click',function(){dd.querySelectorAll('input[type=checkbox]').forEach(function(cb){cb.checked=false});applySigMultiFilters(tableId)});

var rect=thEl.getBoundingClientRect();
dd.style.left=Math.max(0,rect.left)+'px';dd.style.top=(rect.bottom+2)+'px';
document.body.appendChild(dd);
setTimeout(function(){document.addEventListener('click',function closeSigDd(e){
if(!dd.contains(e.target)){dd.remove();document.removeEventListener('click',closeSigDd)}})},0)}
window.showSigFilterDropdown=showSigFilterDropdown;

function applySigMultiFilters(tableId){
var table=document.getElementById(tableId);if(!table)return;
document.querySelectorAll('.filter-dropdown').forEach(function(dd){
if(dd.dataset.tableId!==tableId)return;
var attr=dd.dataset.attr;var checked=new Set();
dd.querySelectorAll('input[type=checkbox]:checked').forEach(function(cb){checked.add(cb.value)});
var allCbs=dd.querySelectorAll('input[type=checkbox]');
if(checked.size===allCbs.length){delete _sigMultiFilters[attr]}
else{_sigMultiFilters[attr]=checked}});

var rows=table.querySelectorAll('tbody tr');
rows.forEach(function(r){var show=true;
for(var a in _sigMultiFilters){var allowed=_sigMultiFilters[a];var v=r.getAttribute(a);
if(!allowed.has(v)){show=false;break}}
r.style.display=show?'':'none'});

var persist={};for(var a2 in _sigMultiFilters){persist[a2]=Array.from(_sigMultiFilters[a2])}
try{localStorage.setItem('df_sig_multi',JSON.stringify(persist))}catch(e){}
updateSumRow(table)}

function restoreSigMultiFilters(){
try{var stored=JSON.parse(localStorage.getItem('df_sig_multi')||'{}');
for(var attr in stored){_sigMultiFilters[attr]=new Set(stored[attr])}
var table=document.getElementById('sig-tbl');if(!table)return;
var rows=table.querySelectorAll('tbody tr');
rows.forEach(function(r){var show=true;
for(var a in _sigMultiFilters){var allowed=_sigMultiFilters[a];var v=r.getAttribute(a);
if(!allowed.has(v)){show=false;break}}
r.style.display=show?'':'none'})}catch(e){}}

/* ── Init: add sum rows + restore multi-filters + charts + heatmap ────── */
function initTableFeatures(){
restoreFilters();
restoreMultiFilters();
restoreSigMultiFilters();
/* Add sum rows to all data tables */
['pos-tbl','trd-tbl','sig-tbl'].forEach(function(id){
    var t=document.getElementById(id);
    if(t)addSumRow(t);
});
/* Initialize candlestick charts from JSON data tags */
initCandleCharts();
/* Render heatmap with saved portfolio filter */
var hmPf='ALL';try{hmPf=localStorage.getItem('df_hm_pf')||'ALL'}catch(e){}
renderHeatmap(hmPf);
/* Restore heatmap filter button active state */
var hmSection=document.getElementById('heatmap');
if(hmSection&&hmPf!=='ALL'){
var btns=hmSection.querySelectorAll('.filter-btn');
btns.forEach(function(b){b.classList.remove('active');if(b.textContent.trim()===hmPf)b.classList.add('active')})}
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

/* ── Equity curve day filter ────────────────────────────────────────────── */
function eqFilter(btn,days){
var row=btn.parentElement;row.querySelectorAll('.filter-btn').forEach(function(b){b.classList.remove('active')});
btn.classList.add('active');
if(!window._eqFull||!window._eqBuildChart)return;
var full=window._eqFull;
if(days==='all'){window._eqBuildChart(full.labels,full.datasets);return}
var n=parseInt(days);if(isNaN(n)||n<=0){window._eqBuildChart(full.labels,full.datasets);return}
var sliceIdx=Math.max(0,full.labels.length-n);
var slicedLabels=full.labels.slice(sliceIdx);
var slicedDatasets=full.datasets.map(function(ds){
var nd=JSON.parse(JSON.stringify(ds));
nd.data=ds.data.slice(sliceIdx);
nd.pointRadius=ds.pointRadius?ds.pointRadius.slice(sliceIdx):[1];
return nd});
window._eqBuildChart(slicedLabels,slicedDatasets)}
window.eqFilter=eqFilter;

document.addEventListener('DOMContentLoaded',initTableFeatures);
