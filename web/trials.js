'use strict';
let modelRows=[],openedModels=new Set();
const groupLabel=t=>[t.batch,t.group].filter((s,i)=>s&&(!i||s!==t.batch)).join(' / ');
function drawTrials(rows){
 const byModel=new Map();
 for(const [t,i] of rows){
  const key=t.model.trim().toUpperCase();
  if(!byModel.has(key))byModel.set(key,[]);
  byModel.get(key).push(i)
 }
 modelRows=[...byModel.values()];
 const detail=(i,inGroup)=>{
  const t=groups[i];
  const qualBtn=inGroup?'':`<button data-model="${esc(t.model)}" onclick="qual.open(this.dataset.model)">可靠性报告</button>`;
  return [inGroup?'':`<button class="link" onclick="openGroup(${i})">${esc(t.model)}</button>`,
    esc(groupLabel(t)),`<button class="link trialName" onclick="openGroup(${i})">${esc(trialLabel(t))}</button>`,
    esc(t.stats.at(-1).date.slice(0,10)),t.ids.length,t.bad.length||0,t.failures?badge(t.failures+' 颗'):'0',
    `<button onclick="openGroup(${i})">${t.stats.length>1?'查看对比':'查看测量'}</button>
     ${qualBtn}
     <button class="remove" onclick="removeTrial(${i})">删除</button>`]
 };
 const lines=modelRows.flatMap((indices,j)=>{
  if(indices.length===1)return [detail(indices[0],false)];
  const model=groups[indices[0]].model,open=openedModels.has(model);
  const batches=new Set(indices.map(i=>groups[i].batch).filter(Boolean));
  const labels=[...new Set(indices.map(i=>trialLabel(groups[i])))];
  const overview=[`<button class="link expandModel" aria-expanded="${open}" onclick="toggleModel(${j})">${open?'▾':'▸'} ${esc(model)}　· ${indices.length} 项</button>`,
   batches.size?batches.size+' 个已知批次':'—',esc(labels.slice(0,2).join('　/　'))+(labels.length>2?' …':''),
   esc(indices.map(i=>groups[i].stats.at(-1).date.slice(0,10)).sort().at(-1)),'','','',
   `<button onclick="toggleModel(${j})">${open?'收起':'展开'}</button> <button onclick="compareTrials(${j})">对比试验</button> <button data-model="${esc(model)}" onclick="qual.open(this.dataset.model)">可靠性报告</button>`];
  return [overview,...(open?indices.map(i=>detail(i,true)):[])]
 });
 return table(['器件型号','批次 / 组','试验','测量日期','编号数','异常数','确认失效',''],lines)
}
function toggleModel(j){
 const name=groups[modelRows[j][0]].model;
 if(openedModels.has(name))openedModels.delete(name);else openedModels.add(name);
 filterList()
}
function compareTrials(j){
 const trials=modelRows[j].map(i=>groups[i]);
 const keys=new Map();
 for(const t of trials)for(const p of t.metrics){
  const key=JSON.stringify([p.pk,p.unit]);
  if(!keys.has(key))keys.set(key,{p,n:0});
  keys.get(key).n++
 }
 const params=[...keys.values()].sort((a,b)=>b.n-a.n).map(t=>t.p);
 const label=p=>[p.param+' ('+p.unit+')',p.condition,p.method==='静态'?'':p.method].filter(Boolean).join(' · ');
 const entries=trials.map((t,i)=>({
  t,i,title:trialLabel(t),date:t.stats.at(-1).date.slice(0,10),
  search:[t.batch,t.group,t.task,...t.stats.map(s=>s.label)].join(' ').toUpperCase()
 }));
 const selected=new Set(entries.map(e=>e.i));
 popup(`<section class="trialPicker">
  <h2>${esc(trials[0].model)}　试验对比</h2>
  <div class="row trialTools">
   <input type="search" id="trialQuery" aria-label="筛选批次、组或试验" placeholder="批次、组或试验，多个用逗号分隔">
   <button id="trialAll">全选</button><button id="trialOnly" hidden>只选匹配</button><button id="trialClear">清空</button>
   <label><input type="checkbox" id="trialSelected">只看已选</label>
   ${params.length?`<select class="push" id="compareParam" aria-label="对比参数">${options(params.map(label),0)}</select>`:''}
  </div>
  <div id="trialChecks"><div id="trialComparison"></div></div>
  <div class="row trialFooter"><span id="trialCount" aria-live="polite"></span>
   <button class="primary push" id="exportBatchExcel">导出汇总 Excel</button></div>
 </section>`);
 const search=$('trialQuery'),only=$('trialOnly'),all=$('trialAll'),selectedOnly=$('trialSelected');
 const output=$('trialComparison'),download=$('exportBatchExcel');
 let shown=[],exporting=false;
 function update(){
  const hidden=selected.size-shown.filter(e=>selected.has(e.i)).length;
  $('trialCount').textContent=`已选 ${selected.size} / ${entries.length} 项`+(hidden?`（其中 ${hidden} 项未显示）`:'');
  download.disabled=exporting||selected.size<2;
  $('trialClear').disabled=!selected.size;
  all.disabled=!shown.length||shown.every(e=>selected.has(e.i));
  only.disabled=!shown.length;
 }
 function renderComparison(){
  const terms=search.value.toUpperCase().split(/[\s,，、;；]+/).filter(Boolean);
  const matches=e=>!terms.length||terms.some(term=>e.search.includes(term));
  shown=entries.filter(e=>matches(e)&&(!selectedOnly.checked||selected.has(e.i)));
  only.hidden=!terms.length;
  all.textContent=terms.length?'全选匹配':'全选';
  const p=params[+$('compareParam')?.value];
  output.innerHTML=table(['批次 / 组','试验','日期','编号数','异常','确认失效',...(p?['末测均值','首尾配对','配对平均 Δ']:[])],
   shown.map(({t,i,title,date})=>{
    const m=p&&t.metrics.find(x=>x.pk===p.pk&&x.unit===p.unit);
    const batch=`<label><input type="checkbox" value="${i}" ${selected.has(i)?'checked':''}>${esc(groupLabel(t))}</label>`;
    return [batch,esc(title),date,t.ids.length,t.bad.length,t.failures,...(p?[fmt(m?.avg),m?.count??'—',diff(m?.change)]:[])]
   }));
  update()
 }
 function selectShown(replace){
  if(replace)selected.clear();
  shown.forEach(e=>selected.add(e.i));
  renderComparison()
 }
 search.oninput=renderComparison;
 selectedOnly.onchange=renderComparison;
 all.onclick=()=>selectShown(false);
 only.onclick=()=>selectShown(true);
 $('trialClear').onclick=()=>{selected.clear();selectedOnly.checked=false;renderComparison()};
 output.onchange=e=>{
  const i=Number(e.target.value);
  if(e.target.checked)selected.add(i);else selected.delete(i);
  if(selectedOnly.checked)renderComparison();else update()
 };
 if($('compareParam'))$('compareParam').onchange=renderComparison;
 renderComparison();
 download.onclick=async()=>{
  if(exporting||selected.size<2)return;
  exporting=true;update();
  try{await exportBatchExcel(trials.filter((t,i)=>selected.has(i)))}
  finally{exporting=false;if(download.isConnected)update()}
 };
}
async function exportBatchExcel(chosen){
 const button=$('exportBatchExcel');
 const oldText=button.textContent;
 button.textContent='正在导出…';
 try{
  const res=await fetch('/api/batch-report',{
   method:'POST',headers:{'X-Lab':'1','Content-Type':'application/json'},
   body:JSON.stringify({items:chosen.map(t=>({id:t.id,v:t.v}))})
  });
  if(!res.ok){
   let message='导出失败';
   try{message=(await res.json()).error||message}catch{}
   alert(message);return;
  }
  const blob=await res.blob();
  const d=new Date(),pad=n=>String(n).padStart(2,'0');
  const stamp=`${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
  const name=`${chosen[0].model}-多批次试验汇总-${stamp}.xlsx`.replace(/[\\/:*?"<>|]/g,'_');
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a');
  a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),20000);
 }finally{
  if(button.isConnected)button.textContent=oldText
 }
}
function removeTrial(i){
 const t=groups[i];
 popup(`<h2>永久删除这项试验？</h2><p>${esc(t.model+'　'+groupLabel(t))}</p>
 <p>${esc(trialLabel(t)+'　'+t.stats.at(-1).date)}　${t.ids.length} 个编号</p>
 <p>将一并删除该试验的所有测量、历史版本、库内报告和仅供本试验使用的文件副本。此操作无法撤销。</p>
 <div class="row"><button onclick="modal.close()">取消</button><button class="erase push" id="eraseTrial">永久删除试验</button></div>`);
 $('eraseTrial').onclick=async()=>{
  await api('delete',{id:t.id,v:t.v,target:'group',confirm:true});
  modal.close();await refresh();filterList();msg('已删除试验及关联数据')
 }
}
function removeReport(i){
 const t=reports[i];
 popup(`<h2>永久删除报告？</h2><p>${esc(g.model+'　'+groupLabel(g)+'　'+t.stamp+'　'+t.id)}</p><p>库内报告将被删除，试验记录和已下载的文件保留。</p>
 <div class="row"><button onclick="modal.close()">取消</button><button class="erase push" id="eraseReport">永久删除报告</button></div>`);
 $('eraseReport').onclick=async()=>{
  await api('delete',{id:g.id,v:g.v,target:'report',rid:t.id,confirm:true});
  modal.close();reports=reports.filter(r=>r.id!==t.id);report();msg('已删除报告')
 }
}
function report(){
 $('body').innerHTML=`<section class="card"><h2>${esc(g.model+'　'+groupLabel(g))}</h2>
 ${table(['生成时间','试验版本','报告编号',''],reports.map((r,i)=>[esc(r.stamp),'v'+r.v,esc(r.id),`<a href="/report/${esc(r.id)}">下载原报告</a> <button class="remove" onclick="removeReport(${i})">删除</button>`]))}</section>`
}
