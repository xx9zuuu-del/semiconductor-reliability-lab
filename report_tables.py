"""测量与失效统计。每颗器件一行，所有测次保留在同一张表。"""
from collections import defaultdict
from openpyxl.utils import get_column_letter as col

PCT='+0.00%;-0.00%;0.00%'
NUM='0.0#####'
DIFF='+0.0#####;-0.0#####;0'


def fx(f,v):
    return dict(f=f,v=v if v is not None else '')


def tab(name,title,headers,width,body,alerts='',formats=None):
    if isinstance(headers,str):headers=headers.split()
    assert len(headers)==len(width) and all(len(r)<=len(headers) for r in body),name
    rows=[[],[title],[name],[],headers]+(body or [['无记录']])
    return dict(name=name,width=width,rows=rows,bands=[5],alerts=list(alerts),
                formats={f'{k}6:{k}{len(rows)}':v for k,v in (formats or {}).items()})


def grouped(t,caption,groups,marked=(),pending=()):
    """分组标题独立于第 5 行筛选，冻结编号与两列摘要。"""
    end=col(1+len(t['width']))
    t['rows'][2]=[caption]
    t['rows'][3]=[None]*len(t['width'])
    t.update(merge=['B2:'+end+'2','B3:'+end+'3'],groups=[],marked=marked,pending=pending)
    x=2
    for text,n in groups:
        t['rows'][3][x-2]=text
        if n>1:t['merge'].append(f'{col(x)}4:{col(x+n-1)}4')
        t['groups'].append([x-1,n])
        x+=n
    assert x==len(t['width'])+2
    return t


def stage(s,kind):
    if kind=='time':
        h=(f"{s['hours']:g} h" if s['hours'] is not None else
           f"计划 {s['plan']:g} h" if s['plan'] is not None else '时长待核')
        return ' · '.join(filter(None,[h,s.get('rest')]))
    if kind=='step' and s['level'] not in ('',None):
        return str(s['level'])+' '+(s['unit'] or '单位待核')
    return s['label']


def parameter(p):
    name=p['param']+(f" ({p['unit']})" if p['unit'] else '')
    return '    '.join(filter(None,[name,p['condition'],p['method'] if p['method']!='静态' else '']))


def measurement_table(g,a,indices,kind,title,ref,pct):
    attempts=defaultdict(list)
    records=defaultdict(list)
    for r in a['attempts']:
        if r['i'] in indices:attempts[r['id'],r['i']].append(r)
    for r in a['records']:
        if r['i'] in indices:records[r['key']].append(r)
    selected={(r['id'],r['i'],r['pk']):r for r in a['comparisons'] if r['i'] in indices}
    source={r['rid']:r for rs in records.values() for r in rs}
    ids=[s for s in a['ids'] if any((s,i) in attempts for i in indices)]
    names={i:stage(a['stats'][i],kind) for i in indices}
    groups=[('器件',3)]
    headers=['编号','仪器原判','异常阶段']
    widths=[13,18,18]
    body=[];marked=[];pending=[];formats={};extras=[]
    for j,s in enumerate(ids,6):
        states=[];alerts=[];other=[]
        for i in indices:
            rows=attempts[s,i]
            prefix=f'M{i} '
            state='/'.join(dict.fromkeys(t['pf'] for t in rows)) or '缺测'
            if any(not r['confirmed'] for r in rows):state+=' 待配对'
            event=next((t['cells'].get(s) for t in a['matrix'] if t['i']==i),None)
            if event=='失效':state=state+' 确认失效' if rows else '确认失效'
            states.append(state)
            if s in a['stats'][i]['bad']:alerts.append(f'M{i}')
            if len(rows)>1:
                key=g['nodes'][i]['pick'].get(s,rows[0]['key'])
                for t in rows:
                    cells='  '.join(r['param']+' '+r['text'] for r in records[t['key']])
                    other.append(prefix+('选用 ' if t['key']==key else '')+f"行{t['line']} {t['pf']}  {cells}")
        if alerts:marked.append(f'D{j}')
        if any('待配对' in t for t in states):pending.append(f'C{j}')
        body.append([s,' / '.join(states),'、'.join(alerts)])
        extras.append('\n'.join(other))
    present={r['pk'] for r in source.values()}
    for p in a['params']:
        pk=p['pk']
        if pk not in present or p['param'].lower()=='contest':continue
        start=len(headers)
        addresses={}
        for k,i in enumerate(indices):
            label=names[i]
            headers.append(f'M{i}\n{label}')
            widths.append(max(14,min(25,len(label)+7)))
            x=col(len(headers)+1)
            addresses[i]=x
            formats[x]=NUM
            if k:
                prev=indices[k-1] if ref=='adj' else indices[0]
                headers.append(('变化率' if pct else 'Δ')+f'\nM{i}−M{prev}')
                widths.append(16)
                y=col(len(headers)+1)
                formats[y]=PCT if pct else DIFF
            for j,line in enumerate(body,6):
                r=selected.get((line[0],i,pk))
                value=r['current'] if r else None
                if r and r['rid'] and value is None:value=source[r['rid']]['text']
                line.append(value)
                if r and r['bad']:marked.append(x+str(j))
                elif not r or r['current'] is None or r['excluded']:pending.append(x+str(j))
                if not k:continue
                cmp=r[ref] if r else None
                if not cmp or cmp['d'] is None:
                    line.append(None)
                    continue
                left=addresses[prev]+str(j);right=x+str(j)
                expr=f'{right}-{left}'
                if pct:
                    rule=source[r['rid']]['rule']
                    denom=f'ABS({left})' if rule.get('absolute') else left
                    eps=float(rule.get('epsilon',0))
                    expr=f'IF({denom}>{eps},({expr})/{denom},"不可计算")'
                v=cmp['rate' if pct else 'd']
                line.append(fx(f'IF(COUNT({left},{right})=2,{expr},"")',v if v is not None else '不可计算'))
                if cmp['degradation']=='退化超限':marked.append(y+str(j))
        groups.append((parameter(p),len(headers)-start))
    if any(extras):
        groups.append(('重测原始记录',1));headers.append('阶段、来源行、原判及全部测次');widths.append(76)
        for line,info in zip(body,extras):line.append(info)
    caption='     '.join(f'M{i}  {names[i]}  '+a['stats'][i]['date'][:10] for i in indices)
    return grouped(tab('测量表',title,headers,widths,body,formats=formats),caption,groups,marked,pending)


def failure_table(a,indices,kind,title,stamp,report_id):
    groups=[('测量',3),('按编号去重',5),('实物事件',1)]
    headers=['阶段','实测编号','测量次数','仪器 F 数','超规','退化超限','异常合计','异常占比','确认失效']
    widths=[28,14,14,13,12,15,15,15,15]
    matrix={t['i']:t for t in a['matrix']}
    if kind=='step':
        groups[-1]=('实物事件',2)
        headers.append('累计失效');widths.append(14)
    groups.append(('复核',2))
    headers.extend(['异常编号','确认失效编号']);widths.extend([39,22])
    rows=[];marked=[]
    all_bad=set();all_failed=set();all_f=set()
    for j,i in enumerate(indices,6):
        s=a['stats'][i]
        instrument={t['id'] for t in a['attempts'] if t['i']==i and 'F' in t['pf'].upper()}
        spec={r['id'] for r in a['records'] if r['i']==i and r['spec']=='超规'}
        drift={r['id'] for r in a['comparisons'] if r['i']==i and any(
            r[key]['degradation']=='退化超限' for key in ('adj','initial','ref'))}
        step=matrix.get(i)
        failed=[k for k,v in step['cells'].items() if v=='失效'] if step else []
        bad=set(s['bad'])
        all_bad.update(bad);all_failed.update(failed);all_f.update(instrument)
        ratio=fx(f'IF(C{j}>0,H{j}/C{j},"")',len(bad)/s['ids'] if s['ids'] else '')
        row=[f'M{i}  '+stage(s,kind),s['ids'],s['total'],len(instrument),len(spec),len(drift),len(bad),ratio,len(failed)]
        if kind=='step':row.append(len(all_failed))
        row.extend(['、'.join(sid for sid in a['ids'] if sid in bad),'、'.join(failed)])
        if bad:marked.append(f'H{j}')
        if failed:marked.append(f'J{j}')
        rows.append(row)
    complete=all(t['confirmed'] for t in a['attempts'] if t['i'] in indices)
    total=f"仪器 F {len(all_f)} 颗，异常 {len(all_bad)} 颗，确认失效 {len(all_failed)} 颗" if complete else '部分编号未配对，按阶段统计'
    note=f"{total}    {stamp}    {report_id}"
    return grouped(tab('失效汇总',title,headers,widths,rows,formats={'I':'0.00%'}),note,groups,marked)
