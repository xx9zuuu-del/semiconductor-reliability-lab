'use strict';
const QUAL_JUDGEMENTS=['合格','有条件合格','不合格','待判定'];
const qual={model:null,state:null,token:0,pick:null};

qual.models=async function(){
 await refresh();
 const names=[...new Set(groups.map(t=>t.model))];
 if(!names.length)return msg('还没有已入库的试验');
 popup(`<h2>选择器件型号</h2><p class="muted">进入该型号的可靠性测试报告草稿与生成历史。</p>
 ${table(['器件型号','试验组数','批次',''],names.map(m=>{
  const list=groups.filter(t=>t.model===m);
  const batches=[...new Set(list.map(t=>t.batch).filter(Boolean))];
  return [esc(m),list.length,esc(batches.join('、')||'—'),`<button class="primary" data-model="${esc(m)}" onclick="modal.close();qual.open(this.dataset.model)">打开报告</button>`]
 }))}`)
};

qual.open=async function(model){
 ++screen;qual.model=model;const token=++qual.token;
 view.innerHTML=`<div class="pageTitle"><h1>${esc(model)}　可靠性测试报告</h1></div><section class="card">正在读取报告草稿…</section>`;
 try{
  const r=await api('qual-load',{model});
  if(token!==qual.token)return;
  qual.state=r;qual.render();
 }catch(e){}
};

qual.back=function(){home()};

qual.sync=function(){
 if(!qual.state)return;
 const v=id=>$(id)?$(id).value:'';
 const d=qual.state.draft,m=d.meta;
 ['report_no','material_name','material_no','supplier_model','brand','supplier','remark','conclusion','header','footer'].forEach(k=>{if($('q_'+k))m[k]=v('q_'+k).trim()});
 m.prepared={name:v('q_prep_name').trim(),date:v('q_prep_date').trim()};
 m.checked={name:v('q_check_name').trim(),date:v('q_check_date').trim()};
 m.approved={name:v('q_appr_name').trim(),date:v('q_appr_date').trim()};
 d.revisions=[...document.querySelectorAll('#q_revisions tr')].map(tr=>{
  const a=tr.querySelector('.rv_version');if(!a)return null;
  return {version:a.value.trim(),date:tr.querySelector('.rv_date').value.trim(),
   content:tr.querySelector('.rv_content').value.trim(),editor:tr.querySelector('.rv_editor').value.trim()};
 }).filter(r=>r&&Object.values(r).some(Boolean));
 d.equipment=[...document.querySelectorAll('#q_equipment tr')].map(tr=>{
  const a=tr.querySelector('.eq_name');if(!a)return null;
  return {name:a.value.trim(),model:tr.querySelector('.eq_model').value.trim(),
   serial:tr.querySelector('.eq_serial').value.trim(),calibrated:tr.querySelector('.eq_calibrated').value.trim()};
 }).filter(r=>r&&Object.values(r).some(Boolean));
 d.modules.forEach((mod,i)=>{
  if($('qm_title_'+i))mod.title=$('qm_title_'+i).value.trim();
  if($('qm_standard_'+i))mod.standard=$('qm_standard_'+i).value.trim();
  if($('qm_condition_'+i))mod.condition=$('qm_condition_'+i).value.trim();
  if($('qm_remark_'+i))mod.remark=$('qm_remark_'+i).value.trim();
  if($('qm_judgement_'+i))mod.judgement=$('qm_judgement_'+i).value;
  if($('qm_trend_'+i))mod.include_trend=$('qm_trend_'+i).checked;
  if($('qm_detail_'+i))mod.include_detail=$('qm_detail_'+i).checked;
 });
};

qual.persist=async function(text){
 try{
  const r=await api('qual-save',{model:qual.model,draft:qual.state.draft});
  qual.state=r;qual.render();if(text)msg(text);return true;
 }catch(e){return false}
};

qual.save=async function(){
 qual.sync();
 try{
  const r=await api('qual-save',{model:qual.model,draft:qual.state.draft});
  qual.state=r;qual.render();msg('草稿已保存');
 }catch(e){}
};

qual.generate=async function(){
 qual.sync();
 try{
  qual.state=await api('qual-save',{model:qual.model,draft:qual.state.draft});
  const r=await api('qual-generate',{model:qual.model});
  qual.state.history=r.history;qual.render();
  const a=document.createElement('a');a.href=r.url;a.download='';document.body.appendChild(a);a.click();a.remove();
  msg('已生成 Word 报告');
 }catch(e){if(qual.state)qual.render()}
};

qual.moveModule=function(i,d){
 qual.sync();const m=qual.state.draft.modules,j=i+d;
 if(j<0||j>=m.length)return;
 [m[i],m[j]]=[m[j],m[i]];qual.persist();
};

qual.removeModule=function(i){
 qual.sync();
 if(!confirm('移除该测试项目？草稿保存后生效，已生成的报告不受影响。'))return;
 qual.state.draft.modules.splice(i,1);qual.persist('已移除测试项目');
};

qual.addRevision=function(){qual.sync();qual.state.draft.revisions.push({version:'',date:'',content:'',editor:''});qual.render()};
qual.delRevision=function(i){qual.sync();qual.state.draft.revisions.splice(i,1);qual.render()};
qual.addEquipment=function(){qual.sync();qual.state.draft.equipment.push({name:'',model:'',serial:'',calibrated:''});qual.render()};
qual.delEquipment=function(i){qual.sync();qual.state.draft.equipment.splice(i,1);qual.render()};

qual.removeSource=function(i,j){
 qual.sync();const mod=qual.state.draft.modules[i];
 if(mod.sources.length<=1)return alert('测试项目至少保留一个试验组，可直接移除整个测试项目');
 mod.sources.splice(j,1);qual.persist('已移除试验组');
};

qual.refreshSource=function(i,j){
 qual.sync();const mod=qual.state.draft.modules[i],src=mod.sources[j];
 const s=qual.state.sources.find(x=>x.id===src.gid);
 if(!s)return alert('来源试验已删除');
 src.v=s.v;qual.persist('已更新到最新版本');
};

qual.used=function(){return new Set(qual.state.draft.modules.flatMap(m=>m.sources.map(s=>s.gid)))};

qual.picker=function(title,note,cands,mode,index){
 qual.pick={mode,index,map:Object.fromEntries(cands.map(s=>[s.id,s]))};
 popup(`<h2>${esc(title)}</h2><p class="muted">${esc(note)}</p>
 <div class="qWide"><label>测试项目名称<input id="pick_title" placeholder="留空则按试验阶段自动命名"></label></div>
 <div class="qPicker">${table(['选入','试验组（任务 / 组）','批次','阶段','编号数','确认失效','日期','版本'],
  cands.map(s=>[`<input type="checkbox" class="pickbox" value="${esc(s.id)}" onchange="qual.pickHint(this)">`,
   esc(s.task+' / '+s.group),esc(s.batch||'—'),esc(s.nodes_text),s.ids,s.failures,esc(s.date),'v'+s.v]))}</div>
 <div class="row"><button onclick="modal.close()">取消</button><button class="primary push" onclick="qual.confirmPick()">确认添加</button></div>`);
};

qual.pickHint=function(el){
 if(!el.checked)return;
 const s=qual.pick&&qual.pick.map[el.value],t=$('pick_title');
 if(s&&t&&!t.value)t.value=s.title||'';
};

qual.pickModule=function(){
 qual.sync();const used=qual.used();
 const cands=qual.state.sources.filter(s=>!used.has(s.id));
 if(!cands.length)return alert('该型号的试验组已全部加入报告');
 qual.picker('添加测试项目','选择一个或多个试验组；同一测试项目的多批次数据将合并统计，不区分批次。所选试验组需具有相同的测量阶段。',cands,'new',-1);
};

qual.pickSource=function(i){
 qual.sync();const mod=qual.state.draft.modules[i],used=qual.used();
 const first=mod.sources.length?qual.state.sources.find(s=>s.id===mod.sources[0].gid):null;
 const cands=qual.state.sources.filter(s=>!used.has(s.id)&&(!first||s.sig===first.sig));
 if(!cands.length)return alert('没有可加入的试验组（需未加入其他项目，且测量阶段与当前测试项目一致）');
 qual.picker('添加同项目试验组','选择与当前测试项目阶段一致的试验组，合并为统一测试结果。',cands,'add',i);
};

qual.confirmPick=function(){
 const ids=[...document.querySelectorAll('.pickbox:checked')].map(x=>x.value);
 if(!ids.length)return alert('请选择至少一个试验组');
 const picked=ids.map(id=>qual.pick.map[id]).filter(Boolean);
 const sigs=new Set(picked.map(s=>s.sig));
 if(sigs.size>1)return alert('所选试验组的测量阶段不一致，不能合并为同一测试项目');
 if(qual.pick.mode==='add'){
  const mod=qual.state.draft.modules[qual.pick.index];
  const first=qual.state.sources.find(s=>s.id===mod.sources[0]?.gid);
  if(first&&picked.some(s=>s.sig!==first.sig))return alert('所选试验组与当前测试项目的测量阶段不一致，无法合并');
  picked.forEach(s=>mod.sources.push({gid:s.id,v:s.v}));
  modal.close();qual.persist('已添加试验组');
 }else{
  const title=($('pick_title')?.value||'').trim()||picked[0].title||'';
  qual.state.draft.modules.push({id:'',title,standard:'',condition:'',remark:'',judgement:'',include_trend:true,include_detail:true,
   sources:picked.map(s=>({gid:s.id,v:s.v}))});
  modal.close();qual.persist('已添加测试项目');
 }
};

qual.removeHistory=function(id){
 popup(`<h2>永久删除报告？</h2><p>库内该份 Word 报告将被删除，已下载的文件和试验记录保留。</p>
 <div class="row"><button onclick="modal.close()">取消</button><button class="erase push" id="qErase">永久删除报告</button></div>`);
 $('qErase').onclick=async()=>{
  try{
   const r=await api('qual-delete',{model:qual.model,id,confirm:true});
   qual.state.history=r.history;modal.close();qual.render();msg('已删除报告');
  }catch(e){}
 };
};

qual.judgementSelect=function(i,cur){
 const auto=(qual.state.previews[qual.state.draft.modules[i].id]||{}).auto_judgement||'待判定';
 const opts=[`<option value="">自动（${esc(auto)}）</option>`,...QUAL_JUDGEMENTS.map(j=>`<option value="${esc(j)}" ${cur===j?'selected':''}>${esc(j)}</option>`)];
 return `<select id="qm_judgement_${i}">${opts.join('')}</select>`;
};

qual.moduleCard=function(m,i){
 const p=qual.state.previews[m.id]||{};
 const srcs=m.sources.map((src,j)=>{
  const s=qual.state.sources.find(x=>x.id===src.gid);
  const st=(p.states||{})[src.gid]||{};
  const missing=!s||st.missing;
  let ver=missing?badge('来源已删除'):`v${src.v}`;
  let op='';
  if(!missing&&st.latest!=null&&st.v!==st.latest){
   ver=`v${st.v} → 最新 v${st.latest}`;
   op=`<button onclick="qual.refreshSource(${i},${j})">更新到最新</button> `;
  }
  op+=`<button class="remove" onclick="qual.removeSource(${i},${j})">移除</button>`;
  return [esc(missing?'（已删除）':s.task+' / '+s.group),esc(missing?'—':(s.batch||'—')),ver,op];
 });
 const badges=[];
 if(p.error)badges.push(badge(p.error));
 if((p.stale||[]).length)badges.push(badge('数据有更新'));
 if(m.sources.length>1)badges.push(badge('合并 '+m.sources.length+' 个试验组'));
 if(m.judgement)badges.push(badge('人工判定'));
 const auto=p.error?'':
  `<div class="qAuto">自动汇总：样品 ${p.sample_count} 颗（已确认 ${p.formal_count}） / ${p.batch_count} 个批次；失效 ${p.failures}/${p.sample_count}；异常 ${p.anomalies} 颗；阶段：${esc((p.stages||[]).join(' → '))}；自动判定：<b>${esc(p.auto_judgement||'待判定')}</b></div>`;
 return `<section class="qualModule">
  <div class="row"><h3>${i+1}. ${esc(m.title||p.title||'未命名测试项目')}</h3>${badges.join(' ')}
   <span class="push"><button onclick="qual.moveModule(${i},-1)" title="上移">↑</button> <button onclick="qual.moveModule(${i},1)" title="下移">↓</button> <button class="remove" onclick="qual.removeModule(${i})">移除项目</button></span></div>
  <div class="qGrid">
   <label>测试项目名称<input id="qm_title_${i}" value="${esc(m.title||p.title||'')}"></label>
   <label>参考标准或测试要求<input id="qm_standard_${i}" value="${esc(m.standard||'')}"></label>
   <label>结果判断${qual.judgementSelect(i,m.judgement)}</label>
   <label>测试条件（留空自动）<input id="qm_condition_${i}" value="${esc(m.condition||'')}" placeholder="${esc(p.auto_condition||'')}"></label>
   <label>备注<input id="qm_remark_${i}" value="${esc(m.remark||'')}"></label>
  </div>
  <div class="qChecks"><label><input type="checkbox" id="qm_trend_${i}" ${m.include_trend?'checked':''}> 附参数趋势图</label>
   <label><input type="checkbox" id="qm_detail_${i}" ${m.include_detail?'checked':''}> 附逐颗测量明细</label></div>
  ${auto}
  <div class="qSources">${table(['试验组（任务 / 组）','批次','数据版本',''],srcs)}</div>
  <button onclick="qual.pickSource(${i})">＋ 添加同项目试验组</button>
 </section>`;
};

qual.render=function(){
 if(!qual.state)return;
 const d=qual.state.draft,m=d.meta,p=qual.state.previews||{},hist=qual.state.history||[];
 const revRows=d.revisions.map((r,i)=>`<tr>
  <td><input class="rv_version" value="${esc(r.version)}" style="width:70px"></td>
  <td><input class="rv_date" value="${esc(r.date)}" style="width:110px"></td>
  <td><input class="rv_content" value="${esc(r.content)}" style="width:100%"></td>
  <td><input class="rv_editor" value="${esc(r.editor)}" style="width:100px"> <button class="remove" onclick="qual.delRevision(${i})">删除</button></td></tr>`).join('');
 const eqRows=d.equipment.map((e,i)=>`<tr>
  <td>${i+1}</td><td><input class="eq_name" value="${esc(e.name)}" style="width:100%"></td>
  <td><input class="eq_model" value="${esc(e.model)}" style="width:100%"></td>
  <td><input class="eq_serial" value="${esc(e.serial)}" style="width:100%"></td>
  <td><input class="eq_calibrated" value="${esc(e.calibrated)}" style="width:100%"></td>
  <td><button class="remove" onclick="qual.delEquipment(${i})">删除</button></td></tr>`).join('');
 const modules=d.modules.map((mod,i)=>qual.moduleCard(mod,i)).join('');
 view.innerHTML=`<div class="row pageTitle">
  <div><h1>${esc(qual.model)}　可靠性测试报告</h1><small class="muted">${esc(m.report_no||'')} · 草稿与生成历史保存在本地库</small></div>
  <div class="row push"><button onclick="qual.back()">返回试验列表</button><button onclick="qual.save()">保存草稿</button><button class="primary" onclick="qual.generate()">生成 Word 报告</button></div></div>
 <section class="card qMeta"><h2>报告信息</h2>
  <div class="qGrid">
   <label>报告编号<input id="q_report_no" value="${esc(m.report_no)}"></label>
   <label>物料名称<input id="q_material_name" value="${esc(m.material_name)}"></label>
   <label>物料编码<input id="q_material_no" value="${esc(m.material_no)}"></label>
   <label>供方型号<input id="q_supplier_model" value="${esc(m.supplier_model)}"></label>
   <label>品牌<input id="q_brand" value="${esc(m.brand)}"></label>
   <label>供应商<input id="q_supplier" value="${esc(m.supplier)}"></label>
  </div>
  <div class="qWide"><label>其他说明<textarea id="q_remark">${esc(m.remark)}</textarea></label></div>
  <div class="qWide"><label>测试结论 / 总体结论（留空则自动汇总）<textarea id="q_conclusion" placeholder="留空将按各测试项目结果自动生成总体结论">${esc(m.conclusion)}</textarea></label></div>
  <h3>签署</h3>
  <div class="qSign">
   <fieldset><legend>拟制 Prepared By</legend><label>姓名<input id="q_prep_name" value="${esc((m.prepared||{}).name||'')}"></label><label>日期<input id="q_prep_date" value="${esc((m.prepared||{}).date||'')}"></label></fieldset>
   <fieldset><legend>审核 Checked By</legend><label>姓名<input id="q_check_name" value="${esc((m.checked||{}).name||'')}"></label><label>日期<input id="q_check_date" value="${esc((m.checked||{}).date||'')}"></label></fieldset>
   <fieldset><legend>批准 Approved By</legend><label>姓名<input id="q_appr_name" value="${esc((m.approved||{}).name||'')}"></label><label>日期<input id="q_appr_date" value="${esc((m.approved||{}).date||'')}"></label></fieldset>
  </div>
  <details><summary>页眉页脚设置（按模板预填）</summary>
   <div class="qGrid"><label>页眉左侧文字<input id="q_header" value="${esc(m.header)}"></label><label>页脚文字<input id="q_footer" value="${esc(m.footer)}"></label></div>
  </details>
 </section>
 <section class="card"><div class="row"><h2>修订记录</h2><button class="push" onclick="qual.addRevision()">＋ 添加一行</button></div>
  <div class="scroll"><table><thead><tr><th>版本</th><th>生效年月</th><th>修订内容</th><th>修订人</th></tr></thead>
  <tbody id="q_revisions">${revRows||'<tr><td colspan="4" class="empty">暂无记录</td></tr>'}</tbody></table></div>
 </section>
 <section class="card"><div class="row"><h2>测试设备</h2><button class="push" onclick="qual.addEquipment()">＋ 添加设备</button></div>
  <div class="scroll"><table><thead><tr><th>序号</th><th>设备名称</th><th>型号</th><th>管理编号</th><th>校准日期（有效期一年）</th><th></th></tr></thead>
  <tbody id="q_equipment">${eqRows||'<tr><td colspan="6" class="empty">暂无记录</td></tr>'}</tbody></table></div>
 </section>
 <section class="card">
  <div class="row"><h2>可靠性测试项目</h2><button class="primary push" onclick="qual.pickModule()">＋ 添加测试项目</button></div>
  <p class="muted">从该型号已入库试验中选择一个或多个试验组；同一测试项目的多批次数据将合并统计，不体现批次差异。可调整章节顺序、名称、标准、条件与结果判断；趋势图和逐颗明细可按项目勾选。</p>
  ${modules||`<div class="qEmpty">还没有测试项目。点右上角“添加测试项目”，选择已入库的试验组。</div>`}
 </section>
 <section class="card"><h2>生成历史</h2>
  ${table(['生成时间','报告编号','测试项目数',''],hist.map(r=>[esc(r.stamp),esc(r.report_no),r.modules,`<span class="qHistory"><a href="/qual-report/${esc(r.id)}">下载 Word</a><button class="remove" onclick="qual.removeHistory('${esc(r.id)}')">删除</button></span>`]))}
 </section>`;
};
