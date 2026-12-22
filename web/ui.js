'use strict';
const $=id=>document.getElementById(id),view=$('view'),modal=$('modal');
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(v,f=1)=>v==null?'—':Number((v*f).toPrecision(7)).toLocaleString('zh-CN',{maximumFractionDigits:9});
const diff=v=>v==null?'—':(v>0?'+':'')+fmt(v),rate=v=>v==null?'—':(v>0?'+':'')+(v*100).toFixed(2)+'%';
const badge=s=>'<span class="badge '+(/超|失效|不通过|冲突|异常|\*F/.test(s)?'danger':/缺|未|待|不可/.test(s)?'warn':'ok')+'">'+esc(s)+'</span>';
const table=(head,rows)=>'<div class="scroll"><table><thead><tr>'+head.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table>'+(rows.length?'':'<p class="empty">暂无记录</p>')+'</div>';
const opt=(arr,v)=>arr.map(x=>'<option '+(String(x)===String(v)?'selected':'')+'>'+esc(x)+'</option>').join('');
const options=(arr,v)=>arr.map((x,i)=>'<option value="'+i+'" '+(i===v?'selected':'')+'>'+esc(x)+'</option>').join('');
const field=(name,id,v='',kind='text')=>'<label>'+name+'<input id="'+id+'" type="'+kind+'" value="'+esc(v)+'"></label>';
const tiles=items=>'<div class="tiles">'+items.map(([k,v])=>'<section class="card"><small>'+k+'</small><span class="metric">'+esc(v)+'</span></section>').join('')+'</div>';
let groups=[],g,a,hist,reports,tab='',files=[],parts=[],timer,err=[],choice=[];
const statuses=['原始资料未记录','已知','信息冲突待核实'];
const msg=text=>{$('toast').textContent=text;$('toast').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,4500)};
function popup(html){$('content').innerHTML=html;modal.showModal()}
async function api(op,body={}){
 const multi=body instanceof FormData;
 const res=await fetch('/api/'+op,{method:'POST',headers:{'X-Lab':'1',...multi?{}:{'Content-Type':'application/json'}},body:multi?body:JSON.stringify(body)});
 const data=await res.json().catch(()=>({error:'请求失败，请检查服务和文件大小'}));
 if(!res.ok||data.error){alert(data.error);throw Error(data.error)}return data
}
async function refresh(){const r=await api('list');groups=r.groups;$('db').textContent='本地  /  '+r.db}
async function backup(){let r=await api('backup');alert('备份已校验并保存到 '+r.path)}
async function home(){
 ++screen;g=null;const current=screen;await refresh();if(current!==screen)return;
 view.innerHTML=`<div class="row pageTitle"><h1>试验列表</h1><button class="push primary" onclick="importer()">＋ 导入数据</button></div>
 <section class="card"><div class="row" id="filters" oninput="filterList()"><input type="search" id="q" placeholder="搜索型号、批次或任务" aria-label="搜索试验"><button onclick="$('extras').hidden=!$('extras').hidden">筛选</button></div>
 <div hidden id="extras"><div class="row searchOptions" oninput="filterList()"><select id="status">${opt(['全部批次状态',...statuses])}</select>${field('编号','sid')}${field('项目','project')}${field('参数','para')}${field('从','from','','date')}${field('至','to','','date')}${field('累计 h','hours','','number')}${field('挡位','level')}${field('结论','result')}</div></div><div id="grid"></div></section>`;filterList()
}
function filterList(){
 const v=id=>$(id).value.trim(),has=(s,t)=>String(s).toUpperCase().includes(t.toUpperCase());
 let rows=groups.map((t,i)=>[t,i]).filter(([t])=>v('q').split(/\s+/).every(q=>has([t.task,t.group,t.model,t.batch,t.model+'-'+t.batch,...t.stats.map(s=>s.label)].join(' '),q))&&(!$('status').selectedIndex||v('status')===t.status)&&(!v('sid')||t.ids.includes(v('sid')))&&has(t.params,v('para'))&&has(t.results,v('result'))&&t.stats.some(s=>has(s.label,v('project'))&&(!v('hours')||s.hours===Number(v('hours')))&&(!v('level')||s.level===v('level'))&&(!v('from')||s.date>=v('from'))&&(!v('to')||s.date.slice(0,10)<=v('to'))));
 $('grid').innerHTML=groups.length?drawTrials(rows):`<div class="empty"><h2>还没有试验</h2><button onclick="importer()" class="primary">选择测量文件</button></div>`
}
async function importer(){
 ++screen;g=null;const current=screen;await refresh();if(current!==screen)return;
 view.innerHTML=`<div class="pageTitle row"><h1>导入数据</h1></div><section class="card" id="dropArea"><div class="row"><label class="file primary">选择测量文件<input type="file" multiple accept=".csv,.xlsx" onchange="preview(this)"></label><label class="file">选择文件夹<input type="file" multiple webkitdirectory onchange="preview(this)"></label><span id="dropText">可同时选择多次测量文件，或拖到这里</span></div></section><div id="preview"></div>`;
 const drop=$('dropArea');drop.ondragover=e=>{e.preventDefault();drop.classList.add('hover')};
 drop.ondragleave=()=>drop.classList.remove('hover');
 drop.ondrop=e=>{e.preventDefault();drop.classList.remove('hover');preview(e.dataTransfer)}
}
function form(){let fd=new FormData();files.forEach(f=>fd.append('files',f,f.webkitRelativePath||f.name));return fd}
async function preview(input){
 const current=++screen;
 files=[...input.files].filter(f=>/\.(csv|xlsx)$/i.test(f.name));$('preview').textContent='正在识别仪器区块…';
 const r=await api('preview',form());if(current!==screen)return;
 parts=r.parts;err=r.errors;
 if(!parts.length){$('preview').textContent=err.join(' / ')||'没有可识别的测量文件';return}
 const keys=parts.map(p=>p.info.model+' / '+(p.info.batch||'无批次，需划分独立组'));
 choice=[...new Set(keys)].map(k=>({k,ids:keys.map((x,i)=>x===k?i:-1).filter(i=>i>=0)}));
 $('dropText').textContent=files.length+' 份文件';
 if(canSeriesImport())seriesReview();else if(canQuickImport())quickReview(0,1);else advancedReview();
}
function advancedReview(){
 const known=parts[0]?.duplicate;
 const to=groups.findIndex(t=>t.task+' / '+t.group===known);
 if(to>=0&&parts.every(p=>p.duplicate===known)&&!err.length){
   $('preview').innerHTML=`<section class="card"><div class="row"><b>这组测量已有记录</b>${esc(known)}<button class="primary push" onclick="openGroup(${to})">查看对比</button><button onclick="showImportOptions()">继续复核来源</button></div></section>`;
   return
 }
 if(choice.length>1)batchReview();else showImportOptions()
}
function showImportOptions(){
 $('preview').innerHTML=`<section class="card"><div class="row">${err.length?badge(err.length+' 个异常提示'):''}${esc(err.join(' / '))}<label>候选组<select id="cg" onchange="review()">${options(choice.map(x=>x.k+' （'+x.ids.length+'）'),0)}</select></label><label>入库目标<select id="dest" onchange="review()">${options(['新建样品组',...groups.map(t=>t.task+' / '+t.group+' / '+t.model)])}</select></label>${choice.length>1?'<button class="push" onclick="batchReview()">返回批量导入</button>':canSeriesImport()?'<button class="push" onclick="seriesReview()">返回多阶段导入</button>':canQuickImport()?'<button class="push" onclick="quickReview(0,1)">返回前后测</button>':''}</div><div id="review"></div></section>`;review()
}
function batchPlans(){
 const used=new Set(groups.map(t=>t.task+' / '+t.group));
 return choice.map(c=>{
  const ix=c.ids,first=parts[ix[0]],model=first.info.model,batch=first.info.batch,items=[],notes=[];
  for(const i of ix){
   const p=parts[i];
   if(p.duplicate){notes.push('已入库 '+p.duplicate);continue}
   if(p.info.mixed){notes.push('组合项目须拆分');continue}
   if(!p.ids.length){notes.push('无编号');continue}
   if(!(batch||ix.length===1||i===ix[0]||first.sha===p.sha||first.digest===p.digest)){notes.push('未选入 '+p.label);continue}
   items.push(i);
   for(const w of p.warnings)notes.push(w)
  }
  const task=model+' 认证';
  let n=1,group=batch||'组 '+(groups.length+1);
  while(used.has(task+' / '+group)){n++;group=batch?batch+' ('+n+')':'组 '+(groups.length+n)}
  used.add(task+' / '+group);
  return {ids:ix,model,batch,task,group,items,notes:[...new Set(notes)]}
 })
}
function batchReview(){
 const plans=batchPlans();
 $('preview').innerHTML=`<section class="card"><div class="row">${err.length?badge(err.length+' 个异常提示'):''}${err.length?esc(err.join(' / ')):''}
 <b>识别到 ${plans.length} 个候选组</b><small>确认后一次导入所选候选组；需追加到已有试验、修改限值或指定部分编号时，点“逐组复核”。</small>
 <button class="push" onclick="showImportOptions()">逐组复核</button></div>
 ${table(['选入','型号 / 批次','将导入区段 / 编号','任务','组名','批次','状态','需复核'],plans.map((g,n)=>{
  const on=!!g.items.length;
  return [`<input type="checkbox" id="btake${n}" ${on?'checked':''} ${on?'':'disabled'}>`,
   esc(g.model)+'<br><small>'+esc(g.batch||'无批次')+'</small>',
   g.items.length+' / '+g.ids.length+' 段 · '+(new Set(g.items.flatMap(i=>selectedIDs(parts[i]))).size)+' 个编号',
   field('','btask'+n,g.task),field('','bgroup'+n,g.group),field('','bbatch'+n,g.batch),
   `<select id="bstatus${n}">${opt(statuses,g.batch?'已知':statuses[0])}</select>`,
   (g.notes.length?g.notes.map(badge).join('<br>'):'')+(on?'':'<br>'+badge('无可用区段'))]
 }))}
 <div class="row"><label><input type="checkbox" id="confirm">我已核对同号实物、重测与退出情况，确认所选节点的同号关联</label><button class="primary push" id="batchCommit" onclick="commitBatch(this)">确认入库</button></div></section>`
}
async function commitBatch(btn){
 const plans=batchPlans(),chosen=[],keys=new Set();
 for(const [n,p] of plans.entries()){
  if(!$('btake'+n)?.checked)continue;
  const task=$('btask'+n).value.trim(),group=$('bgroup'+n).value.trim(),batch=$('bbatch'+n).value.trim(),status=$('bstatus'+n).value;
  if(!task||!group)return alert('请填写任务和独立组名');
  if(status==='已知'&&!batch)return alert('已知批次不能为空');
  const key=task+' / '+group;
  if(keys.has(key)||groups.some(t=>t.task+' / '+t.group===key))return alert('组名已存在，请选择追加或另命名：'+key);
  if(!p.items.length)return alert(p.model+' 没有可导入的区段');
  keys.add(key);
  chosen.push({task,model:p.model,group,batch,status,origin:'文件名候选经导入复核',confirm:$('confirm').checked,
   reason:$('confirm').checked?'批量导入并确认同号实物':'批量导入候选组，实物对应待核',
   items:p.items.map(i=>{const t=parts[i];return {index:i,sha:t.sha,direction:t.direction,columns:t.columns,include:t.include,template:t.template,reuse:t.reuse,label:t.label}})})
 }
 if(!chosen.length)return alert('请选择至少一个候选组');
 const fd=form();fd.append('config',JSON.stringify({groups:chosen}));
 btn.disabled=true;
 try{
  const r=await api('import-batch',fd);
  await home();
  msg('已导入 '+r.groups.length+' 个候选组');
 }finally{btn.disabled=false}
}
const indices=()=>choice[Number($('cg')?.value??0)].ids;
const selectedIDs=p=>p.include?.length?p.include:p.ids;
let existing;
async function review(){
 let ix=indices(),p=parts[ix[0]],dest=groups[+$('dest').value-1];
 const current=++screen;
 $('review').textContent='正在读取试验…';
 const target=dest?(await api('load',{id:dest.id})).g:null;
 if(current!==screen||!$('review'))return;
 existing=target;
 let base=existing?existing.nodes[0].parts.flatMap(p=>p.ids):p.ids;
 $('review').innerHTML=`
 ${dest?'追加到 '+esc(dest.task+' / '+dest.group+' / '+dest.batch):`<div class="row">${field('任务','task',p.info.model+' 认证')}${field('型号','model',p.info.model)}${field('组名','group',p.info.batch||'组 '+(groups.length+1))}${field('批次','batch',p.info.batch)}<select id="bs">${opt(statuses,p.info.batch?'已知':statuses[0])}</select></div>`}
 ${table(['选入','文件 / 程序 / 日期','节点项目','编号 / 测量 / 追加','同号 / 仅前 / 仅后','需复核','区块'],ix.map(i=>{
 let t=parts[i],n=t.ids.filter(x=>base.includes(x)).length;
 return [`<input type="checkbox" onchange="tally()" id="take${i}" ${p.info.batch||ix.length===1||i===ix[0]||p.sha===t.sha||p.digest===t.digest?'checked':''}>`,
 esc(t.path)+'<br><small>'+esc(t.device+'  '+t.date+'  '+t.enc)+'</small>',field('','label'+i,t.label)+(existing?`<br><select id="target${i}">${options(['新节点',...existing.nodes.map(n=>'合入 '+n.label)])}</select>`:''),
 [t.ids.length,t.rows.length,t.retests].join(' / '),[n,base.length-n,t.ids.length-n].join(' / '),
 [...t.warnings,...t.clues.map(x=>'判据线索 '+x[0]),...(t.device!==p.device?['程序不同']:[]),...(t.duplicate?['重复 '+t.duplicate]:[]),...(t.seen?['摘要已存']:[])].map(badge).join('<br>'),`<button onclick="block(${i})">查看与更正</button>`]
 }))}
 <div id="tally" class="hint"></div><div class="row"><label><input type="checkbox" id="confirm">我已核对同号实物、重测与退出情况，确认所选节点的同号关联</label><button class="primary push" onclick="commit()">确认入库</button></div>`;tally()
}
function tally(){
 let list=indices().filter(i=>$('take'+i).checked).map(i=>parts[i]);
 const sets=list.map(p=>new Set(selectedIDs(p)));
 const common=list.length?[...sets[0]].filter(id=>sets.every(s=>s.has(id))):[];
 $('tally').textContent='已选 '+list.length+' 个区段，全部节点同号交集 '+common.length+' 个。'+list.map((p,i)=>p.label+' '+p.rows.filter(r=>sets[i].has(r.id)).length+' 次').join('，')
}
function block(i){
 let p=parts[i];
 popup(`<h2>原始区块与模板</h2>${esc(p.path)}  /  ${esc(p.sheet)}  /  表头行 ${p.head}<p>${esc(p.sha)}</p><div class="row">限值行<select id="dir">${opt(['上限优先','下限优先','待确认'],p.direction)}</select>${field('模板版本','template',p.template||'仪器静态 v1')}<label><input id="applyAll" type="checkbox">应用到本组相同表头</label><label><input type="checkbox" id="reuse" ${p.reuse?'checked':''}>同型号、同项目、同程序和表头复用</label></div>
 ${table(['列','参数','方法','完整条件','第一行','第二行'],p.cols.map(c=>[c.x,field('','c'+c.x,p.columns?.[c.x]?.name||c.name),field('','m'+c.x,p.columns?.[c.x]?.method||c.method),esc(c.cond.map(x=>x.join(' ')).join(' / ')),...c.loc.map((x,j)=>esc(x+' '+c.limits[j]))]))}
 ${field('仅选编号（逗号分隔）','include',p.include?.join(','))}<button onclick="saveBlock(${i})">保存至预览</button>
 <details open><summary>原始片段、备注及判据线索</summary><pre>${esc([...p.snippet,...p.notes,...p.clues].map(r=>r.join('  ')).join('\n'))}</pre></details>
 ${table(['行','编号','原判',...p.cols.map(c=>esc(c.name))],p.rows.map(r=>[r.line,esc(r.raw),esc(r.pf),...r.cells.map(esc)]))}`)
}
function saveBlock(i){
 const p=parts[i],include=[...new Set($('include').value.split(/[,，]/).map(x=>x.trim()).filter(Boolean))];
 const unknown=include.filter(s=>!p.ids.includes(s));
 if(unknown.length)return alert('找不到编号 '+unknown.join('、'));
 p.include=include;
 for(let j of indices())if(j===i||($('applyAll').checked&&JSON.stringify(parts[j].cols.map(c=>[c.x,c.name]))===JSON.stringify(p.cols.map(c=>[c.x,c.name])))){
 Object.assign(parts[j],{reuse:$('reuse').checked,template:$('template').value,direction:$('dir').value,columns:Object.fromEntries(p.cols.map(c=>[c.x,{name:$('c'+c.x).value,method:$('m'+c.x).value}]))})}
 modal.close();
 if($('cg'))tally();
 else if(include.length||p.direction==='待确认')showImportOptions();
 msg('已更新当前预览')
}
async function commit(){
 const cfg=existing?{gid:existing.id,v:existing.v}:{task:$('task').value,group:$('group').value,model:$('model').value,batch:$('batch').value,status:$('bs').value,origin:'文件名候选经导入复核'};
 cfg.confirm=$('confirm').checked;
 cfg.items=indices().filter(i=>$('take'+i).checked).map(i=>({index:i,sha:parts[i].sha,direction:parts[i].direction,columns:parts[i].columns,include:parts[i].include,template:parts[i].template,reuse:parts[i].reuse,label:$('label'+i).value,target:existing?.nodes[+$('target'+i)?.value-1]?.id}));
 if(!cfg.items.length)return alert('请选择区段');
 if(existing&&(cfg.items.some(x=>parts[x.index].info.model!==existing.model||(parts[x.index].info.batch&&parts[x.index].info.batch!==existing.batch)))&&!confirm('候选型号或批次与目标组不一致，确认实际归属后才能追加。继续吗？'))return;
 
 let fd=form();fd.append('config',JSON.stringify(cfg));let r=await api('import',fd);
 await refresh();await openGroup(groups.findIndex(t=>t.id===r.id));
}
let screen=0;
async function openGroup(i){tab='';resetView();seriesState=null;await load({id:groups[i].id})}
async function load(c){
 const current=++screen,data=await api('load',c);
 if(current!==screen)return;
 g=data.g;a=data.a;matrix=data.comparison;hist=data.history;reports=data.reports;
 prepareSeries(data.kind);
 render()
}
const buttons=['试验历程','样品配对','判据配置','报告历史','变更记录'];
function render(){
 view.innerHTML=`<div class="row pageTitle">
 <div><h1>${esc(g.model)}　${tab||trialTitle()}</h1></div>
 <div class="row push">${tab?'':`<button id="failures" onclick="confirmFailures()">确认失效 · ${a.matrix.reduce((n,t)=>n+t.fail,0)}</button>`}<button class="primary" id="wideExport" onclick="exportWide()">导出 Excel</button>
 <details class="menu"><summary>更多 ▾</summary><div>${buttons.map((s,i)=>`<button onclick="go(${i})">${s}</button>`).join('')}<button onclick="batchEdit()">补录批次</button></div></details></div></div>
  ${!tab?seriesNav():'<button class="link" onclick="go()">← 返回测量表</button>'}
 <section id="body"></section>`;
 const page=tab?[timeline,pairing,rules,report,versions][buttons.indexOf(tab)]:showTrial;
 page()
}
function go(i){tab=buttons[i]||'';render()}
async function edit(op,params,reason){
 reason=reason||prompt('请记录本次'+op+'的原因或依据');if(!reason)return;
 const current=screen,id=g.id;
 await api('edit',{id,v:g.v,op,reason,...params});
 if(current!==screen)return;
 modal.close();
 if(op==='回滚导入'){await home();return}
 const reset=op==='恢复版本'||(op==='历程'&&params.nodes.some((n,i)=>n.id!==g.nodes[i].id));
 if(reset){resetView();seriesState=null}
 await load(reset?{id}:{id,base:a.base,end:a.end});
 if(g?.id===id){msg('已保存 v'+g.v);return true}
}
function batchEdit(){
 popup(`<h2>补录影响预览</h2><p>本次变更仅影响 ${esc(g.task+' / '+g.group)} 的 ${a.formal.length} 个已确认实物及 ${a.attempts.length} 条记录。保留实物 ID，不合并同号样品。</p>原值 ${esc(g.batch||g.status)} → ${field('新批次','newbatch',g.batch)}<select id="newstatus">${opt(statuses,'已知')}</select><button onclick="edit('批次',{batch:$('newbatch').value,status:$('newstatus').value})">确认变更</button>`)
}
const summary=(z=a)=>tiles([['样品编号',z.ids.length],['确认实物',z.formal.length],['异常编号 / 总编号',Object.keys(z.first).length+' / '+z.ids.length],['测量次数',z.stats.reduce((s,t)=>s+t.total,0)],['追加次数',z.stats.reduce((s,t)=>s+t.repeat,0)]])
function nodeTable(z=a){return table(['节点','项目','测量时间','实际 h','编号 / 已确认','测量 / 追加','P / F','相邻有效配对','异常数','确认失效'],z.stats.map((s,i)=>['M'+i,esc(s.label),esc(s.date),fmt(s.hours),s.ids+' / '+s.confirmed,s.total+' / '+s.repeat,s.p+' / '+s.f,s.paired,s.bad.length,a.matrix.find(t=>t.i===i)?.fail||0]))}
function timeline(){
 $('body').innerHTML=summary()+`<section class="card"><div class="row"><h2>测量节点</h2><small>整项 ${badge(a.conclusion)}</small></div>${nodeTable()}</section>
 <section class="card"><div class="row"><h2>阶段与节点设置</h2>${kindSelect()}</div><p class="muted">条件含单位。计划时长来自文件名，实际累计时长须核实后填写。静置单独记录。</p>
 ${table(['顺序','项目','应力条件与单位','计划 h','累计 h','挡位','单位','静置'],g.nodes.map((n,i)=>['seq','label','stress','plan','hours','level','unit','rest'].map(k=>field('',k+i,k==='seq'?i:n[k],['seq','plan','hours'].includes(k)?'number':'text'))))}
 <button onclick="saveNodes()">保存历程</button>　<button onclick="g.nodes.forEach((n,i)=>{if(n.plan!=null)$('hours'+i).value=n.plan})">按已核实计划填入累计小时</button></section><section class="card"><h2>文件依据</h2>${g.nodes.flatMap((n,i)=>n.parts.map(p=>`<details><summary>M${i}　${esc(p.path)}　${esc(p.device)}　${p.sources.length} 个来源</summary><pre>${esc(JSON.stringify({模板:p.template,来源:p.sources,原始候选:p.info,方向:p.direction,参数:p.cols,备注:p.notes,判据线索:p.clues,识别规则:p.rules},null,2))}</pre></details>`)).join('')}</section>`
}
function saveNodes(){
 const nodes=g.nodes.map((n,i)=>({id:n.id,...Object.fromEntries(['seq','label','stress','plan','hours','level','unit','rest'].map(k=>{let v=$(k+i).value;return [k,['seq','plan','hours'].includes(k)?(v===''?null:Number(v)):v]}))})).sort((x,y)=>x.seq-y.seq);
 edit('历程',{nodes,kind:$('trialKind').value})
}
function sourceRows(rows){
 const t=rows[0];
 if(rows.length<2||!t.confirmed)return rows.map(r=>r.line).join(', ');
 const rank=r=>{const p=String(r.pf||'').trim().toUpperCase();return p==='P'?0:p==='*P'?1:2};
 let def=0;for(let j=1;j<rows.length;j++)if(rank(rows[j])<rank(rows[def]))def=j;
 const selected=g.nodes[t.i].pick[t.id]||'';
 return `<select aria-label="${esc('M'+t.i+' '+t.id+' 选用源行')}" onchange="chooseRow(${a.attempts.indexOf(t)},this)">${rows.map((r,j)=>{
  const key=j===def?'':r.key,isSel=selected?selected===r.key:j===def;
  return `<option value="${esc(key)}" ${isSel?'selected':''}>${r.line} 行 · ${esc(r.pf)}${j===def?'（默认）':''}</option>`
 }).join('')}</select>`
}
function chooseRow(index,select){
 const t=a.attempts[index],key=select.value;
 select.value=g.nodes[t.i].pick[t.id]||'';
 if([...document.querySelectorAll('.map')].some(x=>x.defaultValue!==x.value))return msg('请先保存配对修改');
 edit('选用重测',{node:g.nodes[t.i].id,sample:t.id,key})
}
function pairing(){
 const byNode=g.nodes.map(()=>new Map());
 for(const row of a.attempts){
  const rows=byNode[row.i];
  if(!rows.has(row.local))rows.set(row.local,[]);
  rows.get(row.local).push(row)
 }
 $('body').innerHTML=`<section class="card"><h2>核对实物身份</h2><p>实物编号只在本组有效。先检查原始行、退出和重测。相同后缀仅为候选，不自动应用。无编号行需手动输入实物编号。清空后保存即可撤销。</p>
 <div class="row"><button onclick="fillMap(false)">填入同号</button><button onclick="fillMap(true)">填入唯一后缀候选</button><button onclick="document.querySelectorAll('.map').forEach(x=>x.value='')">全部清空</button><button class="primary" onclick="saveMap()">核实后保存</button></div>
 ${g.nodes.map((n,i)=>{
  const ids=Object.keys(n.candidates),base=Object.keys(g.nodes[0].candidates);
  const missing=base.filter(x=>!byNode[i].has(x)),extra=ids.filter(x=>!byNode[0].has(x));
  const rows=ids.map((s,j)=>{
   const rs=byNode[i].get(s),linked=Object.hasOwn(n.links,s)?n.links[s]:'';
   return [esc(s),sourceRows(rs),esc(rs.map(r=>r.pf).join(', ')),esc(n.candidates[s].join(' / '))||'待核实',
    `<input class="map" id="map${i}_${j}" value="${esc(linked)}">`,esc(g.samples[linked])]
  });
  return `<details ${i===1||g.nodes.length===1?'open':''}><summary>M${i} ${esc(n.label)}　已确认 ${Object.keys(n.links).length}/${ids.length}　仅初测 ${esc(missing.join(', '))||'无'}　仅本次 ${esc(extra.join(', '))||'无'}</summary>${table(['原编号','源行','原判','候选实物','实物编号','内部 ID'],rows)}</details>`
 }).join('')}</section>`
}
function eachMap(fn){return Object.fromEntries(g.nodes.map((n,i)=>[n.id,Object.fromEntries(Object.keys(n.candidates).map((s,j)=>[s,fn($('map'+i+'_'+j),s,n.candidates[s])]))]))}
function fillMap(suffix){eachMap((x,s,c)=>{if(!x.value&&!s.startsWith('@行'))x.value=suffix?(c.length===1?c[0]:''):c.includes(s)?s:''})}
function saveMap(){
 const mapping=eachMap(x=>x.value.trim());let conflicts=[];
 for(const [idx,n] of g.nodes.entries()){
  const row=mapping[n.id],used=new Map();
  for(const s of Object.values(row))if(s)used.set(s,(used.get(s)||0)+1);
  for(const [id,s] of Object.entries(row))if(s&&used.get(s)>1){conflicts.push('M'+idx+' '+id+' → '+s);row[id]=n.links[id]||''}
 }
 if(conflicts.length&&!confirm('以下冲突将保留原映射，仅保存其他改动。继续吗？\\n'+conflicts.join('，')))return;
 edit('配对',{mapping})
}
function confirmFailures(){
 if(!a.formal.length){go(1);msg('请先核实样品编号');return}
 const stages=g.nodes.map((n,i)=>'M'+i+'　'+stageName(i)+'　'+a.stats[i].date.slice(0,10));
 const changes=g.nodes.map(n=>({...n.events}));
 popup(`<h2>确认失效</h2><div class="row"><label>测量阶段<select id="failStage">${options(stages,a.end)}</select></label>
 <b id="failCount"></b></div><div id="failIDs"></div>
 <div class="row actions"><button onclick="modal.close()">取消</button><button id="saveFailures" class="primary push">保存失效编号</button></div>`);
 const draw=()=>{
  const i=+$('failStage').value,events=changes[i],bad=new Set(a.stats[i].bad);
  const eligible=new Set(a.attempts.filter(t=>t.confirmed&&t.i===i).map(t=>t.id));
  const available=a.formal.filter(s=>events[s]==='失效'||(eligible.has(s)&&
   !changes.some((other,j)=>j!==i&&(other[s]==='失效'||(j<i&&['通过后撤样','主动撤样'].includes(other[s]))))));
  const list=(title,ids)=>ids.length?`<h3>${title}</h3><div class="chips">${ids.map(s=>`<label><input type="checkbox" value="${esc(s)}" ${events[s]==='失效'?'checked':''}>${esc(s)}</label>`).join('')}</div>`:'';
  $('failIDs').innerHTML=list('异常编号',available.filter(s=>bad.has(s)))+list('其他编号',available.filter(s=>!bad.has(s)))||'<p>本阶段没有可确认的编号</p>';
  const count=()=>{$('failCount').textContent='本阶段 '+Object.values(events).filter(e=>e==='失效').length+' 颗失效'};
  count();
  $('failIDs').onchange=e=>{
   const s=e.target.value,prior=g.nodes[i].events[s];
   if(e.target.checked)events[s]='失效';
   else if(prior&&prior!=='失效')events[s]=prior;
   else delete events[s];
   count()
  }
 };
 $('failStage').onchange=draw;
 draw();
 $('saveFailures').onclick=()=>{
  const nodes=g.nodes.map((n,i)=>({id:n.id,events:changes[i]}));
  const diff=[];
  for(const [i,n] of g.nodes.entries()){
   for(const s of a.formal)if(n.events[s]!==changes[i][s])diff.push('M'+i+' '+s+(changes[i][s]==='失效'?' 确认失效':' 撤销失效'))
  }
  if(!diff.length)return modal.close();
  edit('历程',{nodes},diff.join('，'))
 }
}
function versions(){
 let last=hist.find(h=>h.action==='导入');
 $('body').innerHTML=`<section class="card"><h2>数据版本与修改依据</h2>${table(['版本','时间','操作','原因',''],hist.map(h=>[h.v,h.stamp,esc(h.action),esc(h.reason),h.v===g.v?'当前':`<button onclick="edit('恢复版本',{target:${h.v}})">恢复此快照</button>`]))}<button onclick="rollback(${last.v})">回滚最近一次导入</button> <small>恢复到导入前，包括撤回其后编辑。原文件和历史版本仍在库内。</small></section>`
}
function rollback(v){if(confirm('确认恢复到 v'+v+' 导入之前？首次导入回滚后本组将从试验列表移除。'))edit('回滚导入',{target:v})}
window.addEventListener("DOMContentLoaded",home)

