'use strict';
let seriesDraft;
function canSeriesImport(){
 if(err.length||choice.length!==1||parts.length<2)return false;
 if(parts.some(p=>p.duplicate||p.seen||p.include?.length||p.info.mixed||!p.ids.length||
    p.direction==='待确认'||!p.rows.every(r=>r.raw)))return false;
 const tests=new Set(parts.map(p=>p.info.label.toUpperCase().match(/^H3?TRB/)?.[0]).filter(Boolean));
 if(tests.size>1)return false;
 return parts.length>=3||parts.some(p=>p.level||p.info.plan>0)
}

function seriesReview(){
 if(!canSeriesImport())return msg('请在当前页面核对分组和选入的编号');
 const kind=parts.some(p=>p.level)?'step':parts.some(p=>p.info.plan>0||p.info.rest)?'time':'sequence';
 // 以多数仪器程序提出候选，不能让误选在前的文件决定整组归属。
 const counts=new Map();
 for(const p of parts)counts.set(p.device,(counts.get(p.device)||0)+1);
 const program=[...counts.keys()].sort((a,b)=>counts.get(b)-counts.get(a))[0];
 const rows=parts.map((p,index)=>{
  const flags=[];
  if(p.device!==program)flags.push('程序不同');
  if(kind==='time'&&p.info.plan!=null&&parts.some((q,j)=>q.device===program&&
     q.info.plan===p.info.plan&&q.info.rest===p.info.rest&&(p.device!==program||j<index)))flags.push('计划时长重复');
  return {index,flags,selected:false,hours:'',level:p.level}
 });
 const first=rows.find(r=>!r.flags.length);
 for(const r of rows)r.selected=!r.flags.length&&(!!parts[0].info.batch||parts[r.index].sha===parts[first.index].sha);
 seriesDraft={rows,kind,unit:''};
 renderSeries()
}
function selectSeries(){
 for(const r of seriesDraft.rows)r.selected=!r.flags.length;
 renderSeries()
}
function moveSeries(k,step){
 const rows=seriesDraft.rows;
 [rows[k],rows[k+step]]=[rows[k+step],rows[k]];
 renderSeries()
}
function fillSeriesHours(){
 for(const r of seriesDraft.rows){
  const plan=parts[r.index].info.plan;
  if(r.selected&&plan!=null&&!r.hours.trim())r.hours=String(plan)
 }
 renderSeries()
}

function seriesPairs(base,p){
 const pairs=matchIDs(base.ids,p.ids);
 const left=new Set(pairs.map(t=>t[0])),right=new Set(pairs.map(t=>t[1]));
 return {pairs,changed:pairs.filter(([a,b])=>a!==b),missing:base.ids.filter(s=>!left.has(s)),extra:p.ids.filter(s=>!right.has(s))}
}
function seriesDetails(k){
 const {rows}=seriesDraft,p=parts[rows[k].index],base=parts[(rows.find(r=>r.selected)||rows[0]).index];
 const m=seriesPairs(base,p);
 const list=(title,ids)=>ids.length?' <h3>'+title+'</h3><div class="chips">'+ids.map(s=>'<span>'+esc(s)+'</span>').join('')+'</div>':'';
 const repeats=new Map();
 for(const r of p.rows){
  if(!repeats.has(r.id))repeats.set(r.id,[]);
  repeats.get(r.id).push(r.line+' 行 '+r.pf)
 }
 popup(`<h2>${esc(p.label)}</h2><p>${esc(p.path)}　${esc(p.sheet)}　${esc(p.date)}　程序 ${esc(p.device)}</p>
 ${p.warnings.map(badge).join(' ')}
 ${list('缺少的基准编号',m.missing)}${list('本次未配对',m.extra)}
 ${list('重测记录',[...repeats].filter(([,a])=>a.length>1).map(([id,a])=>id+'　'+a.join(' / ')))}
 ${list(base===p?'基准编号':'候选配对 · '+esc(base.label)+' → '+esc(p.label),m.pairs.map(([a,b])=>a===b?a:a+' → '+b))}
 <details><summary>原始测量</summary>${table(['行','编号','原判',...p.cols.map(c=>esc(c.name))],p.rows.map(r=>[r.line,esc(r.raw),esc(r.pf),...r.cells.map(esc)]))}</details>`)
}

function renderSeries(){
 const {rows,kind,unit}=seriesDraft,chosen=rows.filter(r=>r.selected),count=chosen.length;
 const base=parts[(chosen[0]||rows[0]).index],timed=kind==='time',step=kind==='step';
 const changes=[],candidates=rows.filter(r=>!r.flags.length);
 const {scrollTop,scrollLeft}=$('preview').querySelector('.scroll')||{};
 let hasPairs=false;
 const data=rows.map((r,k)=>{
  const p=parts[r.index],m=seriesPairs(base,p),first=r===chosen[0];
  const move=(d,title)=>`<button title="${title}" aria-label="${title} ${esc(p.label)}" onclick="moveSeries(${k},${d})" ${!rows[k+d]?'disabled':''}>${d<0?'↑':'↓'}</button>`;
  const input=(key,label)=>`<input aria-label="${label} ${esc(p.label)}" value="${esc(r[key])}" placeholder="待确认" ${key==='hours'?'inputmode="decimal"':''}
    oninput="seriesDraft.rows[${k}].${key}=this.value" ${r.selected?'':'disabled'}>`;
  const notes=[...r.flags,...p.warnings.filter(s=>s!=='候选挡位，单位待确认')];
  if(p.clues.length)notes.push('判据线索 '+p.clues.length);
  if(p.retests)notes.unshift('重测 '+p.retests+' 次');
  if(r.selected&&!first){
   if(m.pairs.length)hasPairs=true;
   if(m.missing.length)notes.push('缺测 '+m.missing.length);
   if(m.extra.length)notes.push('未配对 '+m.extra.length);
   if(m.changed.length){
    notes.push('改号 '+m.changed.length);
    if(r.selected)changes.push(`<div><b>${esc(p.label)}</b>${m.changed.map(([a,b])=>'<span>'+esc(a)+' → '+esc(b)+'</span>').join('')}</div>`)
   }
  }
  const review=notes.map(x=>' <span class="badge '+(r.flags.includes(x)?'danger':'warn')+'">'+esc(x)+'</span>').join('');
  return [
   `<label><input type="checkbox" aria-label="选入 ${esc(p.label)}" onchange="seriesDraft.rows[${k}].selected=this.checked;renderSeries()" ${r.selected?'checked':''}>${r.selected?'M'+chosen.indexOf(r):'—'}</label>`,
   move(-1,'上移')+move(1,'下移'),
   `<button class="link" title="${esc(p.path+' / '+p.device)}" onclick="seriesDetails(${k})">${esc(p.label)}</button>`,
   esc(p.date.slice(0,10)),
   ...(timed?[p.info.plan??'—',input('hours','实际累计小时')]:step?[input('level','挡位')]:[]),
   !r.selected?'— / '+p.ids.length:first?'基准 · '+p.ids.length:m.pairs.length+' / '+p.ids.length,
   `<button class="link seriesNote" onclick="seriesDetails(${k})">${review||'核对编号'}</button>`
  ]
 });
 const kinds={sequence:'多阶段试验',time:'累计时长试验',step:'阶梯试验'};
 $('preview').innerHTML=`<section class="card series">
 <div class="row"><h2>${esc(base.info.model)}　${esc(base.info.batch||'批次未记录')}</h2>
 <select id="seriesKind" aria-label="试验类型" onchange="seriesDraft.kind=this.value;renderSeries()">${Object.entries(kinds).map(([k,t])=>'<option value="'+k+'" '+(k===kind?'selected':'')+'>'+t+'</option>').join('')}</select>
 ${candidates.some(r=>!r.selected)?`<button id="seriesSelect" onclick="selectSeries()">同组，选入 ${candidates.length} 个匹配节点</button>`:''}
 ${timed&&chosen.some(r=>parts[r.index].info.plan!=null)?'<button id="seriesHours" title="只填入所选节点中空白的实际累计小时" onclick="fillSeriesHours()">确认实际时长与计划一致</button>':''}
 ${step?`<label>挡位单位<input id="seriesUnit" placeholder="待确认" value="${esc(unit)}" oninput="seriesDraft.unit=this.value"></label>`:''}
 <button class="link push" onclick="advancedReview()">调整归属或追加试验</button></div>
 ${table(['选入','顺序','项目 / 原表','测量日期',...(timed?['计划 h','实际累计 h']:step?['挡位']:[]),'配对 / 编号','核对'],data)}
 ${changes.length?'<section class="seriesChanges"><b>编号变化 · 基准 → 本次</b>'+changes.join('')+'</section>':''}
 <div class="row actions"><b>已选 ${count} 个节点</b>
 <button id="seriesConfirm" class="primary push" onclick="saveSeries(true)" ${!hasPairs?'disabled':''}>${count>1&&!hasPairs?'无匹配编号':'确认配对并查看对比'}</button>
 <button id="seriesLater" onclick="saveSeries(false)" ${!count?'disabled':''}>先导入，稍后配对</button></div></section>`;
 if(scrollTop||scrollLeft){
  const next=$('preview').querySelector('.scroll');
  next.scrollTop=scrollTop;next.scrollLeft=scrollLeft
 }
}

async function saveSeries(confirmed){
 const {rows,kind,unit}=seriesDraft,selected=rows.filter(r=>r.selected);
 if(!selected.length||confirmed&&selected.length<2)return;
 const base=parts[selected[0].index],{model,batch}=base.info,task=model+' 认证';
 let n=1,group=batch||'组 1';
 while(groups.some(t=>t.task===task&&t.group===group)){n++;group=batch?batch+' ('+n+')':'组 '+n}
 const items=[];
 for(const r of selected){
  const p=parts[r.index],value=r.hours.trim(),level=r.level.trim();
  const item={index:r.index,sha:p.sha,label:p.label,direction:p.direction,template:p.template,columns:p.columns,reuse:p.reuse};
  if(kind==='time'&&value){
   if(!/^(?:\d+\.?\d*|\.\d+)$/.test(value)||!Number.isFinite(+value))return alert(p.label+' 的实际累计小时须为非负数');
   item.hours=Number(value)
  }
  if(kind==='step'){
   item.level=level;
   if(p.level&&p.label==='IFSM '+p.level)item.label=level?'IFSM '+level:'IFSM';
   if(level&&unit.trim())item.unit=unit.trim()
  }
  if(confirmed)item.mapping=Object.fromEntries(matchIDs(base.ids,p.ids).map(([a,b])=>[b,a]));
  items.push(item)
 }
 const cfg={task,model,batch,group,status:batch?'已知':statuses[0],origin:batch?'文件名候选经确认':'原始资料未记录',
   confirm:confirmed,kind,items,reason:confirmed?'已按首节点核实同号及改号配对':'仅导入，未确认配对'};
 const fd=form();fd.append('config',JSON.stringify(cfg));
 const buttons=$('preview').querySelectorAll('button,input,select');
 const enabled=[...buttons].filter(x=>!x.disabled);
 enabled.forEach(x=>x.disabled=true);
 try{const result=await api('import',fd);await refresh();await openGroup(groups.findIndex(t=>t.id===result.id))}
 finally{enabled.forEach(x=>x.disabled=false)}
}
