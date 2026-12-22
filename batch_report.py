"""同型号同实验的多批次汇总和各试验完整测量表。"""
import re
from collections import defaultdict

from store import check, get, now
from engine import analyze
from scenarios import scenario_kind
from qual_report import stage_signature
from report import render_workbook
from report_tables import fx, grouped, measurement_table, tab

SUMMARY_NAME = '批次汇总'


def batch_label(g):
    return str(g.get('batch') or g.get('group') or g.get('id') or '未命名批次')


def workbook_title(g):
    return '    '.join(filter(None, [
        g.get('model'),
        g.get('batch') or g.get('group'),
        g.get('task') if g.get('task') != g.get('model') + ' 认证' else '',
    ]))


def load_groups(db, items):
    check(isinstance(items, list) and items, '请选择需要汇总的试验批次')
    groups = []
    for item in items:
        check(isinstance(item, dict) and item.get('id'), '所选试验缺少编号')
        g = get(db, item['id'])
        check(g.get('v') == item.get('v'),
              f'试验“{batch_label(g)}”已更新，请刷新列表后再导出')
        groups.append(g)
    return validate_groups(groups)


def validate_groups(groups):
    check(len(groups) >= 2, '请至少选择两个同型号批次')
    check(len({g['id'] for g in groups}) == len(groups), '请勿重复选择同一项试验')
    model = groups[0].get('model')
    check(model and all(g.get('model') == model for g in groups),
          '所选试验必须属于同一器件型号')
    signature = stage_signature(groups[0])
    kind = scenario_kind(groups[0])
    for g in groups[1:]:
        check(stage_signature(g) == signature,
              '所选试验的阶段结构不一致，不能按同一实验汇总')
        check(scenario_kind(g) == kind,
              '所选试验的试验类型不一致，不能按同一实验汇总')
    return groups


def summary_tab(model, batches):
    """组内沿用测量表的编号顺序和分析结果，跨独立试验组不推定实物相同。"""
    rows, marked = [], []
    for row, entries in enumerate(batches.values(), 5):
        label = batch_label(entries[0][0])
        total = 0
        failed, abnormal = 0, []
        for g, ids, bad, sheet in entries:
            total += len(ids)
            failures = {sid for n in g['nodes'] for sid, event in n['events'].items()
                        if event == '失效'}
            # 仅同批次含多个独立试验时加表序号，防止不同组的同号样品混淆。
            prefix = (sheet.split('-', 1)[0] + '表 / ') if len(entries) > 1 else ''
            failed += len(failures.intersection(ids))
            abnormal.extend(prefix + sid for sid in ids if sid in bad)
        ratio = fx(f'IF(C{row}>0,E{row}/C{row},"")', len(abnormal) / total if total else '')
        rows.append([label, total, failed, len(abnormal), ratio, '、'.join(abnormal) or None])
        if failed:
            marked.append(f'D{row}')
        if abnormal:
            marked.append(f'E{row}')

    headers = ['批次', '样品数', '确认失效数', '异常合计', '异常占比', '异常编号']
    t = tab(SUMMARY_NAME, f'{model}    批次失效汇总', headers, [18, 11, 14, 12, 12, 44],
            rows, formats={'F': '0.00%'}, compact=True)
    grouped(t, '', [('测量', 2), ('测试结果', 4)], marked, compact=True)
    t.update(filter=False, freeze=None, paperSize=9, fitToHeight=0,
             printRows='$1:$4', printCols='$B:$C')
    return t


def sheet_name(index, label, used):
    cleaned = re.sub(r'[\\/?*\[\]:]+', '-', f'{index + 1:02d}-{label}').strip('- ')
    name = cleaned[:31] or f'{index + 1:02d}'
    if name.lower() == 'history':
        name = f'{index + 1:02d}-批次'
    base = name
    n = 2
    while name.lower() in used:
        suffix = f'-{n}'
        name = base[:31 - len(suffix)] + suffix
        n += 1
    used.add(name.lower())
    return name


def build_tabs(groups):
    batches = defaultdict(list)
    sheets, used = [], {SUMMARY_NAME.lower()}
    for index, g in enumerate(groups):
        a = analyze(g, 0, len(g['nodes']) - 1)
        indices = list(range(len(g['nodes'])))
        title = workbook_title(g) + '    测试数据'
        t = measurement_table(g, a, indices, scenario_kind(g), title, 'adj', False)
        t['name'] = sheet_name(index, batch_label(g), used)
        sheets.append(t)
        # 未记录批次的试验仍按组展示，避免把所有未知批次合为一批。
        key = ('batch', g['batch']) if g.get('batch') else ('group', g['id'])
        batches[key].append((g, a['ids'], a['first'], t['name']))
    return [summary_tab(groups[0]['model'], batches), *sheets]


def export_batch(db, items):
    groups = load_groups(db, items)
    tabs = build_tabs(groups)
    filename = f"{groups[0].get('model')}-多批次试验汇总-{now()[:10]}.xlsx"
    return render_workbook(tabs), filename
