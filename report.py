"""报告视图与 Excel 公式。缓存与界面共用分析结果。"""
import io,json,shutil,subprocess,tempfile,zipfile,os
from pathlib import Path
from lxml import etree as ET
from openpyxl.utils import get_column_letter as col
from engine import analyze
from scenarios import scenario_kind
from report_tables import measurement_table,failure_table


def build(g,base,end,report_id,stamp,focus=None,layout=None,view='auto',trend_pk=None,ref='adj',pct=False):
    kind=scenario_kind(g)
    a=analyze(g,base,end)
    if view=='pair':
        indices=list(dict.fromkeys([base,end]))
        ref='ref'
    else:
        indices=list(range(end+1))
        if ref not in ('adj','initial'):ref='adj'
    title='    '.join(filter(None,[g['model'],g['batch'] or g['group'],g['task'] if g['task']!=g['model']+' 认证' else '',f"v{g['v']}"]))
    return [measurement_table(g,a,indices,kind,title,ref,pct),
            failure_table(a,indices,kind,title,stamp,report_id)]


NS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
def finish(path,tabs):
    """补齐 Excel 原生组合冻结、跨页标题和逐项公式缓存。"""
    buf=io.BytesIO()
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as dst:
        book=ET.fromstring(src.read('xl/workbook.xml'))
        names=book.find(NS+'definedNames')
        if names is None:
            names=ET.Element(NS+'definedNames')
            book.insert(book.index(book.find(NS+'sheets'))+1,names)
        calc=book.find(NS+'calcPr')
        if calc is None:calc=ET.SubElement(book,NS+'calcPr')
        calc.attrib.update(dict(calcMode='autoNoTable',fullCalcOnLoad='1',iterate='0',iterateCount='100',iterateDelta='0.001'))
        edits={}
        for i,t in enumerate(tabs):
            if t.get('hidden'):book.find(NS+'sheets')[i].set('state','hidden')
            file=f'xl/worksheets/sheet{i+1}.xml'
            root=ET.fromstring(src.read(file))
            data=root.find(NS+'sheetData')
            rows={int(r.get('r')):r for r in data}
            for j,row in enumerate(t['rows'],1):
                if not row:continue
                rr=rows[j]
                cells={c.get('r'):c for c in rr}
                for k,item in enumerate(row,2):
                    if not isinstance(item,dict):continue
                    addr=col(k)+str(j)
                    c=cells.get(addr)
                    if c is None:
                        c=ET.SubElement(rr,NS+'c',r=addr)
                        rr[:]=sorted(rr,key=lambda x:(len(x.get('r')),x.get('r')))
                    c[:]=[]
                    c.set('t','str' if isinstance(item['v'],str) else 'n')
                    ET.SubElement(c,NS+'f').text=item['f']
                    ET.SubElement(c,NS+'v').text=str(item['v'])
            end=col(len(t['width'])+1)
            def define(key,ref):
                ET.SubElement(names,NS+'definedName',name='_xlnm.'+key,localSheetId=str(i)).text=ref
            title="'"+t['name']+"'!"
            define('Print_Area',title+'$B$2:$'+end+'$'+str(t.get('printEnd',len(t['rows']))))
            # Some JS runtimes omit printLayout. Excel needs both flags to keep a device on one page.
            pr=root.find(NS+'sheetPr')
            if pr is None:
                pr=ET.Element(NS+'sheetPr')
                root.insert(0,pr)
            settings=pr.find(NS+'pageSetUpPr')
            if settings is None:settings=ET.SubElement(pr,NS+'pageSetUpPr')
            settings.set('fitToPage','1')
            margins=root.find(NS+'pageMargins')
            if margins is not None:
                margins.attrib.update(dict(top='0.35',bottom='0.35',left='0.25',right='0.25',header='0.15',footer='0.15'))
                setup=root.find(NS+'pageSetup')
                if setup is None:
                    setup=ET.Element(NS+'pageSetup')
                    root.insert(root.index(margins)+1,setup)
                setup.attrib.update(dict(orientation='landscape',paperSize='8' if len(t['width'])>17 else '9',
                    fitToWidth='1',fitToHeight='1' if t.get('chart') or (t.get('wide') and len(t['rows'])<=26) else '0'))
            if not t.get('chart'):
                wide=t.get('wide')
                h=4 if wide else 5
                define('Print_Titles',title+f'$1:${h},'+title+('$B:$B' if wide else '$B:$D'))
                view=root.find('.//'+NS+'sheetView')
                if view is not None:
                    view[:]=[]
                    ET.SubElement(view,NS+'pane',xSplit='2' if wide else '4',ySplit=str(h),topLeftCell='C5' if wide else 'E6',activePane='bottomRight',state='frozen')
                root.insert(root.index(data)+1,ET.Element(NS+'autoFilter',ref=f'B{h}:'+end+str(len(t['rows']))))
            edits[file]=ET.tostring(root,encoding='UTF-8',xml_declaration=True)
        edits['xl/workbook.xml']=ET.tostring(book,encoding='UTF-8',xml_declaration=True)
        for name in src.namelist():dst.writestr(name,edits[name] if name in edits else src.read(name))
    return buf.getvalue()


def export(g,base,end,report_id,stamp,focus=None,layout='compact',view='auto',trend_pk=None,ref='adj',pct=False):
    tabs=build(g,base,end,report_id,stamp,focus,layout,view,trend_pk,ref,pct)
    return render_workbook(tabs)


def render_workbook(tabs):
    with tempfile.TemporaryDirectory() as td:
        js=Path(__file__).with_name('workbook.mjs')
        source=Path(td)/'input.json';target=Path(td)/'report.xlsx'
        source.write_text(json.dumps(tabs,ensure_ascii=False,allow_nan=False),'utf8')
        bundled=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe'
        node=os.environ.get('REPORT_NODE') or (str(bundled) if bundled.exists() else shutil.which('node'))
        if not node:raise ValueError('请设置 REPORT_NODE 指向含 artifact-tool 的 node.exe')
        run=subprocess.run([node,str(js),str(source),str(target)],capture_output=True,timeout=180)
        if run.returncode:raise ValueError(run.stderr.decode('utf8','replace')[-1300:])
        return finish(target,tabs)
