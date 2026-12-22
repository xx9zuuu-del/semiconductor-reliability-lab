"""测量与失效统计。每颗器件一行，所有测次保留在同一张表。"""
from collections import defaultdict
from openpyxl.utils import get_column_letter as col

PCT='+0.00%;-0.00%;0.00%'
NUM='0.0#####'
DIFF='\\+0.0#####;\\-0.0#####;0'


def fx(f,v):
    return dict(f=f,v=v if v is not None else '')


def tab(name,title,headers,width,body,alerts='',formats=None,compact=False):
    if isinstance(headers,str):headers=headers.split()
    assert len(headers)==len(width) and all(len(r)<=len(headers) for r in body),name
    start=5 if compact else 6
    rows=[[],[title],None,headers] if compact else [[],[title],[name],[],headers]
    rows=rows+(body or [['无记录']])
    t=dict(name=name,width=width,rows=rows,bands=[] if compact else [5],alerts=list(alerts),
           formats={f'{k}{start}:{k}{len(rows)}':v for k,v in (formats or {}).items()})
    if compact:t['compact']=True
    return t


def grouped(t,caption,groups,marked=(),pending=(),compact=False):
    """分组标题独立于表头，冻结编号与摘要。"""
    end=col(1+len(t['width']))
    n=len(t['width'])
    if compact:
        t['rows'][2]=[None]*n
        row=2;merge_row=3
        merges=['B2:'+end+'2']
    else:
        t['rows'][2]=[caption]
        t['rows'][3]=[None]*n
        row=3;merge_row=4
        merges=['B2:'+end+'2','B3:'+end+'3']
    pos=0;meta=[]
    for text,count in groups:
        t['rows'][row][pos]=text
        if count>1:merges.append(f'{col(pos+2)}{merge_row}:{col(pos+1+count)}{merge_row}')
        meta.append([pos+1,count])
        pos+=count
    assert pos==n,(pos,n)
    t.update(merge=merges,groups=meta,marked=marked,pending=pending)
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
    bad_ids={s for i in indices for s in a['stats'][i]['bad']}
    groups=[('器件',1)]
    headers=['编号']
    widths=[13]
    body=[[s] for s in ids]
    marked=[];pending=[];formats={};passed=[];failed=[]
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
            for j,line in enumerate(body,5):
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
    conclusion=col(len(widths)+2)
    headers.append(None)
    widths.append(10.63)
    groups.append(('结论',1))
    for j,line in enumerate(body,5):
        verdict='FAIL' if line[0] in bad_ids else 'PASS'
        line.append(verdict)
        (failed if verdict=='FAIL' else passed).append(conclusion+str(j))
    t=tab('测量表',title,headers,widths,body,formats=formats,compact=True)
    grouped(t,'',groups,marked,pending,compact=True)
    t.update(passed=passed,failed=failed,freeze=(2,4,'C5'),filter=False,paperSize=8,fitToHeight=0,
             printRows='$1:$4',printCols='$B:$B')
    t['merge'].append(conclusion+'3:'+conclusion+'4')
    return t


def failure_table(a,indices,kind,title,stamp,report_id):
    groups=[('测量',2),('测试结果',5)]
    headers=['阶段','样品数','超规','退化超限','异常合计','异常占比','异常编号']
    widths=[12.54,14,12,15,15,15,39]
    rows=[];marked=[]
    for j,i in enumerate(indices,5):
        s=a['stats'][i]
        spec={r['id'] for r in a['records'] if r['i']==i and r['spec']=='超规'}
        drift={r['id'] for r in a['comparisons'] if r['i']==i and any(
            r[key]['degradation']=='退化超限' for key in ('adj','initial','ref'))}
        bad=set(s['bad'])
        ratio=fx(f'IF(C{j}>0,F{j}/C{j},"")',len(bad)/s['ids'] if s['ids'] else '')
        rows.append([stage(s,kind),s['ids'],len(spec),len(drift),len(bad),ratio,
                     '、'.join(sid for sid in a['ids'] if sid in bad) or None])
        if bad:marked.append(f'F{j}')
    t=tab('失效汇总',title,headers,widths,rows,formats={'G':'0.00%'},compact=True)
    grouped(t,'',groups,marked,compact=True)
    t.update(filter=False,freeze=None,paperSize=9,fitToHeight=0,printRows='$1:$4',printCols='$B:$C')
    return t
