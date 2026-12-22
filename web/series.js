'use strict';
const trialTypes={auto:'自动识别',sequence:'顺序试验',time:'长时间试验',step:'阶梯试验'};
let seriesState;
function trialLabel(t){
 const labels=t.stats.map(s=>s.label),count=labels.length;
 if(t.kind==='step')return '阶梯试验 · '+t.stats.filter(s=>s.level).length+' 挡　'+labels[0]+' → '+labels.at(-1);
 if(t.kind==='time')return '长时间 · '+count+' 次　'+labels[0]+' → '+labels.at(-1);
 return count<=4?labels.join(' → '):'顺序试验 · '+count+' 次　'+labels[0]+' → '+labels.at(-1)
}
function kindSelect(){
 return `<label class="push">试验类型<select id="trialKind">${Object.entries(trialTypes).map(([k,v])=>`<option value="${k}" ${k===(g.kind||'auto')?'selected':''}>${v}</option>`).join('')}</select></label>`
}
const seriesActive=()=>['sequence','time','step'].includes(seriesState?.kind);
function trialTitle(){
 if(!seriesActive())return matrix.single?'静态测量':'前后对比';
 return {sequence:'顺序试验',time:'长时间试验',step:'阶梯试验'}[seriesState.kind]
}
function prepareSeries(kind){
 const params=a.params.filter(p=>p.param.toLowerCase()!=='contest');
 if(seriesState?.kind!==kind||seriesState?.id!==g.id){
  let metric=Math.max(0,params.findIndex(p=>/^(IR|ICES|IDSS)$/i.test(p.param)));
  seriesState={kind,id:g.id,page:'series',ref:'adj',pct:false,metric,
    all:kind==='sequence'||params.length*g.nodes.length<=12,filter:'',query:'',sort:null};
 }
 if(!seriesActive())return;
 const st=seriesState;
 st.params=params;
 if(!params[st.metric])st.metric=0;
 st.samples=new Map(a.ids.map(id=>[id,{id,first:Object.hasOwn(a.first,id)?a.first[id]:null,
  raw:new Set([id]),rows:g.nodes.map(()=>[]),values:new Map()}]));
 for(const r of a.attempts){
  const sample=st.samples.get(r.id);
  sample.rows[r.i].push(r);sample.raw.add(r.raw)
 }
 for(const r of a.comparisons){
  const values=st.samples.get(r.id).values;
  if(!values.has(r.pk))values.set(r.pk,[]);
  values.get(r.pk)[r.i]=r
 }
 st.original=new Map(a.records.map(r=>[r.rid,r.text]));
 st.confirmed=a.attempts.every(r=>r.confirmed);
 for(const s of st.samples.values()){
  s.missing=s.rows.some((rs,i)=>!rs.length&&!/后未参加|^未参加/.test(a.matrix.find(t=>t.i===i)?.cells[s.id]||''));
  s.retest=s.rows.some(rs=>rs.length>1);
  s.unpaired=s.rows.some(rs=>rs.some(r=>!r.confirmed))
 }
}
function seriesNav(){
 if(!seriesActive())return '';
 const {kind,page}=seriesState;
 const tabs=[['series',{step:'各挡读数',time:'时间趋势',sequence:'全程对比'}[kind]]];
 tabs.push(['pair','两点对比']);
 return `<div class="row trialNav"><div class="switch">${tabs.map(([id,title])=>`<button class="${id===page?'chosen':''}" onclick="openTrialPage('${id}')">${title}</button>`).join('')}</div>
 <span>${esc(g.batch||g.group)}</span>
 <div class="push row">${seriesState.confirmed?'':'<button class="link" onclick="go(1)">核对配对</button>'}
 <button onclick="go(0)">${{sequence:'调整顺序',time:'核实时长',step:'设置挡位'}[kind]}</button></div></div>`
}
function openTrialPage(page,from,to){
 seriesState.page=page;
 if(page==='pair'){
  resetView();
  if(from!=null)return load({id:g.id,base:from,end:to})
 }else if(a.base!==0||a.end!==g.nodes.length-1){
  return load({id:g.id,base:0,end:g.nodes.length-1})
 }
 render()
}
function showTrial(){
 if(!seriesActive()||seriesState.page==='pair')return showMatrix();
 showReadings()
}
function stageName(i){
 const n=g.nodes[i];
 if(seriesState.kind==='step'&&n.level)return n.level+' '+(n.unit||'单位待核');
 if(seriesState.kind==='time'){
  const hours=n.hours!=null?fmt(n.hours)+' h':n.plan!=null?'计划 '+fmt(n.plan)+' h':n.label;
  return hours+(n.rest?' · '+n.rest:'')
 }
 return n.label
}
function stageSummary(){
 return `<div class="milestones">${a.stats.map((s,i)=>{
  let missing=[...seriesState.samples.values()].filter(t=>!t.rows[i].length).length;
  return `<div><span class="stageNum">${i+1}</span><div><b>${esc(stageName(i))}</b>
    <div>${s.ids} 个编号${s.repeat?' · 追加 '+s.repeat+' 次':''}${missing?' · '+missing+' 缺测':''}
    ${s.bad.length?`<strong>${s.bad.length} 个异常</strong>`:''}</div></div>
    ${i?`<button class="link" onclick="openTrialPage('pair',${i-1},${i})" title="${esc(stageName(i-1)+' → '+stageName(i))}">对比上次</button>`:''}</div>`
 }).join('')}</div>`
}
function sampleTools(){
 const st=seriesState,items=[...st.samples.values()];
 const filters=[['','全部编号'],['first','有异常'],['retest','有重测'],['missing','有缺测'],['unpaired','待配对']];
 const count=k=>items.filter(s=>k==='first'?s.first!=null:!k||s[k]).length;
 return `<div class="row sampleSearch"><input type="search" value="${esc(st.query)}" placeholder="查找编号" aria-label="查找编号" oninput="seriesState.query=this.value;fillSeriesRows()">
 <select aria-label="筛选编号" id="sampleFilter" onchange="seriesState.filter=this.value;fillSeriesRows()">${filters.filter(([k])=>count(k)||st.filter===k).map(([k,v])=>`<option value="${k}" ${st.filter===k?'selected':''}>${v} (${count(k)})</option>`).join('')}</select></div>`
}
function seriesChange(patch){
 const box=$('seriesScroll'),offset=box?[box.scrollLeft,box.scrollTop]:[0,0];
 Object.assign(seriesState,patch);showTrial();
 if($('seriesScroll')&&patch.metric==null&&patch.all==null)$('seriesScroll').scrollTo(...offset)
}
function groupRows(active){
 const st=seriesState;
 if(st.kind==='sequence')return '';
 const metrics=active.flatMap(p=>g.nodes.map((n,i)=>{
  const readings=a.stats[i].trends[a.params.indexOf(p)];
  const changes=[...st.samples.values()].map(s=>s.values.get(p.pk)?.[i]?.[st.ref])
    .map(c=>st.pct?c?.rate:c?.d).filter(v=>v!=null);
  const mean=changes.length?changes.reduce((v,x)=>v+x,0)/changes.length:null;
  return {i,readings,changes,mean}
 }));
 const row=(label,cell)=>`<tr><th class="fixed">${label}</th>${metrics.map(m=>`<td class="${m.i?'':'line'}">${cell(m)}</td>`).join('')}<td class="result"></td></tr>`;
 return '<tbody class="groupRows">'+row('测量均值',m=>fmt(m.readings.avg)+' <span>('+m.readings.n+' 次)</span>')+
  row(st.pct?'平均变化率':'平均差值',m=>m.i?(st.pct?rate(m.mean):diff(m.mean))+' <span>('+m.changes.length+' 对)</span>':'—')+'</tbody>'
}
function showReadings(){
 const st=seriesState,{params,kind,all,metric}=st;
 const time=kind==='time',active=all?params:[params[metric]].filter(Boolean);
 const caption=p=>[p.condition,p.method!=='静态'?p.method:''].filter(Boolean).join(' · ');
 const headings=active.map((p,k)=>`<th colspan="${g.nodes.length}" class="grouphead g${k%2}"><div>${esc(p.param+(p.unit?' ('+p.unit+')':''))}</div><span>${esc(caption(p))}</span></th>`);
 const stages=active.map(p=>g.nodes.map((n,i)=>{
  const key=st.sort,arrow=key?.pk===p.pk&&key.i===i?(key.desc?' ↓':' ↑'):'';
  return `<th class="${!i?'line':''}"><button title="${esc(n.label+' · '+a.stats[i].date.slice(0,10))}　${i?'按变化排序':'按读数排序'}" onclick="seriesSort(${params.indexOf(p)},${i})">${esc(stageName(i))}${arrow}</button></th>`
 }).join('')).join('');
 const choice=`<select id="seriesParam" aria-label="参数" onchange="seriesChange({metric:+this.value,all:false,sort:null})">${params.map((p,k)=>`<option value="${k}" ${metric===k?'selected':''}>${esc(p.param+' · '+caption(p))}</option>`).join('')}</select>`;
 const switches=`<div class="switch"><button class="${st.ref==='adj'?'chosen':''}" onclick="seriesChange({ref:'adj'})">相邻变化</button><button class="${st.ref==='initial'?'chosen':''}" onclick="seriesChange({ref:'initial'})">相对初始</button></div>
 <div class="switch"><button class="${st.pct?'':'chosen'}" onclick="seriesChange({pct:false})">差值</button><button class="${st.pct?'chosen':''}" onclick="seriesChange({pct:true})">变化率</button></div>`;
 $('body').innerHTML=`<section class="compareCard trialReadings ${time?'timeView':''}">
 ${time&&params.length?timeChart(params[metric],choice):kind==='sequence'?stageSummary():''}
 <div class="row tools">${sampleTools()}${time||params.length<2?'':`<select aria-label="选择参数" onchange="seriesChange({all:this.value==='all',metric:this.value==='all'?0:+this.value,sort:null})"><option value="all">全部参数</option>${options(params.map(p=>p.param+' · '+caption(p)),all?-1:metric)}</select>`}
 ${time&&params.length>1?`<label><input type="checkbox" id="allParams" ${all?'checked':''} onchange="seriesChange({all:this.checked,sort:null})">显示全部参数</label>`:''}
 <div class="push row">${switches}</div></div>
 <div class="wideScroll" id="seriesScroll"><table class="wide seriesGrid"><thead><tr><th class="fixed" rowspan="2">编号</th>${headings.join('')}<th class="result" rowspan="2">判定</th></tr><tr>${stages}</tr></thead>${groupRows(active)}<tbody id="seriesRows"></tbody></table></div></section>`;
 fillSeriesRows()
}
function seriesSort(k,i){
 const old=seriesState.sort,pk=seriesState.params[k].pk;
 seriesChange({sort:{pk,i,desc:!(old?.i===i&&old.pk===pk&&old.desc)}})
}
function readingCell(sample,p,i,k){
 const st=seriesState,r=sample.values.get(p.pk)?.[i],cmp=r?.[st.ref],rows=sample.rows[i];
 const event=a.matrix.find(t=>t.i===i)?.cells[sample.id];
 let info=[],value='',change='',flag=r?.staticBad||cmp?.degradation==='退化超限';
 if(!r?.count){
  value=!rows.length&&!event?.endsWith('未参加')?'缺测':'—';
  info.push(rows.length?'本次没有相同条件的参数':'本次无读数')
 }else if(!r.rid){
  value='—';info.push('选用行缺项');
 }else{
  value=r.current==null?st.original.get(r.rid)||'—':fmt(r.current);
  if(r.count>1)info.push((r.selected?'手动选用':'默认选用')+'，原始行 '+r.lines);
  if(i){
   if(cmp.d!=null)change=st.pct?(cmp.rate==null?'不可计算':rate(cmp.rate)):diff(cmp.d);
   else change=cmp.reason==='配对待核实'?'待配对':'—';
   info.push(stageName(cmp.j)+' → '+stageName(i),cmp.reason||diff(cmp.d)+' '+p.unit+'　'+rate(cmp.rate));
   if(cmp.changed)info.push('前后限值不同');
   if(cmp.degradation==='退化超限')info.push('退化超限')
  }
 }
 const mixed=new Set(rows.map(x=>x.pf)).size>1;
 if(mixed)info.push('原判含 '+[...new Set(rows.map(x=>x.pf))].join(' / '));
 if(r?.excluded&&rows.length){change='';info.push('退出后的同号读数不计算变化')}
 const tag=cmp?.changed?'限值变更':mixed?'P/F 并存':r?.selected?'已选用':'';
 return `<td class="reading ${k%2?'alt':''} ${!i?'line':''} ${flag?'flag':''}" title="${esc(info.join(' · '))}">
 <span class="${r?.count?'':'noRead'}">${esc(value)}</span>${tag?`<sup>${tag==='P/F 并存'?'P/F':tag}</sup>`:''}
 ${change?`<div class="change ${cmp?.d==null?'noRead':''}">${esc(change)}</div>`:''}</td>`
}
function fillSeriesRows(){
 const st=seriesState,filter=st.filter;
 const params=st.all?st.params:[st.params[st.metric]].filter(Boolean);
 const rows=[...st.samples.values()].filter(s=>(filter==='first'?s.first!=null:!filter||s[filter])&&
   [...s.raw].some(x=>String(x).toLowerCase().includes(st.query.trim().toLowerCase())));
 if(st.sort){
  const {pk,i,desc}=st.sort;
  const val=s=>{const r=s.values.get(pk)?.[i];return i?r?.[st.ref][st.pct?'rate':'d']:r?.current};
  rows.sort((x,y)=>{let m=val(x),n=val(y);return m==null?Number(n!=null):n==null?-1:(m-n)*(desc?-1:1)})
 }
 $('seriesRows').innerHTML=rows.map(s=>{
  const failed=g.nodes.findIndex(n=>n.events[s.id]==='失效');
  const first=failed>=0?badge('失效 · '+stageName(failed)):s.first==null?'—':badge('异常 · '+stageName(s.first));
  const cells=params.map((p,k)=>g.nodes.map((n,i)=>readingCell(s,p,i,k)).join('')).join('')+`<td class="result">${first}</td>`;
  return `<tr><td class="fixed">${esc(s.id)}${s.unpaired?'<div class="pending">待配对</div>':''}</td>${cells}</tr>`
 }).join('')||'<tr><td class="empty" colspan="999">没有符合条件的编号</td></tr>'
}

function timeChart(p,choice){
 const idx=a.params.indexOf(p);
 const points=a.stats.map((s,i)=>({i,v:s.trends[idx].avg,n:s.trends[idx].n,h:s.hours}));
 const actual=points.every((t,i)=>t.h!=null&&(!i||t.h>=points[i-1].h))&&points.at(-1).h>points[0].h;
 const values=points.map(t=>t.v).filter(v=>v!=null);
 const lo=Math.min(...values),hi=Math.max(...values),span=(hi-lo)||Math.abs(lo)*.05||1;
 const min=lo-span*.12,max=hi+span*.12;
 const w=Math.max(980,points.length*86),end=w-55;
 const x=t=>86+(end-86)*(actual?(t.h-points[0].h)/(points.at(-1).h-points[0].h):t.i/(points.length-1));
 const y=v=>22+(max-v)/(max-min)*100;
 let elements=[];
 if(values.length){
  for(let k=0;k<3;k++){
   let v=lo+(hi-lo)*k/2;
   elements.push(`<path d="M86 ${y(v)}H${end}" stroke="#d9e5ec" stroke-dasharray="4 4"/><text x="76" y="${y(v)+4}" text-anchor="end">${esc(fmt(v))}</text>`);
   if(lo===hi)break
  }
  let last=[-100,-100,-100];
  for(const t of points){
   const pre=points[t.i-1],cx=x(t);
   if(t.v!=null&&pre?.v!=null)elements.push(`<line x1="${x(pre)}" y1="${y(pre.v)}" x2="${cx}" y2="${y(t.v)}" stroke="#0b8480" stroke-width="2.3"/>`);
   const label=actual?fmt(t.h)+' h':String(t.i+1);
   const r=last.findIndex(left=>cx-left>Math.max(label.length*7,36));
   if(r>=0&&(!actual||t.h!==pre?.h)){
    last[r]=cx;
    elements.push(`<text x="${cx}" y="${143+r*15}">${esc(label)}</text>`)
   }
   const details=stageName(t.i)+' · '+(t.v==null?'无可用读数':fmt(t.v)+' '+p.unit)+' · '+t.n+' 次有效测量';
   elements.push(t.v==null?`<text fill="#9e621d" x="${cx}" y="80"><title>${esc(details)}</title>缺</text>`:
    `<circle cx="${cx}" cy="${y(t.v)}" r="4.6" stroke="#fff" stroke-width="1.5" fill="#087b78"><title>${esc(details)}</title></circle>`)
  }
 }
 const ys=values.length?`<div class="plot"><svg viewBox="0 0 ${w} 178" role="img" aria-label="${esc(p.param)} 时间趋势" style="min-width:${w*.88}px">${elements.join('')}</svg></div>`:'<p class="muted">没有可用于绘图的读数</p>';
 return `<div class="timeChart"><div class="row">${choice}
 <span>全部测量均值</span> <b>${esc(p.unit)}</b><span class="push">${actual?'实际累计时长 (h)':'按测量顺序 · 实际时长待核'}</span></div>${ys}</div>`
}
