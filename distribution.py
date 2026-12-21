"""参数画布。仅从当前试验版本选取样本，不修改测量或判据。"""
from collections import defaultdict
from decimal import Decimal
from statistics import mean, median, stdev
import json
import re

from engine import facts, representatives, convert, UNITS
from store import listing, check, pack, get, uid
from report_tables import tab, grouped, NUM, PCT, DIFF


def profiles(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_profiles'").fetchone():
        return {}
    return {r[0]:json.loads(r[1]) for r in db.execute('SELECT model,body FROM model_profiles')}


def save_profile(db, data):
    db.execute('BEGIN IMMEDIATE')
    model=data['model']
    check(any(g['model']==model for g in listing(db)), '型号已不存在')
    old=profiles(db).get(model,{})
    check(old.get('revision','')==data.get('revision',''), '型号资料已更新，请重新打开画布')
    def text(s):
        check(isinstance(s,str) and len(s)<=100,'型号资料应在 100 个字符内')
        return s.strip()
    record={k:text(data.get(k,'')) for k in ('brand','type','voltage','current')}
    for field in ('voltage','current'):
        value=record[field]
        if value:
            check(re.fullmatch(r'\d+(?:\.\d+)?',value) and Decimal(value)>0,'额定值应为正数')
            record[field]=format(Decimal(value).normalize(),'f')
    record['aliases']={text(k):text(v) for k,v in data.get('aliases',{}).items() if text(v) and v!=k}
    record['revision']=uid()
    db.execute('CREATE TABLE IF NOT EXISTS model_profiles(model TEXT PRIMARY KEY,body TEXT NOT NULL)')
    db.execute('INSERT OR REPLACE INTO model_profiles VALUES(?,?)',(model,pack(record)))
    return record


def canonical(name):
    return re.sub(r'[\s()（）_]', '', name).upper()


def stage_name(node):
    label=node['label'].strip() or '未命名阶段'
    if label in ('静态','初测','初始静态','静态测试'):label='初始静态'
    extra=[node.get('stress','').strip()]
    if node.get('hours') is not None:
        extra.append(f"实测 {node['hours']:g} h")
    elif node.get('plan') and not re.search(r'\d\s*[hH]',label):
        extra.append(f"计划 {node['plan']:g} h")
    if node.get('level'):
        extra.append(str(node['level'])+' '+(node.get('unit') or '单位待核'))
    if node.get('rest') and node['rest'] not in label:extra.append(node['rest'])
    return ' · '.join(filter(None,[label,*extra]))


def measure_sets(group,profile):
    """每个测量节点、原始参数键对应一份可选来源。"""
    nodes=group['nodes']
    _,groups,_,attempts,_=facts(group)
    chosen=representatives(nodes,attempts,groups)
    by_node=defaultdict(list)
    for (i,s,pk),rows in groups.items():
        r=rows[0]
        if r['param'].lower()=='contest' or r['unit'] not in UNITS:continue
        by_node[i,pk].append((s,r,chosen.get((i,s,pk))))
    failures={(i,s) for i,n in enumerate(nodes) for s,status in n['events'].items() if status=='失效'}
    exited={}
    for i,n in enumerate(nodes):
        for s,status in n['events'].items():
            if status in ('失效','主动撤样','通过后撤样'):exited.setdefault(s,i)
    for (i,pk),rows in by_node.items():
        n=nodes[i]
        r=rows[0][1]
        param=r['param']
        alias=profile.get('aliases',{}).get(param,param)
        condition=r['condition'] or '条件未记录'
        if r['method']!='静态':condition+=' · '+r['method']
        if not r['unique']:condition+=' · 原列 '+r['x']
        ref=[group['id'],group['v'],n['id'],pk,profile.get('revision','')]
        samples=[]
        for s,_,z in rows:
            if not z or z['v'] is None or exited.get(s,i)<i:continue
            if n['events'].get(s) in ('未参加','参加缺测'):continue
            samples.append((z,(i,s) in failures))
        dates=sorted({p['date'][:10] for p in n['parts']})
        yield dict(ref=ref,model=group['model'],batch=group['batch'].strip(),group=group['group'],
                   task=group['task'],stage=stage_name(n),index=i,date=dates[0],last=dates[-1],
                   param=param,alias=alias,key=canonical(alias),condition=condition,method=r['method'],
                   unit=r['unit'],dimension=UNITS[r['unit']][0],n=len(samples),total=len(rows),
                   failed=sum(f for _,f in samples),samples=samples)


def catalog(db,model):
    meta=profiles(db)
    groups=list(listing(db))
    models=sorted({g['model'] for g in groups},key=str.casefold)
    model=model if model in models else (models[0] if models else '')
    sources=[]
    for g in groups:
        if g['model']==model:
            for source in measure_sets(g,meta.get(model,{})):
                del source['samples']
                sources.append(source)
    sources.sort(key=lambda r:(r['date'],r['batch'],r['index']),reverse=True)
    return dict(model=model,models=models,profiles={m:meta.get(m,{}) for m in models},sources=sources)


def statistics(values):
    check(values,'没有符合条件的有效读数')
    avg=mean(values)
    sd=stdev(values) if len(values)>1 else None
    return dict(n=len(values),avg=avg,sd=sd,lo=min(values),hi=max(values),median=median(values),
                cv=sd/abs(avg) if avg and sd is not None else None,
                low3=avg-3*sd if sd is not None else None,high3=avg+3*sd if sd is not None else None)


def limit_pair(r,unit):
    rule=r['rule']
    if rule.get('spec'):
        value=convert(Decimal(str(rule['limit'])),rule['unit'],unit)
        return (value,None) if rule['spec'] in ('≥','>') else (None,value)
    if r['direction']=='待确认' or rule.get('conflict'):return None,None
    return tuple(convert(r[k],r['unit'],unit) for k in ('lo','hi'))


def curves(db,requests,unit,include_rows=False):
    """一条曲线只合并同型号、同阶段、同条件的来源。不同条件只能单独叠加。"""
    check(requests and unit in UNITS,'请选择参数及单位')
    meta=profiles(db)
    sources={}
    loaded=set()
    output=[]
    parameter=None
    for req in requests:
        picked=[]
        for ref in req['refs']:
            gid=ref[0]
            if gid not in loaded:
                g=get(db,gid)
                for item in measure_sets(g,meta.get(g['model'],{})):
                    sources[tuple(item['ref'])]=item
                loaded.add(gid)
            check(tuple(ref) in sources,'试验或型号资料已更新，请重新选择数据')
            picked.append(sources[tuple(ref)])
        check(picked,'请选择数据来源')
        first=picked[0]
        parameter=parameter or first['key']
        check(first['key']==parameter,'只能对比同一参数')
        check(all(x['dimension']==UNITS[unit][0] for x in picked),'单位不可换算')
        for k in ('model','key','stage','condition','method'):
            check(len({x[k] for x in picked})==1,'合并数据需要同型号、同一阶段和相同测试条件')
        seen=set()
        source_rows=set()
        values=[]
        limits=set()
        details=[]
        for item in sorted(picked,key=lambda x:(x['date'],x['index'])):
            for r,failed in item['samples']:
                if req.get('exclude') and failed:continue
                identity=(item['ref'][0],r['physical'] or (item['ref'][2],r['local']))
                original=(r['sha'],r['sheet'],r['line'],r['x'])
                if original in source_rows or identity in seen:continue
                source_rows.add(original)
                seen.add(identity)
                value=float(convert(r['v'],r['unit'],unit))
                values.append(value)
                limits.add(limit_pair(r,unit))
                if include_rows:
                    details.append([item['batch'] or '未记录',item['group'],item['date'],item['param'],r['id'],
                                    value,'是' if failed else '',r['file'],r['sheet'],r['cell']])
        low,high=limits.pop() if len(limits)==1 else (None,None)
        profile=meta.get(first['model'],{})
        curve=dict(**statistics(values),values=values,unit=unit,
                   lower=float(low) if low is not None else None,upper=float(high) if high is not None else None,
                   alias=first['alias'],key=first['key'],model=first['model'],brand=profile.get('brand',''),
                   stage=first['stage'],condition=first['condition'],
                   batches=sorted({x['batch'] or x['group'] for x in picked}))
        if include_rows:curve['details']=details
        output.append(curve)
    return output


def distribution_tabs(db,payload):
    entries=payload['curves']
    unit=payload['unit']
    fitted=curves(db,entries,unit,True)
    base=next((d['avg'] for d,e in zip(fitted,entries) if e.get('base')),None)
    summary=[]
    raw=[]
    for fit,entry in zip(fitted,entries):
        name=str(entry['name'])[:160]
        delta=fit['avg']-base if base is not None else None
        summary.append([name,fit['model'],fit['stage'],fit['condition'],fit['n'],fit['avg'],fit['sd'],
                        fit['lo'],fit['hi'],fit['median'],fit['cv'],fit['low3'],fit['high3'],delta,
                        delta/base if base else None,'是' if entry.get('base') else '',
                        '排除' if entry.get('exclude') else '保留',fit['brand']])
        raw.extend([[name,fit['model'],fit['stage'],fit['condition'],*r] for r in fit['details']])
    title=f"{fitted[0]['alias']} ({unit})    参数分布"
    sheet=tab('统计汇总',title,'曲线 型号 测试阶段 测试条件 样本数 均值 标准差 最小值 最大值 中位数 CV 均值−3s 均值+3s 均值差 差异率 基准 确认失效 品牌',
              [27,24,22,36,10,14,14,14,14,14,13,14,14,14,14,10,12,18],summary,
              formats={**{k:NUM for k in 'GHIJKMN'},'L':PCT,'O':DIFF,'P':PCT})
    samples=tab('取样明细',title,'曲线 型号 测试阶段 测试条件 批次 试验组 测量日期 原参数 编号 测量值 确认失效 来源文件 工作表 单元格',
                [27,24,22,36,15,17,15,15,13,15,12,45,18,12],raw,formats={'K':NUM})
    return [grouped(sheet,'按器件取样  ·  样本标准差  ·  '+unit,[('数据范围',4),('分布统计',9),('对比设置',5)]),
            grouped(samples,'有效样本  ·  '+unit,[('数据范围',4),('测量',7),('来源',3)])]
