"""报告视图与 Excel 公式。缓存与界面共用分析结果。"""
import io,re,tempfile,zipfile
from pathlib import Path
from lxml import etree as ET
from openpyxl import Workbook
from openpyxl.styles import Alignment,Border,Color,Font,PatternFill,Side
from openpyxl.utils import get_column_letter as col
from openpyxl.worksheet.page import PageMargins
from openpyxl.worksheet.properties import PageSetupProperties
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
    title='    '.join(filter(None,[g['model'],g['batch'] or g['group'],g['task'] if g['task']!=g['model']+' 认证' else '']))
    return [failure_table(a,indices,kind,title+'    测试结果汇总',stamp,report_id),
            measurement_table(g,a,indices,kind,title+'    测试数据',ref,pct)]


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
                rr=rows.get(j)
                if rr is None:
                    rr=ET.Element(NS+'row',r=str(j))
                    at=next((i for i,x in enumerate(data) if int(x.get('r'))>j),len(data))
                    data.insert(at,rr)
                    rows[j]=rr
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
                setup.attrib.update(dict(orientation='landscape',
                    paperSize=str(t.get('paperSize',8 if len(t['width'])>17 else 9)),
                    fitToWidth='1',
                    fitToHeight=str(t.get('fitToHeight',1 if t.get('chart') or (t.get('wide') and len(t['rows'])<=26) else 0))))
            if not t.get('chart'):
                wide=t.get('wide')
                h=t.get('headerRow',4 if wide else 5)
                define('Print_Titles',title+t.get('printRows','$1:$'+str(h))+','+title+t.get('printCols','$B:$B' if wide else '$B:$D'))
                freeze=t.get('freeze','default')
                if freeze=='default':
                    x=2 if wide else 4;cell='C5' if wide else 'E6'
                elif freeze:
                    x,y,cell=freeze;h=y
                if freeze:
                    view=root.find('.//'+NS+'sheetView')
                    if view is not None:
                        view[:]=[]
                        ET.SubElement(view,NS+'pane',xSplit=str(x),ySplit=str(h),topLeftCell=cell,activePane='bottomRight',state='frozen')
                if t.get('filter',True):
                    root.insert(root.index(data)+1,ET.Element(NS+'autoFilter',ref=f'B{h}:'+end+str(len(t['rows']))))
            edits[file]=ET.tostring(root,encoding='UTF-8',xml_declaration=True)
        edits['xl/workbook.xml']=ET.tostring(book,encoding='UTF-8',xml_declaration=True)
        for name in src.namelist():dst.writestr(name,edits[name] if name in edits else src.read(name))
    return buf.getvalue()


def export(g,base,end,report_id,stamp,focus=None,layout='compact',view='auto',trend_pk=None,ref='adj',pct=False):
    tabs=build(g,base,end,report_id,stamp,focus,layout,view,trend_pk,ref,pct)
    return render_workbook(tabs)


FONT='Microsoft YaHei'
def _argb(color):return 'FF'+color.lstrip('#').upper()
def _fill(color):return PatternFill(fill_type='solid',start_color=_argb(color),end_color=_argb(color))
def _font(size=10,color='173651',bold=False):return Font(name=FONT,size=size,bold=bold,color=_argb(color))
def _line_count(value,width):
    text='' if value is None else str(value)
    return sum(max(1,-(-len(re.sub(r'[^\x00-\x7f]','##',line))//max(1,width-2))) for line in text.split('\n'))


def _render_sheet(ws,t):
    widths=t['width'];n=len(widths);rows=t['rows'];m=len(rows)
    compact=bool(t.get('compact'))
    gr=t.get('groupRow',3 if compact else 4)
    hr=t.get('headerRow',4 if compact else 5)
    br=t.get('bodyStart',5 if compact else 6)
    ws.sheet_view.showGridLines=False
    ws.column_dimensions['A'].width=2.82
    for i,w in enumerate(widths,2):ws.column_dimensions[col(i)].width=w
    base_font=_font()
    base_align=Alignment(vertical='center')
    for r in range(1,m+1):
        ws.row_dimensions[r].height=14
        for c in range(1,n+2):
            cell=ws.cell(r,c)
            cell.font=base_font
            cell.alignment=base_align
    for i,row in enumerate(rows,1):
        for j,item in enumerate(row,2):
            if item is None:continue
            cell=ws.cell(i,j)
            if isinstance(item,dict):
                cell.value='='+item['f'] if item.get('f') else item.get('v')
            elif isinstance(item,str) and item.startswith('='):
                cell.value="'"+item
            else:
                cell.value=item
    title_font=_font(14,'123559',True)
    bottom=Border(bottom=Side(style='thin',color=_argb('91C7CB')))
    for c in range(2,n+2):
        cell=ws.cell(2,c)
        cell.font=title_font
        cell.border=bottom
    ws.row_dimensions[2].height=31
    if not compact:
        caption=rows[2][0] if len(rows)>2 and rows[2] else ''
        ws.row_dimensions[3].height=min(100,_line_count(caption,sum(widths))*17+8)
        for c in range(2,n+2):
            cell=ws.cell(3,c)
            cell.font=_font(10,'456274')
            cell.alignment=Alignment(vertical='center',wrap_text=True)
    groups=t.get('groups') or []
    group_lines=1
    for x,w in groups:
        text=rows[gr-1][x-1] if len(rows)>=gr and x-1<len(rows[gr-1]) else None
        group_lines=max(group_lines,_line_count(text,sum(widths[x-1:x+w-1])))
    ws.row_dimensions[gr].height=min(100,group_lines*17+7)
    for c in range(2,n+2):
        cell=ws.cell(gr,c)
        cell.fill=_fill('123559')
        cell.font=_font(10,'FFFFFF',True)
        cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
    for gi,(x,w) in enumerate(groups):
        for c in range(x+1,x+w+1):
            ws.cell(gr,c).fill=_fill('087F83' if gi%2 else '123559')
    headers=rows[hr-1] if len(rows)>=hr else []
    ws.row_dimensions[hr].height=min(120,5+16*max([1]+[_line_count(v,widths[j]) for j,v in enumerate(headers)]))
    for c in range(2,n+2):
        cell=ws.cell(hr,c)
        cell.fill=_fill('123559')
        cell.font=_font(10,'FFFFFF',True)
        cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
    for gi,(x,w) in enumerate(groups):
        for c in range(x+1,x+w+1):
            ws.cell(hr,c).fill=_fill('106770' if gi%2 else '244D70')
    for r in range(br,m+1):
        ws.row_dimensions[r].height=21
        lines=max([1]+[_line_count(v,widths[j]) for j,v in enumerate(rows[r-1]) if isinstance(v,str)])
        if lines>1:ws.row_dimensions[r].height=min(400,16*lines+5)
        for c in range(2,n+2):
            cell=ws.cell(r,c)
            cell.font=_font(10,'173651',c==2)
            cell.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
    for gi,(x,w) in enumerate(groups):
        if gi%2:
            for r in range(br,m+1):
                for c in range(x+1,x+w+1):ws.cell(r,c).fill=_fill('EFF8F7')
    for r in t.get('sectionRows') or []:
        ws.row_dimensions[r].height=22
        for c in range(2,n+2):
            cell=ws.cell(r,c)
            cell.fill=_fill('D9EAF0')
            cell.font=_font(10,'123559',True)
            cell.alignment=Alignment(horizontal='left',vertical='center',wrap_text=True)
    for rng,fmt in (t.get('formats') or {}).items():
        cells=ws[rng]
        if not isinstance(cells,tuple):cells=((cells,),)
        for row in cells:
            if not isinstance(row,tuple):row=(row,)
            for cell in row:
                cell.number_format=fmt
                cell.alignment=Alignment(horizontal='right',vertical='center',wrap_text=True)
    for addr in t.get('pending') or []:
        cell=ws[addr]
        cell.fill=_fill('FFF1CC')
        cell.font=_font(10,'84540D',bool(cell.font.bold))
    for addr in t.get('marked') or []:
        cell=ws[addr]
        cell.fill=_fill('FFE3E1')
        cell.font=_font(10,'AB2F29',True)
    for addr in t.get('passed') or []:
        cell=ws[addr]
        cell.fill=PatternFill(fill_type='solid',fgColor=Color(theme=6,tint=0.6),bgColor=Color(indexed=64))
        cell.font=_font(10,'173651',False)
    for addr in t.get('failed') or []:
        cell=ws[addr]
        cell.fill=_fill('FFE3E1')
        cell.font=_font(10,'AB2F29',True)
    for addr in t.get('merge') or []:ws.merge_cells(addr)
    freeze=t.get('freeze','default')
    if freeze=='default':ws.freeze_panes='E6'
    elif freeze:ws.freeze_panes=freeze[2]
    ws.page_margins=PageMargins(left=0.25,right=0.25,top=0.35,bottom=0.35,header=0.15,footer=0.15)
    ws.sheet_properties.pageSetUpPr=PageSetupProperties(fitToPage=True)
    ws.page_setup.orientation='landscape'
    ws.page_setup.paperSize=t.get('paperSize',8 if n>17 else 9)
    ws.page_setup.fitToWidth=1
    ws.page_setup.fitToHeight=t.get('fitToHeight',1 if t.get('chart') or (t.get('wide') and m<=26) else 0)
    if t.get('hidden'):ws.sheet_state='hidden'


def render_workbook(tabs):
    order=list(tabs)
    if {t['name'] for t in tabs}=={'测量表','失效汇总'}:
        order=[t for t in tabs if t['name']=='失效汇总']+[t for t in tabs if t['name']=='测量表']
    wb=Workbook()
    wb.remove(wb.active)
    for t in order:_render_sheet(wb.create_sheet(title=t['name']),t)
    wb.active=next((i for i,t in enumerate(order) if t['name']=='测量表'),0)
    with tempfile.TemporaryDirectory() as td:
        target=Path(td)/'report.xlsx'
        wb.save(target)
        return finish(target,order)
