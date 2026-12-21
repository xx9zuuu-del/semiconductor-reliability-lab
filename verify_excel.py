"""只读打开生成的报告，独立 Excel 实例中临时改值，不保存修改。"""
from pathlib import Path
import win32com.client as com
from examples import OUT
import time
import pywintypes
import win32gui,win32process

def retry(fn):
    for _ in range(40):
        try:return fn()
        except pywintypes.com_error as e:
            if e.hresult not in (-2147418111,-2147417846):raise
            time.sleep(.25)
    return fn()

def check():
    app=com.DispatchEx('Excel.Application')
    app.Visible=False
    app.DisplayAlerts=False
    app.AutomationSecurity=3
    pid=win32process.GetWindowThreadProcessId(app.Hwnd)[1]
    def inspect_dialog(h,unused):
        if win32process.GetWindowThreadProcessId(h)[1]==pid and win32gui.IsWindowVisible(h):
            print('Excel window',win32gui.GetClassName(h),win32gui.GetWindowText(h),flush=True)
            if win32gui.GetWindowText(h)=='Microsoft Office 激活向导':
                win32gui.PostMessage(h,0x0010,0,0)
    try:
        for path in sorted(OUT.glob('*.xlsx')):
            book=app.Workbooks.Open(str(path),UpdateLinks=0,ReadOnly=True,AddToMru=False)
            try:
                time.sleep(1)
                win32gui.EnumWindows(inspect_dialog,None)
                wide=retry(lambda:book.Worksheets(1))
                totals=book.Worksheets(2)
                assert book.Worksheets.Count==2 and [wide.Name,totals.Name]==['测量表','失效汇总']
                retry(app.CalculateFullRebuild)
                for sheet in (wide,totals):
                    assert sheet.Visible==-1 and sheet.PageSetup.PrintArea and sheet.AutoFilterMode
                    for row in retry(lambda:sheet.UsedRange.Value):
                        assert not any(isinstance(v,int) and v<-2000000000 for v in row)
                if path.stem=='顺序试验':
                    assert abs(wide.Range('N28').Value-389.11)<1e-8
                    assert abs(wide.Range('N34').Value-19.622)<1e-8
                    assert totals.Range('H8').Value==9 and abs(totals.Range('I8').Value-.18)<1e-8
                    assert '行40' in wide.Range('T28').Value
                    assert '#' not in wide.Range('S28').Text
                    try:
                        wide.Range('M34').Value=0
                        app.CalculateFull()
                        assert abs(wide.Range('N34').Value+3.958)<1e-8
                        wide.Range('M34').ClearContents()
                        app.CalculateFull()
                        assert wide.Range('N34').Value in (None,'')
                    except pywintypes.com_error as err:
                        if '许可已经过期' not in str(err):raise
                        print('SKIP temporary edit: Office license expired')
                if path.stem=='长时间试验':
                    assert wide.Range('K7').Value in ('',None) and wide.Range('Q7').Value==4
                if path.stem=='阶梯试验':
                    assert [totals.Range(k+'8').Value for k in 'JK']==[1,2]
                if path.stem.startswith('IFSM-'):
                    assert totals.Range('J8').Value==1 and totals.Range('K12').Value==1
                    assert totals.Range('M8').Text=='1'
                if path.stem.startswith('C4D'):
                    assert abs(wide.Range('J6').Value+4.03)<1e-8
                print(path.stem,'OK',wide.UsedRange.Rows.Count-5,'rows',flush=True)
            finally:retry(lambda:book.Close(False))
    finally:retry(app.Quit)

if __name__=='__main__':check()
