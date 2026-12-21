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
  return [inGroup?'':`<button class="link" onclick="openGroup(${i})">${esc(t.model)}</button>`,
    esc(groupLabel(t)),`<button class="link trialName" onclick="openGroup(${i})">${esc(trialLabel(t))}</button>`,
    esc(t.stats.at(-1).date.slice(0,10)),t.ids.length,t.bad.length||0,t.failures?badge(t.failures+' 颗'):'0',
    `<button onclick="openGroup(${i})">${t.stats.length>1?'查看对比':'查看测量'}</button>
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
   `<button onclick="toggleModel(${j})">${open?'收起':'展开'}</button> <button onclick="compareTrials(${j})">对比试验</button>`];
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
 popup(`<h2>${esc(trials[0].model)}　试验对比</h2><div id="trialChecks" class="chips">${trials.map((t,i)=>`<label><input type="checkbox" checked>${esc(groupLabel(t)+' · '+t.stats.at(-1).label+' '+t.stats.at(-1).date.slice(0,10))}</label>`).join('')}</div>
 ${params.length?`<select id="compareParam" aria-label="对比参数">${options(params.map(label),0)}</select>`:''}
 <div id="trialComparison"></div>`);
 const renderComparison=()=>{
  const p=params[+$('compareParam')?.value];
  const checked=$('trialChecks').querySelectorAll('input');
  $('trialComparison').innerHTML=table(['批次 / 组','试验','日期','编号数','异常','确认失效',...(p?['末测均值','首尾配对','配对平均 Δ']:[])],
   trials.filter((t,i)=>checked[i].checked).map(t=>{
    const m=p&&t.metrics.find(x=>x.pk===p.pk&&x.unit===p.unit);
    return [esc(groupLabel(t)),esc(trialLabel(t)),esc(t.stats.at(-1).date.slice(0,10)),t.ids.length,t.bad.length,t.failures,...(p?[fmt(m?.avg),m?.count??'—',diff(m?.change)]:[])]
   }))
 };
 $('trialChecks').onchange=renderComparison;
 if($('compareParam'))$('compareParam').onchange=renderComparison;
 renderComparison()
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
