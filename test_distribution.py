"""独立库的画布回归。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from examples import ingest, sample
from store import database, edit, backup, save
from distribution import catalog, curves, profiles, save_profile, distribution_tabs


class Distribution(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.path=Path(self.tmp.name)/'dist.sqlite'
        self.ctx=database(self.path)
        self.db=self.ctx.__enter__()

    def tearDown(self):
        self.ctx.__exit__(None,None,None)
        self.tmp.cleanup()

    def add(self,batch,data,model='X'):
        g=ingest(self.db,data,group=batch)
        g.update(model=model,batch=batch,status='已知')
        if len(g['nodes'])==1:g['nodes'][0]['label']='初始静态'
        save(self.db,g,'批次','模拟')
        self.db.commit()
        return g

    def refs(self,model='X'):
        return [s['ref'] for s in catalog(self.db,model)['sources']]

    def test_weighted_merge_and_export(self):
        self.add('A',[sample('single',0,[('01','1mA'),('02','2mA')])])
        self.add('B',[sample('single',1,[('01','6000uA')])])
        req=dict(refs=self.refs(),name='全部',base=True)
        s=curves(self.db,[req],'mA')[0]
        self.assertEqual((s['n'],s['avg'],s['median']),(3,3,2))
        self.assertAlmostEqual(s['sd'],7**.5)
        tables=distribution_tabs(self.db,dict(curves=[req],unit='mA'))
        self.assertEqual(tables[0]['rows'][5][4:6],[3,3])
        self.assertEqual(sorted(r[9] for r in tables[1]['rows'][5:]),[1,2,6])
        self.assertEqual(len(tables),2)

    def test_zero_single_invalid(self):
        self.add('A',[sample('single',0,[('01','0mA'),('02','0mA'),('03','OL'),('04','-')])])
        z=curves(self.db,[dict(refs=self.refs())],'mA')[0]
        self.assertEqual((z['n'],z['sd'],z['cv']),(2,0,None))
        self.add('B',[sample('single',1,[('01','1mA')])])
        one=curves(self.db,[dict(refs=self.refs()[:1])],'mA')[0]
        self.assertIsNone(one['sd'])

    def test_retest_selection_and_outdated_ref(self):
        g=self.add('A',[sample('single',0,[('1','1mA'),('1','3mA')])])
        req=dict(refs=self.refs()*2)
        self.assertEqual(curves(self.db,[req],'mA')[0]['values'],[1])
        n=g['nodes'][0];p=n['parts'][0]
        edit(self.db,g['id'],dict(op='选用重测',v=g['v'],node=n['id'],sample='1',
             key=p['uid']+'-'+str(p['rows'][1]['line']),reason='模拟'))
        self.db.commit()
        with self.assertRaisesRegex(ValueError,'已更新'):curves(self.db,[req],'mA')
        self.assertEqual(curves(self.db,[dict(refs=self.refs())],'mA')[0]['values'],[3])

    def test_confirmed_failure_filter(self):
        g=self.add('A',[sample('single',i,[('1','1mA'),('2','1.1mA')]) for i in range(2)])
        nodes=[dict(id=n['id'],label=str(i)) for i,n in enumerate(g['nodes'])]
        nodes[0]['events']={'1':'失效'}
        edit(self.db,g['id'],dict(op='历程',v=g['v'],nodes=nodes,reason='模拟'))
        self.db.commit()
        reqs=[dict(refs=[ref]) for ref in self.refs()]
        self.assertEqual([s['n'] for s in curves(self.db,reqs,'mA')],[1,2])
        self.assertEqual([s['n'] for s in curves(self.db,[dict(r,exclude=True) for r in reqs],'mA')],[1,1])
        with self.assertRaises(ValueError):curves(self.db,[dict(refs=self.refs())],'mA')

    def test_same_device_multiple_nodes_once(self):
        g=self.add('A',[sample('single',i,[('1',str(i+1)+'mA')]) for i in range(2)])
        for n in g['nodes']:n['label']='初始静态'
        save(self.db,g,'历程','模拟');self.db.commit()
        self.assertEqual(curves(self.db,[dict(refs=self.refs())],'mA')[0]['values'],[1])

    def test_separate_conditions_and_dimensions(self):
        self.add('A',[sample('single',0,[('1','1mA')])])
        self.add('B',[sample('single',1,[('1','1mA')],condition='VR=20V')])
        with self.assertRaisesRegex(ValueError,'条件'):curves(self.db,[dict(refs=self.refs())],'mA')
        with self.assertRaisesRegex(ValueError,'单位'):curves(self.db,[dict(refs=self.refs())],'V')
        self.assertEqual(len(curves(self.db,[dict(refs=[ref]) for ref in self.refs()],'mA')),2)

    def test_profile_alias_and_backup(self):
        self.add('A',[sample('single',0,[('1','1mA')])])
        name,data=sample('single',1,[('1','1200uA')])
        self.add('B',[(name,data.replace(b',IR',b',Leak'))],model='Y')
        req=dict(refs=self.refs())
        with self.assertRaisesRegex(ValueError,'同一参数'):
            curves(self.db,[req,dict(refs=self.refs('Y'))],'mA')
        p=save_profile(self.db,dict(model='Y',brand='B',type='Diode',voltage='650.0',current='75',aliases={'Leak':'IR'}))
        self.db.commit()
        self.assertEqual(p['voltage'],'650')
        with self.assertRaisesRegex(ValueError,'资料已更新'),self.db:save_profile(self.db,dict(model='Y'))
        s=curves(self.db,[req,dict(refs=self.refs('Y'))],'mA')
        self.assertEqual(s[1]['values'],[1.2])
        dest=self.path.with_name('restored.sqlite')
        backup(self.path,dest)
        with database(dest) as db:self.assertEqual(profiles(db)['Y'],p)


if __name__=='__main__':unittest.main(verbosity=2)
