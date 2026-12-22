"""器件级可靠性测试报告：草稿、跨批次合并统计与生成快照。"""
import json, math, re
from collections import OrderedDict, defaultdict, Counter
from store import get, listing, now, uid, check, pack
from engine import analyze
from scenarios import scenario_kind
from report_tables import stage as stage_text
from distribution import profiles

JUDGEMENTS = ('合格', '有条件合格', '不合格', '待判定')
DEFAULT_HEADER = '可靠性测试报告'
DEFAULT_FOOTER = ''


def stage_signature(g):
    """用于判断多个批次能否合并为同一测试项目；不含日期和来源。"""
    out = []
    for n in g['nodes']:
        out.append((str(n.get('label') or '').strip(), str(n.get('stress') or '').strip(),
                    n.get('plan') or None, n.get('hours'), str(n.get('level') or ''),
                    str(n.get('unit') or ''), str(n.get('rest') or '')))
    return out


def default_title(groups):
    g = groups[0]
    model = (g.get('model') or '').strip()
    task = (g.get('task') or '').strip()
    labels = [str(n.get('label') or '').strip() for n in g.get('nodes', [])]
    last = labels[-1] if labels else ''
    if task and task not in (model, model + ' 认证', model + '认证'):
        return task
    if last and last not in ('静态', '初测', '初始静态', '后测', '阶段 1') and not re.fullmatch(r'\d+(?:\.\d+)?\s*(?:h|H|A|V|次)?', last):
        return last
    return task or (g.get('group') or '').strip() or model


def judgement_from_conclusion(raw):
    return {'通过': '合格', '不通过': '不合格'}.get(raw, '待判定')


def condition_text(merged):
    parts = []
    for s in merged['stages']:
        bits = [s['display']]
        if s.get('stress'):
            bits.append(s['stress'])
        if s.get('rest') and '静置' not in s['display']:
            bits.append('静置 ' + s['rest'])
        parts.append('，'.join(bits))
    return ' → '.join(parts)


def source_info(g):
    a = analyze(g, summary=True)
    failed = {s for t in a['matrix'] for s, e in t['cells'].items() if e == '失效'}
    stats = a.get('stats') or []
    return dict(id=g['id'], v=g['v'], model=g['model'], task=g['task'], group=g['group'],
                batch=g.get('batch') or '', nodes=[n.get('label') or '' for n in g['nodes']],
                nodes_text=' → '.join(str(n.get('label') or '') for n in g['nodes']),
                ids=len(a['ids']), failures=len(failed), bad=len(a['first']),
                date=str(stats[-1]['date'])[:10] if stats and stats[-1].get('date') else '',
                kind=scenario_kind(g), title=default_title([g]),
                sig=json.dumps(stage_signature(g), ensure_ascii=False))


def default_draft(db, model):
    stamp = now()
    prof = profiles(db).get(model, {})
    return dict(
        model=model,
        meta=dict(report_no='RQ-' + model + '-' + stamp[:10].replace('-', ''),
                  material_name=model, material_no='', supplier_model=model,
                  brand=str(prof.get('brand') or ''), supplier='', remark='', conclusion='',
                  prepared=dict(name='', date=''), checked=dict(name='', date=''),
                  approved=dict(name='', date=''), header=DEFAULT_HEADER, footer=DEFAULT_FOOTER),
        revisions=[dict(version='001', date=stamp[:7].replace('-', '/'), content='首次发布', editor='')],
        equipment=[], modules=[])


def normalize_draft(db, model, body):
    base = default_draft(db, model)
    if not isinstance(body, dict):
        return base
    meta = dict(base['meta'])
    src_meta = body.get('meta') if isinstance(body.get('meta'), dict) else {}
    for k in meta:
        if k in ('prepared', 'checked', 'approved'):
            v = src_meta.get(k) if isinstance(src_meta.get(k), dict) else {}
            meta[k] = dict(name=str(v.get('name') or '').strip(), date=str(v.get('date') or '').strip())
        elif k in src_meta:
            meta[k] = str(src_meta.get(k) or '').strip()
    revisions = []
    for r in body.get('revisions') or []:
        if isinstance(r, dict):
            revisions.append({k: str(r.get(k) or '').strip() for k in ('version', 'date', 'content', 'editor')})
    equipment = []
    for e in body.get('equipment') or []:
        if isinstance(e, dict):
            equipment.append({k: str(e.get(k) or '').strip() for k in ('name', 'model', 'serial', 'calibrated')})
    modules = []
    for raw in body.get('modules') or []:
        if not isinstance(raw, dict):
            continue
        sources = []
        for s in raw.get('sources') or []:
            if not isinstance(s, dict) or not s.get('gid'):
                continue
            try:
                v = int(s.get('v'))
            except Exception:
                v = None
            if v is not None:
                sources.append(dict(gid=str(s['gid']), v=v))
        modules.append(dict(id=str(raw.get('id') or uid()), title=str(raw.get('title') or '').strip(),
                            standard=str(raw.get('standard') or '').strip(),
                            condition=str(raw.get('condition') or '').strip(),
                            remark=str(raw.get('remark') or '').strip(),
                            judgement=raw.get('judgement') if raw.get('judgement') in JUDGEMENTS else '',
                            include_trend=bool(raw.get('include_trend', True)),
                            include_detail=bool(raw.get('include_detail', True)), sources=sources))
    return dict(model=model, meta=meta, revisions=revisions, equipment=equipment, modules=modules)


def load_draft(db, model):
    row = db.execute('SELECT body FROM qual_drafts WHERE model=?', (model,)).fetchone()
    return normalize_draft(db, model, json.loads(row['body']) if row else None)


def merge_groups(groups, detail=True):
    """合并同一型号、同一测试项目的多个批次试验组。阶段结构必须一致。"""
    check(groups, '请至少选择一个试验组')
    model = groups[0]['model']
    for g in groups:
        check(g['model'] == model, '所选试验组不属于同一型号')
    sig0 = stage_signature(groups[0])
    kind = scenario_kind(groups[0])
    for g in groups[1:]:
        check(stage_signature(g) == sig0, '所选试验组的测量阶段不一致，无法合并为同一测试项目')
        check(scenario_kind(g) == kind, '所选试验组的试验类型不一致，无法合并为同一测试项目')
    analyses = [analyze(g, 0, len(g['nodes']) - 1) for g in groups]
    n = len(groups)
    k = len(groups[0]['nodes'])
    prefixes = [(g.get('batch') or g.get('group') or g.get('task') or g['id']).strip() or g['id'] for g in groups]
    dup_prefix = {p for p, c in Counter(prefixes).items() if c > 1}

    def sample_label(gi, s):
        if n == 1:
            return s
        p = prefixes[gi]
        return (p + '-' + groups[gi]['id'][:4] + '-' + s) if p in dup_prefix else (p + '-' + s)

    param_meta = OrderedDict()
    pk_maps = []
    for g, a in zip(groups, analyses):
        counts = defaultdict(int)
        m = {}
        for p in a['params']:
            base = (p['param'], p.get('condition') or '', p.get('method') or '', p.get('unit') or '')
            idx = counts[base]
            counts[base] += 1
            key = base + (idx,)
            m[p['pk']] = key
            if key not in param_meta:
                param_meta[key] = dict(param=p['param'], condition=p.get('condition') or '',
                                       method=p.get('method') or '', unit=p.get('unit') or '')
        pk_maps.append(m)

    total_samples = sum(len(a['ids']) for a in analyses)
    total_formal = sum(len(a.get('formal') or []) for a in analyses)
    batches = {g.get('batch') or g.get('group') or g['id'] for g in groups}
    all_bad = set()
    all_failed = set()
    for gi, (g, a) in enumerate(zip(groups, analyses)):
        formal = a.get('formal') or []
        for x in formal:
            if any((g['nodes'][j].get('events') or {}).get(x) == '失效' for j in range(k)):
                all_failed.add((gi, x))
        for s in a['stats']:
            for x in (s.get('bad') or []):
                all_bad.add((gi, x))

    nodes = groups[0]['nodes']
    stages = []
    for i in range(k):
        node = nodes[i]
        meta = dict(i=i, label=str(node.get('label') or ''), stress=str(node.get('stress') or ''),
                    plan=node.get('plan'), hours=node.get('hours'), level=str(node.get('level') or ''),
                    unit=str(node.get('unit') or ''), rest=str(node.get('rest') or ''))
        meta['display'] = stage_text(meta, kind)
        dates = []
        agg = dict(ids=0, confirmed=0, total=0, repeat=0, p=0, f=0, instrument_f=0, spec=0,
                   drift=0, bad=0, fail=0, cumulative=0)
        bad_ids, fail_ids = [], []
        for gi, (g, a) in enumerate(zip(groups, analyses)):
            s = a['stats'][i]
            if s.get('date'):
                dates.append(str(s['date'])[:10])
            for key in ('ids', 'confirmed', 'total', 'repeat', 'p', 'f'):
                agg[key] += s.get(key) or 0
            bad_set = set(s.get('bad') or [])
            agg['bad'] += len(bad_set)
            bad_ids.extend(sample_label(gi, x) for x in a['ids'] if x in bad_set)
            f_ids = {t['id'] for t in a['attempts'] if t['i'] == i and 'F' in str(t.get('pf') or '').upper()}
            agg['instrument_f'] += len(f_ids)
            spec_ids = {r['id'] for r in a['records'] if r['i'] == i and r.get('spec') == '超规'}
            agg['spec'] += len(spec_ids)
            drift_ids = {r['id'] for r in a['comparisons'] if r['i'] == i and any(
                (r.get(q) or {}).get('degradation') == '退化超限' for q in ('adj', 'initial', 'ref'))}
            agg['drift'] += len(drift_ids)
            formal = a.get('formal') or []
            failed_here = [x for x in formal if (g['nodes'][i].get('events') or {}).get(x) == '失效']
            agg['fail'] += len(failed_here)
            fail_ids.extend(sample_label(gi, x) for x in failed_here)
            cum = {x for j in range(i + 1) for x in formal if (g['nodes'][j].get('events') or {}).get(x) == '失效'}
            agg['cumulative'] += len(cum)
        meta.update(agg)
        if dates:
            lo, hi = min(dates), max(dates)
            meta['date'] = lo if lo == hi else lo + ' ~ ' + hi
        else:
            meta['date'] = ''
        meta['ratio'] = (agg['bad'] / agg['ids']) if agg['ids'] else None
        meta['bad_ids'] = bad_ids
        meta['fail_ids'] = fail_ids
        stages.append(meta)

    raw = [a.get('conclusion') for a in analyses]
    if any(x == '不通过' for x in raw):
        conclusion_raw = '不通过'
    elif raw and all(x == '通过' for x in raw):
        conclusion_raw = '通过'
    else:
        conclusion_raw = '待判定'

    params = []
    param_stats = []
    detail_tables = []
    if detail:
        vals, trends, init_chg, comp_maps, rec_maps = [], [], [], [], []
        for gi, (g, a) in enumerate(zip(groups, analyses)):
            m = pk_maps[gi]
            vd = defaultdict(list)
            for r in a['records']:
                if r.get('v') is not None and r['pk'] in m:
                    vd[(r['i'], m[r['pk']])].append(r['v'])
            vals.append(vd)
            td = defaultdict(lambda: [0, 0.0, 0, 0.0])
            for i in range(k):
                for t in (a['stats'][i].get('trends') or []):
                    key = m.get(t['pk'])
                    if key is None:
                        continue
                    cell = td[(i, key)]
                    nn = t.get('n') or 0
                    pp = t.get('paired') or 0
                    cell[0] += nn
                    if t.get('avg') is not None:
                        cell[1] += t['avg'] * nn
                    cell[2] += pp
                    if t.get('change') is not None:
                        cell[3] += t['change'] * pp
            trends.append(td)
            idict = defaultdict(lambda: [0.0, 0])
            cmap = {}
            for r in a['comparisons']:
                key = m.get(r['pk'])
                if key is None:
                    continue
                cmap[(r['i'], r['id'], key)] = r
                ini = r.get('initial') or {}
                if r['i'] > 0 and ini.get('d') is not None:
                    cell = idict[(r['i'], key)]
                    cell[0] += ini['d']
                    cell[1] += 1
            init_chg.append(idict)
            comp_maps.append(cmap)
            rec_maps.append({r['rid']: r for r in a['records']})

        for key, pm in param_meta.items():
            if pm['param'].lower() == 'contest':
                continue
            params.append(dict(pm))
            prows, series = [], []
            for i in range(k):
                vv = []
                for gi in range(n):
                    vv.extend(vals[gi].get((i, key), []))
                cnt = len(vv)
                mean = sum(vv) / cnt if cnt else None
                std = math.sqrt(sum((x - mean) ** 2 for x in vv) / (cnt - 1)) if cnt > 1 else None
                pn = sum(trends[gi][(i, key)][2] for gi in range(n))
                ch = sum(trends[gi][(i, key)][3] for gi in range(n))
                adj = ch / pn if pn else None
                inits = [init_chg[gi].get((i, key)) for gi in range(n)]
                icnt = sum(c[1] for c in inits if c)
                ich = sum(c[0] for c in inits if c)
                init_mean = ich / icnt if icnt else None
                prows.append(dict(param=pm['param'], condition=pm['condition'], method=pm['method'], unit=pm['unit'],
                                  stage=stages[i]['display'], stage_index=i, n=cnt, mean=mean, std=std,
                                  paired=pn, change=adj, init_n=icnt, init_change=init_mean))
                series.append(dict(label='M%d %s' % (i, stages[i]['display']), n=cnt, mean=mean, std=std))
            param_stats.append(dict(pm, key=key, rows=prows, series=series))

        for pm in param_stats:
            key = pm['key']
            rows = []
            for gi, (g, a) in enumerate(zip(groups, analyses)):
                m = pk_maps[gi]
                pks = [pk for pk, kk in m.items() if kk == key]
                if not pks:
                    continue
                pk = pks[0]
                cmap = comp_maps[gi]
                rmap = rec_maps[gi]
                confirmed = {t['id'] for t in a['attempts'] if t.get('confirmed')}
                f_ids = {t['id'] for t in a['attempts'] if 'F' in str(t.get('pf') or '').upper()}
                spec_ids = {r['id'] for r in a['records'] if r.get('spec') == '超规'}
                drift_ids = {r['id'] for r in a['comparisons'] if any(
                    (r.get(q) or {}).get('degradation') == '退化超限' for q in ('adj', 'initial', 'ref'))}
                fail_ids = {x for j in range(k) for x in (a.get('formal') or [])
                            if (g['nodes'][j].get('events') or {}).get(x) == '失效'}
                withdraw = {x for j in range(k) for x, e in (g['nodes'][j].get('events') or {}).items()
                            if e in ('主动撤样', '通过后撤样')}
                for s in a['ids']:
                    values = []
                    missing = False
                    for i in range(k):
                        c = cmap.get((i, s, key))
                        if c is None:
                            values.append('—')
                            continue
                        if c.get('current') is not None:
                            values.append(fmt_num(c['current']))
                        elif c.get('rid') and c['rid'] in rmap:
                            values.append(str(rmap[c['rid']].get('text') or '—'))
                        else:
                            values.append('—')
                            if c.get('spec') in ('缺测', '选用行缺项') or c.get('excluded'):
                                missing = True
                    if all(v == '—' for v in values):
                        missing = True
                    lastc = cmap.get((k - 1, s, key)) if k else None
                    delta = ((lastc or {}).get('initial') or {}).get('d') if lastc else None
                    flags = []
                    if s not in confirmed:
                        flags.append('待配对')
                    if missing:
                        flags.append('缺测')
                    if s in f_ids:
                        flags.append('仪器F')
                    if s in spec_ids:
                        flags.append('超规')
                    if s in drift_ids:
                        flags.append('退化超限')
                    if s in fail_ids:
                        flags.append('确认失效')
                    if s in withdraw:
                        flags.append('撤样')
                    rows.append(dict(id=sample_label(gi, s), values=values, delta=delta,
                                     flags='、'.join(dict.fromkeys(flags))))
            detail_tables.append(dict(param=pm['param'], condition=pm['condition'], method=pm['method'],
                                      unit=pm['unit'], rows=rows))

    sources = []
    for g, a in zip(groups, analyses):
        stats = a.get('stats') or []
        sources.append(dict(gid=g['id'], v=g.get('v'), task=g.get('task'), group=g.get('group'),
                            batch=g.get('batch') or '',
                            date=str(stats[-1]['date'])[:10] if stats and stats[-1].get('date') else ''))
    return dict(model=model, kind=kind, stages=stages, sample_count=total_samples, formal_count=total_formal,
                batch_count=len(batches), failures=len(all_failed), anomalies=len(all_bad),
                conclusion_raw=conclusion_raw, params=params, param_stats=param_stats, detail=detail_tables,
                sources=sources)


def fmt_num(v):
    if v is None:
        return '—'
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, int):
        return str(v)
    if not isinstance(v, (int, float)) or not math.isfinite(v):
        return '—'
    return format(float(v), '.6g')


def module_preview(db, mod, model, source_map):
    missing, stale, groups, states = [], [], [], {}
    for src in mod.get('sources') or []:
        gid, v = src.get('gid'), src.get('v')
        s = source_map.get(gid)
        if not s or s['model'] != model:
            missing.append(gid)
            states[gid] = dict(missing=True, v=v, latest=None)
            continue
        latest = s['v']
        if v != latest:
            stale.append(dict(gid=gid, v=v, latest=latest))
        states[gid] = dict(missing=False, v=v, latest=latest)
        try:
            g = get(db, gid, v)
        except ValueError:
            missing.append(gid)
            states[gid]['missing'] = True
            continue
        groups.append(g)
    base = dict(id=mod.get('id'), states=states, missing=missing, stale=stale, error=None, title='',
                auto_condition='', auto_judgement='待判定', conclusion_raw='', sample_count=0, formal_count=0,
                batch_count=0, failures=0, anomalies=0, stages=[], kind='')
    if missing:
        return dict(base, error='来源试验已删除，请移除后再保存或生成')
    try:
        m = merge_groups(groups, detail=False)
        return dict(base, title=default_title(groups), auto_condition=condition_text(m),
                    auto_judgement=judgement_from_conclusion(m['conclusion_raw']), conclusion_raw=m['conclusion_raw'],
                    sample_count=m['sample_count'], formal_count=m['formal_count'], batch_count=m['batch_count'],
                    failures=m['failures'], anomalies=m['anomalies'], stages=[s['display'] for s in m['stages']],
                    kind=m['kind'])
    except ValueError as exc:
        return dict(base, error=str(exc))


def qual_history(db, model):
    rows = db.execute('SELECT id,stamp,body FROM qual_reports WHERE model=? ORDER BY stamp DESC,rowid DESC',
                      (model,)).fetchall()
    out = []
    for r in rows:
        try:
            b = json.loads(r['body'])
        except Exception:
            b = {}
        out.append(dict(id=r['id'], stamp=r['stamp'], model=model,
                        report_no=(b.get('meta') or {}).get('report_no', ''),
                        modules=len(b.get('modules') or [])))
    return out


def qual_load(db, model):
    model = (model or '').strip()
    groups = [g for g in listing(db) if g['model'] == model]
    check(groups, '该型号没有已入库的试验')
    draft = load_draft(db, model)
    sources = [source_info(g) for g in groups]
    source_map = {s['id']: s for s in sources}
    previews = {mod['id']: module_preview(db, mod, model, source_map) for mod in draft['modules']}
    return dict(draft=draft, sources=sources, previews=previews, history=qual_history(db, model))


def save_draft(db, model, data):
    model = (model or '').strip()
    groups = [g for g in listing(db) if g['model'] == model]
    check(groups, '该型号没有已入库的试验')
    base = default_draft(db, model)
    data = data if isinstance(data, dict) else {}
    meta = dict(base['meta'])
    src_meta = data.get('meta') if isinstance(data.get('meta'), dict) else {}
    for k in meta:
        if k in ('prepared', 'checked', 'approved'):
            v = src_meta.get(k) if isinstance(src_meta.get(k), dict) else {}
            meta[k] = dict(name=str(v.get('name') or '').strip(), date=str(v.get('date') or '').strip())
        elif k in src_meta:
            meta[k] = str(src_meta.get(k) or '').strip()
    revisions = []
    for r in data.get('revisions') or []:
        if isinstance(r, dict):
            revisions.append({k: str(r.get(k) or '').strip() for k in ('version', 'date', 'content', 'editor')})
    equipment = []
    for e in data.get('equipment') or []:
        if isinstance(e, dict):
            equipment.append({k: str(e.get(k) or '').strip() for k in ('name', 'model', 'serial', 'calibrated')})
    modules, seen, module_ids = [], set(), set()
    for raw in data.get('modules') or []:
        if not isinstance(raw, dict):
            continue
        mid = str(raw.get('id') or uid())
        if mid in module_ids:
            mid = uid()
        module_ids.add(mid)
        sources, group_objs = [], []
        for src in raw.get('sources') or []:
            if not isinstance(src, dict):
                continue
            gid = str(src.get('gid') or '')
            if not gid:
                continue
            check(gid not in seen, '同一试验组不能重复加入报告')
            row = db.execute('SELECT max(v) FROM versions WHERE gid=?', (gid,)).fetchone()
            latest = row[0] if row else None
            check(latest is not None, '来源试验已删除，请移除后再保存')
            try:
                v = int(src.get('v', latest))
            except Exception:
                v = latest
            check(db.execute('SELECT 1 FROM versions WHERE gid=? AND v=?', (gid, v)).fetchone(), '所选试验版本不存在，请刷新')
            gv = get(db, gid, v)
            check(gv['model'] == model, '所选试验组不属于当前型号')
            sources.append(dict(gid=gid, v=v))
            group_objs.append(gv)
            seen.add(gid)
        check(sources, '测试项目至少需要一个试验组')
        sigs = [stage_signature(g) for g in group_objs]
        check(all(sig == sigs[0] for sig in sigs[1:]), '所选试验组的测量阶段不一致，无法合并为同一测试项目')
        kinds = [scenario_kind(g) for g in group_objs]
        check(all(kk == kinds[0] for kk in kinds[1:]), '所选试验组的试验类型不一致，无法合并为同一测试项目')
        title = str(raw.get('title') or '').strip() or default_title(group_objs)
        judgement = str(raw.get('judgement') or '').strip()
        check(not judgement or judgement in JUDGEMENTS, '结果判断无效')
        modules.append(dict(id=mid, title=title, standard=str(raw.get('standard') or '').strip(),
                            condition=str(raw.get('condition') or '').strip(),
                            remark=str(raw.get('remark') or '').strip(), judgement=judgement,
                            include_trend=bool(raw.get('include_trend', True)),
                            include_detail=bool(raw.get('include_detail', True)), sources=sources))
    draft = dict(model=model, meta=meta, revisions=revisions, equipment=equipment, modules=modules)
    db.execute('INSERT OR REPLACE INTO qual_drafts(model,stamp,body) VALUES(?,?,?)', (model, now(), pack(draft)))
    return draft


def auto_conclusion(model, modules):
    n = len(modules)
    samples = sum(m['data']['sample_count'] for m in modules)
    failures = sum(m['data']['failures'] for m in modules)
    c = Counter(m['judgement'] for m in modules)
    parts = ['%s %d 项' % (k, c[k]) for k in JUDGEMENTS if c.get(k)]
    return '本报告对 %s 共纳入 %d 项可靠性试验，合计 %d 颗样品，确认失效 %d 颗。结果判断：%s。' % (
        model, n, samples, failures, '、'.join(parts) or '—')


def generate_report(db, model):
    model = (model or '').strip()
    draft = load_draft(db, model)
    check(draft['modules'], '请先添加至少一个可靠性测试项目')
    modules = []
    for mod in draft['modules']:
        groups = []
        for src in mod['sources']:
            gid, v = src['gid'], src['v']
            row = db.execute('SELECT max(v) FROM versions WHERE gid=?', (gid,)).fetchone()
            check(row and row[0] is not None, '来源试验已删除，请先移除：' + gid)
            check(row[0] == v, '试验组数据已更新，请刷新到最新版本后再生成：' + (mod.get('title') or gid))
            g = get(db, gid, v)
            check(g['model'] == model, '所选试验组不属于当前型号')
            groups.append(g)
        m = merge_groups(groups, detail=True)
        auto_title = default_title(groups)
        auto_condition = condition_text(m)
        auto_judgement = judgement_from_conclusion(m['conclusion_raw'])
        judgement = mod.get('judgement') or auto_judgement
        modules.append(dict(id=mod['id'], title=mod.get('title') or auto_title,
                            standard=mod.get('standard') or '', condition=mod.get('condition') or auto_condition,
                            remark=mod.get('remark') or '', judgement=judgement, judgement_auto=auto_judgement,
                            manual=bool(mod.get('judgement')), include_trend=mod.get('include_trend', True),
                            include_detail=mod.get('include_detail', True), data=m))
    rid = 'Q-' + uid()[:10]
    stamp = now()
    conclusion = draft['meta'].get('conclusion') or auto_conclusion(model, modules)
    try:
        from docx_report import build_report
    except ImportError as exc:
        raise ValueError('生成 Word 报告需要 python-docx，请先执行 pip install -r requirements.txt') from exc
    blob = build_report(model, draft, modules, conclusion, stamp, rid)
    snap_mods = []
    for m in modules:
        snap_mods.append(dict(id=m['id'], title=m['title'], standard=m['standard'], condition=m['condition'],
                              remark=m['remark'], judgement=m['judgement'], include_trend=m['include_trend'],
                              include_detail=m['include_detail'],
                              sources=[dict(gid=s['gid'], v=s['v'], task=s.get('task'), group=s.get('group'),
                                            batch=s.get('batch')) for s in m['data']['sources']],
                              sample_count=m['data']['sample_count'], failures=m['data']['failures']))
    snapshot = dict(model=model, meta=draft['meta'], revisions=draft['revisions'], equipment=draft['equipment'],
                    generated=stamp, report_id=rid, conclusion_text=conclusion, modules=snap_mods)
    db.execute('INSERT INTO qual_reports(id,model,stamp,body,content) VALUES(?,?,?,?,?)',
               (rid, model, stamp, pack(snapshot), blob))
    return dict(id=rid, stamp=stamp, url='/qual-report/' + rid, report_no=draft['meta'].get('report_no', ''),
                history=qual_history(db, model))


def delete_qual_report(db, model, rid, confirm):
    check(confirm is True, '请确认永久删除')
    cur = db.execute('DELETE FROM qual_reports WHERE id=? AND model=?', (rid, model))
    check(cur.rowcount == 1, '报告不存在或不属于该型号')
    return dict(history=qual_history(db, model))
