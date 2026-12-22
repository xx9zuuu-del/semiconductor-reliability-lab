import unittest,io,zipfile,os,shutil,subprocess,json
from tempfile import TemporaryDirectory
from collections import Counter
from pathlib import Path
from openpyxl import load_workbook
from examples import sample,ingest,suite,configure
from store import get,edit,database,listing,preview,identifiers,link,backup,parse,import_group,import_groups,save
from engine import analyze,read,judge,candidate,delta,NONE
from scenarios import scenario_kind


def row(a,i,s,p='IR'):
    return next(r for r in a['comparisons'] if r['id']==s and r['param']==p and r['i']==i)

class Lab(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.path=Path(self.tmp.name)/'a.sqlite'
        self.ctx=database(self.path)
        self.db=self.ctx.__enter__()

    def tearDown(self):
        self.ctx.__exit__(None,None,None)
        self.tmp.cleanup()


    @unittest.skipUnless(os.name=='nt' and Path(r'D:\Anaconda\python.exe').is_file(),'本机 Anaconda 启动脚本')
    def test_launcher_without_conda_activation(self):
        root=Path(__file__).resolve().parent
        work=Path(self.tmp.name)/'启动 测试'
        work.mkdir()
        shutil.copyfile(root/'启动系统.cmd',work/'启动系统.cmd')
        # 替代入口只验证启动参数和实际应用的数据库接口，不拉起浏览器。
        (work/'app.py').write_text(f"""
import sys
assert sys.argv[1:]==['--open']
sys.path.insert(0,{str(root)!r})
from app import app
from pathlib import Path
app.config.update(TESTING=True,DB=Path.cwd()/'test.sqlite')
res=app.test_client().post('/api/list',json={{}},headers={{'X-Lab':'1'}})
assert res.status_code==200 and res.get_json()['groups']==[]
""",encoding='utf8')
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(('CONDA','_CONDA','_CE_','PYTHON'))}
        win=Path(os.environ['SystemRoot'])
        env['PATH']=os.pathsep.join(map(str,[win/'System32',win]))
        result=subprocess.run(['cmd.exe','/d','/c',r'启动 测试\启动系统.cmd'],cwd=self.tmp.name,
            env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr.decode('utf8','replace'))
        self.assertTrue((work/'test.sqlite').exists())

    def test_batch_import_candidates(self):
        from app import app
        from unittest.mock import patch
        fs=[sample('A',0,[('01','1mA')]),sample('B',1,[('01','2mA')])]
        parts,errors=preview(self.db,fs)
        assert not errors and len({p['info']['model'] for p in parts})==2
        def config(i,p,group='组 1'):
            return dict(task=p['info']['model']+' 认证',model=p['info']['model'],group=group,batch='',
                        status='原始资料未记录',origin='合成测试',confirm=True,
                        items=[dict(index=i,sha=p['sha'],direction=p['direction'],include=p.get('include'),label=p['label'])])
        with self.assertRaisesRegex(ValueError,'组名已存在'),self.db:
            import_groups(self.db,parts,fs,[dict(config(0,parts[0]),task='同名任务',group='同名'),
                                            dict(config(1,parts[1]),task='同名任务',group='同名')])
        assert not list(listing(self.db)) and not self.db.execute('select 1 from files').fetchone()
        parts,_=preview(self.db,fs)
        cfgs=[config(0,parts[0]),config(1,parts[1])]
        with patch.dict(app.config,DB=self.path,TESTING=True):
            client=app.test_client()
            res=client.post('/api/import-batch',data={'files':[(io.BytesIO(data),name) for name,data in fs],
                'config':json.dumps({'groups':cfgs})},content_type='multipart/form-data',headers={'X-Lab':'1'})
            assert res.status_code==200,res.get_data(as_text=True)
            out=res.get_json()['groups']
        assert len(out)==2
        got=list(listing(self.db))
        assert sorted(g['model'] for g in got)==sorted(p['info']['model'] for p in parts)
        assert all(len(g['nodes'])==1 and g['nodes'][0]['links']=={'01':'01'} for g in got)
        assert self.db.execute('select count(*) from files').fetchone()[0]==2

    def test_report_export_without_artifact_tool(self):
        from report import export
        from app import app
        from unittest.mock import patch
        g=ingest(self.db,[sample('A',0,[('01','1mA'),('02','0mA')]),
                          sample('B',1,[('01','1.2mA'),('02','0mA')])],task='单次试验')
        self.db.commit()
        blob=export(g,0,1,'TEST','2026-12-22 10:00:00','01','full',pct=True)
        wb=load_workbook(io.BytesIO(blob),data_only=True)
        assert wb.sheetnames==['失效汇总','测量表'] and wb.active.title=='测量表'
        assert wb['测量表'].freeze_panes=='C5' and wb['失效汇总'].freeze_panes is None
        assert not wb['测量表'].auto_filter.ref and not wb['失效汇总'].auto_filter.ref
        for ws in wb:
            assert ws.print_area and ws.sheet_state=='visible'
        ws=wb['测量表']
        assert ws['B2'].font.name=='Microsoft YaHei' and ws['B2'].font.bold and ws['B2'].font.size==14
        assert ws['B4'].fill.fgColor.rgb in ('FF123559','FF244D70','FF106770')
        assert ws['C5'].number_format=='0.0#####' and ws['E5'].number_format=='+0.00%;-0.00%;0.00%'
        assert ws['E5'].value==0.2 and ws['E6'].value=='不可计算'
        assert ws['F5'].value==ws['F6'].value=='PASS' and ws['F5'].fill.fgColor.type=='theme'
        assert {'B2:F2','C3:E3','F3:F4'}<=set(str(x) for x in ws.merged_cells.ranges)
        assert ws.print_title_rows=='$1:$4' and ws.print_title_cols=='$B:$B'
        fail=wb['失效汇总']
        assert [fail.cell(4,c).value for c in range(2,9)]==['阶段','样品数','超规','退化超限','异常合计','异常占比','异常编号']
        assert fail['C5'].value==2 and fail['F5'].value==0 and fail['G5'].value==0
        wb.close()
        raw=load_workbook(io.BytesIO(blob),data_only=False)
        assert raw['测量表']['E5'].value.startswith('=IF(COUNT(C5,D5)=2')
        raw.close()
        with patch.dict(app.config,DB=self.path,TESTING=True):
            client=app.test_client()
            r=client.post('/api/report',json=dict(id=g['id'],v=g['v'],base=0,end=1),headers={'X-Lab':'1'})
            assert r.status_code==200,r.get_data(as_text=True)
            url=r.get_json()['url']
            assert load_workbook(io.BytesIO(client.get(url).data),data_only=True)['测量表']['E5'].value==0.2

    def test_multi_batch_summary_excel(self):
        from batch_report import export_batch, validate_groups
        from app import app
        from unittest.mock import patch

        def make_batch(tag,batch,first,second,fail=False):
            fs=[sample(tag+'-0',0,[('01',first[0]),('02',first[1])],upper='≤10mA'),
                sample(tag+'-1',1,[('01',second[0]),('02',second[1])],upper='≤10mA')]
            g=ingest(self.db,fs,task='多批次试验',group=batch)
            g.update(model='MultiBatch',batch=batch,status='已知')
            for i,n in enumerate(g['nodes']):
                n['label']=['初始静态','IFSM360A'][i]
            if fail:
                g['nodes'][1]['events']={'01':'失效'}
            save(self.db,g,'批次','R17 合成多批次')
            self.db.commit()
            return get(self.db,g['id'])

        g1=make_batch('MBA','A',('1mA','2mA'),('1.1mA','2.2mA'),True)
        g2=make_batch('MBB','B',('3mA','4mA'),('3.3mA','4.4mA'))
        items=[{'id':g1['id'],'v':g1['v']},{'id':g2['id'],'v':g2['v']}]
        blob,filename=export_batch(self.db,items)
        assert filename.startswith('MultiBatch-多批次试验汇总-') and filename.endswith('.xlsx')
        wb=load_workbook(io.BytesIO(blob),data_only=True)
        assert wb.sheetnames==['批次汇总','01-A','02-B']
        summary=wb['批次汇总']
        assert summary.freeze_panes is None and not summary.auto_filter.ref
        assert summary.print_title_rows=='$1:$4' and summary.print_title_cols=='$B:$C'
        assert summary.max_row==6 and summary.max_column==7
        rows=list(summary.iter_rows(min_col=2,min_row=4,values_only=True))
        assert rows==[
            ('批次','样品数','确认失效数','异常合计','异常占比','异常编号'),
            ('A',2,1,1,0.5,'01'),('B',2,0,0,0,None)]
        assert summary['F5'].number_format=='0.00%'
        assert summary['E5'].font.bold and not summary['E6'].font.bold
        sheet=wb['01-A']
        assert sheet['C5'].value==1 and sheet['D5'].value==1.1 and sheet['E5'].value==0.1
        assert sheet['F5'].value=='FAIL' and sheet['F6'].value=='PASS'
        assert wb['02-B']['F5'].value=='PASS'
        wb.close()
        raw=load_workbook(io.BytesIO(blob),data_only=False)
        assert raw['批次汇总']['F5'].value=='=IF(C5>0,E5/C5,"")'
        assert raw['01-A']['E5'].value.startswith('=IF(COUNT(C5,D5)=2')
        raw.close()

        with patch.dict(app.config,DB=self.path,TESTING=True):
            client=app.test_client()
            res=client.post('/api/batch-report',json={'items':items},headers={'X-Lab':'1'})
            assert res.status_code==200,res.get_data(as_text=True)
            api_wb=load_workbook(io.BytesIO(res.data),data_only=True)
            assert api_wb.sheetnames==['批次汇总','01-A','02-B']
            api_wb.close()

        with self.assertRaisesRegex(ValueError,'已更新'):
            export_batch(self.db,[{'id':g1['id'],'v':g1['v']+1},{'id':g2['id'],'v':g2['v']}])
        bad=json.loads(json.dumps(g2))
        bad['nodes'][1]['label']='其他阶段'
        with self.assertRaisesRegex(ValueError,'阶段结构不一致'):
            validate_groups([g1,bad])

    def test_batch_summary_unique_ids(self):
        from batch_report import export_batch
        groups=[]
        for tag,batch in [('one','A'),('two','B'),('three','A')]:
            # 01 重测且跨阶段反复异常，02 只在初测出现，03 在后测新增且确认失效。
            value=f'1.{len(groups)}mA'
            fs=[sample(tag,0,[('01','2mA'),('01','1mA'),('02',value)]),
                sample(tag,1,[('01','3mA'),('03',value)]),
                sample(tag,2,[('01',value),('03','1mA')])]
            g=ingest(self.db,fs,task='多批试验',group=tag)
            g.update(model='Multi',batch=batch,status='已知')
            for i,n in enumerate(g['nodes']):n['label']=str(i)
            g['nodes'][2]['events']={'03':'失效'}
            save(self.db,g,'批次','汇总去重测试')
            self.db.commit()
            groups.append(dict(id=g['id'],v=g['v']))
        blob,_=export_batch(self.db,groups)
        w=load_workbook(io.BytesIO(blob),data_only=True)
        assert w.sheetnames==['批次汇总','01-A','02-B','03-A']
        a,b=w['批次汇总'].iter_rows(min_col=2,min_row=5,values_only=True)
        assert b==('B',3,1,2,2/3,'01、03'),b
        assert a[:4]==('A',6,2,4)
        assert a[4]==2/3 and a[5]=='01表 / 01、01表 / 03、03表 / 01、03表 / 03'
        with self.assertRaisesRegex(ValueError,'重复选择'):
            export_batch(self.db,[groups[0],groups[0]])


    def test_scenario_step_events(self):
        fs=dict(suite())['阶梯试验']
        parts,errors=preview(self.db,fs)
        assert not errors
        items=[dict(index=i,sha=p['sha'],level=100+10*i,unit=' A ',label=str(100+10*i)+' A')
               for i,p in enumerate(parts)]
        g=import_group(self.db,parts,fs,dict(task='阶梯试验',model='DEMO',group='模拟',kind='step',
                       status='原始资料未记录',confirm=True,items=items))
        self.db.commit()
        assert [(n['level'],n['unit']) for n in g['nodes']]==[('100','A'),('110','A'),('120','A')]
        # 合成一次仪器 F，实物事件仍需单独核实。
        draft=get(self.db,g['id'])
        draft['nodes'][0]['parts'][0]['rows'][0]['pf']='*F'
        a=analyze(draft)
        assert a['first']['1']==0 and a['matrix'][0]['cells']['1']=='待定'
        assert not a['matrix'][-1]['dead']
        g=configure(self.db,g)
        z=analyze(g)['matrix'][-1]
        assert z['cells']['1']=='失效后未参加' and z['cells']['2']=='撤样后未参加'
        assert (z['start'],z['joined'],z['dead'],z['out'],z['remaining'])==(3,3,2,1,2)
        for sid in ('1','2'):
            nodes=[dict(id=n['id'],events=n['events'].copy()) for n in g['nodes']]
            nodes[-1]['events'][sid]='通过'
            with self.subTest(sid=sid),self.assertRaisesRegex(ValueError,'已退出'),self.db:
                edit(self.db,g['id'],dict(v=g['v'],op='历程',reason='退出后再次参加',nodes=nodes))
        assert get(self.db,g['id'])==g

    def test_scenario_kind_override(self):
        g=ingest(self.db,dict(suite())['顺序模拟'])
        self.db.commit()
        actual=[dict(id=n['id'],hours=h) for n,h in zip(g['nodes'],[0,6,20])]
        for kind,expected in [('sequence','sequence'),('auto','time')]:
            g=edit(self.db,g['id'],dict(v=g['v'],op='历程',kind=kind,reason='试验类型复核',nodes=actual))
            self.db.commit()
            assert scenario_kind(get(self.db,g['id']))==expected
        with self.assertRaisesRegex(ValueError,'试验类型'),self.db:
            edit(self.db,g['id'],dict(v=g['v'],op='历程',kind='未知',reason='无效类型',nodes=actual))
        assert get(self.db,g['id'])==g


    def test_simulations(self):
        for task,fs in suite():
            g=ingest(self.db,fs,task);self.db.commit()
            g=configure(self.db,g);a=analyze(g)
            if task=='单次试验':
                r=row(a,1,'01')
                assert r['spec']=='符合' and r['ref']['d']==.2 and r['ref']['rate']==.2 and r['ref']['degradation']=='退化超限'
                assert row(a,1,'02')['ref']['degradation']=='通过' and row(a,1,'03')['ref']['rate']==None
            if task=='顺序模拟':
                assert len(a['attempts'])==3
                assert [row(a,i,'01')['adj']['rate'] for i in [1,2]]==[.1,.1] and row(a,2,'01')['initial']['rate']==.21
            if task=='长时间试验':
                assert row(a,2,'01')['spec']=='缺测' and row(a,3,'01')['initial']['d']==12
                assert row(a,6,'01')['adj']['elapsed']==160
            if task=='阶梯试验':
                z=a['matrix'][-1]
                assert [z[k] for k in ('fail','joined','dead','total','out','remaining')]==[1,3,2,5,1,2]
                g['nodes'][-1]['events']['4']='参加缺测'
                assert analyze(g)['matrix'][-1]['pending']==1

    def test_identity_backup(self):
        groups=[]
        for i in [0,2]:
            fs=[sample('initial',i,[('01','1mA'),('02','2mA')]),sample('last',i+1,[('02','4mA'),('01','3mA')])]
            g=ingest(self.db,fs,str(i));self.db.commit()
            old=g['samples']['01']
            g=edit(self.db,g['id'],dict(v=g['v'],op='批次',batch='A',status='已知',reason='补录验证'))
            self.db.commit()
            assert g['samples']['01']==old and row(analyze(g),1,'01')['ref']['d']==2
            groups.append(g)
        assert groups[0]['samples']['01']!=groups[1]['samples']['01']
        with self.assertRaises(ValueError):link(g,g['nodes'][0],{'01':'X','02':'X'})
        assert len(candidate(['A1','B1'],'1'))==2
        b=self.path.with_name('backup.sqlite');rest=self.path.with_name('restored.sqlite')
        backup(self.path,b);backup(b,rest)
        with database(rest) as db:
            assert list(listing(db))==list(listing(self.db))
            assert db.execute('select count(*) from files').fetchone()[0]==4

    def test_comparability(self):
        g=ingest(self.db,[sample('A',0,[('01','1mA')]),sample('B',1,[('01','2mA')],'VR=20V')])
        assert not any(r['adj']['d'] is not None for r in analyze(g)['comparisons'])
        assert judge(1,None,1)=='边界待核' and judge(1,None,1,'','≤')=='符合'
        assert judge(0,None,None)=='未给限值'
        assert read('0μA')[0]==0 and read('OL')[-1]=='超量程' and read('<3uA')[-1]=='不等式'
        assert delta(-1,2)==(3,None)

    def test_partial_mapping_never_becomes_a_retest(self):
        from comparison import comparison
        from report import build
        g=ingest(self.db,[sample('A',0,[('01','1mA')]),
                          sample('B',1,[('01','1.1mA'),('02','1.2mA')])],confirm=False)
        link(g,g['nodes'][0],{'01':'01'})
        link(g,g['nodes'][1],{'02':'01'})
        a=analyze(g)
        assert a['formal']==['01'] and a['stats'][1]['repeat']==0
        assert row(a,1,'01')['count']==1 and row(a,1,'01')['ref']['d']==.2
        assert len(comparison(g,a)['rows'])==2
        report=build(g,0,1,'test','now')[1]['rows'][4:]
        assert len(report)==2 and report[0][1]==1 and report[0][2]==1.2 and report[0][3]['v']==0.2
        assert report[1][2]==1.1 and report[1][3] is None and '待配对' in report[1][0]

    def test_placeholder_and_instrument_case(self):
        from report import build
        from comparison import comparison
        name,data=sample('A',0,[('01','OL'),('02','0.8mA'),('03','1')])
        data=data.replace(b'01,P,P',b'01,*f,P').replace(b'02,P,P',b'02,p,P')
        g=ingest(self.db,[(name,data),sample('B',1,[('01','1mA'),('02','900uA'),('03','1mA')])])
        a=analyze(g)
        assert (a['stats'][0]['p'],a['stats'][0]['f'])==(2,1)
        assert len(comparison(g,a)['columns'])==1 and a['stats'][0]['bad']==['01']
        assert row(a,1,'01')['ref']['d'] is None and row(a,1,'03')['ref']['d'] is None
        assert row(a,1,'02')['ref']['d']==.1 and row(a,0,'03')['current'] is None
        failure,measure=build(g,0,1,'test','now')
        assert measure['rows'][4][1]=='OL' and failure['rows'][4][4]==1 and failure['rows'][4][6]=='01'
        assert read('1e-999A')[0] is None

    def test_effective_limit_consistency(self):
        from report import build
        from comparison import comparison
        g=ingest(self.db,[sample('A',0,[('01','1mA')]),sample('B',1,[('01','1.7mA')])])
        pk=row(analyze(g),0,'01')['pk']
        g.update(accept=dict(required=[pk],allowed=0,missing='待判定'),
                 rules=[dict(key=pk,param='IR',spec='≤',unit='mA',limit=2)])
        for limit,fail in [(2,False),(1.6,True)]:
            g['rules'][0]['limit']=limit
            a=analyze(g)
            assert next(r for r in a['records'] if r['i']==1 and r['pk']==pk)['result']=='超规'
            assert (a['conclusion']=='不通过')==fail
            assert comparison(g,a)['rows'][0]['alert']==fail
            assert build(g,0,1,'test','now')[0]['rows'][5][2]==int(fail)

    def test_unique_suffixes_only(self):
        from engine import candidates
        m=candidates(['S01','B2','A3','B3','4'],['1','X2','Y2','3','4'])
        assert m=={'1':[],'X2':[],'Y2':[],'3':['A3','B3'],'4':['4']}
        assert candidates(['S01'],['01'])=={'01':['S01']}

    def test_reordered_initial_threshold(self):
        g=ingest(self.db,dict(suite())['顺序模拟'])
        self.db.commit()
        pk=row(analyze(g),0,'01')['pk']
        g=edit(self.db,g['id'],dict(op='判据',v=g['v'],reason='相对初测',accept={},ohm=False,rules=[
            dict(key=pk,param='IR',direction='增幅',op='≤',pct=5,source='模拟',version='v1',ref=g['nodes'][0]['id'])]))
        self.db.commit()
        nodes=[dict(id=g['nodes'][i]['id']) for i in (1,0,2)]
        g=edit(self.db,g['id'],dict(op='历程',v=g['v'],reason='重新排序',nodes=nodes))
        assert row(analyze(g),2,'01')['initial']['degradation']=='退化超限'

    def test_stage_confirmation_requires_verified_id(self):
        g=ingest(self.db,[sample('A',0,[('01','1mA')]),sample('B',1,[('02','1mA')])])
        self.db.commit()
        g=get(self.db,g['id'])
        nodes=[dict(id=n['id']) for n in g['nodes']]
        nodes[1]['events']={'01':'失效'}
        with self.assertRaisesRegex(ValueError,'核实本阶段'),self.db:
            edit(self.db,g['id'],dict(op='历程',v=g['v'],reason='未核实',nodes=nodes))
        assert get(self.db,g['id'])==g


    def test_revoking_failure_restores_legacy_status(self):
        g=ingest(self.db,dict(suite())['阶梯试验'],task='阶梯试验')
        self.db.commit()
        g=configure(self.db,g)
        def mark(group,flag):
            nodes=[dict(id=n['id']) for n in group['nodes']]
            events=group['nodes'][-1]['events'].copy()
            if flag:events['4']='失效'
            else:events.pop('4')
            nodes[-1]['events']=events
            updated=edit(self.db,group['id'],dict(v=group['v'],op='历程',nodes=nodes,reason='失效确认'))
            self.db.commit()
            return updated
        failed=mark(g,True)
        assert failed['nodes'][-1]['events']['4']=='失效'
        assert mark(failed,False)['nodes'][-1]['events']==g['nodes'][-1]['events']

    def test_full_selection_dedup(self):
        fs=[sample('A',0,[('01','1mA'),('02','1.2mA')])]
        g=ingest(self.db,fs)
        self.db.commit()
        parts,_=preview(self.db,fs)
        item=dict(index=0,sha=parts[0]['sha'],include=['02','01'])
        config=dict(gid=g['id'],v=g['v'],items=[item])
        assert import_group(self.db,parts,fs,config)['v']==g['v']
        self.db.commit()
        with self.assertRaisesRegex(ValueError,'重复'),self.db:
            import_group(self.db,parts,fs,dict(config,items=[item,item]))

    def test_explicit_file_rules(self):
        first=sample('A',0,[('01','1mA')])
        name,b=sample('B',1,[('01','1.2mA')])
        b+='\r\nIR相对初始增幅≤10%\r\n整项接收：必测IR，允许失效数≤0，缺测待判定'.encode()
        g=ingest(self.db,[first,(name,b)])
        a=analyze(g)
        assert row(a,1,'01')['ref']['degradation']=='退化超限'
        assert a['conclusion']=='原文件有接收条件，待确认范围'
        g['accept']=dict(required=[row(a,1,'01')['pk']],allowed=0,missing='待判定',degradation=True)
        assert analyze(g)['conclusion']=='不通过'


if __name__=='__main__':unittest.main(verbosity=2)
