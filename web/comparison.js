'use strict';
let matrix,relative=false,sortBy=-1,order=-1,onlyFlags=false,findID='';
function resetView(){relative=false;sortBy=-1;order=-1;onlyFlags=false;findID=''}
function canQuickImport(){
 return files.length===2&&parts.length===2&&choice.length===1&&!err.length&&
  parts.every(t=>!t.duplicate&&!t.level&&!t.info.mixed&&t.rows.every(r=>r.raw)&&t.direction!=='待确认')
}
function matchIDs(l,r){
 // 只提出一对一候选。不同前缀时先核对两端唯一性，工程师明确确认才写入。
 const suffix=s=>s.match(/\d+$/)?.[0];
 const index=arr=>{
  const result=new Map();
  for(const id of arr){
   const key=suffix(id);
   if(key)result.set(key,result.has(key)?null:id)
  }
  return result
 };
 const left=new Set(l),right=new Set(r),before=index(l),after=index(r);
 const pairs=[];
 for(const id of l){
  let post=right.has(id)?id:undefined;
  if(!post&&before.get(suffix(id))===id){
   const candidate=after.get(suffix(id));
   if(candidate&&!left.has(candidate))post=candidate
  }
  if(post)pairs.push([id,post])
 }
 return pairs
}
function quickReview(i,j){
 const x=parts[i],y=parts[j],pairs=matchIDs(x.ids,y.ids);
 const mapped=pairs.some(([u,v])=>u!==v);
 const sample=(p,t,k)=>`<div class="source"><div class="row"><span class="tag">${t}</span><b>${esc(p.label)}</b></div>
 <div class="fileName">${esc(p.path)}</div><div class="row">${esc(p.date)}　${p.ids.length} 个编号 ${p.retests?' · 重测 '+p.retests+' 次':''}
 <button class="link push" onclick="block(${k})">查看原表</button></div></div>`;
 const note=[...new Set([...(x.device!==y.device?['两次仪器程序不同']:[]),...x.warnings,...y.warnings])];
 $('preview').innerHTML=`<section class="card quick"><div class="row"><h2>${esc(x.info.model)}${x.info.batch?'　批次 '+esc(x.info.batch):''}　前后测</h2><button class="push link" onclick="advancedReview()">调整归属或追加试验</button></div>
 <div class="sources">${sample(x,'前测',i)}<button onclick="quickReview(${j},${i})" aria-label="互换前后测">⇄ 互换</button>${sample(y,'后测',j)}</div>
 ${note.length?'<p>'+note.map(badge).join(' ')+'</p>':''}
 <details ${mapped||pairs.length<Math.max(x.ids.length,y.ids.length)?'open':''}><summary>${pairs.length} 对候选　${mapped?'编号有变化':pairs.length?'编号相同':'需手动配对'}　${x.ids.length>pairs.length?'仅前测 '+(x.ids.length-pairs.length):''}　${y.ids.length>pairs.length?'仅后测 '+(y.ids.length-pairs.length):''}</summary>
 <div class="chips">${pairs.map(([u,v])=>'<span>'+esc(u)+' → '+esc(v)+'</span>').join('')}${x.ids.filter(s=>!pairs.some(p=>p[0]===s)).map(s=>badge('仅前测 '+s)).join('')}${y.ids.filter(s=>!pairs.some(p=>p[1]===s)).map(s=>badge('仅后测 '+s)).join('')}</div></details>
 <div class="row actions">${pairs.length?`<button class="primary" onclick="quickSave(this,${i},${j},true)">确认 ${pairs.length} 对并查看对比</button>`:''}
 <button onclick="quickSave(this,${i},${j},false)">先导入，稍后配对</button></div></section>`
}
async function quickSave(btn,i,j,confirmed){
 if(parts[i].include?.length||parts[j].include?.length){advancedReview();return alert('已指定部分编号，请在分组页面核对范围。')}
 const p=parts[i],q=parts[j],pairs=matchIDs(p.ids,q.ids);
 const mappings=[Object.fromEntries(pairs.map(([x])=>[x,x])),Object.fromEntries(pairs.map(([x,y])=>[y,x]))];
 const task=p.info.model+' 认证',batch=p.info.batch;
 let n=1,group=batch||'组 1';
 while(groups.some(t=>t.task===task&&t.group===group)){n++;group=batch?batch+' ('+n+')':'组 '+n}
 const cfg={task,batch,group,model:p.info.model,status:batch?'已知':statuses[0],origin:batch?'文件名候选经确认':'原始资料未记录',confirm:confirmed,
 reason:confirmed?'已核实前后测编号 '+pairs.map(t=>t.join('→')).join('，'):'仅导入，未确认配对',
 items:[i,j].map((index,k)=>{const x=parts[index];return {index,sha:x.sha,label:x.label==='待核实'?(k?'后测':'前测'):x.label,
 direction:x.direction,template:x.template,columns:x.columns,reuse:x.reuse,mapping:confirmed?mappings[k]:undefined}})};
 const fd=form();fd.append('config',JSON.stringify(cfg));btn.disabled=true;
 try{const t=await api('import',fd);await refresh();await openGroup(groups.findIndex(x=>x.id===t.id))}finally{btn.disabled=false}
}
function showMatrix(){
 const s=matrix.single,items=matrix.rows,paired=items.filter(r=>r.paired).length;
 const timed=seriesState?.kind==='time',elapsed=timed&&matrix.before.hours!=null&&matrix.after.hours!=null?matrix.after.hours-matrix.before.hours:null;
 const node=(key,label,i)=>g.nodes.length===2?'<strong>'+esc(a.stats[i].label)+'　'+esc(a.stats[i].date.slice(0,10))+'</strong>':`<label>${label}<select id="${key}" onchange="switchNode('${key}')">${options(g.nodes.map((n,z)=>n.label+'　'+a.stats[z].date.slice(0,10)),i)}</select></label>`;
 const heading=(c,k)=>`<th colspan="${s?1:3}" class="grouphead g${k%2}"><div>${esc(c.title)}${c.unit?' ('+esc(c.unit)+')':''}</div><span>${esc(c.caption)}</span></th>`;
 const unit=(c,k)=>s?'':`<th class="line">前测</th><th>后测</th><th class="delta"><button class="link" onclick="sortDelta(${k})">${relative?'变化率':'差值'} ${sortBy===k?(order>0?'↑':'↓'):'↕'}</button></th>`;
 $('body').innerHTML=`<section class="compareCard">
 <div class="row range">${g.nodes.length>1?node('base','前测',a.base)+'<span>→</span>'+node('end','后测',a.end):esc(matrix.after.label+'　'+matrix.after.date)}
 <span class="push meta">${timed?(elapsed==null?'实际时长待核':'实际跨度 '+fmt(elapsed)+' h'):esc(g.batch||g.group)}</span></div>
 <div class="row tools"><b>${!s&&items.length===paired?'已配对 '+paired+' 颗':items.length+' 个编号'}</b>${s||items.length===paired?'':`<span>已配对 ${paired}</span>`}
 ${!s&&items.some(t=>t.status.includes('待配对')||t.status.includes('仅'))?'<button class="link" onclick="go(1)">核对配对</button>':''}
 ${items.some(r=>r.pending)?`<label><input type="checkbox" ${onlyFlags?'checked':''} onchange="onlyFlags=this.checked;fillTable()">只看异常和待核</label>`:''}
 <div class="push row"><input type="search" placeholder="查找编号" aria-label="查找编号" value="${esc(findID)}" oninput="findID=this.value;fillTable()">
 ${s?'':`<div class="switch"><button class="${!relative?'chosen':''}" onclick="setRate(false)">差值</button><button class="${relative?'chosen':''}" onclick="setRate(true)">变化率</button></div>`}</div></div>
 <div class="wideScroll"><table class="wide"><thead><tr><th rowspan="${s?1:2}" class="fixed">编号</th>${matrix.columns.map(heading).join('')}<th class="result" rowspan="${s?1:2}">静态判定</th></tr>
 ${s?'':'<tr>'+matrix.columns.map(unit).join('')+'</tr>'}</thead><tbody id="wideRows"></tbody></table></div></section>`;
 fillTable()
}
function switchNode(key){
 let l=+$('base').value,r=+$('end').value;
 if(l>=r){
  if(key==='base'){l=Math.min(l,g.nodes.length-2);r=l+1}else{r=Math.max(r,1);l=r-1}
 }
 resetView();load({id:g.id,base:l,end:r})
}
function setRate(flag){relative=flag;showMatrix()}
function sortDelta(k){order=sortBy===k?-order:-1;sortBy=k;showMatrix()}
function fillTable(){
 let items=matrix.rows.filter(r=>(!onlyFlags||r.pending)&&[r.id,...r.raw.flat()].some(s=>s.toLowerCase().includes(findID.toLowerCase())));
 const metric=x=>x?.[relative?'rate':'delta'];
 if(sortBy>=0)items.sort((r,s)=>{let m=metric(r.values[sortBy]),n=metric(s.values[sortBy]);return m==null?Number(n!=null):n==null?-1:(m-n)*order});
 const display=v=>typeof v==='string'?esc(v):fmt(v);
 const cell=(x,k)=>{
  let compare=metric(x),msg=x.reason||(relative&&compare==null?'变化率不可计算':'');
  return (matrix.single?'':`<td class="line ${x.marked[0]?'flag':''}">${display(x.before)}</td>`)+
   `<td class="${x.marked[1]?'flag':''}">${display(x.after)}</td>`+
   (matrix.single?'':`<td class="delta tint${k%2}" title="${esc(msg)}">${relative?rate(compare):diff(compare)}</td>`)
 };
 $('wideRows').innerHTML=items.map(r=>`<tr><td class="fixed">${esc(r.id)}</td>
 ${r.values.map(cell).join('')}<td class="result"><span class="badge ${r.alert?'danger':r.pending?'warn':'ok'}">${esc(r.status)}</span></td></tr>`).join('')||`<tr><td colspan="${matrix.columns.length*3+2}" class="empty">没有符合条件的编号</td></tr>`
}
async function exportWide(){
 const el=$('wideExport');el.disabled=true;el.textContent='正在导出…';
 const fullSeries=seriesActive()&&seriesState.page!=='pair';
 const data={id:g.id,v:g.v,base:fullSeries?0:a.base,end:fullSeries?g.nodes.length-1:a.end,view:fullSeries?'auto':'pair'};
 data.ref=fullSeries?seriesState.ref:'ref';data.pct=fullSeries?seriesState.pct:relative;
 try{
 const link=document.createElement('a');
 link.download=(g.model+'-'+groupLabel(g)+'-'+(fullSeries?trialTitle():matrix.after.label+(matrix.single?'静态测量':'前后对比'))).replace(/[\\/:*?"<>|]/g,'_')+'.xlsx';
 const r=await api('report',data);
 link.href=r.url;link.click();
 if(g?.id===data.id&&r.reports){reports=r.reports;if(tab==='报告历史')report()}
 }finally{el.disabled=false;el.textContent='导出 Excel'}
}
