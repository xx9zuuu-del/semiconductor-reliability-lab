"""分析层不依赖存储或界面。Decimal 计算后再转换为显示数。"""
from decimal import Decimal as D
from math import isfinite
from collections import defaultdict, Counter
import re, json, operator

UNITS={'V':('V',1),'mV':('V','0.001'),'A':('A',1),'mA':('A','0.001'),
       'µA':('A','0.000001'),'nA':('A','0.000000001'),'Ω':('Ω',1),'mΩ':('Ω','0.001'),'kΩ':('Ω',1000)}
OPS={'≤':operator.le,'<':operator.lt,'≥':operator.ge,'>':operator.gt}
NONE='原文件未给出对应判据'


def read(raw, resistance=False):
    s=raw.strip().lstrip('*').strip().replace('μ','µ').replace('uA','µA').replace('<=','≤').replace('>=','≥')
    m=re.fullmatch(r'([<>≤≥]?)\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d{1,3})?)\s*(.*)',s)
    if not m:
        state=('空值' if not s else '未测' if s in ('-','未测','N/A') else
               '超量程' if s.upper() in ('OL','OVER','OVR','O.L','超量程') else
               '仪器错误' if re.search('err|错误',s,re.I) else '文本')
        return None,'','',state
    op,num,u=m.groups()
    if resistance and u in ('mR\ue6b8','mR','KR'):
        u='kΩ' if u=='KR' else 'mΩ'
    if u not in UNITS:
        return None,u,op,'单位待核'
    if abs(D(num))>D('1e100') or 0<abs(D(num))<D('1e-100'):
        return None,u,op,'超量程'
    return D(num),u,op,('不等式' if op else '数值')


def convert(num,u,target):
    if num is not None and u in UNITS and target in UNITS and UNITS[u][0]==UNITS[target][0]:
        return num*D(UNITS[u][1])/D(UNITS[target][1])


def judge(v,lo,hi,lop='',hop='',invalid=''):
    if invalid: return invalid
    if v is None: return '不可判'
    if lo is None and hi is None: return '未给限值'
    if (lo is not None and (lo>v or (lo==v and lop=='>'))) or (hi is not None and (hi<v or (hi==v and hop=='<'))):
        return '超规'
    if (lo==v and not lop) or (hi==v and not hop): return '边界待核'
    return '符合'


def delta(a,b,absolute=False,epsilon=0):
    if a is None or b is None: return None,None
    base=abs(a) if absolute else a
    return b-a,(b-a)/base if base>D(str(epsilon)) else None


def number(v):
    if not isinstance(v,D):return v
    result=float(v)
    if not isfinite(result) or (v and not result):
        raise ValueError('测量值或变化率超出可表示范围，请核对单位和指数')
    return result


def clean(x):
    if isinstance(x,dict):return {k:clean(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)):return [clean(v) for v in x]
    return number(x)


def match_rule(g,n,param,cond,method,pk):
    found=[r for r in g.get('rules',[]) if r['param']==param and (not r.get('key') or r['key']==pk) and
           all(not r.get(k) or r[k]==v for k,v in [('node',n['id']),('project',n['label']),
               ('model',g['model']),('condition',cond),('method',method)])]
    return found[0] if len(found)==1 else {'conflict':True} if found else {}


def signature(c):
    cond=' / '.join(a[1] for a in c['cond'])
    return c['name'],cond,c['method']


def candidates(ids, keys):
    """只预填双侧均唯一的后缀。编号按文本处理，保留前导零。"""
    def suffix(s):
        m=re.search(r'\d+$',s)
        return m[0] if m and not s.startswith('@行') else None
    base=set(ids)
    by_suffix=defaultdict(list)
    for s in ids:
        if suffix(s):by_suffix[suffix(s)].append(s)
    counts=Counter(suffix(s) for s in keys)
    result={}
    for s in keys:
        key=suffix(s)
        if s.startswith('@行'):result[s]=[]
        elif s in base:result[s]=[s]
        else:result[s]=by_suffix[key] if key and counts[key]==1 else []
    return result


def candidate(ids, key):
    return candidates(ids,[key])[key]


def pending_labels(nodes):
    """未核实的局部编号不能借用已确认实物的读数、重测选择或失效记录。"""
    linked={s for n in nodes for s in n['links'].values()}
    raw={r['id'] for n in nodes for p in n['parts'] for r in p['rows']}
    used=linked|raw
    labels={}
    for s in sorted(linked & raw):
        name=s+'（待配对）'
        while name in used:name+='*'
        labels[s]=name
        used.add(name)
    return labels


def column_unit(part,j,ohm):
    """仅为无单位的空值、OL 等定位所属列，不给无单位数字补值。"""
    units={}
    for r in part['rows']:
        unit=read(r['cells'][j],ohm)[1]
        if unit in UNITS:units.setdefault(UNITS[unit][0],unit)
    if not units:
        for raw in part['cols'][j]['limits']:
            unit=read(raw,ohm)[1]
            if unit in UNITS:units.setdefault(UNITS[unit][0],unit)
    return next(iter(units.values())) if len(units)==1 else ''


def facts(g):
    records=[]; groups=defaultdict(list); units={}; params={}; attempts=[]; ids={}
    pending=pending_labels(g['nodes'])
    for i,n in enumerate(g['nodes']):
        for part in n['parts']:
            duplicates=Counter(signature(c) for c in part['cols'])
            hints={}
            bounds={}
            for r in part['rows']:
                key=part['uid']+'-'+str(r['line'])
                sid=n['links'].get(r['id'])
                label=sid or (n['id']+r['id'] if not r['raw'] else pending.get(r['id'],r['id']))
                ids[label]=None
                attempt=dict(i=i,id=label,raw=r['raw'],local=r['id'],confirmed=bool(sid),
                  physical=g['samples'].get(sid,''),key=key,pf=r['pf'],line=r['line'],file=part['path'],
                  sha=part['sha'],sheet=part['sheet'],block=part['block'],date=part['date'],device=part['device'])
                attempts.append(attempt)
                for j,(c,raw) in enumerate(zip(part['cols'],r['cells'])):
                    param,cond,method=signature(c)
                    val,u,op,state=read(raw,g['ohm'])
                    if not u and param.lower()!='contest':
                        if j not in hints:hints[j]=column_unit(part,j,g['ohm'])
                        u=hints[j]
                    unique=duplicates[signature(c)]==1
                    sig=(param,cond,method,UNITS.get(u,(u,))[0],'' if unique else part['uid']+c['x'])
                    pk=json.dumps(sig,ensure_ascii=False)
                    unit=units.setdefault(pk,u)
                    value=convert(val,u,unit) if not op else None
                    params[pk]=dict(pk=pk,param=param,condition=cond,method=method,unit=unit)
                    hi,lo=c['limits'] if part['direction']!='下限优先' else c['limits'][::-1]
                    if (j,unit) not in bounds:
                        def bound(t):
                            x,src,cmp,_=read(t,g['ohm'])
                            return convert(x,src,unit),cmp
                        bounds[j,unit]=bound(lo),bound(hi)
                    (low,lop),(high,hop)=bounds[j,unit]
                    problem=''
                    if part['direction']=='待确认':problem='方向待核'
                    elif ((lo not in ('','-') and low is None) or (hi not in ('','-') and high is None) or
                          (low is not None and high is not None and low>high) or lop in ('<','≤') or hop in ('>','≥')):
                        problem='规则冲突'
                    if state!='数值':problem=state
                    calculated=judge(value,low,high,lop,hop,problem)
                    rule=match_rule(g,n,param,cond,method,pk)
                    file_rules=[x for x in part.get('rules',[]) if x.get('param')==param]
                    if file_rules:
                        if len(file_rules)>1 or rule.get('op') or sum(c['name']==param for c in part['cols'])>1:
                            rule={**rule,'driftConflict':True}
                        else:
                            fr=file_rules[0]
                            ref=0 if fr['reference']=='初始' else i-1
                            rule={**rule,**fr,'ref':g['nodes'][ref]['id'],'source':'仪器文件行 '+str(fr['line'])}
                    spec=calculated
                    if rule.get('conflict'): spec='规则冲突'
                    elif rule.get('spec'):
                        v=convert(value,unit,rule['unit'])
                        spec=('不可比' if v is None else '符合' if OPS[rule['spec']](v,D(str(rule['limit']))) else '超规')
                    star=raw.startswith('*')
                    excess=max(D(0),low-value if low is not None else 0,value-high if high is not None else 0) if calculated=='超规' else None
                    issue=('星号与复算不符' if calculated in ('符合','超规') and star!=(calculated=='超规') else
                           '原判 P 与复算冲突' if r['pf']=='P' and calculated=='超规' else '')
                    rec=dict(**attempt, **params[pk],cell=c['x']+str(r['line']),x=c['x'],text=raw,star=star,
                       val=val,originalUnit=u,v=value,state=state,lo=low,hi=high,lop=lop,hop=hop,
                       source='/'.join(c['loc']),limits=c['limits'],test=c['cond'],direction=part['direction'],
                       result=calculated,spec=spec,excess=excess,rule=rule,issue=issue,unique=unique,
                       rid=key+c['x'],bad=star or raw.upper() in ('F','*F') or spec=='超规')
                    groups[i,label,pk].append(rec)
                    records.append(rec)
    return records,groups,list(params.values()),attempts,list(ids)


def event_table(nodes,ids,attempts):
    dead=set();out=set();matrix=[]
    seen={(a['i'],a['id']) for a in attempts if a['confirmed']}
    for i,n in enumerate(nodes):
        if not n['level'] and not n['events'] and not dead and not out:continue
        start=len(ids)-len(dead)-len(out)
        count=fail=withdraw=pending=0
        cells={}
        for s in ids:
            status=n['events'].get(s,'待定' if (i,s) in seen else '参与待核')
            if s in dead:status='失效后未参加'
            elif s in out:status='撤样后未参加'
            elif status in ('通过','失效','通过后撤样','主动撤样','参加缺测','待定'):
                count+=1
                if status=='失效':
                    dead.add(s);fail+=1
                if status in ('主动撤样','通过后撤样'):out.add(s);withdraw+=1
                if status in ('待定','参加缺测'): pending+=1
            elif status=='参与待核':pending+=1
            cells[s]=status
        matrix.append(dict(i=i,label=n['label'],level=n['level'],unit=n['unit'],start=start,joined=count,
                           fail=fail,dead=len(dead),withdraw=withdraw,out=len(out),pending=pending,
                           remaining=len(ids)-len(dead)-len(out),total=len(ids),cells=cells))
    return matrix


def default_keys(nodes,attempts):
    """同一阶段、同一实物的多条源行：优先原判 P，其次 *P，最后按导入顺序取首次。"""
    order={p['uid']:i for n in nodes for i,p in enumerate(n['parts'])}
    def rank(t):
        pf=str(t.get('pf') or '').strip().upper()
        return 0 if pf=='P' else 1 if pf=='*P' else 2
    best={}
    for t in sorted(attempts,key=lambda t:(order[t['key'].rsplit('-',1)[0]],t['line'])):
        k=(t['i'],t['id'])
        if k not in best or rank(t)<rank(best[k]):
            best[k]=t
    return {k:t['key'] for k,t in best.items()}


def representatives(nodes,attempts,groups):
    # 同一次测量的各列必须来自同一行。默认优先原判 P，手动选用优先。
    defaults=default_keys(nodes,attempts)
    chosen={}
    for (i,s,pk),rows in groups.items():
        key=nodes[i]['pick'].get(s,defaults[i,s])
        for r in rows:
            if r['key']==key:
                chosen[i,s,pk]=r
                break
    return chosen


def degrade(rule,a,b,rate,ref):
    if rule.get('conflict') or rule.get('driftConflict'):return '规则冲突'
    if not rule.get('op'):return NONE
    if rule.get('ref') and rule['ref']!=ref:return '不适用'
    if rate is None:return '不可计算'
    d={'增幅':rate,'降幅':-rate,'绝对变化率':abs(rate)}[rule['direction']]
    return '通过' if OPS[rule['op']](d*100,D(str(rule['pct']))) else '退化超限'


def analyze(g,base=0,end=None,*,summary=False):
    nodes=g['nodes'];end=len(nodes)-1 if end is None else end
    if not 0<=base<=end<len(nodes):raise ValueError('参照节点须在当前节点之前')
    records,groups,params,attempts,ids=facts(g)
    chosen=representatives(nodes,attempts,groups)
    confirmed={t['id'] for t in attempts if t['confirmed']}
    formal=[s for s in ids if s in confirmed and s in g['samples']]
    by_stage=defaultdict(list)
    measures=defaultdict(list)
    values=defaultdict(list)
    signatures=defaultdict(set)
    for t in attempts:by_stage[t['i']].append(t)
    for r in records:
        measures[r['i']].append(r)
        signatures[r['id']].add(r['pk'])
        if r['v'] is not None:values[r['i'],r['pk']].append(r['v'])
    by_sample={s:[p for p in params if p['pk'] in signatures[s]] for s in ids}
    matrix=event_table(nodes,formal,attempts)
    # 同号在退出后又出现时保留原始证据，暂停该读数的实物比较。
    skipped={(t['i'],s):status for t in matrix for s,status in t['cells'].items()
             if status.endswith('未参加') or status=='参加缺测'}
    comparisons=[];stats=[];observed={}; pernode=[]
    for i,n in enumerate(nodes):
        rows=by_stage[i]
        bad={a['id'] for a in rows if 'F' in a['pf'].upper()} | {r['id'] for r in measures[i] if r['bad']}
        bad.update(s for s,e in n['events'].items() if e=='失效')
        for s in bad:observed.setdefault(s,i)
        local={a['local'] for a in rows}
        buckets=defaultdict(set)
        for a in rows:buckets[a['local']].add(a['pf'])
        stats.append(dict(i=i,label=n['label'],date=n['parts'][0]['date'],ids=len(local),confirmed=len(n['links']),
             total=len(rows),repeat=len(rows)-len(local),p=sum(a['pf'].upper() in ('P','*P') for a in rows),
             f=sum('F' in a['pf'].upper() for a in rows),bad=sorted(bad),mixed=[s for s,p in buckets.items() if len(p)>1],
             plan=n['plan'],hours=n['hours'],rest=n.get('rest',''),level=n['level'],unit=n['unit'],paired=0))
        start=len(comparisons)
        for s in ids:
            for p in by_sample[s]:
                pk=p['pk']; rs=groups.get((i,s,pk),[])
                cur=chosen.get((i,s,pk))
                readings=[r['v'] for r in rs if r['v'] is not None]
                item=dict(**p,i=i,id=s,current=cur['v'] if cur else None,rid=cur['rid'] if cur else '',
                          span=' ~ '.join(str(x.normalize()) for x in (min(readings),max(readings))) if len(rs)>1 and readings else '',
                          lines=','.join(str(r['line']) for r in rs),count=len(rs),
                          spec=cur['spec'] if cur else '选用行缺项' if rs else '缺测',
                          bad=any(r['bad'] for r in rs),staticBad=any(r['bad'] for r in rs),selected=n['pick'].get(s,''),
                          limit=cur['limits'] if cur else [],time=n['hours'],excluded=skipped.get((i,s),''))
                for key,j in [('adj',i-1),('initial',0),('ref',base)]:
                    old=chosen.get((j,s,pk)) if 0<=j<i else None
                    reason=('不适用' if i<=j or j<0 else '当前缺测或条件不同' if not rs else
                            '缺少参照或条件不同' if (j,s,pk) not in groups else
                            skipped[i,s] if (i,s) in skipped else skipped[j,s] if (j,s) in skipped else
                            '选用行缺项' if not cur or not old else '配对待核实' if not(cur['confirmed'] and old['confirmed']) else
                            '重复列待核' if not(cur['unique'] and old['unique']) else '读数不可比' if None in (cur['v'],old['v']) else '')
                    rule=cur['rule'] if cur else {}
                    a=old['v'] if old else None
                    d,rate=delta(a,item['current'],rule.get('absolute'),rule.get('epsilon',0)) if not reason else (None,None)
                    item[key]=dict(j=j,v=a,d=d,rate=rate,reason=reason,rid=old['rid'] if old else '',
                        changed=bool(old and cur and (old['limits'],old['direction'])!=(cur['limits'],cur['direction'])),
                        elapsed=n['hours']-nodes[j]['hours'] if old and n['hours'] is not None and nodes[j]['hours'] is not None else None,
                        degradation=degrade(rule,a,item['current'],rate,nodes[j]['id'] if j>=0 else ''),
                        prior=old['spec'] if old else '')
                compare=item['ref']
                item['finding']=('前测已超规' if compare['prior']=='超规' and not compare['reason'] else
                    '新增超规' if item['spec']=='超规' and compare['prior']=='符合' and not compare['reason'] else
                    '规格内退化超限' if compare['degradation']=='退化超限' and item['spec']=='符合' else
                    '有异常证据' if item['bad'] else compare['reason'])
                if any(item[k]['degradation']=='退化超限' for k in ('adj','ref','initial')):
                    item['bad']=True
                    if s not in stats[-1]['bad']:stats[-1]['bad'].append(s)
                    observed.setdefault(s,i)
                comparisons.append(item)
        here=comparisons[start:]
        stats[-1]['paired']=len({r['id'] for r in here if r['adj']['d'] is not None})
        trends=[]
        for p in params:
            vals=values[i,p['pk']]
            paired=[r['adj']['d'] for r in here if r['pk']==p['pk'] and r['adj']['d'] is not None]
            trends.append(dict(pk=p['pk'],n=len(vals),avg=sum(vals)/len(vals) if vals else None,
                    paired=len(paired),change=sum(paired)/len(paired) if paired else None))
        stats[-1]['trends']=trends
        pernode.append(aggregate(g,n,here,formal,rows))
    accept=g.get('accept',{})
    failures=set().union(*(set(t['failed']) for t in pernode))
    conclusion=NONE
    if accept:
        conclusion=('不通过' if len(failures)>accept['allowed'] else
                    '待判定' if any(t['result']=='待判定' for t in pernode) else '通过')
    elif any('required' in r for n in nodes for p in n['parts'] for r in p.get('rules',[])):
        conclusion='原文件有接收条件，待确认范围'
    if summary:
        # 首页仅需末测和初始配对结果，避免深拷贝全部原始行和各段明细。
        return clean(dict(stats=stats,ids=ids,first=observed,params=params,matrix=matrix,end=end,
                          conclusion=conclusion,specs=sorted({r['spec'] for r in records}),
                          comparisons=[dict(i=end,pk=r['pk'],initial={'d':r['initial']['d']})
                                       for r in comparisons if r['i']==end]))
    return clean(dict(stats=stats,ids=ids,formal=formal,first=observed,records=records,attempts=attempts,
             params=params,comparisons=comparisons,matrix=matrix,stages=pernode,
             conclusion=conclusion,base=base,end=end))


def aggregate(g,n,items,formal,rows):
    policy=g.get('accept',{})
    failed=[];pending=[];results={}
    indexed={(r['id'],r['pk']):r for r in items} if policy else {}
    for s in formal:
        fail=n['events'].get(s)=='失效'
        if not policy:
            results[s]='记录失效' if fail else NONE
            continue
        missing=False
        for key in policy['required']:
            r=indexed.get((s,key))
            if not r:
                missing=True
                continue
            fail |= r['staticBad'] or r['spec']=='超规'
            missing |= r['spec']!='符合'
            if policy.get('degradation') and n!=g['nodes'][0]:
                fail |= r['initial']['degradation']=='退化超限'
                missing |= r['initial']['degradation']!='通过'
        if fail or (missing and policy.get('missing')=='失败'):failed.append(s)
        elif missing:pending.append(s)
        results[s]='不通过' if s in failed else '待判定' if missing else '通过'
    state=NONE if not policy else ('不通过' if len(failed)>policy['allowed'] else
        '待判定' if pending or not formal or any(not a['confirmed'] for a in rows) else '通过')
    return dict(result=state,failed=failed,pending=pending,results=results)
