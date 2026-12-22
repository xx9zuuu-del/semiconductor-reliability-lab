"""每个样品组采用不可变版本。原文件、报告和历史均在同一备份边界内。"""
import sqlite3, json, uuid, re, math
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime
from reader import parse,sha,split_batch
from engine import OPS,UNITS
from scenarios import KINDS,scenario_kind

def uid():return uuid.uuid4().hex[:16]
def now():return datetime.now().isoformat(' ',timespec='seconds')
def pack(x):return json.dumps(x,ensure_ascii=False,allow_nan=False)
def check(test,msg):
    if not test:raise ValueError(msg)


@contextmanager
def database(path):
    path=Path(path)
    path.parent.mkdir(exist_ok=True,parents=True)
    db=sqlite3.connect(str(path),timeout=12)
    db.row_factory=sqlite3.Row
    try:
        with db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS files(hash TEXT PRIMARY KEY,content BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS versions(v INTEGER PRIMARY KEY,gid TEXT,stamp TEXT,action TEXT,reason TEXT,body TEXT);
            CREATE INDEX IF NOT EXISTS bygroup ON versions(gid,v);
            CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY,gid TEXT,v INTEGER,stamp TEXT,content BLOB);
            CREATE TABLE IF NOT EXISTS qual_drafts(model TEXT PRIMARY KEY,stamp TEXT,body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS qual_reports(id TEXT PRIMARY KEY,model TEXT,stamp TEXT,body TEXT NOT NULL,content BLOB NOT NULL);
            CREATE INDEX IF NOT EXISTS qual_by_model ON qual_reports(model,stamp);
            """)
            yield db
    finally:db.close()


def read_group(row):
    """修正旧快捷导入的批号，保留人工命名及磁盘上的历史版本。"""
    g=json.loads(row['body'])
    if not g:return None
    old=g['model']
    model,batch=split_batch(old)
    if batch and not g['batch'] and g['status']=='原始资料未记录' and all(
            p['info']['model']==old for n in g['nodes'] for p in n['parts']):
        g.update(model=model,batch=batch,origin='文件名识别',status='已知')
        if g['task']==old+' 认证':g['task']=model+' 认证'
        if re.fullmatch('组 [0-9]+',g['group']):g['group']=batch
        for r in g['rules']:
            if r.get('model')==old:r['model']=model
        for n in g['nodes']:
            for p in n['parts']:p['info'].update(model=model,batch=batch)
    return dict(g,v=row['v'])


def listing(db):
    for row in db.execute('SELECT * FROM versions WHERE v IN (SELECT max(v) FROM versions GROUP BY gid) ORDER BY v DESC'):
        g=read_group(row)
        if g:yield g


def get(db,gid,v=None):
    r=db.execute('SELECT * FROM versions WHERE gid=? AND (? IS NULL OR v=?) ORDER BY v DESC LIMIT 1',(gid,v,v)).fetchone()
    check(r and r['body']!='null','未找到该版本')
    return read_group(r)


def remove_record(db,gid,c):
    """永久删除仅限当前组。共享文件须检查其他组的所有可恢复版本。"""
    db.execute('PRAGMA secure_delete=ON')
    db.execute('BEGIN IMMEDIATE')
    check(c.get('confirm') is True,'请确认永久删除')
    check(get(db,gid)['v']==c['v'],'试验已变更，请刷新再删除')
    if c['target']=='report':
        result=db.execute('DELETE FROM reports WHERE gid=? AND id=?',(gid,c['rid']))
        check(result.rowcount==1,'报告不存在或不属于本试验')
        return dict(reports=1)
    check(c['target']=='group','删除目标无效')
    def hashes(clause):
        for row in db.execute('SELECT body FROM versions WHERE gid '+clause+' ? AND body != ?',(gid,'null')):
            for n in json.loads(row[0])['nodes']:
                for p in n['parts']:
                    yield p['sha']
                    for source in p['sources']:yield source['sha']
    unused=set(hashes('='))
    unused.difference_update(hashes('!='))
    reports=db.execute('DELETE FROM reports WHERE gid=?',(gid,)).rowcount
    versions=db.execute('DELETE FROM versions WHERE gid=?',(gid,)).rowcount
    db.executemany('DELETE FROM files WHERE hash=?',[(h,) for h in unused])
    return dict(reports=reports,versions=versions,files=len(unused))


def save(db,g,action,reason,body=True):
    check(reason.strip(),'请填写原因或确认依据')
    latest=db.execute('SELECT MAX(v) FROM versions WHERE gid=?',(g['id'],)).fetchone()[0]
    check(latest==g.get('v'),'数据已有新版本，请刷新后再操作')
    v=db.execute('INSERT INTO versions(gid,stamp,action,reason,body) VALUES(?,?,?,?,?)',
                 (g['id'],now(),action,reason,pack(g if body else None))).lastrowid
    g['v']=v
    return g


def preview(db,files):
    hashes={r[0] for r in db.execute('SELECT hash FROM files')}
    existing={}
    result=[];errors=[]
    templates={}
    for g in listing(db):
        for n in g['nodes']:
            for p in n['parts']:
                existing[p['digest']]=g['task']+' / '+g['group']
                if p.get('reuse'):
                    key=(p['info']['model'],p['info']['label'],p['device'],tuple((c['x'],c.get('originalName',c['name'])) for c in p['cols']))
                    templates.setdefault(key,p)
    for path,data in files:
        try:
            parts,notes=parse(path,data)
            errors.extend(path+' '+x for x in notes)
            for p in parts:
                key=(p['info']['model'],p['info']['label'],p['device'],tuple((c['x'],c['name']) for c in p['cols']))
                if key in templates:
                    t=templates[key]
                    p.update(template=t['template'],direction=t['direction'],reuse=True,
                        columns={c['x']:dict(name=c['name'],method=c['method']) for c in t['cols']})
                    p['warnings'].append('复用模板 '+p['template']+'，请核对')
                p['duplicate']=existing.get(p['digest'],'')
                p['seen']=p['sha'] in hashes
                existing[p['digest']]='本次选择'
                result.append(p)
        except Exception as exc:errors.append(path+' '+str(exc))
    result.sort(key=lambda p:(p['info']['model'],p['info']['batch'],p['info']['plan'] if p['info']['plan'] is not None else 1e12,p['date'],p['segment']))
    return result,errors


def identifiers(n):
    return list(dict.fromkeys(r['id'] for p in n['parts'] for r in p['rows']))


def link(g,n,mapping):
    ids=identifiers(n)
    check(all(k in ids for k in mapping),'编号不存在')
    links={k:s.strip() for k,s in mapping.items() if s.strip()}
    check(len(set(links.values()))==len(links),'一个实物匹配到多个编号，请处理冲突')
    for label in links.values():
        check(len(label)<100 and not label.startswith('@行'),'请为实物指定有效编号')
        g['samples'].setdefault(label,uid())
    if links!=n['links']:
        changed={s for k,s in n['links'].items() if links.get(k)!=s}
        check(not changed.intersection(n['events']),'请先清除受影响的事件记录，再改配对')
        for s in changed:n['pick'].pop(s,None)
    n['links']=links


def validate_timeline(g):
    check(g.get('kind','auto') in KINDS,'试验类型无效')
    last=0
    for n in g['nodes']:
        for key in ('hours','plan'):
            h=n[key]
            check(h is None or (type(h) in (float,int) and math.isfinite(h) and h>=0),'时长应为非负数')
        if n['hours'] is not None and scenario_kind(g)=='time':
            check(n['hours']>=last,'实际累计时长不能倒退，请检查节点顺序')
            last=n['hours']


def import_group(db,parts,files,cfg):
    db.execute('BEGIN IMMEDIATE')
    return _import_group(db,parts,files,cfg)


def import_groups(db,parts,files,configs):
    """一次事务导入多个新建候选组，任一组失败则全部回滚。"""
    check(isinstance(configs,list) and configs,'请选择至少一个候选组')
    indices=[]
    for cfg in configs:
        check(not cfg.get('gid'),'批量导入仅用于新建试验组')
        for a in cfg.get('items') or []:
            check(type(a.get('index')) is int,'所选测量区段无效或重复，请重新预览')
            indices.append(a['index'])
    check(len(indices)==len(set(indices)),'所选测量区段无效或重复，请重新预览')
    db.execute('BEGIN IMMEDIATE')
    return [_import_group(db,parts,files,cfg) for cfg in configs]


def _import_group(db,parts,files,cfg):
    if cfg.get('gid'):
        g=get(db,cfg['gid'])
        check(g['v']==cfg['v'],'组已更新，请刷新')
    else:
        check(all(cfg.get(x,'').strip() for x in ['task','group','model']),'请填写型号、任务和独立组名')
        check(not any((t['task'],t['group'])==(cfg['task'],cfg['group']) for t in listing(db)),'组名已存在，请选择追加或另命名')
        g=dict(id=uid(),task=cfg['task'],group=cfg['group'],model=cfg['model'],batch=cfg.get('batch',''),kind=cfg.get('kind','auto'),
            status=cfg['status'],origin=cfg.get('origin','导入确认'),nodes=[],samples={},rules=[],ohm=False,accept={})
    check(g['status']!='已知' or g['batch'].strip(),'已知批次不能为空')
    seen={p['digest']:p for n in g['nodes'] for p in n['parts']}
    coordinates={(s['sha'],s['sheet'],s['block'],s['segment'],p['digest']) for n in g['nodes'] for p in n['parts'] for s in p['sources']}
    other={p['digest'] for t in listing(db) if t['id']!=g['id'] for n in t['nodes'] for p in n['parts']}
    changed=False
    indices=[a['index'] for a in cfg['items']]
    check(all(type(i) is int and 0<=i<len(parts) for i in indices) and len(indices)==len(set(indices)),
          '所选测量区段无效或重复，请重新预览')
    for a in cfg['items']:
        p=parts[a['index']]
        check(p['sha']==a['sha'],'预览已过期')
        if a.get('include'):
            selected=set(a['include'])
            check(selected.issubset(p['ids']),'部分编号不存在')
            full_selection=selected==set(p['ids'])
            p['rows']=[r for r in p['rows'] if r['id'] in selected]
            p['ids']=sorted(selected)
            if not full_selection:
                p['digest']=sha((p['digest']+pack(p['ids'])).encode())
        check(not p['info']['mixed'] or (a.get('include') and a['label'] in ('HTRB','H3TRB')),'请分组选择编号并指明 HTRB 或 H3TRB')
        check(p['digest'] not in other,'内容已在其他组，请核对所属任务')
        source={k:p[k] for k in ('path','sha','enc','sheet','head','block','segment')}
        point=(p['sha'],p['sheet'],p['block'],p['segment'],p['digest'])
        if point in coordinates:
            continue
        coordinates.add(point)
        if p['digest'] in seen and (p['sha']!=seen[p['digest']]['sha'] or
                (p['block'],p['sheet'],p['segment'])==(seen[p['digest']]['block'],seen[p['digest']]['sheet'],seen[p['digest']]['segment'])):
            saved=seen[p['digest']]
            if source not in saved['sources']:
                saved['sources'].append(source);changed=True
            continue
        changed=True
        p['uid']=uid();p['sources']=[source]
        p['direction']=a.get('direction',p['direction'])
        check(p['direction'] in ('上限优先','下限优先','待确认'),'限值顺序无效')
        p['template']=a.get('template','仪器静态 v1')
        p['reuse']=bool(a.get('reuse'))
        for c in p['cols']:
            override=a.get('columns',{}).get(c['x'],{})
            c['originalName']=c['name']
            if override.get('name'):c['name']=override['name']
            if override.get('method'):c['method']=override['method']
        seen[p['digest']]=p
        target=a.get('target')
        if target:
            n=next(n for n in g['nodes'] if n['id']==target)
            check(not set(p['ids']).intersection(n['links']) or cfg.get('confirm'),'追加到已配对节点须确认同号实物')
            n['parts'].append(p)
        else:
            level=a.get('level',p['level'])
            level=str(level).strip() if level is not None else ''
            n=dict(id=uid(),parts=[p],label=a.get('label') or p['label'],level=level,
                   unit=(a.get('unit') or '').strip() if level else '',hours=a.get('hours'),
                   plan=p['info']['plan'],rest=p['info']['rest'],stress='',links={},pick={},events={})
            g['nodes'].append(n)
        if a.get('mapping') is not None:
            check(not target and not cfg.get('gid') and cfg.get('confirm'),'请先核对新建试验的编号映射')
            check(all(r['raw'] for r in p['rows']),'无编号测量请逐行复核')
            link(g,n,a['mapping'])
        elif cfg.get('confirm'):
            link(g,n,{**n['links'],**{s:s for s in p['ids'] if not s.startswith('@行') and s not in n['links']}})
    check(g['nodes'],'请选择至少一个区块')
    validate_timeline(g)
    if not changed:return g
    hashes={s['sha'] for n in g['nodes'] for p in n['parts'] for s in p['sources']}
    for _,data in files:
        digest=sha(data)
        if digest in hashes:db.execute('INSERT OR IGNORE INTO files VALUES(?,?)',(digest,data))
    return save(db,g,'导入',cfg.get('reason') or ('已核实同号及退出样品' if cfg.get('confirm') else '确认文件归组，实物对应待核'))


def edit(db,gid,c):
    db.execute('BEGIN IMMEDIATE')
    g=get(db,gid)
    check(c['v']==g['v'],'版本不符，请刷新')
    op=c['op'];reason=c['reason']
    if op=='回滚导入':
        last=db.execute("SELECT max(v) FROM versions WHERE gid=? AND action='导入'",(gid,)).fetchone()[0]
        check(last and last==c['target'],'请选择最近一次导入')
        prev=db.execute('SELECT max(v) FROM versions WHERE gid=? AND v<?',(gid,last)).fetchone()[0]
        if not prev:return save(db,g,op,reason,False)
        g=dict(get(db,gid,prev),v=g['v'])
    elif op=='恢复版本':
        g=dict(get(db,gid,c['target']),v=g['v'])
    elif op=='批次':
        check(c['status']!='已知' or c['batch'].strip(),'请填写批次')
        reason=f"{g['status']} {g['batch']} → {c['status']} {c['batch']}，"+reason
        g.update(status=c['status'],batch=c['batch'],origin=reason)
    elif op=='配对':
        for n in g['nodes']:
            if n['id'] in c['mapping']:link(g,n,c['mapping'][n['id']])
    elif op=='历程':
        if 'kind' in c:g['kind']=c['kind']
        order=c['nodes']
        check(sorted(x['id'] for x in order)==sorted(n['id'] for n in g['nodes']),'节点顺序错误')
        original=g['nodes'][0]['id']
        by_id={n['id']:n for n in g['nodes']}
        g['nodes']=[by_id[x['id']] for x in order]
        for rule in g['rules']:
            if rule.get('key') and rule.get('op') and (rule.get('reference')=='初始' or rule.get('ref')==original):
                rule['ref']=g['nodes'][0]['id']
        for n,x in zip(g['nodes'],order):
            for key in ('label','stress','unit','hours','level','plan','rest'):
                if key in x:n[key]=x[key]
            if 'events' in x:
                check(all(s in g['samples'] and e in ('通过','失效','通过后撤样','主动撤样','未参加','参加缺测','待定')
                       for s,e in x['events'].items()),'参与记录无效')
                for s,e in x['events'].items():
                    if e=='失效' and n['events'].get(s)!='失效':
                        check(s in n['links'].values(),'请先核实本阶段的失效编号')
                events=x['events'].copy()
                # 取消人工失效时一并还原旧版的登记状态。
                prior=n.get('before_failure',{})
                for s,old in n['events'].items():
                    if old!='失效' and events.get(s)=='失效':
                        prior[s]=old
                    elif old=='失效' and events.get(s)!='失效' and s in prior:
                        events.setdefault(s,prior.pop(s))
                if prior:n['before_failure']=prior
                else:n.pop('before_failure',None)
                n['events']=events
        validate_timeline(g)
        for s in g['samples']:
            exited=False
            for n in g['nodes']:
                event=n['events'].get(s)
                check(not exited or event in (None,'未参加'),s+' 已退出，后续又有参与事件，请复核')
                exited=exited or event in ('失效','主动撤样','通过后撤样')
    elif op=='选用重测':
        n=next(n for n in g['nodes'] if n['id']==c['node'])
        s=c['sample'];key=c['key']
        if not key:n['pick'].pop(s,None)
        else:
            check(any(n['links'].get(r['id'])==s and key==p['uid']+'-'+str(r['line']) for p in n['parts'] for r in p['rows']),'请先核实身份和来源行')
            n['pick'][s]=key
    elif op=='判据':
        for r in c['rules']:
            check(r.get('param') and r.get('source') and r.get('version'),'填写参数、依据和版本')
            if r.get('spec'):check(r['spec'] in OPS and r['unit'] in UNITS and math.isfinite(float(r['limit'])),'规格配置错误')
            if r.get('op'):check(r['op'] in OPS and r['direction'] in ('增幅','降幅','绝对变化率') and math.isfinite(float(r['pct'])) and float(r['pct'])>=0,'变化规则错误')
            check(math.isfinite(float(r.get('epsilon',0))) and float(r.get('epsilon',0))>=0,'近零阈值无效')
        a=c['accept']
        if a:check(a['required'] and type(a['allowed']) is int and a['allowed']>=0 and a['source'] and a['missing'] in ('待判定','失败'),'补全接收规则')
        g.update(rules=c['rules'],accept=a,ohm=c['ohm'])
    else:raise ValueError('未知操作')
    return save(db,g,op,reason)


def backup(src,dst):
    check(not Path(dst).exists(),'目标已存在，请改用新文件')
    with sqlite3.connect(Path(src).resolve().as_uri()+'?mode=ro',uri=True) as a:
        check(a.execute('PRAGMA integrity_check').fetchone()[0]=='ok','库完整性检查失败')
        for t in ('files','reports','versions'):a.execute('SELECT count(*) FROM '+t)
        with sqlite3.connect(str(dst)) as b:a.backup(b)
        b.close()
    a.close()
