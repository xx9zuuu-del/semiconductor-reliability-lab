'use strict';
const distribution=(()=>{
 const colors=['#117a83','#3968ce','#dd7534','#9855ba','#c44366','#429651','#846238','#576582'];
 const config={normal:true,hist:false,raw:false,means:false,limits:false,extra:false};
 const unique=a=>[...new Set(a)], num=distributionPlot.number;
 const checked=b=>b?'checked':'';
 let items=[],zoom=null,observer,catalog,draft,fetchNo=0;
 const visible=()=>items.filter(s=>!s.hidden);
 function nextColor(){
  const used=new Set(items.map(s=>s.color.toLowerCase()));
  const preset=colors.find(c=>!used.has(c));
  if(preset)return preset;
  const ctx=document.createElement('canvas').getContext('2d');
  for(let i=0;i<360;i++){
   ctx.fillStyle=`hsl(${i*137%360},65%,42%)`;
   if(!used.has(ctx.fillStyle))return ctx.fillStyle
  }
  return colors[items.length%colors.length]
 }
 const dialog=$('modal');
 const select=(id,values,value)=>`<select id="${id}">${opt(values,value)}</select>`;
 const label=(title,input)=>`<label class="distField"><span>${title}</span>${input}</label>`;
 function download(blob,name){
  const link=document.createElement('a');
  link.download=name.replace(/[\\/:*?"<>|]/g,'_');link.href=URL.createObjectURL(blob);link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),20000)
 }
 function popupPanel(html,drawer=false){
  popup(`<section class="distPanel ${drawer?'distDrawer':''}">${html}</section>`)
 }
 function open(){
  if($('distBox')||view.querySelector('.distEmpty'))return;
  ++screen;g=null;
  observer?.disconnect();items=[];zoom=null;
  Object.assign(config,{normal:true,hist:false,raw:false,means:false,limits:false,extra:false});
  render()
 }
 function render(){
  observer?.disconnect();
  if(!items.length){
   view.innerHTML=`<section class="distPage"><h1>参数分析</h1><div class="distEmpty">
    <button id="addSeries" onclick="distribution.add()">＋ 添加数据</button></div></section>`;
   return
  }
  const shown=visible(),first=items[0],base=items.find(x=>x.base);
  const caption=unique(shown.map(s=>s.condition));
  const oneModel=unique(items.map(s=>s.model)).length===1;
  const oneStage=unique(items.map(s=>s.stage)).length===1;
  const context=[oneModel&&first.model,oneStage&&first.stage].filter(Boolean).join(' · ');
  const title=s=>s.custom?s.name:[!oneModel&&s.brand,!oneModel&&s.model,s.suffix,!oneStage&&s.stage].filter(Boolean).join(' · ');
  const expanded=config.extra;
  const heads=['数据组','样本数','平均值','标准差','最小值','最大值',...(base?['均值差','差异率']:[]),
     ...(expanded?['中位数','CV','均值 − 3s','均值 + 3s']:[]),'基准',''];
  const body=items.map((s,i)=>{
   const delta=base?s.avg-base.avg:null;
   const metadata=[s.custom&&!oneModel&&s.model,s.custom&&!oneStage&&s.stage,caption.length>1&&s.condition].filter(Boolean).join(' · ');
   const values=[s.n,num(s.avg),num(s.sd),num(s.lo),num(s.hi),...(base?[s.base?'—':diff(delta),s.base||!base.avg?'—':rate(delta/base.avg)]:[]),
    ...(expanded?[num(s.median),rate(s.cv),num(s.low3),num(s.high3)]:[])];
   return `<tr class="${s.hidden?'distOff':''}"><td><div class="distName">
    <input type="color" value="${s.color}" aria-label="曲线颜色 ${i+1}" onchange="distribution.color(${i},this.value)">
    <div><button class="link" title="编辑名称和颜色" onclick="distribution.rename(${i})">${esc(title(s))}</button>
    ${metadata?'<div>'+esc(metadata)+'</div>':''}</div></div></td>
    ${values.map(v=>`<td>${v}</td>`).join('')}
    <td><input type="checkbox" aria-label="基准 ${i+1}" ${checked(s.base)} onchange="distribution.baseline(${i},this.checked)"></td>
    <td><button class="distX" aria-label="移除 ${esc(s.name)}" onclick="distribution.remove(${i})">×</button></td></tr>`
  }).join('');
  const viewOptions=[['normal','正态曲线'],['hist','直方图'],['raw','原始散点'],['means','均值线'],['limits','规格限值'],['extra','更多统计列']];
  view.innerHTML=`<section class="distPage">
   <div class="row pageTitle"><h1>参数分析</h1>
    <button class="primary push" id="addSeries" onclick="distribution.add()">＋ 添加数据</button>
    <details class="menu"><summary>显示 ▾</summary><div>${viewOptions.map(([k,v])=>`<label><input type="checkbox" id="plot-${k}" ${checked(config[k])} onchange="distribution.setting('${k}',this)">${v}</label>`).join('')}</div></details>
    <details class="menu"><summary>导出 ▾</summary><div>
     <button id="savePng" onclick="distribution.png()">高清图片 PNG</button>
     <button id="saveStats" onclick="distribution.excel(this)">统计数据 Excel</button></div></details>
    <button class="distPlain" onclick="distribution.clear()">清空</button>
   </div>
   <section class="compareCard distGraph">
    <div class="row"><h2>${esc(first.alias)} (${esc(first.unit)})</h2>
    <span>${esc(caption.length===1?caption[0]:'多种测试条件')}</span>
    ${context?'<span class="push">'+esc(context)+'</span>':''}
    ${zoom?'<button class="link push" onclick="distribution.reset()">恢复范围</button>':''}</div>
    <div class="distBox" id="distBox"><canvas aria-label="参数概率密度图，横向拖动放大，双击恢复" title="拖动放大，双击恢复"></canvas>
     <div class="distGuide" hidden></div><div class="distTip" hidden></div></div>
    <div class="distLegend">${items.map((s,i)=>`<button aria-pressed="${!s.hidden}" onclick="distribution.toggle(${i})" title="${esc(s.condition+' · '+s.batches.join('、'))}"><i style="background:${s.color}"></i>${esc(title(s))}${s.sd?'':s.n===1?' · 单点':' · 定值'}</button>`).join('')}</div>
   </section>
   <div class="compareCard distStats"><table><thead><tr>${heads.map(h=>'<th>'+h+'</th>').join('')}</tr></thead><tbody>${body}</tbody></table></div>
   </section>`;
  view.querySelectorAll('.menu').forEach(menu=>menu.ontoggle=()=>{
   if(menu.open)for(const m of view.querySelectorAll('.menu'))if(m!==menu)m.open=false
  });
  observer=distributionPlot.mount($('distBox'),shown,config,zoom,z=>{zoom=z;render()})
 }
 document.addEventListener('click',e=>{
  for(const m of view.querySelectorAll('.distPage .menu[open]'))if(!m.contains(e.target))m.open=false
 });
 function setting(k,el){
  config[k]=el.checked;
  if(!(config.normal||config.hist||config.raw)){el.checked=config[k]=true;return}
  render()
 }
 function toggle(i){
  if(!items[i].hidden&&visible().length===1)return;
  items[i].hidden=!items[i].hidden;
  if(items[i].hidden)items[i].base=false;
  zoom=null;render()
 }
 function baseline(i,on){
  items.forEach((s,j)=>s.base=on&&i===j);
  if(on)items[i].hidden=false;
  render()
 }
 function rename(i){
  const s=items[i];
  popupPanel(`<h2>曲线设置</h2>
   <div class="distPair">${label('名称',`<input id="curveName" maxlength="80" value="${esc(s.name)}">`)}
   ${label('颜色',`<input id="curveColor" type="color" value="${s.color}">`)}</div>
   <p>${esc([s.model,s.stage,s.condition,s.batches.join('、')].join(' · '))}</p>
   <button class="primary" id="curveOK">保存</button>`);
  $('curveOK').onclick=()=>{
   const name=$('curveName').value.trim();
   if(name&&name!==s.name){s.name=name;s.custom=true}
   s.color=$('curveColor').value;dialog.close();render()
  }
 }
 function clear(){
  if(!items.length||confirm('清空画布中的全部曲线？')){items=[];zoom=null;render()}
 }
 function remove(i){
  items.splice(i,1);if(items.length&&!visible().length)items[0].hidden=false;
  zoom=null;render()
 }
 function png(){view.querySelectorAll('details').forEach(d=>d.open=false);distributionPlot.save(visible(),config,zoom)}
 async function excel(btn){
  btn.disabled=true;const list=visible(),unit=list[0].unit;
  try{
   const response=await fetch('/api/distribution-xlsx',{method:'POST',headers:{'X-Lab':'1','Content-Type':'application/json'},
    body:JSON.stringify({unit,curves:list.map(s=>({...s.request,name:s.name,base:s.base}))})});
   if(!response.ok){msg((await response.json()).error);return}
   download(await response.blob(),list[0].alias+'-参数统计.xlsx')
  }finally{btn.disabled=false;btn.closest('details').open=false}
 }
 async function add(){
  draft={stage:items[0]?.stage,param:items[0]?.key,condition:items[0]?.condition,mode:'batch',from:'',to:'',filters:{},exclude:false};
  popupPanel('<h2>添加数据</h2><div id="distForm">正在读取…</div>',true);
  await loadCatalog(items.at(-1)?.model||catalog?.model)
 }
 async function loadCatalog(model){
  const ticket=++fetchNo;
  $('distForm').inert=true;
  $('distForm').style.opacity='.65';
  const result=await api('distribution',{model});
  if(ticket!==fetchNo||!dialog.open||!$('distForm'))return;
  $('distForm').inert=false;$('distForm').style.opacity='';
  catalog=result;
  draft.selected=null;draft.target=null;draft.consent=false;
  form()
 }
 const profileLabel=m=>{
  const p=catalog.profiles[m];
  return [m,p.brand,p.voltage?p.voltage+' V':'',p.current?p.current+' A':''].filter(Boolean).join('  ·  ')
 };
 function change(key,value,reset=true){
  if(reset){draft.selected=null;draft.consent=false}
  draft[key]=value;form()
 }
 function profile(){
  const {model,profiles,sources}=catalog,p=profiles[model];
  const names=unique(sources.map(r=>r.param));
  const input=(id,value)=>`<input id="${id}" maxlength="100" value="${esc(value||'')}">`;
  $('distForm').innerHTML=`<h3>${esc(model)}</h3><div class="distPair">
   ${label('品牌',input('profileBrand',p.brand))}${label('器件类型',input('profileType',p.type))}
   ${label('额定电压 (V)',input('profileV',p.voltage))}${label('额定电流 (A)',input('profileA',p.current))}</div>
   <details class="distFold"><summary>参数名称映射</summary>
    ${names.map((name,i)=>label(esc(name),input('alias'+i,p.aliases?.[name]||name))).join('')}</details>
   <div class="distActions"><button id="cancelProfile">返回</button><button class="primary push" id="saveProfile">保存资料</button></div>`;
  $('cancelProfile').onclick=form;
  $('saveProfile').onclick=async()=>{
   const aliases={...p.aliases};
   names.forEach((name,i)=>aliases[name]=$('alias'+i).value.trim());
   const data={model,revision:p.revision,brand:$('profileBrand').value,type:$('profileType').value,
    current:$('profileA').value,voltage:$('profileV').value,aliases};
   if(items.some(s=>s.model===model)&&!confirm('修改资料后将从本画布移除该型号的旧曲线，继续吗？'))return;
   await api('model-profile',data);
   items=items.filter(s=>s.model!==model);
   if(items.length&&!visible().length)items[0].hidden=false;
   zoom=null;render();draft.filters={};await loadCatalog(model)
  }
 }
 function form(){
  const {models,model,profiles,sources}=catalog,first=items[0],d=draft;
  if(!models.length){$('distForm').innerHTML='<p>还没有试验数据</p><button id="goImport">导入数据</button>';
   $('goImport').onclick=()=>{dialog.close();importer()};return}
  const filters=[['brand','品牌'],['type','器件类型'],['voltage','电压 (V)'],['current','电流 (A)']];
  const filtered=models.filter(m=>filters.every(([k])=>!d.filters[k]||profiles[m][k]===d.filters[k]));
  const main=`<div class="row distLine"><b>器件型号</b><button id="editProfile" class="link push">型号资料</button></div>
   <select id="distModel" aria-label="器件型号">${options(filtered.map(profileLabel),filtered.indexOf(model))}</select>
   <details class="distFold" ${d.showFilters?'open':''}><summary>按品牌与规格筛选</summary><div class="distPair">
   ${filters.map(([k,t])=>label(t,select('filter_'+k,['全部',...unique(models.map(m=>profiles[m][k]).filter(Boolean))],d.filters[k]||'全部'))).join('')}</div></details>`;
  const all=first?sources.filter(r=>r.key===first.key&&r.dimension===first.request.dimension):sources;
  const stages=unique(all.map(x=>x.stage));
  if(!stages.includes(d.stage))d.stage=stages.includes('初始静态')?'初始静态':all.slice().sort((a,b)=>a.index-b.index)[0]?.stage;
  const inStage=all.filter(r=>r.stage===d.stage);
  const params=unique(inStage.map(x=>x.key));
  if(!params.includes(d.param))d.param=params[0];
  const source=inStage.filter(r=>r.key===d.param);
  const conditionKey=r=>r.condition+'  ('+(first?.unit||source.find(x=>x.dimension===r.dimension).unit)+')';
  const conditions=unique(source.map(conditionKey));
  if(!conditions.includes(d.condition))d.condition=conditions.find(c=>c===first?.condition+'  ('+first?.unit+')')||conditions[0];
  const matches=source.filter(r=>conditionKey(r)===d.condition).sort((a,b)=>b.date.localeCompare(a.date));
  const more=matches.length?`<div class="distPair">
   ${label('测试阶段',select('distStage',stages,d.stage))}
   ${label('静态参数',`<select id="distParam">${options(params.map(k=>inStage.find(t=>t.key===k).alias),params.indexOf(d.param))}</select>`)}</div>
   ${label('测试条件',select('distCondition',conditions,d.condition))}`:
   `<p class="distProblem">${first?'没有可与 '+esc(first.alias)+' 对比的参数，可在型号资料中核对名称映射。':'该型号暂无可识别单位的静态参数。'}</p>`;
  $('distForm').innerHTML=main+(filtered.length?more:'<p>没有匹配的型号</p>')+'<div id="distSources"></div>';
  $('editProfile').disabled=!filtered.length;
  $('editProfile').onclick=profile;
  $('distModel').onchange=e=>loadCatalog(filtered[+e.target.value]);
  for(const [k] of filters)$('filter_'+k).onchange=e=>{
   d.filters[k]=e.target.selectedIndex?e.target.value:'';d.showFilters=true;
   const next=models.filter(m=>filters.every(([key])=>!d.filters[key]||profiles[m][key]===d.filters[key]));
   if(next.length&&!next.includes(model))loadCatalog(next[0]);else form()
  };
  if(!matches.length||!filtered.length)return;
  $('distStage').onchange=e=>change('stage',e.target.value);
  $('distParam').onchange=e=>change('param',params[+e.target.value]);
  $('distCondition').onchange=e=>change('condition',e.target.value);
  sourceForm(matches)
 }
 function sourceForm(matches){
  const d=draft,first=items[0],sample=matches[0];
  const known=unique(matches.map(s=>s.batch).filter(Boolean));
  if(known.length<2&&d.mode==='history')d.mode='batch';
  if(!known.includes(d.target))d.target=known[0];
  const history=d.mode==='history';
  const targetDate=matches.find(r=>r.batch===d.target)?.last;
  const current=r=>history&&r.batch===d.target;
  const dateOK=r=>(!d.from||r.date>=d.from)&&(!d.to||r.last<=d.to);
  const allowed=matches.filter(r=>current(r)||(dateOK(r)&&(!history||(r.batch&&r.last<=targetDate))));
  const id=r=>JSON.stringify(r.ref);
  if(!d.selected){
   d.selected=new Set();
   const seen=new Set();
   for(const r of allowed){
    const key=r.batch||r.ref[0];
    // 同批次多份同阶段试验默认仅用最新一份，其他来源由用户勾选。
    if(!r.n)continue;
    if(!seen.has(key))d.selected.add(id(r));
    seen.add(key)
   }
  }
  const mismatch=first&&first.condition!==sample.condition?'测试条件':
   first&&first.model!==sample.model&&first.stage!==sample.stage?'测试阶段':'';
  const conditionsDiffer=!!mismatch;
  const modes=[['batch','分批绘制'],['merge','合并绘制'],...(known.length>1?[['history','新批次 vs 历史']]:[])];
  const flag=r=>matches.filter(x=>x.batch===r.batch).length>1;
  const lines=allowed.map((r,i)=>`<label class="distSource">
   <input type="checkbox" value="${i}" ${checked(d.selected.has(id(r)))} ${!r.n?'disabled':''}>
   <span>${esc(r.batch||r.group)}${flag(r)&&r.batch?' · '+esc(r.group):''}${current(r)?' <b>新批次</b>':''}
   ${flag(r)?'<small>'+esc(r.task+' · M'+r.index)+'</small>':''}</span>
   <time>${esc(r.date)}</time><span>${r.n} 颗</span></label>`).join('');
  $('distSources').innerHTML=`<div class="distModes">${modes.map(([k,title])=>`<button data-mode="${k}" aria-pressed="${k===d.mode}">${title}</button>`).join('')}</div>
   ${history?label('新批次',select('newBatch',known,d.target)):''}
   <div class="row distLine"><b>${history?'数据来源':'生产批次'}</b>
    <button class="link push" id="checkAll">${history?'全部历史':'全选'}</button><button class="link" id="checkNone">取消选择</button></div>
   <div class="distBatchList">${lines||'<p>该日期范围无测量</p>'}</div>
   <details class="distFold" ${d.more?'open':''}><summary>日期与失效样品</summary>
    <div class="distPair">${label(history?'历史起始日期':'起始日期',`<input type="date" id="dateFrom" value="${d.from}">`)}
    ${label(history?'历史结束日期':'结束日期',`<input type="date" id="dateTo" value="${d.to}">`)}</div>
    <label><input type="checkbox" id="excludeFailed" ${checked(d.exclude)}>排除本阶段确认失效的样品</label>
   </details>
   ${conditionsDiffer?`<label class="distProblem"><input id="acceptCondition" type="checkbox" ${checked(d.consent)}>${mismatch}不同，仍要叠加</label>`:''}
   <div class="distActions"><b id="quantity"></b><button id="plotAdd" class="primary push">添加至画布</button></div>`;
  const selection=()=>allowed.filter(r=>r.n&&d.selected.has(id(r)));
  const update=()=>{
   const chosen=selection(),valid=chosen.filter(x=>x.n>(d.exclude?x.failed:0));
   const total=valid.reduce((n,r)=>n+r.n-(d.exclude?r.failed:0),0);
   const hist=valid.filter(r=>!current(r));
   $('quantity').textContent=history?'历史 '+unique(hist.map(r=>r.batch)).length+' 批 · 共 '+total+' 条':'已选 '+total+' 条';
   $('plotAdd').disabled=!total||(conditionsDiffer&&!d.consent)||(history&&(!hist.length||!valid.some(current)))
  };
  $('distSources').querySelectorAll('[data-mode]').forEach(btn=>btn.onclick=()=>{
   const mode=btn.dataset.mode;
   if(mode!==d.mode)change('mode',mode,history||mode==='history')
  });
  if(history)$('newBatch').onchange=e=>change('target',e.target.value);
  for(const [el,k] of [['dateFrom','from'],['dateTo','to']])$(el).onchange=e=>{d.more=true;change(k,e.target.value)};
  $('excludeFailed').onchange=e=>{d.exclude=e.target.checked;update()};
  if(conditionsDiffer)$('acceptCondition').onchange=e=>{d.consent=e.target.checked;update()};
  $('checkAll').onclick=()=>{d.selected=new Set(allowed.map(id));sourceForm(matches)};
  $('checkNone').onclick=()=>{d.selected=new Set(allowed.filter(current).map(id));sourceForm(matches)};
  $('distSources').querySelector('.distBatchList').onchange=e=>{
   const key=id(allowed[+e.target.value]);
   if(e.target.checked)d.selected.add(key);else d.selected.delete(key);
   update()
  };
  update();
  $('plotAdd').onclick=async e=>{
   const chosen=selection().filter(x=>x.n>(d.exclude?x.failed:0)),groups=new Map();
   for(const r of chosen){
    const key=history?(current(r)?'new':'past'):d.mode==='merge'?'all':r.batch||r.ref[0];
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(r)
   }
   const batch=[...groups.entries()].map(([key,rs])=>{
    const count=unique(rs.map(r=>r.batch||r.ref[0])).length;
    const suffix=history?(key==='past'?'历史总体 · '+count+' 批':d.target):d.mode==='merge'?(count===1?rs[0].batch||rs[0].group:'合并 · '+count+' 批'):rs[0].batch||rs[0].group;
    const name=sample.model+' · '+suffix+' · '+sample.stage;
    const request={refs:rs.map(r=>r.ref),exclude:d.exclude,dimension:sample.dimension};
    return {name,suffix,request,base:history&&key==='past',signature:JSON.stringify([request.refs.map(JSON.stringify).sort(),d.exclude])}
   });
   const pending=batch.filter(x=>!items.some(s=>s.signature===x.signature));
   const btn=e.target;btn.disabled=true;
   try{
    const data=pending.length?await api('fit',{curves:pending.map(x=>x.request),unit:first?.unit||sample.unit}):{curves:[]};
    if(d!==draft||!dialog.open||!btn.isConnected)return;
    if(history)items.forEach(s=>s.base=false);
    for(const s of batch){
     const old=items.find(c=>c.signature===s.signature);
     if(old){old.hidden=false;if(history)old.base=s.base;continue}
     const curve=data.curves[pending.indexOf(s)];
     const color=nextColor();
     items.push({...s,...curve,color,hidden:false})
    }
    dialog.close();zoom=null;render()
   }finally{btn.disabled=false}
  }
 }
 return {open,add,toggle,baseline,setting,remove,clear,rename,png,excel,download,
  reset(){zoom=null;render()},color(i,color){items[i].color=color;render()}}
})();
