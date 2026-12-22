"""按《可靠性测试报告》模板生成 Word 文档。"""
import io, math, os, tempfile
from pathlib import Path
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from qual_report import fmt_num, JUDGEMENTS, DEFAULT_HEADER, DEFAULT_FOOTER

CONTENT_W = 17.5
FONT_BODY = '宋体'
FONT_HEAD = '微软雅黑'
COLOR_HEAD = '000080'
COLOR_MUTED = '5B7185'


def _font(run, name=FONT_BODY, size=None, bold=None, color=None):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn('w:rFonts'))
    if rf is None:
        rf = OxmlElement('w:rFonts')
        rpr.insert(0, rf)
    for attr in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
        rf.set(qn(attr), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)


def _style_font(style, name, size=None, bold=None, color=None):
    style.font.name = name
    rpr = style.element.get_or_add_rPr()
    rf = rpr.find(qn('w:rFonts'))
    if rf is None:
        rf = OxmlElement('w:rFonts')
        rpr.insert(0, rf)
    for attr in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
        rf.set(qn(attr), name)
    if size is not None:
        style.font.size = Pt(size)
    if bold is not None:
        style.font.bold = bold
    if color is not None:
        style.font.color.rgb = RGBColor.from_string(color)


def _para(doc, text='', size=10.5, bold=False, font=FONT_BODY, color=None, align=None,
          before=0, after=2, indent=None):
    p = doc.add_paragraph()
    if align == 'center':
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align == 'right':
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.15
    if indent is not None:
        p.paragraph_format.first_line_indent = Pt(indent)
    if text:
        r = p.add_run(text)
        _font(r, font, size, bold, color)
    return p


def _heading(doc, text, level=1):
    p = doc.add_paragraph(style='Heading %d' % level)
    p.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    p.paragraph_format.space_after = Pt(6 if level == 1 else 4)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    _font(r, FONT_HEAD, 14 if level == 1 else 12, True, COLOR_HEAD)
    return p


def _subheading(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    _font(r, FONT_HEAD, 10, True, '123559')
    return p


def _shade(cell, color):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = tcpr.find(qn('w:shd'))
    if shd is None:
        shd = OxmlElement('w:shd')
        tcpr.append(shd)
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), color)


def _cell(cell, text, size=8, bold=False, font=FONT_BODY, color=None, align='center'):
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    p = cell.paragraphs[0]
    for extra in list(cell.paragraphs[1:]):
        extra._element.getparent().remove(extra._element)
    p.alignment = {'left': WD_ALIGN_PARAGRAPH.LEFT, 'center': WD_ALIGN_PARAGRAPH.CENTER,
                   'right': WD_ALIGN_PARAGRAPH.RIGHT}[align]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.0
    for r in list(p.runs):
        r._element.getparent().remove(r._element)
    lines = str('' if text is None else text).split('\n')
    for i, line in enumerate(lines):
        if i:
            p.add_run().add_break()
        r = p.add_run(line)
        _font(r, font, size, bold, color)


def _table(doc, rows, cols, widths):
    t = doc.add_table(rows=rows, cols=cols)
    t.style = 'Table Grid'
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    tblpr = t._tbl.tblPr
    tw = tblpr.find(qn('w:tblW'))
    if tw is None:
        tw = OxmlElement('w:tblW')
        tblpr.append(tw)
    tw.set(qn('w:w'), str(int(sum(widths) * 567)))
    tw.set(qn('w:type'), 'dxa')
    mar = OxmlElement('w:tblCellMar')
    for side, val in (('top', '30'), ('left', '65'), ('bottom', '30'), ('right', '65')):
        el = OxmlElement('w:' + side)
        el.set(qn('w:w'), val)
        el.set(qn('w:type'), 'dxa')
        mar.append(el)
    look = tblpr.find(qn('w:tblLook'))
    if look is not None:
        look.addprevious(mar)
    else:
        tblpr.append(mar)
    for i, w in enumerate(widths):
        t.columns[i].width = Cm(w)
    for row in t.rows:
        for i, c in enumerate(row.cells):
            c.width = Cm(widths[i])
    return t


def _scale(widths):
    total = sum(widths)
    out = [round(w * CONTENT_W / total, 2) for w in widths]
    out[-1] = round(CONTENT_W - sum(out[:-1]), 2)
    return out


def _header_row(row):
    trpr = row._tr.get_or_add_trPr()
    el = OxmlElement('w:tblHeader')
    trpr.append(el)


def _data_table(doc, headers, rows, widths, size=8, header_size=8, aligns=None, header_fill='D9D9D9'):
    t = _table(doc, len(rows) + 1, len(headers), widths)
    for j, h in enumerate(headers):
        c = t.rows[0].cells[j]
        _cell(c, h, header_size, True, FONT_HEAD, '173651', 'center')
        _shade(c, header_fill)
    _header_row(t.rows[0])
    for i, row in enumerate(rows, 1):
        for j, v in enumerate(row):
            al = (aligns[j] if aligns else 'center')
            _cell(t.rows[i].cells[j], v, size, False, FONT_BODY, None, al)
    return t


def _merge(table, r1, c1, r2, c2):
    return table.cell(r1, c1).merge(table.cell(r2, c2))


def _field(paragraph, instr, placeholder='1', size=9, font=FONT_BODY):
    run = paragraph.add_run()
    _font(run, font, size)
    begin = OxmlElement('w:fldChar')
    begin.set(qn('w:fldCharType'), 'begin')
    it = OxmlElement('w:instrText')
    it.set(qn('xml:space'), 'preserve')
    it.text = ' %s ' % instr
    sep = OxmlElement('w:fldChar')
    sep.set(qn('w:fldCharType'), 'separate')
    t = OxmlElement('w:t')
    t.text = placeholder
    end = OxmlElement('w:fldChar')
    end.set(qn('w:fldCharType'), 'end')
    for el in (begin, it, sep, t, end):
        run._r.append(el)


def _bottom_border(p):
    ppr = p._p.get_or_add_pPr()
    pbdr = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '6')
    bottom.set(qn('w:space'), '1')
    bottom.set(qn('w:color'), '7F9BAF')
    pbdr.append(bottom)
    ppr.append(pbdr)


def _judgement(j):
    opts = ['合格', '有条件合格', '不合格']
    if j in opts:
        return '　'.join(('☑ ' if o == j else '□ ') + o for o in opts)
    return '　'.join('□ ' + o for o in opts) + '　（待判定）'


def _delta(v):
    if v is None:
        return '—'
    try:
        f = float(v)
        if f == 0:
            return '0'
        return format(f, '+.6g')
    except Exception:
        return str(v)


def _num(v):
    if v is None or v == '':
        return '—'
    if isinstance(v, str):
        return v
    try:
        return format(float(v), 'g')
    except Exception:
        return str(v)


def _pct(v):
    if v is None:
        return '—'
    try:
        return '%.2f%%' % (float(v) * 100)
    except Exception:
        return '—'


def _trend_png(module):
    ps = [p for p in module['data']['param_stats'] if any(s['n'] for s in p['series'])]
    if len(module['data']['stages']) < 2 or not ps:
        return None
    try:
        mpl_dir = Path(tempfile.gettempdir()) / 'rel-mpl'
        mpl_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault('MPLCONFIGDIR', str(mpl_dir))
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except Exception as exc:
        raise ValueError('生成趋势图需要 matplotlib，请先安装 requirements.txt 中的依赖') from exc
    plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'SimSun', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False
    n = len(ps)
    cols = 2 if n > 1 else 1
    rows = (n + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(7.2, max(2.5 * rows, 2.5)), squeeze=False)
    for idx, p in enumerate(ps):
        ax = axes[idx // cols][idx % cols]
        series = p['series']
        xs = list(range(len(series)))
        ys = [s['mean'] if s['mean'] is not None else float('nan') for s in series]
        es = [(s['std'] or 0) if (s['n'] or 0) > 1 else 0 for s in series]
        ax.errorbar(xs, ys, yerr=es, fmt='-o', color='#087F83', ecolor='#72b6b8',
                    elinewidth=0.8, capsize=2.5, markersize=3.5, linewidth=1.2)
        labels = [s['label'] for s in series]
        rotate = max(len(x) for x in labels) > 8
        ax.set_xticks(xs)
        ax.set_xticklabels(labels, fontsize=6.5, rotation=15 if rotate else 0,
                           ha='right' if rotate else 'center')
        ax.set_title(p['param'] + ((' (' + p['unit'] + ')') if p.get('unit') else ''), fontsize=8, color='#123559')
        ax.tick_params(axis='y', labelsize=6.5)
        ax.grid(True, linestyle='--', linewidth=0.5, alpha=0.35)
        for x, y, s in zip(xs, ys, series):
            if s['n'] and math.isfinite(y):
                ax.annotate(str(s['n']), (x, y), textcoords='offset points', xytext=(0, 4),
                            ha='center', fontsize=5.5, color='#456274')
    for idx in range(n, rows * cols):
        axes[idx // cols][idx % cols].axis('off')
    fig.tight_layout(pad=0.8)
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=180)
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


def build_report(model, draft, modules, conclusion, stamp, report_id):
    meta = draft['meta']
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(1.5)
    sec.bottom_margin = Cm(1.4)
    sec.left_margin = Cm(1.5)
    sec.right_margin = Cm(1.5)
    sec.header_distance = Cm(0.8)
    sec.footer_distance = Cm(0.7)

    normal = doc.styles['Normal']
    _style_font(normal, FONT_BODY, 10.5)
    normal.paragraph_format.space_after = Pt(2)
    normal.paragraph_format.line_spacing = 1.15
    for lvl, sz in ((1, 14), (2, 12)):
        st = doc.styles['Heading %d' % lvl]
        _style_font(st, FONT_HEAD, sz, True, COLOR_HEAD)

    # 页眉页脚
    hp = sec.header.paragraphs[0]
    hp.text = ''
    hp.paragraph_format.tab_stops.add_tab_stop(Cm(CONTENT_W), WD_TAB_ALIGNMENT.RIGHT)
    r = hp.add_run(meta.get('header') or DEFAULT_HEADER)
    _font(r, FONT_BODY, 9)
    r = hp.add_run('\t第 ')
    _font(r, FONT_BODY, 9)
    _field(hp, 'PAGE', '1', 9)
    r = hp.add_run(' 页，共 ')
    _font(r, FONT_BODY, 9)
    _field(hp, 'NUMPAGES', '1', 9)
    r = hp.add_run(' 页')
    _font(r, FONT_BODY, 9)
    _bottom_border(hp)
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run(meta.get('footer') or DEFAULT_FOOTER)
    _font(r, FONT_BODY, 8, False, COLOR_MUTED)

    # 封面标题
    p = _para(doc, '可靠性测试报告', 36, True, FONT_BODY, '000000', 'center', before=60, after=8)
    _para(doc, 'Reliability Qualification Report', 24, False, FONT_HEAD, '333333', 'center', before=0, after=30)

    # 封面信息表
    widths = [3.5, 5.3, 3.3, 5.4]
    t = _table(doc, 5, 4, widths)
    cover_rows = [
        ('报告编号:\nReport No.:', meta.get('report_no', ''), '物料名称:\nMaterial name:', meta.get('material_name', '')),
        ('物料编码:\nMaterial No.:', meta.get('material_no', ''), '供方型号:\nMaterial model:', meta.get('supplier_model', '')),
        ('品牌:\nbrand:', meta.get('brand', ''), '供应商:\nSupplier name:', meta.get('supplier', '')),
        ('其他说明:\nRemark:', meta.get('remark', '')),
        ('测试结论:\nTest Conclusion:', conclusion),
    ]
    for ri, row in enumerate(cover_rows):
        if ri < 3:
            labels = [row[0], row[1], row[2], row[3]]
            for ci, val in enumerate(labels):
                c = t.cell(ri, ci)
                if ci % 2 == 0:
                    _cell(c, val, 9, True, FONT_HEAD, '173651', 'left')
                    _shade(c, 'F2F2F2')
                else:
                    _cell(c, val, 9.5, False, FONT_BODY, None, 'left')
        else:
            _cell(t.cell(ri, 0), row[0], 9, True, FONT_HEAD, '173651', 'left')
            _shade(t.cell(ri, 0), 'F2F2F2')
            mc = _merge(t, ri, 1, ri, 3)
            _cell(mc, row[1], 9.5, False, FONT_BODY, None, 'left')

    # 签署表
    _para(doc, '', 8, after=6)
    t = _table(doc, 2, 3, [5.84, 5.83, 5.83])
    signs = [('拟制&日期\nPrepared By/Date', meta.get('prepared') or {}),
             ('审核&日期\nChecked By/Date', meta.get('checked') or {}),
             ('批准&日期\nApproved By/Date', meta.get('approved') or {})]
    for ci, (label, val) in enumerate(signs):
        c = t.cell(0, ci)
        _cell(c, label, 9, True, FONT_HEAD, '173651', 'center')
        _shade(c, 'F2F2F2')
        text = '\n'.join(x for x in [str(val.get('name') or '').strip(), str(val.get('date') or '').strip()] if x)
        _cell(t.cell(1, ci), text, 9.5, False, FONT_BODY, None, 'left')
    t.rows[1].height = Cm(1.2)

    doc.add_page_break()

    # 修订记录
    p = _para(doc, '修订记录', 14, True, FONT_HEAD, '000000', 'center', before=0, after=8)
    rev_rows = [[r.get('version', ''), r.get('date', ''), r.get('content', ''), r.get('editor', '')]
                for r in draft.get('revisions') or []]
    if not rev_rows:
        rev_rows = [['', '', '', '']]
    _data_table(doc, ['版本', '生效年月', '修订内容', '修订人'], rev_rows, [1.8, 2.8, 8.4, 4.5],
                size=9, header_size=9, aligns=['center', 'center', 'left', 'center'])
    _para(doc, '', 6, after=2)

    # 一、测试项目及结论
    _heading(doc, '一、测试项目及结论', 1)
    _para(doc, '注：同一测试项目的多批次试验数据合并统计，不区分批次；失效数为确认失效数；结果判断由系统按整组接收规则汇总，可在报告中人工确认。',
          8, False, FONT_BODY, COLOR_MUTED, after=4)
    sum_rows = []
    for i, m in enumerate(modules, 1):
        d = m['data']
        qty = '%d 颗 / %d 个批次' % (d['sample_count'], d['batch_count']) if d['batch_count'] > 1 else '%d 颗' % d['sample_count']
        if d['formal_count'] != d['sample_count']:
            qty += '（已确认 %d）' % d['formal_count']
        sum_rows.append([str(i), m['title'], m['condition'], m['standard'] or '—', qty,
                         '%d/%d' % (d['failures'], d['sample_count']), _judgement(m['judgement']), m['remark'] or '—'])
    _data_table(doc, ['序号', '测试项目', '测试条件', '参考标准或测试要求', '样品数量/批次', '失效数', '结果判断', '备注'],
                sum_rows, [0.8, 2.4, 3.9, 3.0, 2.0, 1.1, 2.7, 1.6], size=8, header_size=8,
                aligns=['center', 'left', 'left', 'left', 'center', 'center', 'center', 'left'])
    _para(doc, '注：样品数量含已测编号；多批次合并时按全部样品的有效读数计算均值和配对变化。',
          8, False, FONT_BODY, COLOR_MUTED, before=3, after=2)

    # 二、测试设备
    _heading(doc, '二、测试设备', 1)
    eq_rows = [[str(i), e.get('name', ''), e.get('model', ''), e.get('serial', ''), e.get('calibrated', '')]
               for i, e in enumerate(draft.get('equipment') or [], 1)]
    if not eq_rows:
        eq_rows = [['—', '—', '—', '—', '—']]
    _data_table(doc, ['序号', '设备名称', '型号', '管理编号', '校准日期（有效期一年）'], eq_rows,
                [0.9, 4.4, 3.6, 4.1, 4.5], size=8.5, header_size=8.5,
                aligns=['center', 'left', 'center', 'center', 'center'])

    doc.add_page_break()

    # 目录
    _para(doc, '目录', 14, True, FONT_HEAD, '000000', 'center', before=0, after=8)
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.4
    run = p.add_run()
    _font(run, FONT_BODY, 10.5)
    b = OxmlElement('w:fldChar'); b.set(qn('w:fldCharType'), 'begin'); b.set(qn('w:dirty'), 'true')
    it = OxmlElement('w:instrText'); it.set(qn('xml:space'), 'preserve'); it.text = 'TOC \\o "1-3" \\h \\z \\u'
    sep = OxmlElement('w:fldChar'); sep.set(qn('w:fldCharType'), 'separate')
    tx = OxmlElement('w:t'); tx.text = '目录将在打开 Word 后自动更新（如未更新，请右键此处选择“更新域”）'
    en = OxmlElement('w:fldChar'); en.set(qn('w:fldCharType'), 'end')
    for el in (b, it, sep, tx, en):
        run._r.append(el)
    _para(doc, '提示：打开 Word 后如提示更新域请选择“是”；也可右键目录选择“更新域”刷新页码。',
          8.5, False, FONT_BODY, COLOR_MUTED, before=8, after=2)

    doc.add_page_break()

    # 三、可靠性测试
    _heading(doc, '三、可靠性测试', 1)
    fig_no = 0
    for mi, m in enumerate(modules):
        if mi:
            doc.add_page_break()
        d = m['data']
        _heading(doc, '%d、%s' % (mi + 1, m['title']), 2)

        # 基本信息表
        info = _table(doc, 5, 4, [3.0, 6.4, 2.8, 5.3])
        for ri in range(5):
            for ci in (0, 2):
                _shade(info.cell(ri, ci), 'F2F2F2')
        qty = '%d 颗 / %d 个批次' % (d['sample_count'], d['batch_count']) if d['batch_count'] > 1 else '%d 颗' % d['sample_count']
        if d['formal_count'] != d['sample_count']:
            qty += '（已确认 %d）' % d['formal_count']
        _cell(info.cell(0, 0), '测试项目', 8.5, True, FONT_HEAD, '173651', 'left')
        _cell(info.cell(0, 1), m['title'], 9, False, FONT_BODY, None, 'left')
        _cell(info.cell(0, 2), '测试标准', 8.5, True, FONT_HEAD, '173651', 'left')
        _cell(info.cell(0, 3), m['standard'] or '—', 9, False, FONT_BODY, None, 'left')
        _cell(info.cell(1, 0), '测试条件', 8.5, True, FONT_HEAD, '173651', 'left')
        _cell(_merge(info, 1, 1, 1, 3), m['condition'], 9, False, FONT_BODY, None, 'left')
        _cell(info.cell(2, 0), '样品数量/批次', 8.5, True, FONT_HEAD, '173651', 'left')
        _cell(info.cell(2, 1), qty, 9, False, FONT_BODY, None, 'left')
        _cell(info.cell(2, 2), '失效数', 8.5, True, FONT_HEAD, '173651', 'left')
        _cell(info.cell(2, 3), '%d / %d' % (d['failures'], d['sample_count']), 9, False, FONT_BODY, None, 'center')
        _cell(info.cell(3, 0), '结果判断', 8.5, True, FONT_HEAD, '173651', 'left')
        _cell(info.cell(3, 1), _judgement(m['judgement']), 9, False, FONT_BODY, None, 'left')
        _cell(info.cell(3, 2), '异常数', 8.5, True, FONT_HEAD, '173651', 'left')
        _cell(info.cell(3, 3), '%d 颗' % d['anomalies'], 9, False, FONT_BODY, None, 'center')
        _cell(info.cell(4, 0), '备注', 8.5, True, FONT_HEAD, '173651', 'left')
        _cell(_merge(info, 4, 1, 4, 3), m['remark'] or '—', 9, False, FONT_BODY, None, 'left')

        # 阶段统计
        _subheading(doc, '阶段统计')
        is_step = d['kind'] == 'step'
        headers = ['阶段', '测量日期', '计划 h', '实际 h', '挡位', '实测编号', '测量次数', '仪器 F', '超规', '退化超限',
                   '异常合计', '异常占比', '确认失效']
        widths = [2.7, 2.5, 1.2, 1.2, 1.4, 1.1, 1.2, 1.1, 1.0, 1.2, 1.2, 1.2, 1.5]
        if is_step:
            headers.append('累计失效')
            widths.append(1.2)
        widths = _scale(widths)
        rows = []
        for s in d['stages']:
            row = ['M%d %s' % (s['i'], s['display']), s['date'] or '—', _num(s['plan']), _num(s['hours']),
                   (s['level'] + (' ' + s['unit'] if s['unit'] else '')) if s['level'] else '—',
                   str(s['ids']), str(s['total']), str(s['instrument_f']), str(s['spec']), str(s['drift']),
                   str(s['bad']), _pct(s['ratio']), str(s['fail'])]
            if is_step:
                row.append(str(s['cumulative']))
            rows.append(row)
        _data_table(doc, headers, rows, widths, size=7.5, header_size=7.5)

        _subheading(doc, '异常与失效编号')
        rows = [['M%d %s' % (s['i'], s['display']), '、'.join(s['bad_ids']) or '—', '、'.join(s['fail_ids']) or '—']
                for s in d['stages']]
        _data_table(doc, ['阶段', '异常编号', '确认失效编号'], rows, [3.0, 8.2, 6.3], size=7.5, header_size=7.5,
                    aligns=['center', 'left', 'left'])

        # 参数统计
        _subheading(doc, '参数统计')
        if d['param_stats']:
            headers = ['参数', '条件', '方法', '单位', '阶段', '有效数', '均值', '标准差', '相邻变化均值', '初测变化均值']
            widths = _scale([1.7, 2.5, 1.1, 0.8, 2.0, 0.9, 1.4, 1.4, 1.6, 1.6])
            rows = []
            merges = []
            for ps in d['param_stats']:
                start = len(rows) + 1
                for ri, row in enumerate(ps['rows']):
                    rows.append([ps['param'] if ri == 0 else '', ps['condition'] if ri == 0 else '',
                                 ps['method'] if ri == 0 else '', ps['unit'] if ri == 0 else '',
                                 row['stage'], str(row['n']), fmt_num(row['mean']), fmt_num(row['std']),
                                 _delta(row['change']), _delta(row['init_change'])])
                if len(ps['rows']) > 1:
                    merges.append((start, len(rows), ps))
            t = _data_table(doc, headers, rows, widths, size=7.5, header_size=7.5,
                            aligns=['left', 'left', 'center', 'center', 'center', 'center', 'center', 'center', 'center', 'center'])
            for a, b, ps in merges:
                vals = [ps['param'], ps['condition'], ps['method'], ps['unit']]
                for col, val in enumerate(vals):
                    c = _merge(t, a, col, b, col)
                    _cell(c, val, 7.5, False, FONT_BODY, None, 'left' if col < 2 else 'center')
        else:
            _para(doc, '本试验未识别到可统计的数值参数。', 8.5, False, FONT_BODY, COLOR_MUTED)

        # 趋势图（可选）
        if m.get('include_trend', True):
            _subheading(doc, '趋势图')
            png = _trend_png(m)
            if png:
                fig_no += 1
                doc.add_picture(io.BytesIO(png), width=Cm(17.0))
                doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
                _para(doc, '图 %d　%s 参数均值趋势（误差线为标准差，点旁为有效样本数）' % (fig_no, m['title']),
                      8.5, False, FONT_BODY, COLOR_MUTED, 'center', before=2, after=4)
            else:
                _para(doc, '本试验暂无可绘制趋势的数值参数。', 8.5, False, FONT_BODY, COLOR_MUTED)

        # 逐颗测量明细（可选）
        if m.get('include_detail', True) and d['detail']:
            _subheading(doc, '逐颗测量明细')
            stage_labels = ['M%d %s' % (s['i'], s['display']) for s in d['stages']]
            for dt in d['detail']:
                if not dt['rows']:
                    continue
                title = dt['param'] + (('（' + dt['unit'] + '）') if dt.get('unit') else '')
                extra = '　'.join(x for x in ['条件：' + dt['condition'] if dt.get('condition') else '',
                                              '方法：' + dt['method'] if dt.get('method') else ''] if x)
                _para(doc, title + ('　' + extra if extra else ''), 8.5, True, FONT_HEAD, '123559', before=4, after=2)
                widths = [2.6] + [1.6] * len(stage_labels) + [1.7, 2.3]
                widths = _scale(widths)
                headers = ['样品编号'] + stage_labels + ['末测−初测', '异常/失效']
                rows = [[r['id']] + list(r['values']) + [_delta(r['delta']), r['flags'] or '—'] for r in dt['rows']]
                _data_table(doc, headers, rows, widths, size=7, header_size=7,
                            aligns=['center'] + ['center'] * len(stage_labels) + ['center', 'left'])

        # 数据来源与版本
        src_text = '；'.join(
            '%s / %s%s（v%s）' % (s.get('task') or '', s.get('group') or '',
                                 (' / 批次 ' + s['batch']) if s.get('batch') else '', s.get('v'))
            for s in d['sources'])
        if len(d['sources']) > 1:
            src_text += '　合并统计 %d 个试验组' % len(d['sources'])
        _para(doc, '数据来源：' + src_text, 8, False, FONT_BODY, COLOR_MUTED, before=5, after=2)

    # 四、结论
    doc.add_page_break()
    _heading(doc, '四、结论', 1)
    p = _para(doc, conclusion, 10.5, False, FONT_BODY, '000000', before=4, after=8, indent=21)
    _subheading(doc, '数据版本清单')
    rows = []
    for m in modules:
        for s in m['data']['sources']:
            rows.append([m['title'], '%s / %s%s' % (s.get('task') or '', s.get('group') or '',
                                                    (' / 批次 ' + s['batch']) if s.get('batch') else ''),
                         'v%s' % s.get('v'), stamp[:19]])
    _data_table(doc, ['测试项目', '试验组（任务 / 组 / 批次）', '数据版本', '生成时间'], rows,
                [3.8, 8.0, 1.7, 4.0], size=8, header_size=8, aligns=['left', 'left', 'center', 'center'])
    _para(doc, '—— 报告结束 ——', 9, False, FONT_BODY, COLOR_MUTED, 'center', before=18, after=2)

    # 打开 Word 时更新目录域
    settings = doc.settings.element
    uf = settings.find(qn('w:updateFields'))
    if uf is None:
        uf = OxmlElement('w:updateFields')
        settings.append(uf)
    uf.set(qn('w:val'), 'true')

    props = doc.core_properties
    props.title = '%s 可靠性测试报告' % model
    props.subject = meta.get('report_no') or report_id
    props.author = (meta.get('prepared') or {}).get('name') or meta.get('header') or ''
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
