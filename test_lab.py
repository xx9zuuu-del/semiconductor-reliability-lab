import unittest,io,zipfile,os,shutil,subprocess
from tempfile import TemporaryDirectory
from collections import Counter
from pathlib import Path
from openpyxl import load_workbook
from examples import sample,ingest,suite,configure,OUT
from store import get,edit,database,listing,preview,identifiers,link,backup,parse,import_group,save
from engine import analyze,read,judge,candidate,delta,NONE
from scenarios import scenario_kind

def files(mask):
    result=[(str(p),p.read_bytes()) for p in Path('原始数据').rglob(mask) if p.is_file()]
    assert result,mask
    return result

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

    def group(self,mask,confirm=True):
        g=ingest(self.db,files(mask),confirm=confirm)
        self.db.commit()
        return g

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

    def test_scenario_legacy_group(self):
        from app import app
        from unittest.mock import patch
        g=self.group('*66048*.csv')
        del g['kind']  # 模拟没有类型字段的旧快照
        save(self.db,g,'导入','旧组兼容性测试')
        self.db.commit()
        g=get(self.db,g['id'])
        for count,kind in [(1,'single'),(2,'pair'),(3,'sequence')]:
            assert scenario_kind(dict(g,nodes=g['nodes'][:count]))==kind
        with patch.dict(app.config,DB=self.path,TESTING=True):
            client=app.test_client()
            headers={'X-Lab':'1'}
            groups=client.post('/api/list',json={},headers=headers).get_json()['groups']
            r=client.post('/api/load',json=dict(id=g['id'],base=1,end=2),headers=headers).get_json()
        assert groups[0]['kind']==r['kind']=='sequence'
        assert [s['label'] for s in r['a']['stats']]==['静态','高低温100c','IFSM']
        t=row(r['a'],2,'29')
        assert (t['adj']['d'],t['initial']['d'])==(19.622,19.753)
        assert row(r['a'],2,'23')['initial']['d']==389.058
        assert get(self.db,g['id'])==g

    def test_scenario_time_import(self):
        fs=files('SGTP*-HTRB*')
        parts,errors=preview(self.db,fs)
        assert not errors
        # 模拟核实同程序的六个区块，末次实际累计值与文件名计划不同。
        items=[dict(index=i,sha=p['sha'],hours=p['info']['plan'],
                    mapping={s:candidate(parts[0]['ids'],s)[0] for s in p['ids']})
               for i,p in enumerate(parts) if p['device']==parts[0]['device']]
        items[-1]['hours']=505.25
        cfg=dict(task='HTRB',group='演示',model=parts[0]['info']['model'],kind='time',
                 status='原始资料未记录',confirm=True,items=items)
        invalid=[*items[:-1],dict(items[-1],hours=167)]
        with self.assertRaisesRegex(ValueError,'时长'),self.db:
            import_group(self.db,parts,fs,dict(cfg,items=invalid))
        assert not list(listing(self.db)) and not self.db.execute('select 1 from files').fetchone()
        parts,_=preview(self.db,fs)
        g=import_group(self.db,parts,fs,cfg)
        self.db.commit()
        assert scenario_kind(g)=='time' and g['nodes'][-1]['links']['1']=='S1'
        a=analyze(get(self.db,g['id']))
        assert [s['plan'] for s in a['stats']]==[0,20,48,72,168,504]
        assert [s['paired'] for s in a['stats']]==[0,10,10,10,10,10]
        t=row(a,5,'S1','ICES')
        assert (t['adj']['elapsed'],t['initial']['elapsed'],t['adj']['d'])==(337.25,505.25,.035)

    def test_scenario_rest_and_time_validation(self):
        g=self.group('英飞凌新封装*')
        assert scenario_kind(g)=='time'
        assert all(s['hours'] is None for s in analyze(g)['stats'])
        nodes=[dict(id=n['id'],hours=n['plan']) for n in g['nodes']]
        g=edit(self.db,g['id'],dict(v=g['v'],op='历程',reason='模拟核实',nodes=nodes))
        self.db.commit()
        assert [n['hours'] for n in g['nodes']]==[0,24,168,504,504]
        assert g['nodes'][-1]['rest']=='静置五天'
        nodes[-2]['hours']=None
        for hours in (167,-1,True,float('inf'),float('nan')):
            nodes[-1]['hours']=hours
            with self.subTest(hours=hours),self.assertRaisesRegex(ValueError,'时长'),self.db:
                edit(self.db,g['id'],dict(v=g['v'],op='历程',reason='异常累计时长',nodes=nodes))
        assert get(self.db,g['id'])==g

    def test_scenario_step_markers(self):
        g=self.group('*IFSM摸底*')
        assert scenario_kind(g)=='step'
        a=analyze(g)
        assert [t['i'] for t in a['matrix']]==[1,2,3,4,5,6]
        for t in a['matrix']:
            assert t['unit']=='' and (t['joined'],t['pending'],t['dead'])==(3,3,0)
            assert set(t['cells'].values())=={'待定'}
        assert 'history' not in a and not any(t['fail'] for t in a['matrix'])
        g['nodes'][2]['events']['1']='失效'
        a=analyze(g)
        self.assertIsNotNone(row(a,3,'1')['current'])
        for key in ('adj','initial','ref'):
            self.assertIsNone(row(a,3,'1')[key]['d'])
        self.assertEqual(a['matrix'][-1]['dead'],1)
        self.assertEqual(a['stats'][3]['paired'],2)
        from comparison import comparison
        self.assertIn('失效后未参加',comparison(g,a)['rows'][0]['status'])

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

    def test_inventory(self):
        bs,errors=preview(self.db,files('*.*'))
        assert not errors and len(bs)==135 and sum(len(p['rows']) for p in bs)==3604
        assert not list(listing(self.db))

    def test_ltl(self):
        g=self.group('*66048*.csv',False)
        a=analyze(g,1)
        assert not a['formal'] and not any(r['adj']['d']!=None for r in a['comparisons'])
        m={n['id']:{s:s for s in identifiers(n)} for n in g['nodes']}
        g=edit(self.db,g['id'],dict(v=g['v'],op='配对',reason='模拟核实',mapping=m))
        self.db.commit()
        with database(self.path) as db:a=analyze(get(db,g['id']),1)
        assert len(a['attempts'])==168 and len(a['formal'])==50
        assert [(r['ids'],r['total'],r['p'],r['f']) for r in a['stats']]==[(50,50,50,0)]*2+[(50,68,41,27)]
        assert Counter(r['id'] for r in a['attempts'] if r['pf']=='*F')=={str(i):3 for i in [23,25,26,27,28,30,31,41,44]}
        assert [r['line'] for r in a['attempts'] if r['id']=='23' and r['i']==2]==[38,39,40]
        r=[r for r in a['records'] if r['line']==38 and r['i']==2]
        assert [x['v'] for x in r]==[None,1.438,392.2,1.208] and [x['excess'] for x in r[2:]]==[342.2,1198.792]
        assert row(a,2,'23')['current']==392.2 and row(a,2,'23')['adj']['d']==389.11
        t=row(a,2,'29')
        assert t['ref']['d']==19.622 and round(100*t['ref']['rate'],2)==495.76 and t['spec']=='符合'
        assert t['ref']['degradation']==a['conclusion']==NONE
        assert t['lines']=='54' and row(a,1,'29')['lines']=='43'
        picked=edit(self.db,g['id'],dict(v=g['v'],op='选用重测',node=g['nodes'][2]['id'],sample='23',key=next(t['key'] for t in a['attempts'] if t['i']==2 and t['line']==39),reason='测试'))
        assert row(analyze(picked),2,'23','VF')['current']==1.446
        assert len(analyze(picked)['attempts'])==168

    def test_missing(self):
        a=analyze(self.group('*66050*.csv'))
        assert [s['ids'] for s in a['stats']]==[50,50,45]
        assert [s for s in a['ids'] if row(a,2,s)['spec']=='缺测']==list('12345')
        assert not a['matrix']

    def test_ladder(self):
        ns=self.group('*IFSM摸底*')['nodes']
        assert [n['level'] for n in ns]==['','450','460','470','480','490','500']
        assert [n['parts'][0]['marker'] for n in ns]==[None,16,20,24,28,32,36]
        assert all(not n['unit'] and len(identifiers(n))==3 and n['parts'][0]['head']==8 for n in ns)
        assert [r['line'] for r in ns[0]['parts'][0]['rows']]==[13,14,15]

    def test_prefix(self):
        g=self.group('C4D*H3TRB*',False);n,m=g['nodes']
        assert analyze(g)['stats'][1]['paired']==0
        link(g,n,{s:s for s in identifiers(n)})
        link(g,m,{s:candidate(identifiers(n),s)[0] for s in identifiers(m)})
        assert analyze(g)['stats'][1]['paired']==5

    def test_tg(self):
        n,m=self.group('TG140*H3TRB*')['nodes']
        assert set(identifiers(m))-set(identifiers(n))=={'40'} and len(identifiers(n))==19

    def test_time(self):
        ns=self.group('SGTP*-HTRB*',False)['nodes']
        assert [n['plan'] for n in ns]==[0,20,48,48,72,168,504]
        assert len(set(n['parts'][0]['device'] for n in ns[2:4]))==2
        assert not set(identifiers(ns[2]))&set(identifiers(ns[3]))
        assert identifiers(ns[-1])[0]=='1' and identifiers(ns[0])[0]=='S1'

    def test_duplicate_cols(self):
        cs=parse(*files('aa2.csv')[0])[0][0]['cols'][1:]
        assert len(cs)==6 and len(set(c['cond'][0][1] for c in cs))==6
        assert [c['limits'][0] for c in cs]==['40uA']+['-']*5
        n,m=self.group('英飞凌新封装*504*',False)['nodes']
        assert len(identifiers(n))==10 and len(identifiers(m))==8 and m['rest']=='静置五天'
        cs=[c for c in n['parts'][0]['cols'] if c['name']=='BVCES']
        assert [c['limits'][1] for c in cs]==['-','1400V']
        assert [c['cond'][1][1] for c in cs]==['ICE=1mA','ICE=40uA']

    def test_dedup(self):
        g=self.group('*500K*.csv')
        for mask in ['*500K*.xlsx','*500K*.csv']:
            g=ingest(self.db,files(mask),existing=g);self.db.commit()
        assert len(analyze(g)['attempts'])==18 and len(g['nodes'][0]['parts'][0]['sources'])==2
        assert self.db.execute('select count(*) from files').fetchone()[0]==2
        previous=edit(self.db,g['id'],dict(op='回滚导入',v=g['v'],target=g['v'],reason='回退验证'))
        assert len(previous['nodes'][0]['parts'][0]['sources'])==1

    def test_sic(self):
        g=self.group('SIC MOS*')
        assert [c[1] for c in g['nodes'][0]['parts'][0]['cols'][1]['cond']]==['IDS=11mA','VGS=18V','Delay=10mS','t_float=10mS']
        a=analyze(g)
        assert sum(r['id']=='7' and r['pf']=='*F' for r in a['attempts'])==3
        assert row(a,0,'1','RDS(ON)')['current']==None
        g['ohm']=True
        assert row(analyze(g),0,'1','RDS(ON)')['current']==24.76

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
        report=build(g,0,1,'test','now')[0]['rows'][5:]
        assert len(report)==2 and report[0][4]==1.2 and report[1][4]==1.1
        assert report[1][5] is None and '待配对' in report[1][1]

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
        m,s=build(g,0,1,'test','now')
        assert m['rows'][5][3]=='OL' and s['rows'][5][3]==1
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
            assert build(g,0,1,'test','now')[1]['rows'][6][4]==int(fail)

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

    def test_list_summary_parity(self):
        from comparison import trial_metrics
        g=self.group('*66048*.csv')
        detail=analyze(g)
        summary=analyze(g,summary=True)
        assert trial_metrics(detail)==trial_metrics(summary)
        for key in ('ids','stats','first','conclusion','matrix','params'):
            assert summary[key]==detail[key]
        assert 'attempts' not in summary and 'records' not in summary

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

    def test_permutation_history(self):
        from report import build
        g=self.group('*66048*.csv')
        old=build(g,1,2,'a','t','29')
        for n in g['nodes']:n['parts'][0]['rows'].reverse()
        new=build(g,1,2,'a','t','29')
        for t in [old,new]:
            rows={line[0]:line for line in t[0]['rows'][5:]}
            assert rows['29'][12]['v']==19.622 and rows['23'][12]['v']==389.11
            assert rows['23'][6]==1.438 and rows['23'][16]==1.208
        assert old[0]['rows'][5][0]!=new[0]['rows'][5][0]

    def test_report_archive_and_restore(self):
        from app import app
        import hashlib
        app.config.update(DB=self.path,TESTING=True)
        g=self.group('*66048*.csv')
        client=app.test_client()
        response=client.post('/api/report',json=dict(id=g['id'],v=g['v'],base=1,end=2,focus='29'),headers={'X-Lab':'1'})
        assert response.status_code==200
        url=response.get_json()['url']
        assert response.get_json()['reports'][0]['id']==url.split('/')[-1]
        original=client.get(url).data
        wb=load_workbook(io.BytesIO(original),data_only=True)
        self.assertEqual(wb.sheetnames,['测量表','失效汇总'])
        assert wb.active.max_row==55 and wb.active['B34'].value=='29'
        assert [wb.active[x+'34'].value for x in 'JKM']==[3.827,3.958,23.58]
        assert wb.active['N34'].value==19.622 and wb.active['N28'].value==389.11
        assert '行38' in wb.active['T28'].value and '行40' in wb.active['T28'].value
        assert [wb['失效汇总'][x+'8'].value for x in 'CDEHIJ']==[50,68,9,9,.18,0]
        wb.close()
        edited=edit(self.db,g['id'],dict(op='判据',v=g['v'],reason='第二版',accept={},ohm=False,
           rules=[dict(param='IR',op='≤',pct=1,direction='增幅',version='测试2',source='模拟')]))
        self.db.commit()
        assert row(analyze(edited,1),2,'29')['ref']['degradation']=='退化超限'
        assert row(analyze(get(self.db,g['id'],g['v']),1),2,'29')['ref']['degradation']==NONE
        b=self.path.with_name('copy.sqlite')
        backup(self.path,b)
        dest=self.path.with_name('restored.sqlite')
        backup(b,dest)
        app.config['DB']=dest
        assert client.get(url).data==original
        with database(dest) as db:
            assert all(hashlib.sha256(r[1]).hexdigest()==r[0] for r in db.execute('SELECT * FROM files'))
            assert len(analyze(get(db,g['id']))['attempts'])==168

    def test_wide_single_device(self):
        from comparison import comparison
        g=self.group('C4D*H3TRB*',False)
        n,m=g['nodes']
        pending=comparison(g,analyze(g))
        assert all(not s['paired'] and all(c['delta'] is None for c in s['values']) for s in pending['rows'])
        link(g,n,{s:s for s in identifiers(n)})
        link(g,m,{s:candidate(identifiers(n),s)[0] for s in identifiers(m)})
        v=comparison(g,analyze(g))
        assert len(v['rows'])==5 and [x['name'] for x in v['columns']]==['VF','IR','BVR']
        assert [x['delta'] for x in v['rows'][0]['values']]==[.001,-4.03,10]
        assert v['rows'][0]['status']=='符合'

    def test_wide_repeated_columns(self):
        from comparison import comparison
        g=self.group('aa2.csv')
        view=comparison(g,analyze(g))
        assert len({x['title'] for x in view['columns']})==6
        assert len({x['condition'] for x in view['columns']})==6
        assert all(len(r['values'])==6 for r in view['rows'])

    def test_wide_unpaired(self):
        from comparison import comparison
        g=self.group('*66048*.csv',False)
        view=comparison(g,analyze(g,1))
        assert len(view['rows'])==50 and not any(r['paired'] for r in view['rows'])
        assert all(x['delta'] is None for r in view['rows'] for x in r['values'])

    def test_scenario_reports(self):
        from report import build
        g=self.group('英飞凌新封装*')
        tabs=build(g,0,4,'test','now')
        assert len(tabs)==2 and '计划 504 h' in tabs[0]['rows'][4][8]
        assert '静置五天' in tabs[0]['rows'][4][10]
        g=ingest(self.db,files('*66048*.csv'),group='顺序')
        tabs=build(g,0,2,'test','now',ref='initial',pct=True)
        assert abs(tabs[0]['rows'][27][12]['v']-389.058/3.142)<1e-9
        pair=build(g,1,2,'test','now',view='pair')
        assert len(pair[1]['rows'])==7 and pair[0]['rows'][27][8]['v']==389.11
        assert 'M2−M1' in pair[0]['rows'][4][8]

    def test_simple_failure_confirmation(self):
        from report import build
        g=self.group('*66048*.csv')
        def record(g,events):
            nodes=[dict(id=n['id']) for n in g['nodes']]
            nodes[1]['events']=events
            g=edit(self.db,g['id'],dict(v=g['v'],op='历程',nodes=nodes,reason='确认或撤销失效'))
            self.db.commit()
            return g
        g=record(g,{'23':'失效'})
        a=analyze(g)
        assert sum(t['fail'] for t in a['matrix'])==1
        assert row(a,2,'23')['adj']['d'] is None
        tabs=build(g,0,2,'test','now')
        assert '参加' not in tabs[1]['rows'][4] and '累计失效' not in tabs[1]['rows'][4]
        assert tabs[1]['rows'][6][8]==1 and tabs[1]['rows'][6][-1]=='23'
        g=record(g,{})
        assert row(analyze(g),2,'23')['adj']['d']==389.11

    def test_reports(self):
        for name in ('单次试验','长时间试验','顺序试验','阶梯试验'):
            p=OUT/(name+'.xlsx')
            w=load_workbook(io.BytesIO(p.read_bytes()),data_only=True)
            assert w.sheetnames==['测量表','失效汇总']
            assert all(s.sheet_state=='visible' and s.freeze_panes=='E6' and s.auto_filter.ref and s.print_area for s in w)
            assert not any(c.data_type=='e' for s in w for r in s for c in r)
            with zipfile.ZipFile(p) as z:assert not any('externalLinks' in n or 'vbaProject' in n for n in z.namelist())
            if name=='长时间试验':
                assert w.active['H7'].value is None and w.active['K7'].value is None
                assert w.active['Q7'].value==4
            if name=='阶梯试验':
                assert '确认失效' in w.active['C6'].value
                assert '未参加' not in w.active['C6'].value
                assert '参加' not in [c.value for c in w['失效汇总'][5]]
                assert [w['失效汇总'][k+'8'].value for k in 'JK']==[1,2]
            w.close()

    def test_batch_recognition(self):
        from reader import hint
        for batch in ['IV6FE2','IV6FED','IT6H43','IWCEX8']:
            p=hint('CRG75T65BKSSD-'+batch+'-静态-12.01.csv')
            assert (p['model'],p['batch'])==('CRG75T65BKSSD',batch)
        assert hint('2MBI800XNK120-50-HTRB前-12.08.csv')['model']=='2MBI800XNK120-50'
        g=self.group('*IV6FE2*.csv')
        g.update(model='CRG75T65BKSSD-IV6FE2',batch='',group='组 3')
        for n in g['nodes']:
            for p in n['parts']:p['info'].update(model=g['model'],batch='')
        save(self.db,g,'导入','旧数据兼容');self.db.commit()
        for t in [get(self.db,g['id']),next(listing(self.db))]:
            assert (t['model'],t['batch'])==('CRG75T65BKSSD','IV6FE2')

    def test_delete_permanent(self):
        from app import app
        from unittest.mock import patch
        g=self.group('*66048*.csv')
        save(self.db,g,'批次','创建历史')
        self.db.executemany('INSERT INTO reports VALUES(?,?,?,?,?)',[(k,g['id'],g['v'],'time',b'x') for k in ('r1','r2')])
        self.db.commit()
        with patch.dict(app.config,DB=self.path,TESTING=True):
            client=app.test_client()
            def remove(**params):
                return client.post('/api/delete',json=dict(id=g['id'],v=g['v'],confirm=True,**params),headers={'X-Lab':'1'})
            assert remove(target='report',rid='r1').status_code==200
            assert client.get('/report/r1').status_code==404 and client.get('/report/r2').status_code==200
            assert get(self.db,g['id'])['v']==g['v']
            assert remove(target='group').get_json()==dict(reports=1,versions=2,files=3)
            assert client.get('/report/r2').status_code==404
        with database(self.path) as db:
            for name in ['reports','files','versions']:assert db.execute('SELECT COUNT(*) FROM '+name).fetchone()[0]==0
            parts,errors=preview(db,files('*66048*.csv'))
            assert not errors and not any(p['duplicate'] or p['seen'] for p in parts)

    def test_delete_shared_sources(self):
        from store import remove_record,uid
        g=self.group('*66048*.csv')
        other=dict(g,id=uid(),nodes=g['nodes'][:1],group='共享来源')
        del other['v']
        save(self.db,other,'导入','历史引用')
        other['nodes']=[];save(self.db,other,'历程','仅历史保留引用')
        self.db.execute('INSERT INTO reports VALUES(?,?,?,?,?)',('other',other['id'],other['v'],'time',b'test'))
        self.db.commit()
        cfg=dict(v=g['v'],confirm=True,target='group')
        for c in [dict(cfg,v=0),dict(cfg,confirm=False),dict(cfg,target='report',rid='other')]:
            with self.assertRaises(ValueError),self.db:remove_record(self.db,g['id'],c)
        with self.db:remove_record(self.db,g['id'],cfg)
        assert self.db.execute('SELECT hash FROM files').fetchall()[0][0]==g['nodes'][0]['parts'][0]['sha']
        assert self.db.execute('SELECT id FROM reports').fetchone()[0]=='other'

if __name__=='__main__':unittest.main(verbosity=2)
