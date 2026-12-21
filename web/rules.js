'use strict';
const specChoices=['沿用原表','≤','≥','<','>'];
const driftChoices=['不限','增幅','降幅','绝对变化率'];
function rules(){
 const params=a.params.filter(p=>p.param.toLowerCase()!=='contest'&&p.unit);
 const direct=new Map(g.rules.filter(r=>r.key).map(r=>[r.key,r]));
 const prior=g.rules.filter(r=>!r.key||!params.some(p=>p.pk===r.key));
 const rows=params.map((p,i)=>{
  const rule=direct.get(p.pk)||{};
  const bounds=new Set(a.records.filter(r=>r.pk===p.pk).map(r=>{
   if(r.direction==='待确认')return '方向待核';
   return [r.lo==null?'':(r.lop||'下限 ')+fmt(r.lo),r.hi==null?'':(r.hop||'上限 ')+fmt(r.hi)].filter(Boolean).join('，')||'未设置'
  }));
  const input=(k,v,attr='')=>`<input id="${k}${i}" type="number" step="any" value="${esc(v)}" ${attr}>`;
  const limit=`<select id="spec${i}" aria-label="${esc(p.param)} 规格" onchange="ruleFields(${i})">${opt(specChoices,rule.spec)}</select> ${input('limit',rule.limit)} ${esc(p.unit)}`;
  const drift=`<select id="direction${i}" aria-label="${esc(p.param)} 变化" onchange="ruleFields(${i})">${opt(driftChoices,rule.direction)}</select> <span id="percent${i}">≤ ${input('pct',rule.pct,'min="0"')} %</span>`;
  return [`<b>${esc(p.param)}</b><br>${esc(p.condition)}`,esc([...bounds].join(' / '))+' '+esc(p.unit),limit,...(g.nodes.length>1?[drift]:[])]
 });
 const accept=g.accept;
 const legacy=prior.map((r,i)=>`<p>${esc([r.param,r.condition,r.node?g.nodes.find(n=>n.id===r.node)?.label:'全部阶段',r.spec?r.spec+r.limit+r.unit:'',r.op?r.direction+r.op+r.pct+'%':'',r.source].filter(Boolean).join(' · '))} <label><input type="checkbox" id="dropRule${i}">移除</label></p>`).join('');
 const fileRules=g.nodes.flatMap(n=>n.parts.flatMap(p=>p.rules||[]));
 $('body').innerHTML=`<form id="criteria" class="card">
 <div class="row"><h2>静态参数判据</h2><button class="primary push" type="submit">保存判据</button></div>
 ${table(['参数 / 条件','原表限值','规格要求',...(g.nodes.length>1?['相对初测允许变化']:[])],rows)}
 ${fileRules.length?`<p>文件自带判据　${esc([...new Set(fileRules.map(r=>r.raw))].join(' / '))}</p>`:''}
 ${legacy?`<details open><summary>已有自定义判据</summary>${legacy}</details>`:''}
 <details ${accept.required?'open':''}><summary>整项接收规则${accept.required?' · 已启用':''}</summary>
 <p><label><input type="checkbox" id="accept" ${accept.required?'checked':''} onchange="$('policy').hidden=!this.checked">按必测项和允许失效数判定整项</label></p>
 <div id="policy" ${accept.required?'':'hidden'}><div class="row">必测项 ${params.map((p,i)=>`<label><input type="checkbox" id="need${i}" ${accept.required?.includes(p.pk)?'checked':''}>${esc(p.param+' '+p.condition)}</label>`).join('')}</div>
 <p></p><div class="row">${field('允许失效数','allowed',accept.allowed??0,'number')}缺测<select id="miss">${opt(['待判定','失败'],accept.missing)}</select>
 <label><input type="checkbox" id="needDeg" ${accept.degradation?'checked':''}>同时检查变化率</label></div></div></details>
 ${a.records.some(r=>/^(mR|KR)/.test(r.originalUnit))||g.ohm?`<label><input id="ohm" type="checkbox" ${g.ohm?'checked':''}>确认 mR 代表 mΩ、KR 代表 kΩ</label>`:''}
 <div class="row actions"><label>依据<input id="ruleSource" placeholder="可填规格书或试验要求" value="${esc(accept.source||[...direct.values()][0]?.source||'')}"></label>
 <span id="ruleError" role="alert"></span></div></form>`;
 params.forEach((p,i)=>ruleFields(i));
 $('criteria').onsubmit=async e=>{
  e.preventDefault();
  const source=$('ruleSource').value.trim()||'工程师手动设置',version='v'+g.v;
  const list=prior.filter((r,i)=>!$('dropRule'+i).checked);
  const warn=message=>$('ruleError').textContent=message;
  for(const [i,p] of params.entries()){
   const spec=$('spec'+i),dir=$('direction'+i);
   if(!spec.selectedIndex&&!dir?.selectedIndex)continue;
   if(list.some(r=>r.key?r.key===p.pk:r.param===p.param&&(!r.condition||r.condition===p.condition)&&(!r.method||r.method===p.method)))return warn('请先勾选移除 '+p.param+' 的重叠判据');
   if(dir?.selectedIndex&&fileRules.some(r=>r.param===p.param))return warn(p.param+' 已有文件变化率判据，不能重复设置');
   const r={key:p.pk,param:p.param,condition:p.condition,method:p.method,unit:p.unit,source,version};
   if(spec.selectedIndex)Object.assign(r,{spec:spec.value,limit:+$('limit'+i).value});
   if(dir?.selectedIndex)Object.assign(r,{direction:dir.value,op:'≤',pct:+$('pct'+i).value,ref:g.nodes[0].id,reference:'初始'});
   list.push(r)
  }
  const policy={};
  if($('accept').checked){
   const required=params.filter((p,i)=>$('need'+i).checked).map(p=>p.pk);
   const allowed=$('allowed').valueAsNumber;
   if(!required.length)return warn('请勾选必测参数');
   if(!Number.isInteger(allowed)||allowed<0)return warn('允许失效数应为非负整数');
   Object.assign(policy,{required,allowed,source,missing:$('miss').value,degradation:$('needDeg').checked})
  }
  if(await edit('判据',{rules:list,accept:policy,ohm:$('ohm')?.checked||false},source))go()
 }
}
function ruleFields(i){
 const hasSpec=!!$('spec'+i).selectedIndex,hasPct=!!$('direction'+i)?.selectedIndex;
 $('limit'+i).disabled=$('limit'+i).hidden=!hasSpec;$('limit'+i).required=hasSpec;
 if($('percent'+i)){$('pct'+i).disabled=$('percent'+i).hidden=!hasPct;$('pct'+i).required=hasPct}
}
