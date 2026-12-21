"""面向工程师的前后测视图。比较结果沿用 engine.analyze 的配对与判定。"""
from collections import defaultdict, Counter
from decimal import Decimal


def compact(value):
    return format(Decimal(str(value)).normalize(),'f')


def trial_metrics(a):
    """同型号不同试验按组对照。只在各自试验内配对，绝不跨组匹配编号。"""
    by_key=defaultdict(list)
    for r in a['comparisons']:
        if r['i']==a['end'] and r['initial']['d'] is not None:
            by_key[r['pk']].append(r)
    metrics=[]
    for p,t in zip(a['params'],a['stats'][a['end']]['trends']):
        if not p['unit']:continue
        pairs=by_key[p['pk']]
        metrics.append(dict(**p,n=t['n'],avg=t['avg'],count=len(pairs),
             change=sum(r['initial']['d'] for r in pairs)/len(pairs) if pairs else None))
    return metrics


def limits(rec):
    rule=rec['rule']
    if rule.get('spec'):
        return rule['spec']+compact(rule['limit'])+' '+rule['unit']
    if rec['direction']=='待确认':return '限值方向待核'
    unit=rec['unit']
    bounds=[]
    for side,op,label in [('lo','lop','下限 '),('hi','hop','上限 ')]:
        if rec[side] is not None:
            bounds.append((rec[op] or label)+compact(rec[side])+' '+unit)
    return '，'.join(bounds) or '未给限值'


def comparison(g,a):
    start,end=a['base'],a['end']
    single=start==end
    actual=defaultdict(list)
    by_param=defaultdict(list)
    columns={}
    samples={}
    for r in a['records']:
        if r['i'] not in (start,end):continue
        samples.setdefault(r['id'],None)
        actual[r['id'],r['i']].append(r)
        if r['param'].lower()=='contest':continue
        by_param[r['id'],r['i'],r['pk']].append(r)
        c=columns.setdefault(r['pk'],dict(pk=r['pk'],name=r['param'],unit=r['unit'],method=r['method'],
                                         condition=r['condition'],bounds={}))
        c['bounds'].setdefault(r['i'],set()).add(limits(r))
    freq=Counter(c['name'] for c in columns.values())
    used=Counter()
    for c in columns.values():
        name=c['name'];used[name]+=1
        c['title']=name+(f" [{used[name]}]" if freq[name]>1 else '')
        bounds=c.pop('bounds')
        before,after=[' / '.join(sorted(bounds.get(i,[]))) for i in (start,end)]
        c['limit']=before or after
        if before and after and before!=after:c['limit']='前 '+before+'，后 '+after
        c['caption']='，'.join(filter(None,[c['condition'].replace(' / ','，'),
                         c['method'] if c['method']!='静态' else '',c['limit']]))
    data={(r['id'],r['i'],r['pk']):r for r in a['comparisons']}
    def value(s,i,key):
        source=by_param[s,i,key]
        if not source:return None
        z=data[s,i,key]
        if z['current'] is not None:return z['current']
        return next((r['text'] for r in source if r['rid']==z['rid']),None)
    output=[]
    for s in samples:
        pre,post=actual[s,start],actual[s,end]
        allrows=pre+post
        paired=bool(pre and post and all(r['confirmed'] for r in allrows))
        flags=[]
        if any(g['nodes'][i]['events'].get(s)=='失效' for i in {start,end}):flags.append('实物失效')
        excluded=[r['excluded'] for i in {start,end} for key in columns
                  if (r:=data.get((s,i,key))) and r.get('excluded')]
        if excluded:
            flags.extend(excluded)
            paired=False
        for group,which in ((pre,'前测'),(post,'后测')) if not single else [(post,'')]:
            if any(r['spec']=='超规' for r in group):flags.append(which+'超规')
            elif any(r['bad'] or 'F' in r['pf'].upper() for r in group):flags.append(which+'仪器异常')
        if not single:
            if not pre:flags.append('仅后测')
            elif not post:flags.append('仅前测')
            elif not paired and not excluded:flags.append('待配对')
        cells=[]
        for key in columns:
            a1,a2=value(s,start,key),value(s,end,key)
            r=data.get((s,end,key))
            ref=r['ref'] if r else {}
            marked=[any(x['bad'] for x in by_param[s,i,key]) for i in (start,end)]
            reason=ref.get('reason','')
            if not single and pre and post:
                if any(by_param[s,i,key] and not data[s,i,key]['rid'] for i in (start,end)):
                    flags.append('选用行缺项')
                elif (a1 is None or a2 is None) and (a1 is not None or a2 is not None):flags.append('缺测或条件不同')
                elif paired and reason and (a1 is not None or a2 is not None):flags.append('不可比')
                if ref.get('degradation') in ('退化超限','规则冲突'):flags.append(ref['degradation'])
            cells.append(dict(before=a1,after=a2,delta=ref.get('d') if paired else None,
                              rate=ref.get('rate') if paired else None,marked=marked,reason=reason))
        if any(r['issue'] or (r['param'].lower()!='contest' and r['spec'] not in ('符合','超规')) for r in allrows):
            flags.append('待核实')
        if not columns or not any(isinstance(v['after'],(int,float)) for v in cells):flags.append('无有效读数')
        labels=list(dict.fromkeys(flags))
        status='、'.join(labels) if labels else '符合'
        output.append(dict(id=s,status=status,paired=paired,values=cells,
           alert=any(x in status for x in ('超规','异常','失效','超限')),pending=bool(flags),
           raw=[list(dict.fromkeys(r['raw'] for r in side)) for side in (pre,post)]))
    return dict(columns=list(columns.values()),rows=output,single=single,
                before=a['stats'][start],after=a['stats'][end])
